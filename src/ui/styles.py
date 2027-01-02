"""
UI Styles and client-side CSS module for News Bot.
Encapsulates all layout, responsive design, anti-stale optimizations, and typography rules.
"""

from __future__ import annotations

import hashlib
import html
import time

import streamlit as st

_EARLY_THEME_INIT_JS = r"""
(function() {
    try {
        var norm = function(v) {
            if (typeof v !== "string") return null;
            var c = v.trim().toLowerCase();
            return (c === "light" || c === "dark") ? c : null;
        };
        var lumTheme = function(bg) {
            if (!bg || typeof bg !== "string") return null;
            var m = bg.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([0-9.]+))?\s*\)/i);
            if (!m) return null;
            var a = m[4] === undefined ? 1 : parseFloat(m[4]);
            if (!isFinite(a) || a <= 0) return null;
            var lum = 0.2126 * Number(m[1]) + 0.7152 * Number(m[2]) + 0.0722 * Number(m[3]);
            return lum >= 128 ? "light" : "dark";
        };
        var theme = null;
        try {
            var key = "stActiveTheme-" + window.location.pathname + "-v2";
            var raw = window.localStorage.getItem(key);
            if (raw) {
                theme = norm(raw);
                if (!theme) {
                    var parsed = JSON.parse(raw);
                    if (parsed && typeof parsed === "object") {
                        theme = norm(parsed.name || parsed.base || "");
                    }
                }
            }
        } catch (e) {}
        if (!theme) {
            var appEl = document.querySelector('[data-testid="stApp"]');
            if (appEl) {
                var cs = window.getComputedStyle(appEl);
                theme = norm(cs.colorScheme) || lumTheme(cs.backgroundColor);
            }
        }
        if (!theme) {
            try { theme = norm(window.localStorage.getItem("nb_theme_fallback_v1")); } catch (e) {}
        }
        if (!theme && window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
            theme = "light";
        }
        var resolved = theme || "dark";
        document.documentElement.dataset.appTheme = resolved;
        document.documentElement.style.colorScheme = resolved;
    } catch (e) {}
})();
"""

_LIGHT_THEME_TOKENS_CSS = """
        --nb-bg: #F8FAFC;
        --nb-surface: #FFFFFF;
        --nb-surface-subtle: #F1F5F9;
        --nb-surface-hover: #E2E8F0;
        --nb-ink: #0F172A;
        --nb-ink-secondary: #1E293B;
        --nb-muted: #475569;
        --nb-placeholder: rgba(71, 85, 105, 0.62);
        --nb-border: #E2E8F0;
        --nb-border-strong: #CBD5E1;
        --nb-accent: #0284C7;
        --nb-accent-hover: #0369A1;
        --nb-accent-soft: rgba(2, 132, 199, 0.1);
        --nb-accent-shadow: 0 2px 6px rgba(2, 132, 199, 0.24);
        --nb-link: #0369A1;
        --nb-link-hover: #075985;
        --nb-on-primary: #FFFFFF;
        --nb-shadow-card: 0 4px 14px rgba(15, 23, 42, 0.06);

        /* Status Badges, Pills & Notices (Light - High WCAG-AA Contrast) */
        --nb-info-bg: #E0F2FE;
        --nb-info-border: #7DD3FC;
        --nb-info-accent: #0284C7;
        --nb-info-ink: #0369A1;

        --nb-success-bg: #DCFCE7;
        --nb-success-border: #86EFAC;
        --nb-success-accent: #16A34A;
        --nb-success-ink: #166534;
        --nb-success-close: #166534;
        --nb-success-close-hover: #14532D;

        --nb-warning-bg: #FEF3C7;
        --nb-warning-border: #FCD34D;
        --nb-warning-accent: #D97706;
        --nb-warning-ink: #92400E;
        --nb-warning-close: #92400E;
        --nb-warning-close-hover: #78350F;

        --nb-error-bg: #FEE2E2;
        --nb-error-border: #FCA5A5;
        --nb-error-accent: #DC2626;
        --nb-error-ink: #991B1B;
        --nb-error-close: #991B1B;
        --nb-error-close-hover: #7F1D1D;

        --nb-badge-neutral-bg: #F1F5F9;
        --nb-badge-neutral-border: #CBD5E1;
        --nb-badge-neutral-ink: #334155;
        --nb-kpi-bg: #F1F5F9;
        --nb-kpi-ink: #1E293B;

        /* Interactive Icon Tokens (Light) */
        --nb-feedback-idle: #64748B;
        --nb-feedback-hover-bg: rgba(15, 23, 42, 0.08);
        --nb-feedback-up-ink: #166534;
        --nb-feedback-up-bg: #DCFCE7;
        --nb-feedback-up-border: #86EFAC;
        --nb-feedback-down-ink: #991B1B;
        --nb-feedback-down-bg: #FEE2E2;
        --nb-feedback-down-border: #FCA5A5;
        --nb-danger: #B91C1C;
        --nb-danger-hover: #991B1B;
        --nb-danger-border: rgba(185, 28, 28, 0.42);
        --nb-danger-soft: rgba(220, 38, 38, 0.1);

        /* Tables, Overlays & Skeletons (Light) */
        --nb-table-header-bg: #F1F5F9;
        --nb-table-stripe-bg: #F8FAFC;
        --nb-table-border: #CBD5E1;
        --nb-overlay-bg: rgba(15, 23, 42, 0.68);
        --nb-overlay-ink: #F8FAFC;
        --nb-overlay-muted: #E2E8F0;
        --nb-overlay-spinner-track: rgba(255, 255, 255, 0.25);
        --nb-overlay-spinner-top: #38BDF8;
        --nb-overlay-shadow: 0 2px 6px rgba(0, 0, 0, 0.45);
        --nb-skeleton-bg: #E2E8F0;
        --nb-skeleton-shimmer: #F1F5F9;

        /* Theme Switcher Control (Light) */
        --nb-switcher-track: #E2E8F0;
        --nb-switcher-border: #CBD5E1;
        --nb-switcher-active-bg: #FFFFFF;
        --nb-switcher-active-ink: #0F172A;
        --nb-switcher-active-shadow: 0 1px 3px rgba(15, 23, 42, 0.14);
        --nb-switcher-hover-bg: rgba(15, 23, 42, 0.06);
"""

READER_MODE_CSS = """
    /* Dedicated distraction-free Reader Mode layout */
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
        border-left: 3px solid var(--nb-accent) !important;
        padding: 0.45rem 0.9rem !important;
        margin: 0.9rem 0 !important;
        background-color: var(--nb-surface-subtle) !important;
        color: var(--nb-ink) !important;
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
        background-color: var(--nb-info-bg);
        border: 1px solid var(--nb-info-border);
        border-left: 4px solid var(--nb-info-accent);
        color: var(--nb-info-ink);
    }
    .nb-reader-notice-icon {
        flex: 0 0 auto;
        line-height: 1.4;
    }
    .nb-reader-redirect-card {
        display: flex;
        flex-direction: column;
        gap: 0.45rem;
        padding: 1rem 1.15rem;
        margin: 0.35rem 0 0.75rem 0;
        border-radius: 0.65rem;
        background-color: var(--nb-surface);
        border: 1px solid var(--nb-border-strong);
        border-left: 4px solid var(--nb-accent);
        box-shadow: var(--nb-shadow-card);
        color: var(--nb-ink);
        overflow-wrap: anywhere;
    }
    .nb-reader-redirect-header {
        font-size: 1.05rem;
        font-weight: 700;
        line-height: 1.3;
        color: var(--nb-ink);
    }
    .nb-reader-redirect-title {
        font-size: 0.96rem;
        font-weight: 600;
        line-height: 1.35;
        color: var(--nb-ink-secondary);
    }
    .nb-reader-redirect-reason {
        font-size: 0.9rem;
        line-height: 1.45;
        color: var(--nb-muted);
    }
    .nb-reader-redirect-domain {
        font-size: 0.82rem;
        color: var(--nb-muted);
    }
    .nb-reader-redirect-hint {
        display: none;
        margin-top: 0.25rem;
        padding: 0.45rem 0.65rem;
        border-radius: 0.45rem;
        font-size: 0.83rem;
        line-height: 1.42;
        background-color: var(--nb-info-bg);
        border: 1px solid var(--nb-info-border);
        color: var(--nb-info-ink);
    }
    .nb-reader-redirect-hint[data-state="popup-hint"] {
        display: block;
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
"""


def build_boot_veil_html(label: str) -> str:
    """Returns markup for the unified full-screen boot/hydration/reader loading overlay."""
    escaped = html.escape(str(label or "Wird geladen …").strip())
    return (
        '<div id="nb-auth-check-veil" '
        'class="nb-boot-veil nb-auth-check-veil nb-reader-loading-screen" '
        'role="status" aria-live="polite">'
        '<div class="nb-auth-check-spinner nb-reader-spinner" aria-hidden="true"></div>'
        f'<div class="nb-auth-check-label nb-reader-loading-label">{escaped}</div>'
        "</div>"
    )


def embed_client_script(js_code: str) -> None:
    """Führt Hilfsskripte (z. B. Cookie/Storage-Sync) modern und unsichtbar via st.html aus (Chrome & Firefox)."""
    if not js_code or not js_code.strip():
        return
    html_wrapper = (
        "<div class='nb-hidden-script-stub' style='display:none !important;width:0 !important;height:0 !important;"
        "margin:0 !important;padding:0 !important;overflow:hidden !important;border:none !important;'>"
        f"<script>{js_code}</script></div>"
    )
    st.html(html_wrapper, unsafe_allow_javascript=True)


_VALID_NOTICE_LEVELS: frozenset[str] = frozenset({"success", "warning", "error"})


