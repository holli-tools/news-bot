"""
Authentication and session management for News Bot UI.
Provides a general login gate with 30-day cookie/localStorage persistence,
brute-force protection, and read-only support for signed email briefing links.
"""

from __future__ import annotations

import hmac
import logging
import re
import urllib.parse
from datetime import UTC, datetime, timedelta
from typing import Any

import streamlit as st

from src.auth import (
    ADMIN_EXPIRY_SECONDS,
    COOKIE_ADMIN_NAME,
    COOKIE_AUTH_NAME,
    ROLE_ADMIN,
    ROLE_GUEST,
    ROLE_READONLY,
    LoginRateLimiter,
    generate_admin_token,
    get_auth_role,
    get_configured_app_password,
    verify_admin_token,
    verify_reader_url_signature,
)
from src.filters import unwrap_and_clean_url
from src.ui.styles import build_boot_veil_html, embed_client_script

logger = logging.getLogger(__name__)

_ADMIN_TOKEN_PATTERN = re.compile(r"^adm:\d+:[0-9a-f]{64}$")
_COOKIE_READER_KEY = "news_bot_auth_cookie_reader"

try:
    from streamlit_cookies_controller import CookieController
    from streamlit_cookies_controller.cookie_controller import (
        _cookie_controller as _raw_cookie_controller,
    )
except ImportError:
    CookieController = None  # type: ignore[assignment, misc]
    _raw_cookie_controller = None


def _is_browser_client() -> bool:
    """Returns True when serving a real browser request (HTTP headers present), False in headless AppTest."""
    try:
        headers = getattr(getattr(st, "context", None), "headers", None)
        return bool(headers)
    except (AttributeError, RuntimeError):
        return False


def should_show_boot_veil(*, is_reader_request: bool, reader_target_key: str = "") -> bool:
    """Returns True when the full-screen loading veil should cover initial boot, auth hydration, or load."""
    if not _is_browser_client():
        return False
    if st.session_state.get("logged_out", False) or st.session_state.get("force_admin_login", False):
        return False
    if st.session_state.get("_login_gate_shown", False) and st.session_state.get("_auth_cookies_hydrated", False):
        return False
    if is_reader_request:
        return st.session_state.get("_reader_loaded_key") != reader_target_key
    return not st.session_state.get("_dashboard_boot_done", False)


def _poll_browser_cookies() -> tuple[dict[str, Any] | None, bool]:
    """Reads browser cookies via the Streamlit component and reports whether hydration completed.

    Returns ``(cookies_dict, True)`` once the frontend component has replied (or when
    no component is available), and ``(None, False)`` on the very first run before the
    browser iframe has sent its response.
    """
    if _raw_cookie_controller is None:
        return {}, True
    try:
        raw = _raw_cookie_controller(method="getAll", key=_COOKIE_READER_KEY, default=None)
        if isinstance(raw, dict):
            return raw, True
        return None, False
    except Exception as exc:  # noqa: BLE001 - optional third-party cookie component
        logger.debug("CookieController hydration read failed: %s", exc)
        return {}, True


def _get_cookie_controller() -> Any | None:
    """Erstellt einen sitzungsgebundenen CookieController innerhalb des aktiven ScriptRunContext."""
    if CookieController is None:
        return None
    try:
        return CookieController(key="news_bot_auth_cookie_ctrl")
    except Exception as exc:  # noqa: BLE001 - optional third-party cookie component
        logger.debug("CookieController konnte nicht initialisiert werden: %s", exc)
        return None


@st.cache_resource
def _get_rate_limiter() -> LoginRateLimiter:
    """Prozessweiter Rate-Limiter gegen Brute-Force-Passwortversuche."""
    return LoginRateLimiter()


def _is_valid_admin_token_format(token: str) -> bool:
    """Prüft strikt das Token-Format vor clientseitiger JS-Einbettung (XSS-Schutz)."""
    return bool(token and _ADMIN_TOKEN_PATTERN.fullmatch(token))


