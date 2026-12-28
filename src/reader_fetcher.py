"""
SSRF-safe HTTP fetcher for the Streamlit reader mode.
Uses curl_cffi browser TLS impersonation as primary fetcher with a requests fallback,
enforcing strict URL validation, manual safe redirects, timeouts, and byte limits.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass

import requests

from src.offline_archiver import (
    BROWSER_HEADERS,
    is_bot_challenge_response,
    is_safe_external_url,
)

logger = logging.getLogger(__name__)

READER_CONNECT_TIMEOUT: float = 5.0
READER_READ_TIMEOUT: float = 12.0
READER_MAX_REDIRECTS: int = 5
READER_MAX_HTML_BYTES: int = 2 * 1024 * 1024  # 2 MB cap
CURL_IMPERSONATE_PROFILES: tuple[str, ...] = ("chrome", "safari")
REDIRECT_STATUS_CODES: frozenset[int] = frozenset({301, 302, 303, 307, 308})
BOT_BLOCK_STATUS_CODES: frozenset[int] = frozenset({403, 429, 503})
BLOCKED_HOST_SUFFIXES: tuple[str, ...] = (".local", ".internal", ".localhost")
ALLOWED_CONTENT_TYPE_MARKERS: tuple[str, ...] = (
    "text/html",
    "application/xhtml+xml",
    "text/plain",
)

READER_HTTP_HEADERS: dict[str, str] = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.google.com/",
    "Upgrade-Insecure-Requests": "1",
}


@dataclass(frozen=True)
class FetchResult:
    """Result of an SSRF-checked HTML fetch attempt."""

    ok: bool
    url: str
    final_url: str
    status_code: int
    html: str
    fetcher: str
    blocked_reason: str = ""
    error: str = ""


HopFn = Callable[[str], tuple[int, dict[str, str], bytes]]


def validate_reader_url(url: str) -> tuple[bool, str]:
    """Validates that a target URL is a safe public http(s) URL."""
    raw = str(url or "").strip()
    if not raw:
        return False, "empty_url"
    try:
        parsed = urllib.parse.urlparse(raw)
    except ValueError:
        return False, "invalid_url"

    if parsed.scheme.lower() not in ("http", "https"):
        return False, "unsupported_scheme"
    if parsed.username or parsed.password:
        return False, "embedded_credentials"

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname == "localhost" or hostname.endswith(BLOCKED_HOST_SUFFIXES):
        return False, "blocked_host"

    if not is_safe_external_url(raw):
        try:
            ipaddress.ip_address(hostname)
            return False, "unsafe_ip"
        except ValueError:
            pass
        try:
            socket.getaddrinfo(hostname, None)
        except socket.gaierror:
            return False, "dns_error"
        return False, "unsafe_ip"
    return True, ""


def _decode_html_bytes(raw_bytes: bytes, content_type: str) -> str:
    """Decodes response bytes using Content-Type charset with UTF-8 fallback."""
    charset = ""
    if content_type:
        match = re.search(r"charset=([^\s;\"']+)", content_type, flags=re.IGNORECASE)
        if match:
            charset = match.group(1).strip()
    if charset:
        try:
            return raw_bytes.decode(charset, errors="replace")
        except LookupError:
            logger.debug("Unknown charset '%s', falling back to utf-8.", charset)
    return raw_bytes.decode("utf-8", errors="replace")


def _is_acceptable_content_type(content_type: str) -> bool:
    """Returns True for HTML/XHTML/plain text responses or missing Content-Type."""
    ct_low = (content_type or "").strip().lower()
    if not ct_low:
        return True
    return any(marker in ct_low for marker in ALLOWED_CONTENT_TYPE_MARKERS)


def _header_value(headers: dict[str, str], name: str) -> str:
    """Case-insensitive header lookup."""
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target:
            return str(value)
    return ""


def _fetch_with_safe_redirects(
    url: str,
    hop_fn: HopFn,
) -> tuple[int, dict[str, str], bytes, str, str]:
    """Follows redirects manually while SSRF-checking every hop URL."""
    current_url = url
    for _ in range(READER_MAX_REDIRECTS + 1):
        is_valid, reason = validate_reader_url(current_url)
        if not is_valid:
            return 0, {}, b"", current_url, reason

        status_code, headers, body = hop_fn(current_url)
        if status_code not in REDIRECT_STATUS_CODES:
            return status_code, headers, body, current_url, ""

        location = _header_value(headers, "location").strip()
        if not location:
            return status_code, headers, body, current_url, ""
        current_url = urllib.parse.urljoin(current_url, location)

    return 0, {}, b"", current_url, "too_many_redirects"


def _read_stream_capped(chunk_iter: object) -> bytes:
    """Reads bytes from a chunk iterator up to READER_MAX_HTML_BYTES."""
    chunks: list[bytes] = []
    total = 0
    for chunk in chunk_iter:  # type: ignore[union-attr]
        if not chunk:
            continue
        remaining = READER_MAX_HTML_BYTES - total
        if remaining <= 0:
            break
        piece = chunk[:remaining]
        chunks.append(piece)
        total += len(piece)
        if total >= READER_MAX_HTML_BYTES:
            break
    return b"".join(chunks)


def _try_curl_cffi_fetch(url: str, profile: str) -> FetchResult | None:
    """Fetches HTML using curl_cffi with browser TLS impersonation."""
    try:
        from curl_cffi import requests as curl_requests
    except ImportError:
        return None

    def _hop(target: str) -> tuple[int, dict[str, str], bytes]:
        resp = curl_requests.get(
            target,
            headers=READER_HTTP_HEADERS,
            impersonate=profile,
            allow_redirects=False,
            timeout=(READER_CONNECT_TIMEOUT, READER_READ_TIMEOUT),
            stream=True,
        )
        try:
            headers = {str(k): str(v) for k, v in resp.headers.items()}
            if resp.status_code in REDIRECT_STATUS_CODES:
                return int(resp.status_code), headers, b""
            body = _read_stream_capped(resp.iter_content(chunk_size=16384))
            return int(resp.status_code), headers, body
        finally:
            close_fn = getattr(resp, "close", None)
            if callable(close_fn):
                close_fn()

    try:
        status, headers, body, final_url, redirect_err = _fetch_with_safe_redirects(url, _hop)
    except Exception as exc:  # noqa: BLE001 - curl_cffi raises custom CFFI/network errors
        logger.warning("curl_cffi (%s) fetch failed for %s: %s", profile, url, exc)
        return FetchResult(
            ok=False,
            url=url,
            final_url=url,
            status_code=0,
            html="",
            fetcher=f"curl_cffi:{profile}",
            error=str(exc),
        )

    return _build_fetch_result(url, final_url, status, headers, body, f"curl_cffi:{profile}", redirect_err)


def _requests_fallback_fetch(url: str) -> FetchResult:
    """Fallback HTML fetch using standard requests with strict SSRF and size limits."""
    with requests.Session() as session:
        def _hop(target: str) -> tuple[int, dict[str, str], bytes]:
            with session.get(
                target,
                headers=BROWSER_HEADERS,
                allow_redirects=False,
                timeout=(READER_CONNECT_TIMEOUT, READER_READ_TIMEOUT),
                stream=True,
            ) as resp:
                headers = {str(k): str(v) for k, v in resp.headers.items()}
                if resp.status_code in REDIRECT_STATUS_CODES:
                    return int(resp.status_code), headers, b""
                body = _read_stream_capped(resp.iter_content(chunk_size=16384))
                return int(resp.status_code), headers, body

        try:
            status, headers, body, final_url, redirect_err = _fetch_with_safe_redirects(url, _hop)
        except requests.RequestException as exc:
            logger.warning("requests fallback fetch failed for %s: %s", url, exc)
            return FetchResult(
                ok=False,
                url=url,
                final_url=url,
                status_code=0,
                html="",
                fetcher="requests",
                error=str(exc),
            )

    return _build_fetch_result(url, final_url, status, headers, body, "requests", redirect_err)


def _build_fetch_result(
    url: str,
    final_url: str,
    status: int,
    headers: dict[str, str],
    body: bytes,
    fetcher: str,
    redirect_err: str,
) -> FetchResult:
    """Normalizes raw HTTP response data into a FetchResult."""
    if redirect_err:
        return FetchResult(
            ok=False,
            url=url,
            final_url=final_url,
            status_code=status,
            html="",
            fetcher=fetcher,
            blocked_reason=redirect_err,
            error=redirect_err,
        )

    content_type = _header_value(headers, "content-type")
    if not _is_acceptable_content_type(content_type):
        return FetchResult(
            ok=False,
            url=url,
            final_url=final_url,
            status_code=status,
            html="",
            fetcher=fetcher,
            blocked_reason="unsupported_content_type",
            error=content_type,
        )

    decoded_html = _decode_html_bytes(body, content_type)
    if status in BOT_BLOCK_STATUS_CODES or is_bot_challenge_response(status, decoded_html, headers):
        return FetchResult(
            ok=False,
            url=url,
            final_url=final_url,
            status_code=status,
            html=decoded_html,
            fetcher=fetcher,
            blocked_reason="bot_challenge",
            error=f"HTTP {status}",
        )

    if status < 200 or status >= 300:
        return FetchResult(
            ok=False,
            url=url,
            final_url=final_url,
            status_code=status,
            html=decoded_html,
            fetcher=fetcher,
            blocked_reason="http_error",
            error=f"HTTP {status}",
        )

    return FetchResult(
        ok=True,
        url=url,
        final_url=final_url,
        status_code=status,
        html=decoded_html,
        fetcher=fetcher,
    )


def fetch_article_html(url: str) -> FetchResult:
    """Fetches article HTML using curl_cffi browser impersonation with requests fallback."""
    clean_url = str(url or "").strip()
    is_valid, reason = validate_reader_url(clean_url)
    if not is_valid:
        logger.warning("Blocked unsafe reader URL (%s).", reason)
        return FetchResult(
            ok=False,
            url=clean_url,
            final_url=clean_url,
            status_code=0,
            html="",
            fetcher="validation",
            blocked_reason="unsafe_url",
            error=reason,
        )

    last_result: FetchResult | None = None
    curl_available = False
    for profile in CURL_IMPERSONATE_PROFILES:
        res = _try_curl_cffi_fetch(clean_url, profile)
        if res is None:
            break
        curl_available = True
        if res.ok:
            return res
        last_result = res
        if res.blocked_reason in ("unsafe_url", "blocked_host", "unsafe_ip", "unsupported_scheme", "embedded_credentials", "unsupported_content_type", "too_many_redirects"):
            return res
        if res.blocked_reason == "bot_challenge":
            continue
        break

    if curl_available and last_result is not None and last_result.blocked_reason == "bot_challenge":
        return last_result

    fallback_res = _requests_fallback_fetch(clean_url)
    if fallback_res.ok or last_result is None:
        return fallback_res
    return last_result
