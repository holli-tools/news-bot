"""
Multi-engine article extraction and reader model for the News Bot Streamlit reader mode.
Combines Trafilatura, Readability-lxml, Schema.org JSON-LD, DOM extraction, and offline DB cache.
"""

from __future__ import annotations

import html
import logging
import re
import urllib.parse
from dataclasses import dataclass
from typing import Any

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from src.filters import clean_html_text, get_canonical_url, unwrap_and_clean_url
from src.models import Article, OfflineArticle
from src.offline_archiver import (
    _extract_article_paragraphs_from_html,
    extract_json_ld_article_text,
    extract_meta_description_text,
)
from src.reader_fetcher import FetchResult, fetch_article_html, validate_reader_url
from src.storage import get_storage

logger = logging.getLogger(__name__)

MIN_TRAFILATURA_GOOD_CHARS = 500
MIN_EXTRACTION_CHARS = 350
PAYWALL_MIN_BODY_CHARS = 240
MIN_OFFLINE_CACHE_CHARS = 250
WORDS_PER_MINUTE = 220
WAF_FALLBACK_MARKER = "serverseitigen Bot-/WAF-Schutz"
SKIP_IMAGE_EXTENSIONS: tuple[str, ...] = (".svg", ".ico", ".gif")
SKIP_IMAGE_TOKENS: tuple[str, ...] = (
    "pixel",
    "tracker",
    "avatar",
    "logo",
    "icon",
    "sprite",
    "1x1",
    "badge",
    "doubleclick",
    "vgwort",
    "wappen",
)


@dataclass(frozen=True)
class ReaderArticle:
    """Normalized, XSS-safe article content ready for Streamlit reader rendering."""

    url: str
    final_url: str
    title: str
    content_markdown: str
    author: str = ""
    published: str = ""
    site_name: str = ""
    lead_image_url: str = ""
    lead_image_b64: str = ""
    extractor_used: str = ""
    fetcher_used: str = ""
    word_count: int = 0
    reading_time_minutes: int = 1
    is_fallback: bool = False
    notice: str = ""


def _safe_http_url(raw_url: str, base_url: str = "") -> str:
    """Resolves a URL and returns it only if its scheme is http or https."""
    candidate = html.unescape(str(raw_url or "")).strip()
    if not candidate:
        return ""
    resolved = urllib.parse.urljoin(base_url, candidate) if base_url else candidate
    parsed = urllib.parse.urlsplit(resolved)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return ""
    return resolved