def _render_save_storage_script(token: str) -> None:
    """Persistiert das 30-Tage-Admin-Token in localStorage und document.cookie."""
    if not _is_valid_admin_token_format(token):
        return
    embed_client_script(
        f"""
        (function() {{
            var token = "{token}";
            var secFlag = (window.location && window.location.protocol === "https:") ? "; Secure" : "";
            var cookieVal = "{COOKIE_ADMIN_NAME}=" + encodeURIComponent(token) +
                            "; path=/; max-age={ADMIN_EXPIRY_SECONDS}; SameSite=Lax" + secFlag;
            try {{ localStorage.setItem("{COOKIE_ADMIN_NAME}", token); }} catch(e) {{}}
            try {{ document.cookie = cookieVal; }} catch(e) {{}}
            try {{
                if (window.parent && window.parent !== window) {{
                    window.parent.localStorage.setItem("{COOKIE_ADMIN_NAME}", token);
                    window.parent.document.cookie = cookieVal;
                }}
            }} catch(e) {{}}
        }})();
        """
    )


def _render_clear_storage_script() -> None:
    """Entfernt Auth-Tokens aus localStorage und document.cookie."""
    embed_client_script(
        f"""
        (function() {{
            var secFlag = (window.location && window.location.protocol === "https:") ? "; Secure" : "";
            var clearAuth = "{COOKIE_AUTH_NAME}=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/; max-age=0; SameSite=Lax" + secFlag;
            var clearAdmin = "{COOKIE_ADMIN_NAME}=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/; max-age=0; SameSite=Lax" + secFlag;
            try {{
                localStorage.removeItem("{COOKIE_AUTH_NAME}");
                localStorage.removeItem("{COOKIE_ADMIN_NAME}");
                document.cookie = clearAuth;
                document.cookie = clearAdmin;
            }} catch(e) {{}}
            try {{
                if (window.parent && window.parent !== window) {{
                    window.parent.localStorage.removeItem("{COOKIE_AUTH_NAME}");
                    window.parent.localStorage.removeItem("{COOKIE_ADMIN_NAME}");
                    window.parent.document.cookie = clearAuth;
                    window.parent.document.cookie = clearAdmin;
                }}
            }} catch(e) {{}}
        }})();
        """
    )


def _render_auth_hydration_screen(
    *,
    is_reader_request: bool = False,
    veil_already_mounted: bool = False,
) -> None:
    """Keeps the blank full-screen loader mounted while waiting for CookieController hydration."""
    if not veil_already_mounted:
        loading_label = "Artikel wird geladen …" if is_reader_request else "News Bot wird geladen …"
        st.markdown(build_boot_veil_html(loading_label), unsafe_allow_html=True)

    # Deadlock failsafe ONLY if CookieController fails to reply within 3.5s
    # (Never triggers an immediate location.replace hard reload while cookies are hydrating!)
    embed_client_script(
        f"""
        (function() {{
            try {{
                setTimeout(function() {{
                    try {{
                        if (!document.getElementById("nb-auth-check-veil")) return;
                        var token = "";
                        try {{ token = localStorage.getItem("{COOKIE_ADMIN_NAME}") || ""; }} catch(e) {{}}
                        if (!token) {{
                            try {{
                                if (window.parent && window.parent !== window) {{
                                    token = window.parent.localStorage.getItem("{COOKIE_ADMIN_NAME}") || "";
                                }}
                            }} catch(e) {{}}
                        }}
                        var targetWin = window;
                        try {{
                            if (window.parent && window.parent !== window && window.parent.location && window.parent.location.href) {{
                                targetWin = window.parent;
                            }}
                        }} catch(e) {{}}
                        var url = new URL(targetWin.location.href);
                        if (token && /^adm:\\d+:[0-9a-f]{{64}}$/.test(token) && url.searchParams.get("auth") !== token) {{
                            url.searchParams.set("auth", token);
                            try {{
                                targetWin.location.replace(url.toString());
                            }} catch(e) {{
                                try {{ window.location.replace(url.toString()); }} catch(e2) {{}}
                            }}
                            return;
                        }}
                        var localUrl = new URL(window.location.href);
                        if (localUrl.searchParams.get("_ck") !== "1") {{
                            localUrl.searchParams.set("_ck", "1");
                            try {{ window.location.replace(localUrl.toString()); }} catch(e) {{}}
                        }}
                    }} catch(e) {{}}
                }}, 3500);
            }} catch(e) {{}}
        }})();
        """
    )


