"""
Comprehensive unit and AppTest tests for the Streamlit reader mode (v0.51.0):
- Per-URL HMAC signing and reader URL wrapping (src.auth)
- SSRF validation and safe manual redirect handling (src.reader_fetcher)
- Multi-engine extraction, XSS sanitization, DB cache hit, and fallback (src.article_reader)
- Email link rewriting preserving blockquote quicklinks and query params (src.notifier)
- Streamlit reader page rendering, auth enforcement, and back navigation (src.ui.reader_view)
"""

from __future__ import annotations

import html
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

from src.article_reader import (
    ReaderArticle,
    _sanitize_reader_markdown,
    extract_article_content,
    load_reader_article,
)
from src.auth import (
    build_reader_app_url,
    generate_reader_url_signature,
    generate_readonly_auth_token,
    verify_reader_url_signature,
)
from src.models import Article, OfflineArticle
from src.notifier import markdown_to_html_email
from src.reader_fetcher import (
    FetchResult,
    _fetch_with_safe_redirects,
    validate_reader_url,
)

APP_PATH = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")

SAMPLE_ARTICLE_HTML = """<!DOCTYPE html>
<html lang="de">
<head>
  <title>Beispielartikel Titel</title>
  <meta property="og:title" content="Beispielartikel Titel" />
  <meta property="og:site_name" content="Beispiel News" />
  <meta name="author" content="Max Mustermann" />
  <meta property="og:image" content="https://example.com/images/lead.jpg" />
</head>
<body>
  <header><nav><a href="/home">Startseite</a></nav></header>
  <main>
    <article>
      <h1>Beispielartikel Titel</h1>
      <p>Dies ist der erste ausführliche Absatz eines Nachrichtenartikels über moderne Softwareentwicklung, Sicherheit und sauber strukturierte Lesemodi für mobile Geräte.</p>
      <p>Im zweiten Absatz folgen weitere wichtige Details, Hintergründe, konkrete Zahlen und Beispiele, damit alle Extraktoren diesen Inhalt zuverlässig als Haupttext erkennen können.</p>
      <p>Im dritten Absatz wird zusammengefasst, warum direkte Extraktion im Web-Lesemodus Ablenkungen wie Werbung, Banner und Navigationsmenüs zuverlässig entfernt und das Lesen erleichtert.</p>
      <p>Mehr dazu unter <a href="/weiter">diesem Link</a> oder <a href="javascript:alert(1)">bösem Skript</a>.</p>
    </article>
  </main>
  <footer>Impressum Datenschutz</footer>
</body>
</html>
"""


class TestReaderAuthHelpers(unittest.TestCase):
    def test_signature_roundtrip_and_tampering(self) -> None:
        url = "https://example.com/article?id=42"
        pw = "secret_password"
        sig = generate_reader_url_signature(url, pw)
        self.assertTrue(len(sig) == 24)
        self.assertTrue(verify_reader_url_signature(url, sig, pw))
        self.assertTrue(verify_reader_url_signature(url + "-", sig, pw))
        self.assertFalse(verify_reader_url_signature("https://evil.example/x", sig, pw))
        self.assertFalse(verify_reader_url_signature(url, sig, "wrong_pw"))
        self.assertFalse(verify_reader_url_signature(url, "0" * 24, pw))
        self.assertEqual(generate_reader_url_signature("", pw), "")
        self.assertEqual(generate_reader_url_signature(url, ""), "")

    def test_build_reader_app_url_wraps_external_and_skips_internal(self) -> None:
        base = "https://newsbot.streamlit.app"
        pw = "secret_password"
        raw = "https://rpgwatch.com/show/newsbit?rwsiteid=1&newsbit=60233"
        wrapped = build_reader_app_url(raw, streamlit_base_url=base, password=pw)
        parsed = urllib.parse.urlsplit(wrapped)
        qs = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(parsed.netloc, "newsbot.streamlit.app")
        self.assertEqual(qs["read"], [raw])
        self.assertEqual(qs["auth"], [generate_readonly_auth_token(pw)])
        self.assertEqual(qs["rsig"], [generate_reader_url_signature(raw, pw)])

        # Already pointing to Streamlit app -> untouched
        ql = f"{base}/?category=Tech&auth=abc"
        self.assertEqual(build_reader_app_url(ql, streamlit_base_url=base, password=pw), ql)

        # Unset base URL -> returns cleaned original URL
        self.assertEqual(build_reader_app_url(raw + "-", streamlit_base_url="", password=pw), raw)

        # Non-http(s) scheme -> untouched
        self.assertEqual(build_reader_app_url("mailto:test@example.com", streamlit_base_url=base, password=pw), "mailto:test@example.com")


