"""
Mobile-first Streamlit reader view for News Bot email and Feedly links.
Renders clean full-text articles and redirects immediately to the original page
on scraping errors, restrictions, DNS failures, or feeds configured with direct_open.
"""

from __future__ import annotations

import base64
import email.utils
import hashlib
import html
import ipaddress
import json
import logging
import urllib.parse
from dataclasses import asdict
from datetime import datetime
from typing import Any

import streamlit as st

from src.article_reader import ReaderArticle, load_reader_article
from src.auth import get_configured_app_password, verify_reader_url_signature
from src.filters import get_canonical_url, unwrap_and_clean_url
from src.reader_fetcher import validate_reader_url
from src.sources_manager import build_direct_open_matcher
from src.storage import get_storage
from src.ui.auth import render_sidebar_auth
from src.ui.styles import READER_MODE_CSS, build_boot_veil_html, embed_client_script
from src.ui.theme_switcher import render_sidebar_theme_switcher

logger = logging.getLogger(__name__)

READER_CACHE_TTL_SECONDS = 1800
READER_CACHE_MAX_ENTRIES = 100


@st.cache_data(ttl=READER_CACHE_TTL_SECONDS, max_entries=READER_CACHE_MAX_ENTRIES, show_spinner=False)
def _cached_load_reader_article_dict(url: str, refresh_nonce: int) -> dict[str, Any]:
    """Caches reader articles as plain dicts to stay immune to hot-reload class mismatches."""
    article = load_reader_article(url, force_refresh=(refresh_nonce > 0))
    return asdict(article)


def is_reader_request_authorized(target_url: str, rsig: str, is_admin: bool) -> bool:
    """Authorizes reader mode requests via admin role, HMAC signature, or known DB URL."""
    if is_admin:
        return True
    app_pw = get_configured_app_password()
    if not app_pw:
        return True
    clean_url = unwrap_and_clean_url(str(target_url or "").strip())
    if not clean_url:
        return False
    if rsig and verify_reader_url_signature(clean_url, rsig, app_pw):
        return True
    try:
        storage = get_storage()
        if storage.is_url_known(clean_url):
            return True
        canon_url = get_canonical_url(clean_url)
        if canon_url and canon_url != clean_url and storage.is_url_known(canon_url):
            return True
    except Exception as exc:  # noqa: BLE001 - fail closed on any storage error
        logger.warning("Reader authorization DB check failed: %s", exc)
    return False


def _apply_reader_styles() -> None:
    """Applies calm, readable, phone-friendly CSS tailored for long-form articles."""
    st.markdown(f"<style>{READER_MODE_CSS}</style>", unsafe_allow_html=True)


def _exit_reader_mode() -> None:
    """Clears reader query params and reruns to show the main dashboard."""
    for key in ("read", "rsig"):
        if key in st.query_params:
            del st.query_params[key]
    st.session_state.pop("_reader_loaded_key", None)
    st.rerun()


def _render_reader_sidebar(is_admin: bool) -> None:
    """Renders a minimal sidebar for returning to the main feed and auth actions."""
    if st.sidebar.button("← Alle News", key="btn_reader_sidebar_back", width="stretch"):
        _exit_reader_mode()
    st.sidebar.divider()
    render_sidebar_theme_switcher()
    render_sidebar_auth(is_admin)


def _can_offer_external_link(url: str) -> bool:
    """Returns True only for safe external http(s) URLs that can be linked or redirected to."""
    try:
        parsed = urllib.parse.urlparse(str(url or "").strip())
    except ValueError:
        return False
    if parsed.scheme.lower() not in ("http", "https") or parsed.username or parsed.password:
        return False
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname == "localhost" or hostname.endswith((".local", ".internal", ".localhost")):
        return False
    try:
        ip_obj = ipaddress.ip_address(hostname)
        return not (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        )
    except ValueError:
        return True


def _select_safe_redirect_url(primary_url: str, fallback_url: str = "") -> str:
    """Returns the first SSRF-safe external http(s) redirect target, or empty string if unsafe."""
    clean_primary = str(primary_url or "").strip()
    clean_fallback = str(fallback_url or "").strip()

    for candidate in dict.fromkeys(u for u in (clean_primary, clean_fallback) if u):
        if not _can_offer_external_link(candidate):
            continue
        if candidate == clean_fallback and clean_fallback:
            return candidate
        is_ok, reason = validate_reader_url(candidate)
        if is_ok or reason == "dns_error":
            return candidate
    return ""