def _sanitize_reader_markdown(md_text: str, base_url: str) -> str:
    """Removes raw HTML tags and unsafe link schemes from extracted Markdown."""
    if not md_text:
        return ""
    cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", md_text, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", "", cleaned)

    def _clean_link(match: re.Match[str]) -> str:
        label = match.group(1).strip()
        raw_href = match.group(2).strip()
        safe_href = _safe_http_url(raw_href, base_url=base_url)
        if not safe_href:
            return label
        return f"[{label}]({safe_href})"

    cleaned = re.sub(r"\[([^\]]*)\]\(([^)\s]+)\)", _clean_link, cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _node_to_markdown(node: Any, base_url: str) -> str:
    """Converts a BeautifulSoup node subtree into clean Markdown."""
    if isinstance(node, Comment):
        return ""
    if isinstance(node, NavigableString):
        return re.sub(r"\s+", " ", str(node))
    if not isinstance(node, Tag):
        return ""
    name = node.name.lower()
    if name in ("script", "style", "noscript", "svg", "iframe", "button", "form"):
        return ""
    if name == "br":
        return "\n"
    if name == "a":
        label = "".join(_node_to_markdown(c, base_url) for c in node.children).strip()
        href = _safe_http_url(str(node.get("href") or ""), base_url=base_url)
        return f"[{label}]({href})" if href and label else label
    inner = "".join(_node_to_markdown(c, base_url) for c in node.children)
    if name in ("strong", "b"):
        return f"**{inner.strip()}**" if inner.strip() else ""
    if name in ("em", "i"):
        return f"*{inner.strip()}*" if inner.strip() else ""
    if name == "code":
        return f"`{inner.strip()}`" if inner.strip() else ""
    if name == "pre":
        return f"\n\n```\n{node.get_text().strip()}\n```\n\n"
    if name in ("h1", "h2"):
        return f"\n\n## {inner.strip()}\n\n" if inner.strip() else ""
    if name in ("h3", "h4", "h5", "h6"):
        return f"\n\n### {inner.strip()}\n\n" if inner.strip() else ""
    if name == "blockquote":
        quoted = "\n".join(f"> {line.strip()}" for line in inner.splitlines() if line.strip())
        return f"\n\n{quoted}\n\n" if quoted else ""
    if name == "li":
        item = inner.strip()
        return f"- {item}\n" if item else ""
    if name in ("ul", "ol"):
        return f"\n\n{inner.strip()}\n\n" if inner.strip() else ""
    if name in ("p", "div", "section", "article"):
        block = inner.strip()
        return f"\n\n{block}\n\n" if block else ""
    return inner


def _html_fragment_to_markdown(fragment_html: str, base_url: str) -> str:
    """Converts a Readability HTML fragment to sanitized Markdown."""
    if not fragment_html:
        return ""
    soup = BeautifulSoup(fragment_html, "html.parser")
    raw_md = "".join(_node_to_markdown(child, base_url) for child in soup.contents)
    return _sanitize_reader_markdown(raw_md, base_url=base_url)


def _is_valid_lead_image(img_url: str, page_url: str) -> bool:
    """Filters out unsafe, non-photo, tracking, logo, and Berlin police coat-of-arms URLs."""
    if not img_url or "berlin.de/polizei" in page_url.lower():
        return False
    safe_url = _safe_http_url(img_url)
    if not safe_url:
        return False
    low = safe_url.lower().split("?", 1)[0]
    if low.endswith(SKIP_IMAGE_EXTENSIONS):
        return False
    return not any(token in safe_url.lower() for token in SKIP_IMAGE_TOKENS)


def _extract_meta_tag(raw_html: str, key: str) -> str:
    """Extracts a meta tag content value by property or name attribute."""
    patterns = (
        rf'<meta[^>]+(?:property|name)=[\'"]{re.escape(key)}[\'"][^>]+content=[\'"]([^\'"]+)[\'"]',
        rf'<meta[^>]+content=[\'"]([^\'"]+)[\'"][^>]+(?:property|name)=[\'"]{re.escape(key)}[\'"]',
    )
    for pat in patterns:
        match = re.search(pat, raw_html, flags=re.IGNORECASE)
        if match:
            return html.unescape(match.group(1)).strip()
    return ""


def _extract_metadata(raw_html: str, url: str) -> dict[str, str]:
    """Extracts article title, author, date, site name, description, and lead image URL."""
    meta: dict[str, str] = {
        "title": "",
        "author": "",
        "published": "",
        "site_name": "",
        "lead_image_url": "",
        "description": "",
    }
    try:
        import trafilatura

        t_meta = trafilatura.extract_metadata(raw_html, default_url=url)
        if t_meta is not None:
            meta["title"] = str(getattr(t_meta, "title", "") or "").strip()
            meta["author"] = str(getattr(t_meta, "author", "") or "").strip()
            meta["published"] = str(getattr(t_meta, "date", "") or "").strip()
            meta["site_name"] = str(getattr(t_meta, "sitename", "") or "").strip()
            meta["lead_image_url"] = str(getattr(t_meta, "image", "") or "").strip()
            meta["description"] = str(getattr(t_meta, "description", "") or "").strip()
    except Exception as exc:  # noqa: BLE001 - third-party HTML parser fallback
        logger.debug("trafilatura metadata extraction failed: %s", exc)

    if not meta["title"]:
        meta["title"] = _extract_meta_tag(raw_html, "og:title")
    if not meta["title"]:
        title_match = re.search(r"<title[^>]*>(.*?)</title>", raw_html, flags=re.IGNORECASE | re.DOTALL)
        if title_match:
            meta["title"] = clean_html_text(title_match.group(1))
    if not meta["site_name"]:
        meta["site_name"] = _extract_meta_tag(raw_html, "og:site_name")
    if not meta["author"]:
        meta["author"] = _extract_meta_tag(raw_html, "author")
    if not meta["description"]:
        meta["description"] = extract_meta_description_text(raw_html)
    if not meta["lead_image_url"]:
        meta["lead_image_url"] = _extract_meta_tag(raw_html, "og:image") or _extract_meta_tag(raw_html, "twitter:image")

    resolved_img = _safe_http_url(meta["lead_image_url"], base_url=url) if meta["lead_image_url"] else ""
    meta["lead_image_url"] = resolved_img if _is_valid_lead_image(resolved_img, url) else ""
    return meta


def _extract_with_trafilatura(raw_html: str, url: str) -> str:
    """Extracts main article Markdown using Trafilatura."""
    try:
        import trafilatura

        extracted = trafilatura.extract(
            raw_html,
            url=url,
            output_format="markdown",
            include_formatting=True,
            include_links=True,
            include_images=False,
            include_tables=True,
            include_comments=False,
            favor_recall=True,
            deduplicate=True,
        )
        return _sanitize_reader_markdown(str(extracted or ""), base_url=url)
    except Exception as exc:  # noqa: BLE001 - third-party extractor fallback
        logger.debug("trafilatura extraction failed for %s: %s", url, exc)
        return ""


def _extract_with_readability(raw_html: str, url: str) -> str:
    """Extracts main article Markdown using readability-lxml."""
    try:
        from readability import Document

        doc = Document(raw_html)
        summary_html = doc.summary(html_partial=True)
        return _html_fragment_to_markdown(summary_html, base_url=url)
    except Exception as exc:  # noqa: BLE001 - third-party extractor fallback
        logger.debug("readability extraction failed for %s: %s", url, exc)
        return ""


def _strip_duplicate_leading_heading(md_text: str, title: str) -> str:
    """Removes a leading Markdown heading if it duplicates the article title."""
    if not md_text or not title:
        return md_text
    lines = md_text.splitlines()
    first = lines[0].strip() if lines else ""
    match = re.match(r"^#{1,2}\s+(.*)$", first)
    if not match:
        return md_text
    heading_norm = re.sub(r"\W+", "", match.group(1).lower())
    title_norm = re.sub(r"\W+", "", title.lower())
    if heading_norm and heading_norm == title_norm:
        return "\n".join(lines[1:]).lstrip()
    return md_text


def _ensure_police_district(md_text: str, raw_html: str, url: str) -> str:
    """Preserves the Ereignisort district line on berlin.de/polizei reports."""
    if "berlin.de/polizei" not in url.lower():
        return md_text
    match = re.search(r'title=[\'"]Ereignisort[\'"][^>]*>([^<]+)<', raw_html, flags=re.IGNORECASE)
    if not match:
        return md_text
    district = clean_html_text(match.group(1)).strip()
    if district and district.lower() not in md_text.lower():
        return f"**{district}**\n\n{md_text}".strip()
    return md_text


def _extract_hahaha_joke(raw_html: str, url: str) -> tuple[str, str]:
    """Extracts clean joke title and body from hahaha.de without comments or category H1."""
    if "hahaha.de" not in url.lower():
        return "", ""
    try:
        soup = BeautifulSoup(raw_html, "html.parser")
        witz_div = soup.find("div", class_="witz")
        if not isinstance(witz_div, Tag):
            return "", ""

        title = ""
        for h2 in witz_div.find_all("h2", recursive=False):
            classes = {str(c).lower() for c in (h2.get("class") or [])}
            if "nd" in classes:
                continue
            candidate = clean_html_text(h2.get_text(" ", strip=True))
            if candidate:
                title = candidate
                break

        body_parts: list[str] = []
        for p in witz_div.find_all("p", recursive=False):
            classes = {str(c).lower() for c in (p.get("class") or [])}
            if "bewertung" in classes:
                continue
            text = _sanitize_reader_markdown(
                "".join(_node_to_markdown(c, url) for c in p.children),
                base_url=url,
            )
            if text.strip(" .\u2026"):
                body_parts.append(text)

        hidden_input = witz_div.find("input", attrs={"name": "witztext"})
        hidden_joke = (
            clean_html_text(str(hidden_input.get("value") or ""))
            if isinstance(hidden_input, Tag)
            else ""
        )

        if body_parts:
            body_md = "\n\n".join(body_parts)
            return title or (hidden_joke[:80] if hidden_joke else ""), body_md
        if hidden_joke:
            clean_title = title.rstrip(" .\u2026").strip() or hidden_joke[:80]
            return clean_title, _sanitize_reader_markdown(hidden_joke, base_url=url)
        if title:
            clean_title = title.rstrip(" .\u2026").strip() or title
            return clean_title, clean_title
    except Exception as exc:  # noqa: BLE001 - site-specific parser falls back to generic extractors
        logger.debug("hahaha.de joke extraction failed for %s: %s", url, exc)
    return "", ""


def extract_article_content(raw_html: str, url: str) -> tuple[str, str, dict[str, str]]:
    """Runs multi-engine extraction cascade and returns (markdown, extractor_name, metadata)."""
    metadata = _extract_metadata(raw_html, url)

    joke_title, joke_md = _extract_hahaha_joke(raw_html, url)
    if joke_md:
        if joke_title:
            metadata["title"] = joke_title
        return joke_md.strip(), "hahaha-extractor", metadata

    candidates: list[tuple[str, str]] = []

    traf_md = _extract_with_trafilatura(raw_html, url)
    if traf_md:
        candidates.append(("trafilatura", traf_md))

    if len(traf_md) < MIN_TRAFILATURA_GOOD_CHARS:
        read_md = _extract_with_readability(raw_html, url)
        if read_md:
            candidates.append(("readability-lxml", read_md))

    best_len = max((len(text) for _, text in candidates), default=0)
    if best_len < MIN_EXTRACTION_CHARS:
        ld_text = _sanitize_reader_markdown(extract_json_ld_article_text(raw_html), base_url=url)
        if ld_text:
            candidates.append(("json-ld", ld_text))
        dom_paras = _extract_article_paragraphs_from_html(raw_html)
        dom_text = _sanitize_reader_markdown("\n\n".join(dom_paras), base_url=url)
        if dom_text:
            candidates.append(("dom-extractor", dom_text))

    if not candidates:
        return "", "none", metadata

    extractor_name, best_text = candidates[0]
    for name, text in candidates[1:]:
        if extractor_name == "trafilatura" and name == "readability-lxml":
            if len(text) > int(len(best_text) / 0.85):
                extractor_name, best_text = name, text
        elif len(text) > len(best_text):
            extractor_name, best_text = name, text

    best_text = _strip_duplicate_leading_heading(best_text, metadata.get("title", ""))
    best_text = _ensure_police_district(best_text, raw_html, url)
    return best_text.strip(), extractor_name, metadata


def _detect_paywall_or_truncated(raw_html: str, extracted_len: int) -> bool:
    """Heuristically detects paywalled or heavily truncated article content."""
    if re.search(r'"isAccessibleForFree"\s*:\s*"?false"?', raw_html, flags=re.IGNORECASE):
        return True
    return extracted_len < PAYWALL_MIN_BODY_CHARS


def _lookup_db_context(url: str) -> tuple[OfflineArticle | None, Article | None]:
    """Queries storage for an existing offline snapshot or RSS article entry."""
    canon_url = get_canonical_url(url)
    url_variants = [u for u in dict.fromkeys([url, canon_url]) if u]
    offline_art: OfflineArticle | None = None
    rss_art: Article | None = None
    try:
        storage = get_storage()
        for candidate in url_variants:
            if offline_art is None:
                offline_art = storage.get_offline_article(candidate)
            if rss_art is None:
                rss_art = storage.get_article(candidate)
    except Exception as exc:  # noqa: BLE001 - storage lookup is optional for live reader
        logger.debug("Storage lookup skipped in reader for %s: %s", url, exc)
    return offline_art, rss_art


def _build_reading_stats(md_text: str) -> tuple[int, int]:
    """Calculates word count and estimated reading time in minutes."""
    words = len(re.findall(r"\S+", md_text or ""))
    minutes = max(1, round(words / WORDS_PER_MINUTE))
    return words, minutes


def _domain_label(url: str) -> str:
    """Extracts a clean domain label from a URL."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host.removeprefix("www.")


def _build_offline_cache_article(offline_art: OfflineArticle, clean_url: str) -> ReaderArticle:
    """Builds a ReaderArticle from a valid cached OfflineArticle snapshot."""
    md_text = _sanitize_reader_markdown(offline_art.content_text, base_url=clean_url)
    lead_b64 = ""
    if offline_art.images and isinstance(offline_art.images[0], dict):
        lead_b64 = str(offline_art.images[0].get("data_b64") or "")
    words, mins = _build_reading_stats(md_text)
    return ReaderArticle(
        url=clean_url,
        final_url=clean_url,
        title=offline_art.title or _domain_label(clean_url),
        content_markdown=md_text,
        published=offline_art.published,
        site_name=_domain_label(clean_url),
        lead_image_b64=lead_b64,
        extractor_used="offline-cache",
        fetcher_used="db",
        word_count=words,
        reading_time_minutes=mins,
    )


_BOT_GATE_CONTENT_MARKERS: tuple[str, ...] = (
    "javascript is disabled",
    "verify that you're not a robot",
    "verify that you are not a robot",
    "enable javascript and then reload",
)


def _is_extracted_bot_gate(title: str, content_md: str) -> bool:
    """Detects short extracted content that is actually a JS/robot verification gate."""
    if len(content_md.strip()) >= 400:
        return False
    combined = f"{title}\n{content_md}".lower()
    return any(marker in combined for marker in _BOT_GATE_CONTENT_MARKERS)


def _build_fallback_article(
    clean_url: str,
    rss_art: Article | None,
    fetch_res: FetchResult,
) -> ReaderArticle:
    """Builds a graceful fallback ReaderArticle when live scraping is blocked or fails."""
    if fetch_res.blocked_reason == "bot_challenge":
        notice = "Bot-/Captcha-Schutz – Volltext über Originalartikel öffnen"
    else:
        notice = "Seite nicht direkt ladbar – Volltext über Originalartikel öffnen"
    title = rss_art.title if rss_art else (_domain_label(clean_url) or "Artikel")
    summary = clean_html_text(rss_art.summary) if rss_art else ""
    body = summary if summary else "Kein Vorschautext verfügbar."
    words, mins = _build_reading_stats(body)
    return ReaderArticle(
        url=clean_url,
        final_url=fetch_res.final_url or clean_url,
        title=title,
        content_markdown=body,
        published=(rss_art.published or "") if rss_art else "",
        site_name=(rss_art.source if rss_art and rss_art.source else _domain_label(clean_url)),
        extractor_used="rss-fallback",
        fetcher_used=fetch_res.fetcher,
        word_count=words,
        reading_time_minutes=mins,
        is_fallback=True,
        notice=notice,
    )


def load_reader_article(url: str, force_refresh: bool = False) -> ReaderArticle:
    """Loads and extracts an article for the Streamlit reader mode."""
    clean_url = unwrap_and_clean_url(str(url or "").strip())
    is_valid, reason = validate_reader_url(clean_url)
    if not is_valid:
        return ReaderArticle(
            url=clean_url,
            final_url=clean_url,
            title="Ungültiger Link",
            content_markdown="Diese URL darf aus Sicherheitsgründen nicht geladen werden.",
            extractor_used="validation",
            fetcher_used="validation",
            is_fallback=True,
            notice=f"Sicherheitsprüfung fehlgeschlagen ({reason}).",
        )

    offline_art, rss_art = _lookup_db_context(clean_url)
    if (
        not force_refresh
        and offline_art is not None
        and len(offline_art.content_text.strip()) >= MIN_OFFLINE_CACHE_CHARS
        and WAF_FALLBACK_MARKER not in offline_art.content_text
    ):
        return _build_offline_cache_article(offline_art, clean_url)

    fetch_res = fetch_article_html(clean_url)
    if not fetch_res.ok:
        return _build_fallback_article(clean_url, rss_art, fetch_res)

    content_md, extractor_name, meta = extract_article_content(fetch_res.html, fetch_res.final_url)
    extracted_title = meta.get("title", "")
    if _is_extracted_bot_gate(extracted_title, content_md):
        return _build_fallback_article(
            clean_url,
            rss_art,
            FetchResult(
                ok=False,
                url=clean_url,
                final_url=fetch_res.final_url,
                status_code=fetch_res.status_code,
                html="",
                fetcher=fetch_res.fetcher,
                blocked_reason="bot_challenge",
                error="bot_gate_content",
            ),
        )
    is_fallback = False
    notice = ""

    if not content_md:
        fallback_parts = [
            meta.get("description", ""),
            clean_html_text(rss_art.summary) if rss_art else "",
        ]
        content_md = next((p.strip() for p in fallback_parts if p and p.strip()), "") or "Kein lesbarer Text erkannt."
        extractor_name = "meta-fallback"
        is_fallback = True
        notice = "Nur kurzer Auszug – Volltext über Originalartikel öffnen"
    elif extractor_name != "hahaha-extractor" and _detect_paywall_or_truncated(fetch_res.html, len(content_md)):
        notice = "Gekürzt / Paywall – Volltext über Originalartikel öffnen"

    title = (
        meta.get("title")
        or (rss_art.title if rss_art else "")
        or _domain_label(fetch_res.final_url)
        or "Artikel"
    )
    site_name = meta.get("site_name") or (rss_art.source if rss_art else "") or _domain_label(fetch_res.final_url)
    published = meta.get("published") or ((rss_art.published or "") if rss_art else "")
    words, mins = _build_reading_stats(content_md)

    return ReaderArticle(
        url=clean_url,
        final_url=fetch_res.final_url,
        title=title,
        content_markdown=content_md,
        author=meta.get("author", ""),
        published=published,
        site_name=site_name,
        lead_image_url=meta.get("lead_image_url", ""),
        extractor_used=extractor_name,
        fetcher_used=fetch_res.fetcher,
        word_count=words,
        reading_time_minutes=mins,
        is_fallback=is_fallback,
        notice=notice,
    )