def set_dismissible_notice(
    notice_key: str,
    message: str,
    icon: str = "✅",
    level: str = "success",
) -> None:
    """
    Zentrale Funktion zum Setzen einer persistenten Hinweis-/Statusmeldung über alle Seiten hinweg.
    Unterstützt die Stufen 'success' (grün), 'warning' (gelb/orange) und 'error' (rot).
    Erhöht automatisch die Sequenznummer, damit auch identische Folgemeldungen nach einem
    vorherigen Schließen per '✖' zuverlässig wieder eingeblendet werden.
    """
    if not notice_key or not message or not str(message).strip():
        return
    resolved_level = level if level in _VALID_NOTICE_LEVELS else "success"
    st.session_state[notice_key] = str(message).strip()
    st.session_state[f"_notice_icon_{notice_key}"] = icon
    st.session_state[f"_notice_level_{notice_key}"] = resolved_level
    curr_seq = int(st.session_state.get(f"_notice_seq_{notice_key}", 0))
    st.session_state[f"_notice_seq_{notice_key}"] = curr_seq + 1


def render_dismissible_notice(
    notice_text: str | None = None,
    notice_key: str = "global_notice",
    icon: str = "✅",
    level: str | None = None,
) -> None:
    """
    Zentrale Funktion zum Rendern persistenter Statusmeldungen (success / warning / error).
    Verschwindet NICHT automatisch, sondern ausschließlich bei Klick auf das '✖'.
    """
    resolved_text = notice_text if notice_text is not None else st.session_state.get(notice_key)
    if not resolved_text or not str(resolved_text).strip():
        return

    resolved_str = str(resolved_text).strip()
    if st.session_state.get(f"_notice_last_text_{notice_key}") != resolved_str:
        st.session_state[f"_notice_last_text_{notice_key}"] = resolved_str
        st.session_state[f"_notice_seq_{notice_key}"] = int(st.session_state.get(f"_notice_seq_{notice_key}", 0)) + 1

    resolved_icon = str(st.session_state.get(f"_notice_icon_{notice_key}") or icon)
    raw_level = level if level is not None else st.session_state.get(f"_notice_level_{notice_key}", "success")
    resolved_level = str(raw_level) if str(raw_level) in _VALID_NOTICE_LEVELS else "success"
    seq = int(st.session_state.get(f"_notice_seq_{notice_key}", 1))
    escaped_text = html.escape(resolved_str)
    content_hash = hashlib.md5(
        f"{escaped_text}_{resolved_level}_{seq}".encode(),
        usedforsecurity=False,
    ).hexdigest()[:8]
    banner_id = f"notice-banner-{notice_key}-{content_hash}"
    btn_id = f"notice-close-btn-{notice_key}-{content_hash}"
    html_markup = f"""
    <div id="{banner_id}" class="persistent-dismissible-notice notice-{resolved_level}" data-banner-id="{banner_id}" data-notice-level="{resolved_level}">
        <div class="notice-content">
            <span class="notice-icon">{resolved_icon}</span>
            <span class="notice-message">{escaped_text}</span>
        </div>
        <button id="{btn_id}" class="notice-close-btn" type="button" onclick="try{{sessionStorage.setItem('{banner_id}','dismissed');}}catch(e){{}}var el=document.getElementById('{banner_id}');if(el){{el.style.display='none';el.remove();}}" title="Hinweis schließen">✖</button>
    </div>
    <script>
    (function() {{
        var bId = "{banner_id}";
        var btnId = "{btn_id}";
        try {{
            if (sessionStorage.getItem(bId) === "dismissed") {{
                var el = document.getElementById(bId);
                if (el) {{
                    el.style.display = "none";
                    el.remove();
                }}
                return;
            }}
        }} catch(e) {{}}
        var btn = document.getElementById(btnId);
        if (btn) {{
            btn.onclick = function() {{
                try {{ sessionStorage.setItem(bId, "dismissed"); }} catch(e) {{}}
                var el = document.getElementById(bId);
                if (el) {{
                    el.style.display = "none";
                    el.remove();
                }}
            }};
        }}
    }})();
    </script>
    """
    st.html(html_markup, unsafe_allow_javascript=True)


def release_action_overlay() -> None:
    """Ensure that the loading overlay is released once the page render completes."""
    nonce = time.time()
    embed_client_script(f"""
        (function() {{
            var _t = '{nonce}';
            if (window._newsBotHideActionOverlay) {{
                window._newsBotHideActionOverlay();
            }}
            var el = document.getElementById('news-bot-loading-overlay');
            if (el) {{
                el.classList.remove('active');
                el.style.display = 'none';
                el.style.opacity = '0';
                el.style.visibility = 'hidden';
                el.style.pointerEvents = 'none';
            }}
        }})();
    """)