def _render_auto_restore_script() -> None:
    """Stellt gespeichertes 30-Tage-Admin-Token aus localStorage/Cookie wieder her."""
    embed_client_script(
        f"""
        (function() {{
            try {{
                var token = "";
                try {{ token = localStorage.getItem("{COOKIE_ADMIN_NAME}") || ""; }} catch(e) {{}}
                if (!token) {{
                    try {{
                        if (window.parent && window.parent !== window) {{
                            token = window.parent.localStorage.getItem("{COOKIE_ADMIN_NAME}") || "";
                        }}
                    }} catch(e) {{}}
                }}
                if (!token) {{
                    var re = new RegExp("(^|;\\\\s*){COOKIE_ADMIN_NAME}=([^;]*)");
                    var m = document.cookie.match(re);
                    if (!m && window.parent && window.parent !== window) {{
                        try {{ m = window.parent.document.cookie.match(re); }} catch(e) {{}}
                    }}
                    if (m) token = decodeURIComponent(m[2]);
                }}
                if (token && /^adm:\\d+:[0-9a-f]{{64}}$/.test(token)) {{
                    var targetWin = window;
                    try {{
                        if (window.parent && window.parent !== window && window.parent.location && window.parent.location.href) {{
                            targetWin = window.parent;
                        }}
                    }} catch(e) {{}}
                    var url = new URL(targetWin.location.href);
                    if (url.searchParams.get("auth") !== token) {{
                        url.searchParams.set("auth", token);
                        try {{
                            targetWin.location.replace(url.toString());
                        }} catch(e) {{
                            try {{ window.location.replace(url.toString()); }} catch(e2) {{}}
                        }}
                    }}
                }}
            }} catch(e) {{}}
        }})();
        """
    )


def _set_cookie_val(token: str) -> None:
    """Speichert das Admin-Token über den CookieController für 30 Tage."""
    cookie_controller = _get_cookie_controller()
    if not cookie_controller or not _is_valid_admin_token_format(token):
        return
    try:
        expires_at = datetime.now(UTC) + timedelta(seconds=ADMIN_EXPIRY_SECONDS)
        cookie_controller.set(
            COOKIE_ADMIN_NAME,
            token,
            max_age=float(ADMIN_EXPIRY_SECONDS),
            expires=expires_at,
            same_site="lax",
        )
    except Exception as exc:  # noqa: BLE001 - optional third-party cookie component
        logger.debug("Fehler beim Setzen des Auth-Cookies: %s", exc)


def _remove_cookie_val() -> None:
    """Entfernt gespeicherte Session-Cookies über den CookieController."""
    cookie_controller = _get_cookie_controller()
    if not cookie_controller:
        return
    for name in (COOKIE_AUTH_NAME, COOKIE_ADMIN_NAME):
        try:
            cookie_controller.remove(name, same_site="lax")
        except Exception as exc:  # noqa: BLE001 - optional third-party cookie component
            logger.debug("Fehler beim Entfernen des Cookies %s: %s", name, exc)


def _clear_url_auth_params() -> None:
    """Bereinigt auth- und token-Query-Parameter aus der aktuellen URL."""
    for key in ("auth", "token"):
        if key in st.query_params:
            del st.query_params[key]


