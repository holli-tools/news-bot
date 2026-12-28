"""
Mobile-first Streamlit reader view for News Bot email links.
Renders extracted article content cleanly with a prominent top link to the original page.
"""

from __future__ import annotations

import base64
import email.utils
import hashlib
import html
import ipaddress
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
from src.storage import get_storage
from src.ui.auth import render_sidebar_auth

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
    st.markdown(
        """
        <style>
            .block-container {
                max-width: 740px !important;
                padding-top: 4.5rem !important;
                padding-bottom: 3rem !important;
                padding-left: 1.1rem !important;
                padding-right: 1.1rem !important;
            }
            [data-testid="stMarkdownContainer"] p,
            [data-testid="stMarkdownContainer"] li {
                font-size: 1.05rem !important;
                line-height: 1.7 !important;
                overflow-wrap: anywhere !important;
                word-break: break-word !important;
            }
            [data-testid="stMarkdownContainer"] blockquote {
                border-left: 3px solid var(--nb-accent, #1D4ED8) !important;
                padding: 0.45rem 0.9rem !important;
                margin: 0.9rem 0 !important;
                background-color: var(--nb-surface-subtle, #F1F5F9) !important;
                border-radius: 0 0.4rem 0.4rem 0 !important;
            }
            [data-testid="stMarkdownContainer"] pre {
                overflow-x: auto !important;
                max-width: 100% !important;
            }
            h1 {
                font-family: var(--nb-font-display, Georgia, serif) !important;
                font-size: clamp(1.5rem, 4.5vw, 2.15rem) !important;
                line-height: 1.2 !important;
                margin-top: 0.35rem !important;
                margin-bottom: 0.25rem !important;
            }
            .nb-reader-notice {
                display: flex;
                align-items: flex-start;
                gap: 0.5rem;
                padding: 0.55rem 0.85rem;
                margin: 0.25rem 0 0.2rem 0;
                border-radius: 0.5rem;
                font-size: 0.94rem;
                line-height: 1.42;
                font-weight: 500;
                overflow-wrap: anywhere;
            }
            .nb-reader-notice-icon {
                flex: 0 0 auto;
                line-height: 1.4;
            }
            .nb-reader-notice-warning {
                background-color: #fffbeb;
                border: 1px solid #fcd34d;
                border-left: 4px solid #d97706;
                color: #92400e;
            }
            .nb-reader-notice-info {
                background-color: #eff6ff;
                border: 1px solid #bfdbfe;
                border-left: 4px solid #2563eb;
                color: #1e3a8a;
            }
            @media (prefers-color-scheme: dark) {
                .nb-reader-notice-warning {
                    background-color: rgba(120, 53, 15, 0.38);
                    border-color: rgba(251, 191, 36, 0.42);
                    border-left-color: #fbbf24;
                    color: #fef3c7;
                }
                .nb-reader-notice-info {
                    background-color: rgba(30, 58, 138, 0.38);
                    border-color: rgba(96, 165, 250, 0.42);
                    border-left-color: #60a5fa;
                    color: #dbeafe;
                }
            }
            @media only screen and (max-width: 600px) {
                .block-container {
                    padding-top: 4.75rem !important;
                    padding-left: 0.9rem !important;
                    padding-right: 0.9rem !important;
                }
                [data-testid="stMarkdownContainer"] p,
                [data-testid="stMarkdownContainer"] li {
                    font-size: 1rem !important;
                    line-height: 1.65 !important;
                }
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _exit_reader_mode() -> None:
    """Clears reader query params and reruns to show the main dashboard."""
    for key in ("read", "rsig"):
        if key in st.query_params:
            del st.query_params[key]
    st.rerun()


def _render_reader_sidebar(is_admin: bool) -> None:
    """Renders a minimal sidebar for returning to the main feed and auth actions."""
    if st.sidebar.button("← Alle News", key="btn_reader_sidebar_back", width="stretch"):
        _exit_reader_mode()
    render_sidebar_auth(is_admin)


def _can_offer_external_link(url: str) -> bool:
    """Returns True only for safe external http(s) URLs that can be linked for the user."""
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


def _render_reader_notice(notice: str, *, is_fallback: bool) -> None:
    """Renders a compact, clearly legible notice box directly above the article title."""
    clean_notice = str(notice or "").strip()
    if not clean_notice:
        return
    icon = "⚠️" if is_fallback else "ℹ️"
    variant = "nb-reader-notice-warning" if is_fallback else "nb-reader-notice-info"
    escaped = html.escape(clean_notice)
    st.markdown(
        f'<div class="nb-reader-notice {variant}" role="status">'
        f'<span class="nb-reader-notice-icon">{icon}</span>'
        f"<span>{escaped}</span>"
        f"</div>",
        unsafe_allow_html=True,
    )


def _render_invalid_url_state(clean_url: str, reason: str) -> None:
    """Shows a clear error message and an external link button when the URL is safely linkable."""
    if _can_offer_external_link(clean_url):
        st.link_button("🔗 Originalartikel öffnen", clean_url, type="primary", width="stretch")
    if reason == "dns_error":
        st.error(
            "Die Domain dieser Artikel-URL konnte nicht aufgelöst werden (DNS-Fehler). "
            "Nutze oben 'Originalartikel öffnen'."
        )
    elif reason == "unsafe_ip":
        st.error(
            "Diese Artikel-URL konnte vom Server nicht abgerufen werden (Sicherheitsprüfung / DNS). "
            "Nutze oben 'Originalartikel öffnen'."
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


def render_reader_page(target_url: str, is_admin: bool) -> None:
    """Renders the dedicated distraction-free reader page for a signed email article link."""
    _apply_reader_styles()
    _render_reader_sidebar(is_admin)

    rsig = str(st.query_params.get("rsig") or "").strip()
    if not is_reader_request_authorized(target_url, rsig, is_admin):
        st.error("Zugriff verweigert: Ungültiger oder fehlender Lesemodus-Link.")
        return

    clean_url = unwrap_and_clean_url(str(target_url or "").strip())
    is_valid, reason = validate_reader_url(clean_url)
    if not is_valid:
        _render_invalid_url_state(clean_url, reason)
        return

    url_hash = hashlib.sha256(clean_url.encode("utf-8")).hexdigest()[:12]
    nonce_key = f"_reader_nonce_{url_hash}"
    refresh_nonce = int(st.session_state.get(nonce_key, 0))

    with st.spinner("Lade Artikel im Lesemodus..."):
        article_dict = _cached_load_reader_article_dict(clean_url, refresh_nonce)
    article = ReaderArticle(**article_dict)
    display_url = article.final_url if article.final_url.startswith(("http://", "https://")) else clean_url

    # Top bar: show reload button only when article did not load cleanly
    show_reload = article.is_fallback or bool(article.notice)
    if show_reload:
        col_orig, col_refresh = st.columns([5, 2])
        with col_orig:
            st.link_button("🔗 Originalartikel öffnen", display_url, type="primary", width="stretch")
        with col_refresh:
            if st.button("🔄 Neu laden", key="btn_reader_refresh", width="stretch"):
                st.session_state[nonce_key] = refresh_nonce + 1
                st.rerun()
    else:
        st.link_button("🔗 Originalartikel öffnen", display_url, type="primary", width="stretch")

    if article.notice:
        _render_reader_notice(article.notice, is_fallback=article.is_fallback)
        st.divider()

    st.title(article.title, anchor=False)
    st.caption(_format_meta_line(article))

    _render_lead_image(article)
    st.divider()
    st.markdown(article.content_markdown, unsafe_allow_html=False)
    st.divider()
    st.link_button("🔗 Originalartikel im Browser öffnen", display_url, width="stretch")