class TestReaderSSRFProtection(unittest.TestCase):
    def test_validate_reader_url_blocks_unsafe_targets(self) -> None:
        blocked_urls = [
            "",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "http://127.0.0.1/secret",
            "http://localhost:8501/",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/admin",
            "http://192.168.1.1/",
            "http://user:pass@example.com/article",
            "https://internal.local/doc",
            "https://service.internal/doc",
        ]
        for bad in blocked_urls:
            ok, reason = validate_reader_url(bad)
            self.assertFalse(ok, f"Expected unsafe URL to be blocked: {bad!r}")
            self.assertTrue(bool(reason))

    def test_safe_redirect_loop_blocks_redirect_to_loopback(self) -> None:
        def fake_hop(url: str) -> tuple[int, dict[str, str], bytes]:
            if url == "https://example.com/start":
                return 302, {"Location": "http://127.0.0.1/secret"}, b""
            raise AssertionError(f"Should never fetch blocked hop: {url}")

        with patch("src.reader_fetcher.is_safe_external_url", side_effect=lambda u: "127.0.0.1" not in u):
            status, _, body, final_url, err = _fetch_with_safe_redirects("https://example.com/start", fake_hop)

        self.assertEqual(status, 0)
        self.assertEqual(body, b"")
        self.assertIn("127.0.0.1", final_url)
        self.assertEqual(err, "unsafe_ip")


class TestReaderExtraction(unittest.TestCase):
    def test_sanitize_reader_markdown_strips_scripts_and_js_links(self) -> None:
        dirty = (
            "Hello <script>alert(1)</script><b>world</b>! "
            "[Safe](/post) and [Evil](javascript:alert(2)) and [Data](data:text/html,boom)"
        )
        clean = _sanitize_reader_markdown(dirty, base_url="https://example.com/news/")
        self.assertNotIn("<script>", clean)
        self.assertNotIn("javascript:", clean)
        self.assertNotIn("data:text/html", clean)
        self.assertIn("[Safe](https://example.com/post)", clean)
        self.assertIn("Evil", clean)
        self.assertIn("Data", clean)

    def test_extract_article_content_with_trafilatura(self) -> None:
        md, extractor, meta = extract_article_content(SAMPLE_ARTICLE_HTML, "https://example.com/artikel")
        self.assertIn(extractor, ("trafilatura", "readability-lxml", "dom-extractor"))
        self.assertIn("moderne Softwareentwicklung", md)
        self.assertNotIn("javascript:", md)
        self.assertEqual(meta["title"], "Beispielartikel Titel")
        self.assertEqual(meta["site_name"], "Beispiel News")
        self.assertEqual(meta["author"], "Max Mustermann")
        self.assertEqual(meta["lead_image_url"], "https://example.com/images/lead.jpg")

    def test_extract_article_content_falls_back_to_readability(self) -> None:
        with patch("src.article_reader._extract_with_trafilatura", return_value="kurz"):
            md, extractor, _ = extract_article_content(SAMPLE_ARTICLE_HTML, "https://example.com/artikel")
        self.assertEqual(extractor, "readability-lxml")
        self.assertIn("moderne Softwareentwicklung", md)
        self.assertNotIn("javascript:", md)

    def test_extract_article_content_preserves_police_district(self) -> None:
        police_html = """
        <html><head><title>Polizeimeldung</title></head><body>
        <p class="polizeimeldung" title="Ereignisort">Marzahn-Hellersdorf</p>
        <article><p>Polizeimeldung vom 27.12.2026</p><p>Nr. 1234</p>
        <p>Einsatzkräfte rückten am Abend wegen eines Verkehrsunfalls aus und sicherten die Unfallstelle ab.</p>
        </article></body></html>
        """
        md, _, _ = extract_article_content(police_html, "https://www.berlin.de/polizei/polizeimeldungen/2026/pm.php")
        self.assertIn("Marzahn-Hellersdorf", md)

    def test_load_reader_article_uses_offline_cache_hit(self) -> None:
        cached = OfflineArticle(
            url="https://example.com/cached",
            title="Offline Titel",
            content_text="A" * 300,
            published="2026-12-27",
        )
        with patch("src.article_reader.validate_reader_url", return_value=(True, "")), \
             patch("src.article_reader._lookup_db_context", return_value=(cached, None)), \
             patch("src.article_reader.fetch_article_html") as mock_fetch:
            art = load_reader_article("https://example.com/cached", force_refresh=False)

        self.assertEqual(art.extractor_used, "offline-cache")
        self.assertEqual(art.title, "Offline Titel")
        mock_fetch.assert_not_called()

    def test_load_reader_article_bot_challenge_uses_rss_fallback(self) -> None:
        rss_item = Article(
            title="Fallback Titel",
            link="https://example.com/blocked",
            summary="Kurzer RSS-Teaser für die blockierte Seite.",
            source="Beispiel Feed",
        )
        blocked_fetch = FetchResult(
            ok=False,
            url="https://example.com/blocked",
            final_url="https://example.com/blocked",
            status_code=403,
            html="",
            fetcher="curl_cffi:chrome",
            blocked_reason="bot_challenge",
            error="HTTP 403",
        )
        with patch("src.article_reader.validate_reader_url", return_value=(True, "")), \
             patch("src.article_reader._lookup_db_context", return_value=(None, rss_item)), \
             patch("src.article_reader.fetch_article_html", return_value=blocked_fetch):
            art = load_reader_article("https://example.com/blocked")

        self.assertTrue(art.is_fallback)
        self.assertEqual(art.extractor_used, "rss-fallback")
        self.assertEqual(art.title, "Fallback Titel")
        self.assertIn("RSS-Teaser", art.content_markdown)
        self.assertIn("Originalartikel öffnen", art.notice)