def get_current_role() -> str:
    """
    Ermittelt die aktuelle Benutzerrolle:
    - ROLE_ADMIN: authentifiziert als Admin (oder kein APP_PASSWORD konfiguriert).
    - ROLE_READONLY: gültiges Lese-Token aus E-Mail-Briefing.
    - ROLE_GUEST: nicht authentifiziert (Login-Gate wird angezeigt).
    """
    expected_password = get_configured_app_password()
    if not expected_password:
        return ROLE_ADMIN

    if st.session_state.get("logged_out", False):
        return ROLE_GUEST

    # 1. Aktive Admin-Session im Speicher
    if st.session_state.get("auth_role") == ROLE_ADMIN or st.session_state.get("authenticated") is True:
        st.session_state["authenticated"] = True
        st.session_state["auth_role"] = ROLE_ADMIN
        return ROLE_ADMIN

    # 2. Request-Header-Cookies (st.context.cookies; URL-dekodieren wegen encodeURIComponent '%3A')
    if hasattr(st, "context") and hasattr(st.context, "cookies"):
        raw_admin_cookie = st.context.cookies.get(COOKIE_ADMIN_NAME)
        admin_cookie = urllib.parse.unquote(str(raw_admin_cookie)).strip() if raw_admin_cookie else ""
        if admin_cookie and verify_admin_token(
            admin_cookie, expected_password, max_age_seconds=ADMIN_EXPIRY_SECONDS
        ):
            st.session_state["authenticated"] = True
            st.session_state["auth_role"] = ROLE_ADMIN
            st.session_state["_pending_admin_token"] = admin_cookie
            return ROLE_ADMIN

    # 3. Fast-path query auth BEFORE mounting CookieController (prevents redundant Run-2 rerun!)
    url_auth = str(st.query_params.get("auth") or st.query_params.get("token") or "").strip()
    url_role = get_auth_role(url_auth, expected_password) if url_auth else None
    if url_role == ROLE_ADMIN:
        st.session_state["authenticated"] = True
        st.session_state["auth_role"] = ROLE_ADMIN
        st.session_state["_pending_admin_token"] = url_auth
        return ROLE_ADMIN

    qp_read = str(st.query_params.get("read") or "").strip()
    qp_rsig = str(st.query_params.get("rsig") or "").strip()
    if url_role == ROLE_READONLY and qp_read and qp_rsig:
        clean_read = unwrap_and_clean_url(qp_read)
        if clean_read and verify_reader_url_signature(clean_read, qp_rsig, expected_password):
            st.session_state["authenticated"] = False
            st.session_state["auth_role"] = ROLE_READONLY
            return ROLE_READONLY

    # 4. CookieController (mit expliziter Hydration-Erkennung gegen Login-Flash)
    cookies_dict, cookies_hydrated = _poll_browser_cookies()
    st.session_state["_auth_cookies_hydrated"] = cookies_hydrated
    if cookies_dict:
        raw_admin_ctrl = cookies_dict.get(COOKIE_ADMIN_NAME)
        admin_ctrl = urllib.parse.unquote(str(raw_admin_ctrl)).strip() if raw_admin_ctrl else ""
        if admin_ctrl and verify_admin_token(
            admin_ctrl, expected_password, max_age_seconds=ADMIN_EXPIRY_SECONDS
        ):
            st.session_state["authenticated"] = True
            st.session_state["auth_role"] = ROLE_ADMIN
            st.session_state["_pending_admin_token"] = admin_ctrl
            return ROLE_ADMIN

    # 5. Remaining query-param auth (e.g. non-reader read-only briefing links)
    if url_auth:
        if url_role == ROLE_READONLY:
            st.session_state["authenticated"] = False
            st.session_state["auth_role"] = ROLE_READONLY
            return ROLE_READONLY
        _clear_url_auth_params()
        _render_clear_storage_script()

    if st.session_state.get("auth_role") == ROLE_READONLY:
        return ROLE_READONLY

    return ROLE_GUEST