def _build_redirect_script(target_url: str) -> str:
    """Builds a sandbox-aware JS redirect snippet that avoids blocked top-nav errors in Streamlit iframes."""
    js_url = (
        json.dumps(target_url)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    return (
        "(function() {"
        f" var targetUrl = {js_url};"
        r' if (!targetUrl || !/^https?:\/\//i.test(targetUrl)) return;'
        " var showPopupHint = function(tries) {"
        '   var el = document.getElementById("nb-reader-redirect-hint");'
        "   if (!el) {"
        "     if ((tries || 0) < 20) setTimeout(function() { showPopupHint((tries || 0) + 1); }, 50);"
        "     return;"
        "   }"
        '   el.setAttribute("data-state", "popup-hint");'
        '   el.textContent = "Hinweis: Falls sich kein neuer Tab \\u00f6ffnet, blockiert dein Browser Pop-ups \\u2013 nutze den Button unten oder erlaube Pop-ups f\\u00fcr diese Seite.";'
        " };"
        " var openNewTab = function() {"
        "   showPopupHint();"
        '   try { window.open(targetUrl, "_blank", "noopener,noreferrer"); } catch (e) {}'
        " };"
        " try {"
        "   if (window.top && window.top !== window.self) {"
        "     var canTopNav = true;"
        "     try {"
        "       var fe = window.frameElement;"
        '       if (fe && fe.hasAttribute("sandbox")) {'
        '         var sb = fe.getAttribute("sandbox") || "";'
        r'         if (!/\ballow-top-navigation\b/i.test(sb)) canTopNav = false;'
        "       }"
        "     } catch (e) { canTopNav = false; }"
        "     if (canTopNav) {"
        "       try { window.top.location.replace(targetUrl); return; } catch (e) {}"
        "     }"
        "     openNewTab();"
        "   } else {"
        "     window.location.replace(targetUrl);"
        "   }"
        " } catch (e) { openNewTab(); }"
        "})();"
    )


def _domain_label(url: str) -> str:
    """Extracts a clean display host from a URL."""
    host = (urllib.parse.urlsplit(str(url or "")).hostname or "").strip().lower()
    return host.removeprefix("www.")


def _render_redirect_to_original(
    target_url: str,
    *,
    reason: str,
    title: str = "",
) -> None:
    """Triggers an immediate JS redirect and renders a compact fallback card with a primary link button."""
    if not _can_offer_external_link(target_url):
        st.error("Diese Artikel-URL darf aus Sicherheitsgründen nicht geöffnet werden.")
        return

    domain = _domain_label(target_url)
    clean_reason = str(reason or "").strip() or "Weiterleitung zur Originalseite."
    clean_title = str(title or "").strip()
    show_title = bool(
        clean_title
        and clean_title.lower() not in ("artikel", "ungültiger link", domain.lower())
    )

    title_html = (
        f'<div class="nb-reader-redirect-title">{html.escape(clean_title)}</div>'
        if show_title
        else ""
    )
    domain_html = (
        f'<div class="nb-reader-redirect-domain">Ziel: {html.escape(domain)}</div>'
        if domain
        else ""
    )

    st.markdown(
        '<div class="nb-reader-redirect-card" role="status">'
        '<div class="nb-reader-redirect-header">↗️ Im Originalartikel weiterlesen</div>'
        f"{title_html}"
        f'<div class="nb-reader-redirect-reason">{html.escape(clean_reason)}</div>'
        f"{domain_html}"
        '<div id="nb-reader-redirect-hint" class="nb-reader-redirect-hint"></div>'
        "</div>",
        unsafe_allow_html=True,
    )
    st.link_button("🔗 Originalartikel öffnen", target_url, type="primary", width="stretch")
    embed_client_script(_build_redirect_script(target_url))


def _is_direct_open_reader_url(clean_url: str) -> bool:
    """Returns True if the target URL belongs to a feed configured with direct_open."""
    try:
        matcher = build_direct_open_matcher()
    except Exception as exc:  # noqa: BLE001 - config lookup failure falls back to normal reader
        logger.debug("Direct-open config lookup skipped in reader: %s", exc)
        return False
    if matcher.is_empty:
        return False
    storage = None
    try:
        storage = get_storage()
    except Exception as exc:  # noqa: BLE001 - storage lookup is optional for direct-open check
        logger.debug("Storage lookup skipped for direct-open check: %s", exc)
    return matcher.matches_article(clean_url, storage=storage)


def _format_published_date(raw: str) -> str:
    """Formats RFC-822 or ISO-8601 timestamps into a compact German date string."""
    cleaned = str(raw or "").strip()
    if not cleaned:
        return ""
    for parser in (email.utils.parsedate_to_datetime, datetime.fromisoformat):
        try:
            dt = parser(cleaned)
            if dt is not None:
                return dt.strftime("%d.%m.%Y, %H:%M")
        except (TypeError, ValueError):
            continue
    return cleaned


def _format_meta_line(article: ReaderArticle) -> str:
    """Formats a single compact inline metadata caption for the reader header."""
    published = _format_published_date(article.published)
    parts = [p.strip() for p in (article.site_name, article.author, published) if p and p.strip()]
    parts.append(f"~{article.reading_time_minutes} Min. Lesezeit")
    if article.extractor_used:
        parts.append(f"Extractor: {article.extractor_used}")
    return " · ".join(parts)


def _render_invalid_url_state(reason: str) -> None:
    """Shows a clear fail-closed error message for unsafe or invalid target URLs."""
    if reason == "unsafe_ip":
        st.error(
            "Diese Artikel-URL wurde aus Sicherheitsgründen blockiert (interne oder unzulässige IP-Adresse)."
        )
    else:
        st.error(f"Ungültige Artikel-URL ({reason}).")


def _render_lead_image(article: ReaderArticle) -> None:
    """Safely renders a cached Base64 image or external http(s) lead image."""
    if article.lead_image_b64:
        try:
            img_bytes = base64.b64decode(article.lead_image_b64)
            st.image(img_bytes, width="stretch")
            return
        except Exception as exc:  # noqa: BLE001 - image decode is optional
            logger.debug("Failed to decode cached lead image: %s", exc)
    if article.lead_image_url and article.lead_image_url.startswith(("http://", "https://")):
        try:
            st.image(article.lead_image_url, width="stretch")
        except Exception as exc:  # noqa: BLE001 - external image host failure must not break reader
            logger.debug("Failed to render external lead image: %s", exc)


def render_reader_page(
    target_url: str,
    is_admin: bool,
    *,
    boot_veil: Any | None = None,
    reader_target_key: str = "",
    styles_applied: bool = False,
) -> None:
    """Renders the dedicated distraction-free reader page, releasing the veil only once painted."""
    if not styles_applied:
        _apply_reader_styles()

    local_slot = None
    if boot_veil is None:
        local_slot = st.empty()
        local_slot.markdown(build_boot_veil_html("Artikel wird geladen …"), unsafe_allow_html=True)

    try:
        rsig = str(st.query_params.get("rsig") or "").strip()
        if not is_reader_request_authorized(target_url, rsig, is_admin):
            _render_reader_sidebar(is_admin)
            st.error("Zugriff verweigert: Ungültiger oder fehlender Lesemodus-Link.")
            if reader_target_key:
                st.session_state["_reader_loaded_key"] = reader_target_key
            return

        clean_url = unwrap_and_clean_url(str(target_url or "").strip())
        is_valid, reason = validate_reader_url(clean_url)
        if not is_valid:
            _render_reader_sidebar(is_admin)
            if reason == "dns_error" and _can_offer_external_link(clean_url):
                _render_redirect_to_original(
                    clean_url,
                    reason="Die Domain konnte vom Server nicht aufgelöst werden (DNS-Fehler).",
                )
            else:
                _render_invalid_url_state(reason)
            if reader_target_key:
                st.session_state["_reader_loaded_key"] = reader_target_key
            return

        if _is_direct_open_reader_url(clean_url):
            _render_reader_sidebar(is_admin)
            _render_redirect_to_original(
                clean_url,
                reason="Für diesen Feed ist „Direkt öffnen (ohne Scraper)“ aktiviert.",
            )
            if reader_target_key:
                st.session_state["_reader_loaded_key"] = reader_target_key
            return

        url_hash = hashlib.sha256(clean_url.encode("utf-8")).hexdigest()[:12]
        nonce_key = f"_reader_nonce_{url_hash}"
        refresh_nonce = int(st.session_state.get(nonce_key, 0))

        try:
            article_dict = _cached_load_reader_article_dict(clean_url, refresh_nonce)
            article = ReaderArticle(**article_dict)
        except Exception as exc:  # noqa: BLE001 - unexpected scraper/parser errors redirect safely
            logger.warning("Reader extraction failed unexpectedly for %s: %s", clean_url, exc)
            _render_reader_sidebar(is_admin)
            _render_redirect_to_original(
                clean_url,
                reason="Artikel konnte im Lesemodus nicht geladen werden.",
            )
            if reader_target_key:
                st.session_state["_reader_loaded_key"] = reader_target_key
            return

        _render_reader_sidebar(is_admin)

        if article.is_fallback or bool(article.notice):
            redirect_url = _select_safe_redirect_url(article.final_url, clean_url)
            if redirect_url:
                _render_redirect_to_original(
                    redirect_url,
                    reason=article.notice.strip() or "Artikel konnte im Lesemodus nicht vollständig geladen werden.",
                    title=article.title,
                )
            else:
                st.error("Diese Artikel-URL darf aus Sicherheitsgründen nicht geöffnet werden.")
            if reader_target_key:
                st.session_state["_reader_loaded_key"] = reader_target_key
            return

        display_url = _select_safe_redirect_url(article.final_url, clean_url) or clean_url
        st.link_button("🔗 Originalartikel öffnen", display_url, type="primary", width="stretch")

        st.title(article.title, anchor=False)
        st.caption(_format_meta_line(article))

        _render_lead_image(article)
        st.divider()
        st.markdown(article.content_markdown, unsafe_allow_html=False)
        st.divider()
        st.link_button("🔗 Originalartikel im Browser öffnen", display_url, width="stretch")

        if reader_target_key:
            st.session_state["_reader_loaded_key"] = reader_target_key
    finally:
        if boot_veil is not None:
            boot_veil.empty()
        if local_slot is not None:
            local_slot.empty()