class TestEmailReaderRewriting(unittest.TestCase):
    def test_email_rewrites_article_links_and_keeps_quicklinks(self) -> None:
        md = (
            "## 🤖 Tech & AI\n\n"
            "> 🔗 [Streamlit App](https://newsbot.streamlit.app/?category=Tech&auth=tok) · "
            "Feed: [RPG](https://newsbot.streamlit.app/?category=Tech&feed=RPG&auth=tok)\n\n"
            "- **[RPG News](https://rpgwatch.com/show/newsbit?rwsiteid=1&newsbit=60233)**: Kurzer Text.\n"
        )
        with patch.dict(
            "os.environ",
            {"STREAMLIT_APP_URL": "https://newsbot.streamlit.app", "APP_PASSWORD": "test_password"},
            clear=False,
        ):
            email_html = markdown_to_html_email(md, use_reader_links=True)

        # Quicklink stays intact (not wrapped in ?read=)
        self.assertIn('href="https://newsbot.streamlit.app/?category=Tech&amp;auth=tok"', email_html)
        self.assertNotIn("read=https%3A%2F%2Fnewsbot.streamlit.app", email_html)

        # External article URL with & is properly unescaped before URL-encoding
        expected_target = "https://rpgwatch.com/show/newsbit?rwsiteid=1&newsbit=60233"
        expected_wrapped = build_reader_app_url(
            expected_target,
            streamlit_base_url="https://newsbot.streamlit.app",
            password="test_password",
        )
        self.assertIn(f'href="{html.escape(expected_wrapped, quote=True)}"', email_html)


class TestReaderViewAppTest(unittest.TestCase):
    def _mock_reader_article(self, url: str) -> ReaderArticle:
        return ReaderArticle(
            url=url,
            final_url=url,
            title="Test Lesemodus Artikel",
            content_markdown="Erster lesbarer Absatz.\n\nZweiter Absatz mit **Fettdruck**.",
            author="Redaktion",
            published="2026-12-27",
            site_name="Example News",
            extractor_used="trafilatura",
            fetcher_used="curl_cffi:chrome",
            word_count=10,
            reading_time_minutes=1,
        )

    def test_authorized_reader_link_renders_and_back_button_works(self) -> None:
        target = "https://example.com/reader-test"
        pw = "test_secret_password"
        ro_token = generate_readonly_auth_token(pw)
        rsig = generate_reader_url_signature(target, pw)

        with patch.dict("os.environ", {"APP_PASSWORD": pw}, clear=False), \
             patch("src.ui.reader_view.validate_reader_url", return_value=(True, "")), \
             patch("src.ui.reader_view.load_reader_article", return_value=self._mock_reader_article(target)):
            at = AppTest.from_file(APP_PATH, default_timeout=30)
            at.query_params["read"] = target
            at.query_params["auth"] = ro_token
            at.query_params["rsig"] = rsig
            at.run()

            self.assertFalse(at.exception, f"Unexpected exceptions: {at.exception}")
            self.assertTrue(any("Test Lesemodus Artikel" in t.value for t in at.title))
            self.assertTrue(any("Erster lesbarer Absatz" in m.value for m in at.markdown))
            self.assertEqual(len([b for b in at.button if b.key == "btn_reader_back"]), 1)
            self.assertEqual(len([b for b in at.button if b.key == "btn_reader_refresh"]), 1)

            at.button(key="btn_reader_back").click().run()
            self.assertFalse(at.exception)
            self.assertNotIn("read", dict(at.query_params))
            self.assertNotIn("rsig", dict(at.query_params))

    def test_unauthorized_readonly_reader_request_fails_closed(self) -> None:
        target = "https://example.com/unlisted-article"
        pw = "test_secret_password"
        ro_token = generate_readonly_auth_token(pw)

        mock_storage = MagicMock()
        mock_storage.is_url_known.return_value = False

        with patch.dict("os.environ", {"APP_PASSWORD": pw}, clear=False), \
             patch("src.ui.reader_view.get_storage", return_value=mock_storage), \
             patch("src.ui.reader_view.load_reader_article") as mock_load:
            at = AppTest.from_file(APP_PATH, default_timeout=30)
            at.query_params["read"] = target
            at.query_params["auth"] = ro_token
            at.query_params["rsig"] = "0" * 24
            at.run()

        self.assertFalse(at.exception)
        self.assertTrue(any("Zugriff verweigert" in e.value for e in at.error))
        mock_load.assert_not_called()


if __name__ == "__main__":
    unittest.main()