def is_admin_user() -> bool:
    """Helper returning True if current session has admin privileges."""
    return get_current_role() == ROLE_ADMIN


def login_admin(password: str, remember_me: bool = True) -> bool:
    """Führt den Admin-Login mit Konstantzeit-Passwortprüfung durch."""
    expected_password = get_configured_app_password()
    candidate = str(password or "").strip()
    if not expected_password or (
        candidate and hmac.compare_digest(candidate, expected_password.strip())
    ):
        st.session_state["authenticated"] = True
        st.session_state["auth_role"] = ROLE_ADMIN
        st.session_state["logged_out"] = False
        st.session_state.pop("force_admin_login", None)
        st.session_state.pop("readonly_return_token", None)
        st.session_state.pop("_logout_storage_cleared", None)
        st.session_state.pop("_login_gate_shown", None)
        st.session_state.pop("_dashboard_boot_done", None)
        st.session_state.pop("_reader_loaded_key", None)

        if expected_password:
            _get_rate_limiter().reset("web")
            admin_token = generate_admin_token(expected_password)
            if remember_me:
                st.session_state["remember_me"] = True
                st.session_state["_pending_admin_token"] = admin_token
                st.session_state["_auth_storage_synced"] = False
                st.query_params["auth"] = admin_token
                _set_cookie_val(admin_token)
                _render_save_storage_script(admin_token)
            else:
                st.session_state["remember_me"] = False
                st.session_state.pop("_pending_admin_token", None)
                st.session_state["_auth_storage_synced"] = True
                _clear_url_auth_params()
                _remove_cookie_val()
                _render_clear_storage_script()
        logger.debug("Admin login successful.")
        return True

    logger.warning("Failed admin login attempt.")
    return False


def logout_admin() -> None:
    """Meldet den Administrator ab und setzt die Sitzung auf ROLE_GUEST zurück."""
    st.session_state["authenticated"] = False
    st.session_state["auth_role"] = ROLE_GUEST
    st.session_state["logged_out"] = True
    st.session_state.pop("_pending_admin_token", None)
    st.session_state.pop("_auth_storage_synced", None)
    st.session_state.pop("remember_me", None)
    st.session_state.pop("force_admin_login", None)
    st.session_state.pop("readonly_return_token", None)
    st.session_state.pop("_logout_storage_cleared", None)
    st.session_state.pop("_login_gate_shown", None)
    st.session_state.pop("_dashboard_boot_done", None)
    st.session_state.pop("_reader_loaded_key", None)

    _clear_url_auth_params()
    _remove_cookie_val()
    _render_clear_storage_script()
    logger.debug("Admin logged out.")


def switch_to_admin_login() -> None:
    """Wechselt aus der Read-Only-Ansicht zum General-Admin-Login."""
    url_token = str(st.query_params.get("auth") or st.query_params.get("token") or "").strip()
    if url_token:
        st.session_state["readonly_return_token"] = url_token
    _clear_url_auth_params()
    st.session_state["force_admin_login"] = True