def apply_custom_styles(*, is_reader_mode: bool = False) -> None:
    """Applies synchronous theme detection and editorial Ink & Cobalt Press CSS rules."""
    # Set dataset.appTheme synchronously before <style> paints to prevent dark/light flash
    embed_client_script(_EARLY_THEME_INIT_JS)
    reader_extra_css = READER_MODE_CSS if is_reader_mode else ""
    css_markup = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,500;6..72,600;6..72,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
    /* Dark-Standard Semantic Theme Tokens */
    :root {
        --nb-bg: #0B1120;
        --nb-surface: #111827;
        --nb-surface-subtle: #1E293B;
        --nb-surface-hover: #263449;
        --nb-ink: #F1F5F9;
        --nb-ink-secondary: #E2E8F0;
        --nb-muted: #94A3B8;
        --nb-placeholder: rgba(148, 163, 184, 0.55);
        --nb-border: #1E293B;
        --nb-border-strong: #334155;
        --nb-accent: #3B82F6;
        --nb-accent-hover: #60A5FA;
        --nb-accent-soft: rgba(96, 165, 250, 0.14);
        --nb-accent-shadow: 0 2px 6px rgba(37, 99, 235, 0.35);
        --nb-link: #60A5FA;
        --nb-link-hover: #93C5FD;
        --nb-on-primary: #FFFFFF;
        --nb-shadow-card: 0 6px 18px rgba(0, 0, 0, 0.32);

        /* Status Badges, Pills & Notices (Dark) */
        --nb-info-bg: rgba(30, 58, 138, 0.42);
        --nb-info-border: rgba(96, 165, 250, 0.45);
        --nb-info-accent: #60A5FA;
        --nb-info-ink: #DBEAFE;

        --nb-success-bg: rgba(6, 78, 59, 0.42);
        --nb-success-border: rgba(52, 211, 153, 0.4);
        --nb-success-accent: #34D399;
        --nb-success-ink: #DCFCE7;
        --nb-success-close: #86EFAC;
        --nb-success-close-hover: #FFFFFF;

        --nb-warning-bg: rgba(120, 53, 15, 0.45);
        --nb-warning-border: rgba(251, 191, 36, 0.45);
        --nb-warning-accent: #FBBF24;
        --nb-warning-ink: #FEF3C7;
        --nb-warning-close: #FDE68A;
        --nb-warning-close-hover: #FFFFFF;

        --nb-error-bg: rgba(127, 29, 29, 0.48);
        --nb-error-border: rgba(248, 113, 113, 0.45);
        --nb-error-accent: #F87171;
        --nb-error-ink: #FEE2E2;
        --nb-error-close: #FCA5A5;
        --nb-error-close-hover: #FFFFFF;

        --nb-badge-neutral-bg: rgba(148, 163, 184, 0.14);
        --nb-badge-neutral-border: rgba(148, 163, 184, 0.25);
        --nb-badge-neutral-ink: #CBD5E1;
        --nb-kpi-bg: rgba(148, 163, 184, 0.14);
        --nb-kpi-ink: #E2E8F0;

        /* Interactive Icon Tokens (Dark) */
        --nb-feedback-idle: #94A3B8;
        --nb-feedback-hover-bg: rgba(148, 163, 184, 0.16);
        --nb-feedback-up-ink: #4ADE80;
        --nb-feedback-up-bg: rgba(34, 197, 94, 0.18);
        --nb-feedback-up-border: rgba(74, 222, 128, 0.42);
        --nb-feedback-down-ink: #F87171;
        --nb-feedback-down-bg: rgba(248, 113, 113, 0.18);
        --nb-feedback-down-border: rgba(248, 113, 113, 0.42);
        --nb-danger: #F87171;
        --nb-danger-hover: #FCA5A5;
        --nb-danger-border: rgba(248, 113, 113, 0.42);
        --nb-danger-soft: rgba(248, 113, 113, 0.14);

        /* Tables, Overlays & Skeletons (Dark) */
        --nb-table-header-bg: #1E293B;
        --nb-table-stripe-bg: rgba(30, 41, 59, 0.45);
        --nb-table-border: #334155;
        --nb-overlay-bg: rgba(15, 23, 42, 0.76);
        --nb-overlay-ink: #F8FAFC;
        --nb-overlay-muted: #CBD5E1;
        --nb-overlay-spinner-track: rgba(255, 255, 255, 0.22);
        --nb-overlay-spinner-top: #38BDF8;
        --nb-overlay-shadow: 0 2px 6px rgba(0, 0, 0, 0.6);
        --nb-skeleton-bg: #1E293B;
        --nb-skeleton-shimmer: #334155;

        /* Theme Switcher Control (Dark) */
        --nb-switcher-track: #0F172A;
        --nb-switcher-border: #334155;
        --nb-switcher-active-bg: #2563EB;
        --nb-switcher-active-ink: #FFFFFF;
        --nb-switcher-active-shadow: 0 1px 4px rgba(0, 0, 0, 0.4);
        --nb-switcher-hover-bg: rgba(148, 163, 184, 0.12);

        /* Typography & Motion */
        --nb-font-display: 'Newsreader', Georgia, serif;
        --nb-font-sans: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        --nb-text-heading: 1.25rem;
        --nb-text-body: 0.9375rem;
        --nb-text-sm: 0.8125rem;
        --nb-ease: cubic-bezier(0.22, 1, 0.36, 1);
    }

    /* Light Theme Overrides (WCAG-AA High Contrast) */
    :root[data-app-theme="light"] {
__LIGHT_THEME_TOKENS__
    }

    /* Frame-0 OS Light fallback before JS attributes settle (overridden by explicit dark choice) */
    @media (prefers-color-scheme: light) {
        :root:not([data-app-theme="dark"]) {
__LIGHT_THEME_TOKENS__
        }
    }

    /* Collapse invisible script stubs & out-of-flow loading slots so they take 0px flex gap */
    [data-testid="stElementContainer"]:has(.nb-hidden-script-stub) {
        display: none !important;
        height: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
    }
    [data-testid="stElementContainer"]:has(#news-bot-loading-overlay) {
        position: fixed !important;
        width: 0 !important;
        height: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
        overflow: visible !important;
    }
    .st-key-nb_boot_veil_slot {
        position: fixed !important;
        top: 0 !important;
        left: 0 !important;
        width: 0 !important;
        height: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
        overflow: visible !important;
        z-index: 2147483000 !important;
        pointer-events: none !important;
    }
    .st-key-nb_boot_veil_slot:not(:has(.nb-boot-veil)) {
        display: none !important;
    }

    /* Hide 0px Theme Sync Bridge & CookieController component containers */
    .st-key-nb_theme_sync_bridge,
    [data-testid="stElementContainer"]:has(.nb-theme-sync-bridge),
    [data-testid="stCustomComponentV2"]:has(.nb-theme-sync-bridge) {
        display: none !important;
        height: 0 !important;
        width: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
        overflow: hidden !important;
        border: none !important;
        pointer-events: none !important;
    }
    .st-key-news_bot_auth_cookie_ctrl,
    .st-key-news_bot_auth_cookie_reader,
    [data-testid="stElementContainer"]:has(iframe[title*="streamlit_cookies_controller"]) {
        position: fixed !important;
        width: 0 !important;
        height: 0 !important;
        min-height: 0 !important;
        opacity: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
        overflow: hidden !important;
        border: none !important;
        pointer-events: none !important;
    }

    /* Full-screen blank loading screen for initial boot, auth hydration & Reader Mode */
    .nb-boot-veil,
    .nb-auth-check-veil,
    .nb-reader-loading-screen {
        position: fixed !important;
        inset: 0 !important;
        width: 100vw !important;
        height: 100vh !important;
        z-index: 2147483000 !important;
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 0.9rem !important;
        background-color: var(--nb-bg) !important;
        color: var(--nb-ink) !important;
        pointer-events: all !important;
    }
    .nb-auth-check-spinner,
    .nb-reader-spinner {
        width: 40px !important;
        height: 40px !important;
        border: 3px solid var(--nb-border-strong) !important;
        border-top-color: var(--nb-accent) !important;
        border-radius: 50% !important;
        animation: nbFullscreenSpin 0.8s linear infinite !important;
    }
    .nb-auth-check-label,
    .nb-reader-loading-label {
        font-size: 0.95rem !important;
        font-weight: 500 !important;
        color: var(--nb-muted) !important;
    }
    @keyframes nbFullscreenSpin {
        to { transform: rotate(360deg); }
    }

    /* Keep Streamlit chrome silent while the boot/reader veil covers initial loading */
    body:has(.nb-boot-veil) [data-testid="stHeader"],
    body:has(.nb-boot-veil) [data-testid="stStatusWidget"],
    body:has(.nb-boot-veil) [data-testid="stToolbar"],
    body:has(.nb-boot-veil) section[data-testid="stSidebar"],
    body:has(.nb-boot-veil) [data-testid="stSidebarCollapsedControl"] {
        visibility: hidden !important;
        opacity: 0 !important;
        pointer-events: none !important;
    }

    /* Flicker-free native menu silencing during programmatic theme switch */
    html.theme-menu-silenced [data-testid="stMainMenuPopover"],
    html.theme-menu-silenced [data-testid="stMainMenuPopover"] * {
        opacity: 0 !important;
        visibility: hidden !important;
        pointer-events: none !important;
        transition: none !important;
    }
    html.theme-menu-silenced section[data-testid="stSidebar"] button,
    html.theme-menu-silenced .custom-nav-btn,
    html.theme-menu-silenced .nb-theme-switcher,
    html.theme-menu-silenced .nb-theme-btn {
        transition: none !important;
    }

    /* Sidebar Theme Switcher (2-segment accessible radiogroup) */
    .nb-theme-switcher {
        display: grid !important;
        grid-template-columns: 1fr 1fr !important;
        gap: 3px !important;
        width: 100% !important;
        padding: 3px !important;
        border-radius: 0.55rem !important;
        background-color: var(--nb-switcher-track) !important;
        border: 1px solid var(--nb-switcher-border) !important;
        box-sizing: border-box !important;
        margin: 0.1rem 0 !important;
    }
    .nb-theme-btn {
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 0.35rem !important;
        width: 100% !important;
        min-height: 34px !important;
        height: 34px !important;
        padding: 0 0.5rem !important;
        margin: 0 !important;
        border: 1px solid transparent !important;
        border-radius: 0.4rem !important;
        background-color: transparent !important;
        color: var(--nb-muted) !important;
        font-family: var(--nb-font-sans) !important;
        font-size: var(--nb-text-sm) !important;
        font-weight: 500 !important;
        line-height: 1 !important;
        cursor: pointer !important;
        white-space: nowrap !important;
        box-sizing: border-box !important;
        transition: background-color 150ms var(--nb-ease), color 150ms var(--nb-ease), box-shadow 150ms var(--nb-ease) !important;
    }
    .nb-theme-btn:hover:not([aria-checked="true"]) {
        background-color: var(--nb-switcher-hover-bg) !important;
        color: var(--nb-ink) !important;
    }
    .nb-theme-btn[aria-checked="true"] {
        background-color: var(--nb-switcher-active-bg) !important;
        color: var(--nb-switcher-active-ink) !important;
        font-weight: 600 !important;
        box-shadow: var(--nb-switcher-active-shadow) !important;
    }
    .nb-theme-btn:focus-visible {
        outline: 2px solid var(--nb-accent) !important;
        outline-offset: 1px !important;
    }
    .nb-theme-icon {
        width: 15px !important;
        height: 15px !important;
        flex: 0 0 15px !important;
        display: block !important;
    }

    /* Base typography & surface consistency (2 font families, tabular-nums) */
    html, body, .stApp, [data-testid="stAppViewContainer"] {
        font-family: var(--nb-font-sans) !important;
        font-variant-numeric: tabular-nums;
        background-color: var(--nb-bg) !important;
        color: var(--nb-ink) !important;
    }

    section[data-testid="stSidebar"] {
        background-color: var(--nb-surface-subtle) !important;
        border-right: 1px solid var(--nb-border) !important;
    }

    /* Main container spacing - balanced editorial layout with full stHeader clearance */
    .block-container {
        padding-top: 3.65rem !important;
        padding-bottom: 2.5rem !important;
        padding-left: 1.5rem !important;
        padding-right: 1.5rem !important;
        max-width: 1220px;
    }

    /* Vertical block flow: uniform harmonious gap */
    [data-testid="stVerticalBlock"] {
        gap: 0.55rem !important;
    }

    /* Sidebar vertical flow */
    section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
        gap: 0.45rem !important;
    }

    /* Divider rules: visible, balanced dividers */
    hr, [data-testid="stDivider"], .stMarkdown hr {
        margin-top: 0.65rem !important;
        margin-bottom: 0.65rem !important;
        border: none !important;
        border-top: 1px solid var(--nb-border-strong) !important;
    }

    /* Sidebar dividers: crisp, unmistakably visible with balanced breathing room */
    section[data-testid="stSidebar"] hr,
    section[data-testid="stSidebar"] [data-testid="stDivider"],
    section[data-testid="stSidebar"] [data-testid="stDivider"] hr,
    section[data-testid="stSidebar"] .stMarkdown hr {
        margin-top: 0.35rem !important;
        margin-bottom: 0.35rem !important;
        border: none !important;
        border-top: 1px solid var(--nb-border-strong) !important;
        display: block !important;
        width: 100% !important;
        opacity: 1 !important;
        visibility: visible !important;
    }
    section[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(hr) {
        min-height: 1.5px !important;
        overflow: visible !important;
        margin-top: 0.25rem !important;
        margin-bottom: 0.35rem !important;
    }

    /* Divider directly below custom navigation (Feedly button): balanced breathing room */
    section[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(.custom-nav-container) + [data-testid="stElementContainer"]:has(hr) {
        margin-top: 0.45rem !important;
    }

    /* Snug divider directly below sidebar captions (fixes Gap 1: 24h Newsfeed and Last timestamp) */
    section[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(.stCaption) + [data-testid="stElementContainer"]:has(hr),
    section[data-testid="stSidebar"] [data-testid="stElementContainer"]:has([data-testid="stCaptionContainer"]) + [data-testid="stElementContainer"]:has(hr) {
        margin-top: 0.15rem !important;
    }
    section[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(.stCaption) + [data-testid="stElementContainer"]:has(hr) hr,
    section[data-testid="stSidebar"] [data-testid="stElementContainer"]:has([data-testid="stCaptionContainer"]) + [data-testid="stElementContainer"]:has(hr) hr {
        margin-top: 0.15rem !important;
    }

    /* Sidebar action buttons (e.g. Feeds neu laden, Abmelden): balanced spacing from dividers */
    section[data-testid="stSidebar"] .stButton {
        margin-top: 0.15rem !important;
        margin-bottom: 0.15rem !important;
    }
    section[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(hr) + [data-testid="stElementContainer"]:has(.stButton) {
        margin-top: 0.35rem !important;
    }

    /* Headings & Section Typography: 3-step editorial scale + display masthead */
    h1 {
        font-family: var(--nb-font-display) !important;
        font-size: clamp(1.75rem, 2.6vw, 2.35rem) !important;
        font-weight: 700 !important;
        letter-spacing: -0.025em !important;
        line-height: 1.12 !important;
        color: var(--nb-ink) !important;
        margin-top: 0 !important;
        margin-bottom: 0.2rem !important;
        padding: 0 !important;
    }
    h2, .stSubheader {
        font-family: var(--nb-font-display) !important;
        font-size: var(--nb-text-heading) !important;
        font-weight: 600 !important;
        letter-spacing: -0.015em !important;
        line-height: 1.25 !important;
        color: var(--nb-ink) !important;
        margin-top: 0.35rem !important;
        margin-bottom: 0.25rem !important;
        padding: 0 !important;
    }
    h3, .stMarkdown h3 {
        font-family: var(--nb-font-sans) !important;
        font-size: var(--nb-text-heading) !important;
        font-weight: 600 !important;
        letter-spacing: -0.01em !important;
        color: var(--nb-ink) !important;
        margin-top: 0.9rem !important;
        margin-bottom: 0.35rem !important;
        padding: 0 !important;
    }
    h4, h5, h6 {
        font-family: var(--nb-font-sans) !important;
        font-size: var(--nb-text-body) !important;
        font-weight: 600 !important;
        color: var(--nb-ink) !important;
        margin-top: 0.35rem !important;
        margin-bottom: 0.25rem !important;
        padding: 0 !important;
    }
    p, li, [data-testid="stMarkdownContainer"] p {
        font-size: var(--nb-text-body);
        line-height: 1.55;
    }

    /* Explicit link & table theme styling */
    [data-testid="stMarkdownContainer"] a {
        color: var(--nb-link) !important;
        text-decoration-color: var(--nb-link);
    }
    [data-testid="stMarkdownContainer"] a:hover {
        color: var(--nb-link-hover) !important;
    }
    [data-testid="stMarkdownContainer"] table {
        border-collapse: collapse !important;
        width: 100% !important;
        color: var(--nb-ink) !important;
    }
    [data-testid="stMarkdownContainer"] th {
        background-color: var(--nb-table-header-bg) !important;
        color: var(--nb-ink) !important;
        border: 1px solid var(--nb-table-border) !important;
        padding: 0.45rem 0.65rem !important;
    }
    [data-testid="stMarkdownContainer"] td {
        border: 1px solid var(--nb-table-border) !important;
        padding: 0.4rem 0.65rem !important;
    }
    [data-testid="stMarkdownContainer"] tr:nth-child(even) td {
        background-color: var(--nb-table-stripe-bg) !important;
    }

    /* Subtle placeholder text in text inputs and textareas */
    input::placeholder,
    textarea::placeholder,
    [data-testid="stTextInput"] input::placeholder,
    [data-testid="stTextArea"] textarea::placeholder {
        color: var(--nb-placeholder) !important;
        font-weight: 400 !important;
        opacity: 1 !important;
    }

    /* Explicit primary button text contrast (including nested <p> and <span>) */
    button[kind="primary"],
    button[kind="primary"] p,
    button[kind="primary"] span,
    [data-testid="stBaseButton-primary"],
    [data-testid="stBaseButton-primary"] p,
    [data-testid="stBaseButton-primary"] span,
    [data-testid="stBaseLinkButton-primary"],
    [data-testid="stBaseLinkButton-primary"] p,
    [data-testid="stBaseLinkButton-primary"] span,
    section[data-testid="stSidebar"] button[kind="primary"],
    section[data-testid="stSidebar"] button[kind="primary"] p,
    section[data-testid="stSidebar"] button[kind="primary"] span {
        color: var(--nb-on-primary) !important;
    }

    /* Theme-aware article and archive typography helper classes */
    .nb-article-date {
        font-size: 0.8125rem;
        color: var(--nb-muted);
        font-variant-numeric: tabular-nums;
        margin-top: 0.2rem;
        margin-bottom: 0.4rem;
    }
    .nb-article-summary {
        font-size: 0.9375rem;
        line-height: 1.55;
        color: var(--nb-ink-secondary);
        margin-bottom: 0.75rem;
    }
    .nb-article-spacer {
        margin-bottom: 0.5rem;
    }
    .nb-feed-anchor {
        height: 0;
        margin: 0;
        padding: 0;
    }
    .nb-archive-meta {
        font-size: 0.8rem;
        color: var(--nb-muted);
        margin-top: 0.15rem;
        margin-bottom: 0.4rem;
    }
    .nb-archive-img {
        max-width: 100%;
        border-radius: 8px;
        margin-bottom: 6px;
        border: 1px solid var(--nb-border);
    }

    /* Captions: consistent, uniform margins >= 13px */
    .stCaption, [data-testid="stCaptionContainer"] {
        font-size: var(--nb-text-sm) !important;
        color: var(--nb-muted) !important;
        margin-top: 0.1rem !important;
        margin-bottom: 0.05rem !important;
        line-height: 1.4 !important;
    }
    .stCaption p, [data-testid="stCaptionContainer"] p {
        font-size: var(--nb-text-sm) !important;
        color: var(--nb-muted) !important;
        margin-top: 0 !important;
        margin-bottom: 0 !important;
    }

    section[data-testid="stSidebar"] .stCaption,
    section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
        margin-top: 0.1rem !important;
        margin-bottom: 0 !important;
    }
    section[data-testid="stSidebar"] .stCaption p {
        margin: 0 !important;
        padding: 0 !important;
    }

    /* Gap 2: close excessive whitespace between Stand caption and tabs nav */
    .block-container [data-testid="stElementContainer"]:has(.stCaption) {
        margin-bottom: 0 !important;
    }
    .block-container [data-testid="stElementContainer"]:has(.stTabs) {
        margin-top: -0.05rem !important;
    }

    /* Streamlit tabs & panels: calm editorial tab bar with clear active underline */
    .stTabs, [data-testid="stTabs"] {
        margin-top: 0 !important;
    }
    .stTabs [role="tablist"],
    .stTabs [data-baseweb="tab-list"],
    [data-testid="stTabs"] [role="tablist"],
    [data-testid="stTabs"] [data-baseweb="tab-list"] {
        gap: 0.35rem !important;
        margin-top: 0 !important;
        margin-bottom: 0.3rem !important;
        padding-top: 0 !important;
        padding-bottom: 0.2rem !important;
        border-bottom: 1px solid var(--nb-border) !important;
    }
    .stTabs [data-baseweb="tab"],
    [data-testid="stTab"] {
        font-size: var(--nb-text-body) !important;
        font-weight: 500 !important;
        color: var(--nb-muted) !important;
        padding: 0.45rem 0.9rem !important;
        border-radius: 0.45rem !important;
        transition: color 180ms var(--nb-ease), background-color 180ms var(--nb-ease) !important;
    }
    .stTabs [data-baseweb="tab"]:hover,
    [data-testid="stTab"]:hover {
        color: var(--nb-ink) !important;
        background-color: var(--nb-accent-soft) !important;
    }
    .stTabs [data-baseweb="tab"][aria-selected="true"],
    [data-testid="stTab"][aria-selected="true"] {
        color: var(--nb-accent) !important;
        font-weight: 600 !important;
        background-color: var(--nb-accent-soft) !important;
    }

    /* Gap 3: Eliminate Streamlit 24px paddingTop on tab panels below the nav divider */
    [data-testid="stTabPanel"],
    .react-aria-TabPanel,
    [role="tabpanel"],
    [data-baseweb="tab-panel"],
    [data-testid="stTabContent"] {
        padding-top: 0.15rem !important;
        padding-bottom: 0 !important;
        padding-left: 0 !important;
        padding-right: 0 !important;
        margin-top: 0 !important;
    }
    [data-testid="stTabPanel"] > div > [data-testid="stVerticalBlock"],
    [role="tabpanel"] > div > [data-testid="stVerticalBlock"] {
        gap: 0.45rem !important;
    }
    [data-testid="stTabPanel"] h2,
    [data-testid="stTabPanel"] .stSubheader,
    [role="tabpanel"] h2,
    [role="tabpanel"] .stSubheader {
        margin-top: 0.15rem !important;
        margin-bottom: 0.2rem !important;
        padding-top: 0 !important;
    }
    [data-testid="stTabPanel"] .stCaption,
    [role="tabpanel"] .stCaption {
        margin-top: 0 !important;
        margin-bottom: 0.25rem !important;
    }

    /* Compact alerts */
    [data-testid="stAlert"] {
        padding: 0.5rem 0.8rem !important;
        margin-top: 0.2rem !important;
        margin-bottom: 0.2rem !important;
    }
    [data-testid="stAlert"] [data-testid="stMarkdownContainer"] p {
        margin: 0 !important;
        line-height: 1.35 !important;
    }

    /* Expander spacing: uniform comfortable separation with calm surface tint */
    [data-testid="stExpander"] {
        margin-top: 0.35rem !important;
        margin-bottom: 0.6rem !important;
        border-radius: 0.625rem !important;
        border: 1px solid var(--nb-border) !important;
        background-color: var(--nb-surface) !important;
    }
    [data-testid="stExpander"] details summary {
        padding: 0.55rem 0.9rem !important;
        background-color: var(--nb-surface-subtle) !important;
        border-radius: 0.55rem !important;
        font-size: var(--nb-text-body) !important;
    }
    [data-testid="stExpander"] [data-testid="stExpanderDetails"] {
        padding: 0.75rem 0.9rem !important;
    }
    [data-testid="stExpanderDetails"] [data-testid="stVerticalBlock"] {
        gap: 0.4rem !important;
    }
    [data-testid="stExpanderDetails"] .stCaption {
        margin-top: 0 !important;
        margin-bottom: 0.15rem !important;
    }
    [data-testid="stExpanderDetails"] .stCaption p {
        margin: 0 !important;
        padding: 0 !important;
    }
    [data-testid="stExpanderDetails"] [data-testid="stWidgetLabel"] {
        margin-top: 0.15rem !important;
        margin-bottom: 0.15rem !important;
        min-height: 0 !important;
    }
    [data-testid="stExpanderDetails"] [data-testid="stWidgetLabel"] label,
    [data-testid="stExpanderDetails"] [data-testid="stWidgetLabel"] p {
        margin: 0 !important;
        padding: 0 !important;
    }

    /* Bordered containers (Status box, Feed cards) */
    [data-testid="stVerticalBlockBorderWrapper"] {
        margin-top: 0.35rem !important;
        margin-bottom: 0.65rem !important;
        padding: 0.65rem 0.85rem !important;
    }

    /* Compact buttons */
    .stButton button {
        padding: 0.35rem 0.75rem !important;
        min-height: 2.15rem !important;
    }

    /* Compact modern clear-search icon button */
    div[class*="st-key-btn_search_clear"] button,
    div[class*="st-key-btn_clear_archive_search"] button {
        width: 2.5rem !important;
        min-width: 2.5rem !important;
        max-width: 2.5rem !important;
        height: 2.5rem !important;
        min-height: 2.5rem !important;
        padding: 0 !important;
        border-radius: 0.5rem !important;
        color: var(--nb-muted) !important;
        border: 1px solid var(--nb-border-strong) !important;
        background-color: var(--nb-surface) !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        transition: background-color 160ms var(--nb-ease), color 160ms var(--nb-ease), border-color 160ms var(--nb-ease) !important;
    }
    div[class*="st-key-btn_search_clear"] button:hover,
    div[class*="st-key-btn_clear_archive_search"] button:hover {
        background-color: var(--nb-accent-soft) !important;
        color: var(--nb-accent) !important;
        border-color: var(--nb-accent) !important;
    }
    [data-testid="stHorizontalBlock"]:has(.st-key-btn_search_clear),
    [data-testid="stHorizontalBlock"]:has(.st-key-btn_clear_archive_search) {
        align-items: flex-end !important;
    }
    [data-testid="stHorizontalBlock"]:has(.st-key-btn_search_clear) > [data-testid="stColumn"]:has(.st-key-btn_search_clear),
    [data-testid="stHorizontalBlock"]:has(.st-key-btn_clear_archive_search) > [data-testid="stColumn"]:has(.st-key-btn_clear_archive_search) {
        flex: 0 0 auto !important;
        width: auto !important;
        min-width: 0 !important;
    }

    /* Invisible helper iframes */
    [data-testid="stIFrame"]:has(iframe[height="0"]),
    [data-testid="stIFrame"]:has(iframe[height="1"]),
    [data-testid="stCustomComponentV1"]:has(iframe[height="0"]),
    iframe[height="0"], iframe[height="1"],
    iframe[width="0"], iframe[width="1"] {
        display: none !important;
        height: 0 !important;
        width: 0 !important;
        border: none !important;
        margin: 0 !important;
        padding: 0 !important;
        visibility: hidden !important;
        position: absolute !important;
        pointer-events: none !important;
    }

    /* Header link anchors */
    [data-testid="stHeaderActionElements"],
    .stMarkdown a.anchor-link,
    a.header-anchor,
    h1 a, h2 a, h3 a, h4 a, h5 a, h6 a {
        display: none !important;
        visibility: hidden !important;
        pointer-events: none !important;
        opacity: 0 !important;
        width: 0 !important;
        height: 0 !important;
    }

    /* Skeleton loaders */
    [data-testid="stSkeleton"],
    [data-testid="stSkeletonElement"],
    .stSkeleton {
        display: none !important;
        opacity: 0 !important;
        visibility: hidden !important;
    }

    /* Anti-stale state: prevents greying / fading out during reruns */
    [data-stale="true"],
    [data-testid="stElementContainer"][data-stale="true"],
    [data-testid="stVerticalBlockBorderWrapper"][data-stale="true"],
    [data-testid="stVerticalBlock"][data-stale="true"],
    [data-testid="stHorizontalBlock"][data-stale="true"],
    .stApp [data-stale="true"],
    .stApp div[data-stale="true"] {
        opacity: 1 !important;
        transition: none !important;
        filter: none !important;
    }

    /* Keep buttons and feedback visible and active */
    [data-testid="stFeedback"] button:disabled,
    [data-testid="stFeedback"] button[data-disabled="true"],
    [data-testid="stFeedback"] button[disabled],
    div[class*="st-key-read_"] button:disabled,
    div[class*="st-key-read_"] button[data-disabled="true"],
    div[class*="st-key-read_"] button[disabled] {
        opacity: 1 !important;
        cursor: pointer !important;
    }

    .stApp[data-test-script-state="running"] [data-testid="stVerticalBlockBorderWrapper"],
    .stApp[data-test-script-state="running"] [data-testid="stElementContainer"],
    .stApp[data-test-script-state="running"] [data-testid="stFeedback"],
    .stApp[data-test-script-state="running"] div[class*="st-key-read_"] {
        opacity: 1 !important;
        filter: none !important;
    }

    /* Card container styling */
    [data-testid="stVerticalBlockBorderWrapper"] {
        width: 100% !important;
        max-width: 100% !important;
        box-sizing: border-box !important;
        overflow-wrap: anywhere !important;
        word-break: break-word !important;
        overflow: hidden !important;
        border-radius: 0.625rem !important;
        border: 1px solid var(--nb-border) !important;
        background-color: var(--nb-surface) !important;
        transition: transform 180ms var(--nb-ease), box-shadow 180ms var(--nb-ease), border-color 180ms var(--nb-ease) !important;
    }
    [data-testid="stVerticalBlockBorderWrapper"]:hover {
        border-color: var(--nb-border-strong) !important;
        box-shadow: var(--nb-shadow-card) !important;
        transform: translateY(-1px) !important;
    }
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stMarkdownContainer"] a {
        color: var(--nb-ink) !important;
        text-decoration: none !important;
        font-weight: 600 !important;
        font-size: var(--nb-text-body) !important;
        line-height: 1.4 !important;
        transition: color 160ms var(--nb-ease) !important;
    }
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stMarkdownContainer"] a:hover {
        color: var(--nb-accent) !important;
        text-decoration: underline !important;
        text-underline-offset: 2px !important;
    }

    /* Action bar inside article cards (Desktop & Mobile universal fit) */
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"],
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])),
    [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])),
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) {
        display: flex !important;
        flex-direction: row !important;
        flex-wrap: nowrap !important;
        align-items: center !important;
        justify-content: space-between !important;
        width: 100% !important;
        max-width: 100% !important;
        min-width: 0 !important;
        gap: 0.35rem !important;
        overflow: visible !important;
        overflow-x: hidden !important;
        box-sizing: border-box !important;
        margin-top: 0.4rem !important;
    }

    /* Alle Spalten in der Card-Action-Bar: Streamlit 8rem / 100% min-width zuverlässig aufheben */
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="column"],
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"],
    [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="column"],
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"],
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="column"] {
        min-width: 0 !important;
        width: auto !important;
        max-width: none !important;
        box-sizing: border-box !important;
    }

    /* Links: Bewertungs-Daumen / Download-Aktion */
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child,
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:first-child,
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"]:first-child,
    [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="column"]:first-child,
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"]:first-child,
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="column"]:first-child {
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        justify-content: flex-start !important;
        flex: 0 1 auto !important;
        width: auto !important;
        min-width: 0 !important;
        max-width: calc(100% - 2.5rem) !important;
    }
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child [data-testid="stVerticalBlock"],
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:first-child [data-testid="stVerticalBlock"],
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"]:first-child [data-testid="stVerticalBlock"],
    [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="column"]:first-child [data-testid="stVerticalBlock"],
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"]:first-child [data-testid="stVerticalBlock"],
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="column"]:first-child [data-testid="stVerticalBlock"] {
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        justify-content: flex-start !important;
        width: auto !important;
        min-width: 0 !important;
        gap: 0 !important;
    }
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"]:first-child [data-testid="stElementContainer"],
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"]:first-child [data-testid="stElementContainer"],
    div[class*="st-key-fb_"] {
        width: auto !important;
        min-width: 0 !important;
        max-width: 100% !important;
    }

    /* Rechts: Gelesen-Button / Löschen-Icon immer sichtbar & bündig am rechten Rand */
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child,
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child,
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"]:last-child,
    [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="column"]:last-child,
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"]:last-child,
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="column"]:last-child {
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        justify-content: flex-end !important;
        flex: 0 0 auto !important;
        width: auto !important;
        min-width: 0 !important;
        max-width: none !important;
        margin-left: auto !important;
    }
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child [data-testid="stVerticalBlock"],
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child [data-testid="stVerticalBlock"],
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"]:last-child [data-testid="stVerticalBlock"],
    [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="column"]:last-child [data-testid="stVerticalBlock"],
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"]:last-child [data-testid="stVerticalBlock"],
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="column"]:last-child [data-testid="stVerticalBlock"] {
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        justify-content: flex-end !important;
        width: auto !important;
        min-width: 0 !important;
        gap: 0 !important;
    }
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child .stButton,
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child .stButton,
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child div[class*="st-key-read_"],
    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child div[class*="st-key-read_"],
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"]:last-child .stButton,
    [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="column"]:last-child .stButton,
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"]:last-child div[class*="st-key-read_"],
    [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="column"]:last-child div[class*="st-key-read_"],
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"]:last-child .stButton,
    [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"]:last-child div[class*="st-key-read_"] {
        display: inline-flex !important;
        justify-content: flex-end !important;
        align-items: center !important;
        margin-left: auto !important;
        margin-right: 0 !important;
        width: auto !important;
        min-width: 0 !important;
        flex: 0 0 auto !important;
    }

    /* Badges */
    .news-badge {
        display: inline-block;
        padding: 0.2rem 0.5rem;
        font-size: 0.75rem;
        font-weight: 600;
        border-radius: 0.25rem;
        margin-right: 0.4rem;
        margin-bottom: 0.3rem;
    }
    .news-badge-cat {
        background-color: var(--nb-info-bg);
        color: var(--nb-info-ink);
        border: 1px solid var(--nb-info-border);
    }
    .news-badge-source {
        background-color: var(--nb-badge-neutral-bg);
        color: var(--nb-badge-neutral-ink);
        border: 1px solid var(--nb-badge-neutral-border);
    }
    .news-badge-date {
        background-color: var(--nb-badge-neutral-bg);
        color: var(--nb-muted);
    }

    /* Sidebar Header & Version Badge Spacing */
    .sidebar-header-container {
        display: flex !important;
        align-items: center !important;
        gap: 12px !important;
        margin-top: 0.2rem !important;
        margin-bottom: 0.25rem !important;
    }
    .sidebar-header-title {
        font-family: var(--nb-font-display) !important;
        font-size: 1.45rem !important;
        font-weight: 700 !important;
        letter-spacing: -0.02em !important;
        line-height: 1.15 !important;
        color: var(--nb-ink) !important;
        margin: 0 !important;
        display: inline-flex !important;
        align-items: center !important;
    }
    .sidebar-version-badge {
        display: inline-flex !important;
        align-items: center !important;
        margin-left: 10px !important;
        font-size: var(--nb-text-sm) !important;
        font-weight: 500 !important;
        padding: 1px 6px !important;
        border-radius: 4px !important;
        background: transparent !important;
        border: 1px solid var(--nb-border-strong) !important;
        color: var(--nb-muted) !important;
        letter-spacing: 0.01em !important;
        vertical-align: middle !important;
        white-space: nowrap !important;
    }

    /* Sidebar Navigation */
    .custom-nav-container {
        display: flex !important;
        flex-direction: column !important;
        gap: 0.35rem !important;
        margin-top: 0.35rem !important;
        margin-bottom: 0.65rem !important;
        width: 100% !important;
    }
    .custom-nav-container .custom-nav-btn:last-child {
        margin-bottom: 0.25rem !important;
    }
    .custom-nav-btn {
        display: inline-flex !important;
        align-items: center !important;
        justify-content: flex-start !important;
        width: 100% !important;
        padding-top: 0.45rem !important;
        padding-bottom: 0.45rem !important;
        padding-left: 0.85rem !important;
        padding-right: 0.85rem !important;
        min-height: 2.3rem !important;
        line-height: 1.25 !important;
        font-size: var(--nb-text-body) !important;
        font-weight: 500 !important;
        border-radius: 0.5rem !important;
        border: 1px solid transparent !important;
        background-color: transparent !important;
        color: var(--nb-ink) !important;
        cursor: pointer !important;
        transition: background-color 180ms var(--nb-ease), border-color 180ms var(--nb-ease), color 180ms var(--nb-ease) !important;
        text-align: left !important;
        box-sizing: border-box !important;
        user-select: none !important;
    }
    .custom-nav-btn:hover:not(.disabled-nav-btn) {
        background-color: var(--nb-accent-soft) !important;
        border-color: var(--nb-border-strong) !important;
        color: var(--nb-accent) !important;
    }
    .custom-nav-btn.active-nav-tab {
        background-color: var(--nb-accent) !important;
        color: var(--nb-on-primary) !important;
        font-weight: 600 !important;
        border: 1px solid var(--nb-accent) !important;
        box-shadow: var(--nb-accent-shadow) !important;
    }
    .custom-nav-btn.disabled-nav-btn {
        opacity: 0.42 !important;
        cursor: not-allowed !important;
        border: 1px dashed var(--nb-border-strong) !important;
        color: var(--nb-muted) !important;
        background-color: transparent !important;
    }

    /* Editorial General Login Gate */
    .nb-login-brand {
        text-align: center !important;
        margin-top: 3rem !important;
        margin-bottom: 1.25rem !important;
    }
    .nb-login-brand h1 {
        font-family: var(--nb-font-display) !important;
        font-size: clamp(2.1rem, 4vw, 2.75rem) !important;
        font-weight: 700 !important;
        letter-spacing: -0.03em !important;
        margin-bottom: 0.35rem !important;
        color: var(--nb-ink) !important;
    }
    .nb-login-brand p {
        font-size: var(--nb-text-body) !important;
        color: var(--nb-muted) !important;
        margin: 0 auto !important;
    }
    [data-testid="stForm"] {
        background-color: var(--nb-surface) !important;
        border: 1px solid var(--nb-border-strong) !important;
        border-radius: 0.75rem !important;
        padding: 1.5rem !important;
        box-shadow: var(--nb-shadow-card) !important;
    }


    /* KPI chips */
    .kpi-container {
        display: flex;
        flex-wrap: wrap;
        gap: 0.4rem;
        margin: 0.4rem 0;
    }
    .kpi-chip {
        padding: 0.25rem 0.5rem;
        border-radius: 0.375rem;
        font-size: 0.8rem;
        font-weight: 600;
        background-color: var(--nb-kpi-bg);
        color: var(--nb-kpi-ink);
    }

    /* Bewertungs-Daumen kompakt & direkt unterm Text platzieren */
    [data-testid="stFeedback"] {
        margin-top: 0.25rem !important;
        margin-bottom: 0 !important;
        padding: 0 !important;
        display: inline-flex !important;
        align-items: center !important;
    }
    [data-testid="stFeedback"] button {
        padding: 0.25rem 0.45rem !important;
        min-height: 2rem !important;
        border-radius: 8px !important;
        transition: background-color 160ms var(--nb-ease), color 160ms var(--nb-ease), border-color 160ms var(--nb-ease) !important;
    }
    /* Nicht ausgewählter Button: dezent & Outline */
    [data-testid="stFeedback"] button[data-testid="stFeedbackButton"]:not([data-testid="stFeedbackButtonActive"]):not([aria-checked="true"]) {
        color: var(--nb-feedback-idle) !important;
        background-color: transparent !important;
    }
    [data-testid="stFeedback"] button[data-testid="stFeedbackButton"]:not([data-testid="stFeedbackButtonActive"]):not([aria-checked="true"]) span {
        font-variation-settings: 'FILL' 0, 'wght' 400 !important;
    }
    [data-testid="stFeedback"] button:hover:not(:disabled) {
        background-color: var(--nb-feedback-hover-bg) !important;
    }

    /* Ausgewählter Like-Button (Daumen hoch): Komplett ausgefülltes Icon & grüner Akzent */
    [data-testid="stFeedback"] button[data-testid="stFeedbackButtonActive"][aria-label*="up" i],
    [data-testid="stFeedback"] button[aria-checked="true"][aria-label*="up" i] {
        color: var(--nb-feedback-up-ink) !important;
        background-color: var(--nb-feedback-up-bg) !important;
        border: 1px solid var(--nb-feedback-up-border) !important;
    }
    [data-testid="stFeedback"] button[data-testid="stFeedbackButtonActive"][aria-label*="up" i] span,
    [data-testid="stFeedback"] button[aria-checked="true"][aria-label*="up" i] span,
    [data-testid="stFeedback"] button[data-testid="stFeedbackButtonActive"][aria-label*="up" i] [data-testid="stIconMaterial"],
    [data-testid="stFeedback"] button[aria-checked="true"][aria-label*="up" i] [data-testid="stIconMaterial"] {
        font-variation-settings: 'FILL' 1, 'wght' 700 !important;
        color: var(--nb-feedback-up-ink) !important;
    }

    /* Ausgewählter Dislike-Button (Daumen runter): Komplett ausgefülltes Icon & roter Akzent */
    [data-testid="stFeedback"] button[data-testid="stFeedbackButtonActive"][aria-label*="down" i],
    [data-testid="stFeedback"] button[aria-checked="true"][aria-label*="down" i] {
        color: var(--nb-feedback-down-ink) !important;
        background-color: var(--nb-feedback-down-bg) !important;
        border: 1px solid var(--nb-feedback-down-border) !important;
    }
    [data-testid="stFeedback"] button[data-testid="stFeedbackButtonActive"][aria-label*="down" i] span,
    [data-testid="stFeedback"] button[aria-checked="true"][aria-label*="down" i] span,
    [data-testid="stFeedback"] button[data-testid="stFeedbackButtonActive"][aria-label*="down" i] [data-testid="stIconMaterial"],
    [data-testid="stFeedback"] button[aria-checked="true"][aria-label*="down" i] [data-testid="stIconMaterial"] {
        font-variation-settings: 'FILL' 1, 'wght' 700 !important;
        color: var(--nb-feedback-down-ink) !important;
    }

    /* Gelesen-Symbol Styling: Randlos, transparent, dezent wie st.feedback */
    div[class*="st-key-read_"] {
        display: inline-flex !important;
        justify-content: flex-end !important;
        align-items: center !important;
        margin: 0 !important;
        margin-left: auto !important;
        padding: 0 !important;
        width: auto !important;
    }
    div[class*="st-key-read_"] button {
        background-color: transparent !important;
        border: none !important;
        box-shadow: none !important;
        outline: none !important;
        padding: 0 !important;
        min-height: 2rem !important;
        height: 2rem !important;
        width: 2rem !important;
        min-width: 2rem !important;
        max-width: 2rem !important;
        max-height: 2rem !important;
        border-radius: 50% !important;
        color: var(--nb-feedback-idle) !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        line-height: 1 !important;
        margin: 0 !important;
        margin-left: auto !important;
        transition: background-color 0.15s ease-in-out, color 0.15s ease-in-out !important;
        overflow: hidden !important;
    }
    div[class*="st-key-read_"] button:hover {
        background-color: var(--nb-feedback-up-bg) !important;
        color: var(--nb-feedback-up-ink) !important;
    }
    div[class*="st-key-read_"] button:active,
    div[class*="st-key-read_"] button:focus {
        background-color: var(--nb-feedback-up-bg) !important;
        border: none !important;
        box-shadow: none !important;
        outline: none !important;
        color: var(--nb-feedback-up-ink) !important;
    }
    div[class*="st-key-read_"] button [data-testid="stIconMaterial"],
    div[class*="st-key-read_"] button span {
        color: var(--nb-feedback-up-ink) !important;
        font-variation-settings: 'FILL' 1, 'wght' 600 !important;
    }

    /* Red delete button styling for settings backups */
    div[class*="st-key-pop_del_sb_"] button {
        color: var(--nb-danger) !important;
        border-color: var(--nb-danger-border) !important;
        background-color: transparent !important;
    }
    div[class*="st-key-pop_del_sb_"] button:hover {
        color: var(--nb-danger-hover) !important;
        border-color: var(--nb-danger) !important;
        background-color: var(--nb-danger-soft) !important;
    }
    div[class*="st-key-pop_del_sb_"] button [data-testid="stIconMaterial"],
    div[class*="st-key-pop_del_sb_"] button span {
        color: var(--nb-danger) !important;
    }

    /* Mobile Responsive Rules */
    @media (max-width: 768px) {
        /* Larger touch height for mobile sidebar theme switcher */
        .nb-theme-btn {
            min-height: 40px !important;
            height: 40px !important;
        }

        /* Suchleiste auf Mobile: Eingabefeld, Reset und Go in einer Zeile bündig halten */
        [data-testid="stHorizontalBlock"]:has(.st-key-input_search_query) {
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            align-items: flex-end !important;
            width: 100% !important;
            max-width: 100% !important;
            gap: 0.35rem !important;
            box-sizing: border-box !important;
        }
        [data-testid="stHorizontalBlock"]:has(.st-key-input_search_query) > [data-testid="stColumn"]:has(.st-key-input_search_query),
        [data-testid="stHorizontalBlock"]:has(.st-key-input_search_query) > [data-testid="column"]:has(.st-key-input_search_query) {
            min-width: 0 !important;
            flex: 1 1 0 !important;
            width: auto !important;
        }
        [data-testid="stHorizontalBlock"]:has(.st-key-input_search_query) > [data-testid="stColumn"]:has(.st-key-btn_search_clear),
        [data-testid="stHorizontalBlock"]:has(.st-key-input_search_query) > [data-testid="column"]:has(.st-key-btn_search_clear) {
            min-width: 2.5rem !important;
            max-width: 2.75rem !important;
            flex: 0 0 2.5rem !important;
        }
        [data-testid="stHorizontalBlock"]:has(.st-key-input_search_query) > [data-testid="stColumn"]:has(.st-key-btn_search_go),
        [data-testid="stHorizontalBlock"]:has(.st-key-input_search_query) > [data-testid="column"]:has(.st-key-btn_search_go) {
            min-width: 2.5rem !important;
            max-width: 2.75rem !important;
            flex: 0 0 2.5rem !important;
        }

        /* Kompaktere Seiten- & Expander-Abstände auf Smartphones für maximale Card-Breite */
        .block-container {
            padding-left: 0.75rem !important;
            padding-right: 0.75rem !important;
        }
        [data-testid="stExpander"] [data-testid="stExpanderDetails"] {
            padding: 0.5rem 0.6rem !important;
        }

        /* Äußere Card-Columns innerhalb von Expandern auf Mobile auf 100% Breite stacken (ohne innere Action-Bar-Columns zu beeinflussen) */
        [data-testid="stExpander"] [data-testid="stColumn"]:has([data-testid="stVerticalBlockBorderWrapper"]),
        [data-testid="stExpander"] [data-testid="column"]:has([data-testid="stVerticalBlockBorderWrapper"]),
        [data-testid="stExpander"] [data-testid="stColumn"]:has([data-testid="stHorizontalBlock"]),
        [data-testid="stExpander"] [data-testid="column"]:has([data-testid="stHorizontalBlock"]) {
            min-width: 100% !important;
            width: 100% !important;
            flex: 1 1 100% !important;
            max-width: 100% !important;
            box-sizing: border-box !important;
        }

        /* Feedback-Daumen & Gelesen-Symbol innerhalb der Card AUF MOBILE IMMER in 1 Zeile ohne Scrollen bündig halten */
        [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"],
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])),
        [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])),
        [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) {
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            align-items: center !important;
            justify-content: space-between !important;
            width: 100% !important;
            max-width: 100% !important;
            min-width: 0 !important;
            gap: 0.35rem !important;
            overflow: visible !important;
            overflow-x: hidden !important;
            box-sizing: border-box !important;
        }
        [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
        [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="column"],
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"],
        [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="column"],
        [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"],
        [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="column"] {
            display: flex !important;
            flex-direction: row !important;
            align-items: center !important;
            min-width: 0 !important;
            max-width: none !important;
            width: auto !important;
            flex: 0 0 auto !important;
            box-sizing: border-box !important;
        }
        [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child,
        [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:first-child,
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"]:first-child,
        [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="column"]:first-child,
        [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"]:first-child,
        [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="column"]:first-child {
            justify-content: flex-start !important;
            flex: 0 1 auto !important;
            min-width: 0 !important;
            max-width: calc(100% - 2.5rem) !important;
        }
        [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child,
        [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child,
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"]:last-child,
        [data-testid="stHorizontalBlock"]:has(> [data-testid="column"] div[class*="st-key-read_"]):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="column"]:last-child,
        [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="stColumn"]:last-child,
        [data-testid="stHorizontalBlock"][data-test-wrap="false"]:has(div[class*="st-key-read_"]) > [data-testid="column"]:last-child {
            justify-content: flex-end !important;
            flex: 0 0 auto !important;
            min-width: 0 !important;
            margin-left: auto !important;
        }
    }

    /* Centered Action Loading Overlay: Greys out entire page, disables interaction, shows central spinner */
    #news-bot-loading-overlay {
        position: fixed !important;
        top: 0 !important;
        left: 0 !important;
        width: 100vw !important;
        height: 100vh !important;
        background-color: var(--nb-overlay-bg) !important;
        backdrop-filter: blur(5px) !important;
        -webkit-backdrop-filter: blur(5px) !important;
        z-index: 9999999 !important;
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        justify-content: center !important;
        color: var(--nb-overlay-ink) !important;
        pointer-events: none !important;
        opacity: 0 !important;
        visibility: hidden !important;
        transition: opacity 0.15s ease-in-out, visibility 0.15s ease-in-out !important;
    }
    #news-bot-loading-overlay.active {
        opacity: 1 !important;
        visibility: visible !important;
        pointer-events: all !important;
    }
    .action-spinner-circle {
        width: 58px !important;
        height: 58px !important;
        border: 5px solid var(--nb-overlay-spinner-track) !important;
        border-top-color: var(--nb-overlay-spinner-top) !important;
        border-radius: 50% !important;
        animation: spin-action-overlay 0.85s linear infinite !important;
        margin-bottom: 1.25rem !important;
    }
    @keyframes spin-action-overlay {
        0% { transform: rotate(0deg); }
        100% { transform: rotate(360deg); }
    }
    .action-spinner-title {
        font-size: 1.35rem !important;
        font-weight: 700 !important;
        color: var(--nb-overlay-ink) !important;
        text-align: center !important;
        max-width: 85% !important;
        line-height: 1.4 !important;
        text-shadow: var(--nb-overlay-shadow) !important;
    }
    .action-spinner-subtitle {
        font-size: 0.95rem !important;
        color: var(--nb-overlay-muted) !important;
        margin-top: 0.5rem !important;
        text-align: center !important;
        max-width: 80% !important;
        line-height: 1.4 !important;
    }
    /* Hide all Streamlit toasts globally */
    [data-testid="stToast"],
    .stToast {
        display: none !important;
        visibility: hidden !important;
        opacity: 0 !important;
        pointer-events: none !important;
        height: 0 !important;
        width: 0 !important;
        overflow: hidden !important;
    }

    /* Strikte Formatierung für deaktivierte Buttons (z. B. 💾 Gespeichert) */
    button:disabled,
    button[disabled],
    [data-testid="stBaseButton-secondary"]:disabled,
    [data-testid="stBaseButton-primary"]:disabled {
        opacity: 0.45 !important;
        cursor: not-allowed !important;
        pointer-events: none !important;
        filter: grayscale(0.6) !important;
    }

    /* Persistentes Hinweisfeld mit sofort schließendem X-Button ohne Server-Roundtrip */
    .persistent-dismissible-notice {
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        background-color: var(--nb-success-bg) !important;
        border: 1px solid var(--nb-success-border) !important;
        border-left: 4px solid var(--nb-success-accent) !important;
        border-radius: 8px !important;
        padding: 0.5rem 0.85rem !important;
        margin-bottom: 0.5rem !important;
        color: var(--nb-success-ink) !important;
        font-size: 0.92rem !important;
        line-height: 1.35 !important;
        box-sizing: border-box !important;
        width: 100% !important;
    }
    .persistent-dismissible-notice .notice-content {
        display: flex !important;
        align-items: center !important;
        gap: 0.6rem !important;
        flex: 1 1 auto !important;
        font-weight: 600 !important;
        color: var(--nb-success-ink) !important;
    }
    .persistent-dismissible-notice .notice-icon {
        font-size: 1.15rem !important;
        line-height: 1 !important;
        flex-shrink: 0 !important;
    }
    .persistent-dismissible-notice .notice-message {
        color: var(--nb-success-ink) !important;
        font-weight: 600 !important;
    }
    .persistent-dismissible-notice .notice-close-btn {
        background: transparent !important;
        border: none !important;
        color: var(--nb-success-close) !important;
        font-size: 1.25rem !important;
        font-weight: 700 !important;
        line-height: 1 !important;
        padding: 0.2rem 0.6rem !important;
        margin-left: 0.75rem !important;
        cursor: pointer !important;
        border-radius: 4px !important;
        transition: color 0.15s ease, background-color 0.15s ease !important;
        flex-shrink: 0 !important;
    }
    .persistent-dismissible-notice .notice-close-btn:hover {
        color: var(--nb-success-close-hover) !important;
        background-color: var(--nb-feedback-hover-bg) !important;
    }

    /* Warnhinweis (z. B. Cloud-DB OK, aber GitHub-Sync 401/403) */
    .persistent-dismissible-notice.notice-warning {
        background-color: var(--nb-warning-bg) !important;
        border: 1px solid var(--nb-warning-border) !important;
        border-left: 4px solid var(--nb-warning-accent) !important;
        color: var(--nb-warning-ink) !important;
    }
    .persistent-dismissible-notice.notice-warning .notice-content,
    .persistent-dismissible-notice.notice-warning .notice-message {
        color: var(--nb-warning-ink) !important;
    }
    .persistent-dismissible-notice.notice-warning .notice-close-btn {
        color: var(--nb-warning-close) !important;
    }
    .persistent-dismissible-notice.notice-warning .notice-close-btn:hover {
        color: var(--nb-warning-close-hover) !important;
        background-color: var(--nb-feedback-hover-bg) !important;
    }

    /* Fehlerhinweis (z. B. weder Cloud-DB noch GitHub gespeichert) */
    .persistent-dismissible-notice.notice-error {
        background-color: var(--nb-error-bg) !important;
        border: 1px solid var(--nb-error-border) !important;
        border-left: 4px solid var(--nb-error-accent) !important;
        color: var(--nb-error-ink) !important;
    }
    .persistent-dismissible-notice.notice-error .notice-content,
    .persistent-dismissible-notice.notice-error .notice-message {
        color: var(--nb-error-ink) !important;
    }
    .persistent-dismissible-notice.notice-error .notice-close-btn {
        color: var(--nb-error-close) !important;
    }
    .persistent-dismissible-notice.notice-error .notice-close-btn:hover {
        color: var(--nb-error-close-hover) !important;
        background-color: var(--nb-feedback-hover-bg) !important;
    }
__READER_MODE_CSS__
    @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after {
            animation-duration: 0.01ms !important;
            animation-iteration-count: 1 !important;
            transition-duration: 0.01ms !important;
            scroll-behavior: auto !important;
        }
    }
</style>
"""
    st.markdown(
        css_markup.replace("__LIGHT_THEME_TOKENS__", _LIGHT_THEME_TOKENS_CSS).replace(
            "__READER_MODE_CSS__", reader_extra_css
        ),
        unsafe_allow_html=True,
    )

    # Centered Action Loading Overlay DOM & Client Interceptor
    st.html("""
    <div id="news-bot-loading-overlay">
        <div class="action-spinner-circle"></div>
        <div id="news-bot-loading-title" class="action-spinner-title">Aktion wird ausgeführt...</div>
        <div id="news-bot-loading-subtitle" class="action-spinner-subtitle">Bitte einen Moment Geduld</div>
    </div>
    <script>
    (function() {
        function getOverlay(doc) {
            var el = doc.getElementById("news-bot-loading-overlay");
            if (!el && window.parent && window.parent.document) {
                try { el = window.parent.document.getElementById("news-bot-loading-overlay"); } catch(e) {}
            }
            return el;
        }

        function hideActionOverlay() {
            var overlay = getOverlay(document);
            if (overlay) {
                overlay.classList.remove("active");
                overlay.style.display = "none";
                overlay.style.opacity = "0";
                overlay.style.visibility = "hidden";
                overlay.style.pointerEvents = "none";
            }
        }
        window._newsBotHideActionOverlay = hideActionOverlay;

        function showActionOverlay(title, subtitle) {
            var overlay = getOverlay(document);
            if (overlay) {
                var titleEl = overlay.querySelector(".action-spinner-title") || document.getElementById("news-bot-loading-title");
                var subEl = overlay.querySelector(".action-spinner-subtitle") || document.getElementById("news-bot-loading-subtitle");
                if (titleEl && title) titleEl.innerText = title;
                if (subEl && subtitle) subEl.innerText = subtitle;
                overlay.classList.add("active");
                overlay.style.display = "flex";
                overlay.style.opacity = "1";
                overlay.style.visibility = "visible";
                overlay.style.pointerEvents = "all";

                overlay.onclick = function() {
                    hideActionOverlay();
                };
            }

            // Watch for Streamlit execution finish and release overlay
            var startTime = Date.now();
            var wasRunning = false;
            var checkIdleInterval = setInterval(function() {
                var doc = (overlay && overlay.ownerDocument) ? overlay.ownerDocument : document;
                var rootApp = doc.querySelector('.stApp') || (window.parent && window.parent.document ? window.parent.document.querySelector('.stApp') : null);
                var runningIcon = doc.querySelector('[data-testid="stStatusWidgetRunningIcon"]') || (window.parent && window.parent.document ? window.parent.document.querySelector('[data-testid="stStatusWidgetRunningIcon"]') : null);

                var isRunning = false;
                if (runningIcon) {
                    isRunning = true;
                } else if (rootApp && rootApp.getAttribute('data-test-script-state') === 'running') {
                    isRunning = true;
                }

                if (isRunning) {
                    wasRunning = true;
                }

                var elapsed = Date.now() - startTime;
                if (wasRunning && !isRunning && elapsed > 400) {
                    clearInterval(checkIdleInterval);
                    hideActionOverlay();
                }
            }, 200);

            // Sicherheits-Timeout (Fallback): Mindestens 35 Sekunden für längere KI-Generierungen und Feed-Aktualisierungen
            setTimeout(function() {
                clearInterval(checkIdleInterval);
                hideActionOverlay();
            }, 35000);
        }
        window._newsBotShowActionOverlay = showActionOverlay;

        // Auto-hide immediately upon any script execution / re-render
        hideActionOverlay();
        setTimeout(hideActionOverlay, 80);
        setTimeout(hideActionOverlay, 300);
        setTimeout(hideActionOverlay, 800);

        // Escape key fallback
        document.addEventListener("keydown", function(e) {
            if (e.key === "Escape" || e.keyCode === 27) {
                hideActionOverlay();
            }
        });

        function handleClick(e) {
            var btn = e.target && e.target.closest ? e.target.closest("button") : null;
            if (!btn) return;
            if (btn.disabled || btn.classList.contains("disabled-nav-btn") || btn.classList.contains("arch-html-btn") || btn.classList.contains("arch-open-tab-btn") || btn.classList.contains("arch-art-dl-btn")) return;
            var keyHolder = btn.closest("[class*='st-key-']");
            var keyClass = keyHolder ? keyHolder.className : "";
            if (!keyClass) return;

            var overlayActions = [
                ["btn_add_cat", "📁 Speichere Kategorie...", "Schreibe Änderung direkt in die Datenbank..."],
                ["btn_ren_cat", "✏️ Benenne Kategorie um...", "Speichere Änderung direkt in der Datenbank..."],
                ["del_cat_", "🗑️ Lösche Kategorie...", "Entferne Kategorie und speichere in der Datenbank..."],
                ["btn_submit_new_feed", "➕ Speichere neuen Feed...", "Speichere in der Datenbank & lade Artikel..."],
                ["btn_save_feed_", "💾 Speichere Feed...", "Aktualisiere Feed direkt in der Datenbank..."],
                ["del_feed_", "🗑️ Lösche Feed...", "Entferne Feed & bereinige Datenbank..."],
                ["btn_apply_settings", "⚙️ Speichere Einstellungen...", "Speichere direkt in der Datenbank..."],
                ["btn_save_ki_prompts", "💾 Speichere KI-Prompts...", "Speichere Prompts direkt in der Datenbank..."],
                ["btn_reset_ki_main_prompt", "↩️ Setze Hauptprompt zurück...", "Speichere Standard-Prompt in der Datenbank..."],
                ["btn_save_ai_brain_policy", "🧠 Speichere AI-Brain Optionen...", "Aktualisiere AI-Brain Policy..."],
                ["btn_generate_briefing", "🧠 Generiere KI-Briefing...", "Analysiere Artikel und erstelle Zusammenfassung..."],
                ["sb_btn_refresh_feeds", "🔄 Lese RSS-Feeds ein...", "Lade Feeds live und aktualisiere Datenbank..."],
                ["btn_refresh_rss", "📡 Generiere RSS-Feeds neu...", "Erstelle XML-Dateien für Feedly & Reader..."],
                ["btn_push_rss_cdn", "🚀 Pushe Feeds zu GitHub & CDN...", "Synchronisiere RSS-Feeds mit GitHub & CDN..."],
                ["btn_refresh_and_push_rss", "📡 Aktualisiere & publiziere RSS-Feeds...", "Generiere XML-Feeds neu und synchronisiere mit GitHub & CDN..."],
                ["btn_archive_sync_refresh", "🔄 Aktualisiere Offline-Archiv...", "Synchronisiere Offline-Feeds und lade gespeicherte Artikel..."],
                ["arch_toggle_off_", "⚙️ Speichere Offline-Feed...", "Aktualisiere Feed-Einstellung in der Datenbank..."],
                ["btn_restore_sb_", "🔄 Stelle Settings-Backup wieder her...", "Speichere Einstellungen direkt in der Datenbank..."],
                ["btn_confirm_del_sb_", "🗑️ Lösche Settings-Backup...", "Entferne Backup aus der Datenbank..."],
                ["btn_archive_cleanup_90d", "🧹 Bereinige Offline-Archiv...", "Entferne abgelaufene Artikel älter als 90 Tage..."]
            ];

            for (var i = 0; i < overlayActions.length; i++) {
                if (keyClass.indexOf(overlayActions[i][0]) !== -1) {
                    showActionOverlay(overlayActions[i][1], overlayActions[i][2]);
                    return;
                }
            }
        }

        function handleNoticeClose(e) {
            var target = e.target;
            if (!target) return;
            var closeBtn = target.closest ? target.closest(".notice-close-btn") : null;
            if (!closeBtn && target.classList && target.classList.contains("notice-close-btn")) {
                closeBtn = target;
            }
            if (closeBtn) {
                var notice = closeBtn.closest ? closeBtn.closest(".persistent-dismissible-notice") : null;
                if (!notice && closeBtn.parentElement) {
                    notice = closeBtn.parentElement.closest(".persistent-dismissible-notice");
                }
                if (notice) {
                    var bannerId = notice.getAttribute("id") || notice.getAttribute("data-banner-id");
                    if (bannerId) {
                        try { sessionStorage.setItem(bannerId, "dismissed"); } catch(err) {}
                    }
                    notice.style.setProperty("display", "none", "important");
                    notice.remove();
                }
            }
        }

        document.addEventListener("click", handleNoticeClose, true);
        document.addEventListener("click", handleClick, true);
        try {
            if (window.parent && window.parent.document && window.parent.document !== document) {
                window.parent.document.addEventListener("click", handleNoticeClose, true);
                window.parent.document.addEventListener("click", handleClick, true);
            }
        } catch(e) {}
    })();
    </script>
    """, unsafe_allow_javascript=True)