def enforce_authentication(*, boot_veil: Any | None = None) -> str:
    """
    Zentrales General-Login-Gate für die gesamte Web-App.
    Prüft Session, 30-Tage-Cookie/LocalStorage und signierte URL-Tokens.
    Rendert für nicht authentifizierte Besucher den Login-Screen und beendet den Rerun via st.stop().
    """
    expected_password = get_configured_app_password()
    if not expected_password:
        return ROLE_ADMIN

    role = get_current_role()
    force_admin = bool(st.session_state.get("force_admin_login", False))

    if role == ROLE_ADMIN:
        st.session_state.pop("force_admin_login", None)
        st.session_state.pop("readonly_return_token", None)
        st.session_state.pop("_login_gate_shown", None)
        pending_token = str(st.session_state.get("_pending_admin_token", "")).strip()
        if (
            pending_token
            and st.session_state.get("remember_me", True)
            and not st.session_state.get("_auth_storage_synced", False)
        ):
            _render_save_storage_script(pending_token)
            st.session_state["_auth_storage_synced"] = True
        return ROLE_ADMIN

    if role == ROLE_READONLY and not force_admin:
        st.session_state.pop("_login_gate_shown", None)
        return ROLE_READONLY

    if st.session_state.get("logged_out", False):
        if not st.session_state.get("_logout_storage_cleared", False):
            _remove_cookie_val()
            _render_clear_storage_script()
            st.session_state["_logout_storage_cleared"] = True
    elif not force_admin:
        cookies_hydrated = bool(st.session_state.get("_auth_cookies_hydrated", True))
        skip_hydration = str(st.query_params.get("_ck") or "").strip() == "1"
        if not cookies_hydrated and not skip_hydration and _is_browser_client():
            is_reader_req = bool(str(st.query_params.get("read") or "").strip())
            _render_auth_hydration_screen(
                is_reader_request=is_reader_req,
                veil_already_mounted=(boot_veil is not None),
            )
            st.stop()
            return ROLE_GUEST
        _render_auto_restore_script()

    st.session_state["_login_gate_shown"] = True
    _render_login_gate()
    if boot_veil is not None:
        boot_veil.empty()
    st.stop()
    return ROLE_GUEST


def _render_login_gate() -> None:
    """Rendert die zentrierte Login-Seite im Editorial-Stil (ohne Sidebar)."""
    st.markdown(
        """
        <style>
            section[data-testid="stSidebar"],
            [data-testid="stSidebarCollapsedControl"] {
                display: none !important;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )

    _, center_col, _ = st.columns([1, 1.35, 1])
    with center_col:
        st.markdown(
            """
            <div class="nb-login-brand">
                <h1>News Bot</h1>
                <p>Geschützter Zugang – bitte Passwort eingeben.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        limiter = _get_rate_limiter()
        locked, wait_sec = limiter.is_locked_out("web")
        if locked:
            st.error(f"Zu viele Fehlversuche. Bitte {wait_sec}s warten.")
            return

        with st.form("general_login_form", clear_on_submit=True):
            pwd_input = st.text_input(
                "Passwort",
                type="password",
                placeholder="App-Passwort eingeben...",
                key="login_gate_pwd_input",
            )
            remember_me = st.checkbox(
                "30 Tage angemeldet bleiben",
                value=True,
                key="login_gate_remember_me",
            )
            submitted = st.form_submit_button(
                "Anmelden",
                type="primary",
                use_container_width=True,
            )

        if submitted:
            if login_admin(pwd_input, remember_me=remember_me):
                st.rerun()
            else:
                limiter.record_failure("web")
                st.error("Ungültiges Passwort.")

        return_token = str(st.session_state.get("readonly_return_token", "")).strip()
        if (
            st.session_state.get("force_admin_login")
            and return_token
            and st.button(
                "Zurück zur Leseansicht",
                key="btn_login_back_readonly",
                width="stretch",
            )
        ):
                st.session_state.pop("force_admin_login", None)
                st.session_state["auth_role"] = ROLE_READONLY
                st.query_params["auth"] = return_token
                st.rerun()


def render_sidebar_auth(is_admin: bool) -> None:
    """Rendert Logout (Admin) bzw. Wechsel zum Admin-Login (Read-Only) in der Seitenleiste."""
    expected_password = get_configured_app_password()
    if not expected_password:
        return

    st.sidebar.markdown("---")
    if is_admin:
        if st.sidebar.button("Abmelden", key="btn_sidebar_logout", use_container_width=True):
            logout_admin()
            st.rerun()
    else:
        if st.sidebar.button(
            "Admin-Anmeldung",
            key="btn_sidebar_switch_admin",
            use_container_width=True,
        ):
            switch_to_admin_login()
            st.rerun()
