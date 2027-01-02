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
from streamlit.testing.v1 import AppTest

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

        # Public RSS mode (include_auth=False) -> no auth/rsig secrets in URL
        public_wrapped = build_reader_app_url(raw, streamlit_base_url=base, password=pw, include_auth=False)
        public_qs = urllib.parse.parse_qs(urllib.parse.urlsplit(public_wrapped).query)
        self.assertEqual(public_qs["read"], [raw])
        self.assertNotIn("auth", public_qs)
        self.assertNotIn("rsig", public_qs)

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

    def test_validate_reader_url_distinguishes_dns_error_from_unsafe_ip(self) -> None:
        import socket

        with patch("src.reader_fetcher.is_safe_external_url", return_value=False), \
             patch("src.reader_fetcher.socket.getaddrinfo", side_effect=socket.gaierror("NXDOMAIN")):
            ok, reason = validate_reader_url("https://www.tages24.de/sport/test")
        self.assertFalse(ok)
        self.assertEqual(reason, "dns_error")

        ok_ip, reason_ip = validate_reader_url("http://127.0.0.1/secret")
        self.assertFalse(ok_ip)
        self.assertEqual(reason_ip, "unsafe_ip")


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

    def test_extract_hahaha_joke_uses_h2_title_and_strips_comments(self) -> None:
        hahaha_html = """<!DOCTYPE html>
        <html><head>
          <title>HAHAHA.DE - Zwei Frauen spielen Golf. Die eine macht ...</title>
        </head><body>
          <div id="inhalt">
            <h1>Witze - Sport - Allgemein</h1>
            <div class="witz" id="witz_6831">
              <h2>Zwei Frauen spielen Golf. Die eine macht ...</h2>
              <p>... den Abschlag - kräftig, schnell, weit - und mitten in eine Gruppe Golfer hinein.</p>
              <p class="bewertung">3477 Stimmen:</p>
              <h2 class="nd">Witz als E-Mail verschicken</h2>
              <form method="post"><input name="witztext" type="hidden" value="Zwei Frauen spielen Golf. Die eine macht den Abschlag - kräftig, schnell, weit - und mitten in eine Gruppe Golfer hinein." /></form>
            </div>
            <h3 id="kommentar">24 Kommentare zum Witz</h3>
            <p class="text">Voll gut der Witz. Lache immernoch.</p>
          </div>
        </body></html>
        """
        url = "https://www.hahaha.de/witze/sport/allgemein/6831/zwei-frauen-spielen-golf.html"
        md, extractor, meta = extract_article_content(hahaha_html, url)
        self.assertEqual(extractor, "hahaha-extractor")
        self.assertEqual(meta["title"], "Zwei Frauen spielen Golf. Die eine macht ...")
        self.assertIn("... den Abschlag - kräftig, schnell, weit", md)
        self.assertNotIn("3477 Stimmen", md)
        self.assertNotIn("Lache immernoch", md)

        # Short joke where <p> only contains "..." falls back to hidden witztext without false paywall notice
        short_joke_html = """<!DOCTYPE html>
        <html><head><title>HAHAHA.DE - Kurzwitz</title></head><body>
          <h1>Witze - Kurz</h1>
          <div class="witz" id="witz_5111">
            <h2>Warum sind Machos wie Kaulquappen? - Nur Kopf und Schwanz! ...</h2>
            <p>...</p>
            <form method="post"><input name="witztext" type="hidden" value="Warum sind Machos wie Kaulquappen? - Nur Kopf und Schwanz!" /></form>
          </div>
        </body></html>
        """
        short_url = "https://www.hahaha.de/witze/kurz/5111/kaulquappen.html"
        ok_fetch = FetchResult(
            ok=True,
            url=short_url,
            final_url=short_url,
            status_code=200,
            html=short_joke_html,
            fetcher="curl_cffi:chrome",
        )
        with patch("src.article_reader.validate_reader_url", return_value=(True, "")), \
             patch("src.article_reader._lookup_db_context", return_value=(None, None)), \
             patch("src.article_reader.fetch_article_html", return_value=ok_fetch):
            art = load_reader_article(short_url)
        self.assertEqual(art.extractor_used, "hahaha-extractor")
        self.assertEqual(art.title, "Warum sind Machos wie Kaulquappen? - Nur Kopf und Schwanz!")
        self.assertEqual(art.content_markdown, "Warum sind Machos wie Kaulquappen? - Nur Kopf und Schwanz!")
        self.assertEqual(art.notice, "")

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

    def test_load_reader_article_detects_extracted_js_bot_gate(self) -> None:
        rss_item = Article(
            title="Transfermarkt Artikel",
            link="https://www.transfermarkt.de/news/1",
            summary="Echte RSS-Zusammenfassung des Artikels.",
            source="Transfermarkt",
        )
        ok_fetch = FetchResult(
            ok=True,
            url="https://www.transfermarkt.de/news/1",
            final_url="https://www.transfermarkt.de/news/1",
            status_code=200,
            html="<html><title>JavaScript is disabled</title><body><p>JavaScript is disabled In order to continue, we need to verify that you're not a robot.</p></body></html>",
            fetcher="curl_cffi:chrome",
        )
        with patch("src.article_reader.validate_reader_url", return_value=(True, "")), \
             patch("src.article_reader._lookup_db_context", return_value=(None, rss_item)), \
             patch("src.article_reader.fetch_article_html", return_value=ok_fetch), \
             patch(
                 "src.article_reader.extract_article_content",
                 return_value=(
                     "JavaScript is disabled In order to continue, we need to verify that you're not a robot.",
                     "trafilatura",
                     {"title": "JavaScript is disabled"},
                 ),
             ):
            art = load_reader_article("https://www.transfermarkt.de/news/1")

        self.assertTrue(art.is_fallback)
        self.assertEqual(art.extractor_used, "rss-fallback")
        self.assertEqual(art.title, "Transfermarkt Artikel")
        self.assertIn("Echte RSS-Zusammenfassung", art.content_markdown)
        self.assertIn("Bot-/Captcha-Schutz", art.notice)


class TestEmailReaderRewriting(unittest.TestCase):
    def test_email_rewrites_article_links_and_keeps_quicklinks(self) -> None:
        from src.summarizer import build_category_quicklinks

        with patch.dict(
            "os.environ",
            {"STREAMLIT_APP_URL": "https://newsbot.streamlit.app", "APP_PASSWORD": "test_password"},
            clear=False,
        ):
            quicklinks = build_category_quicklinks(
                {"categories": [{"name": "Tech", "feeds": [{"name": "RPG"}]}]},
                "https://newsbot.streamlit.app",
            )
            self.assertIn("https://newsbot.streamlit.app/?category=Tech", quicklinks["Tech"])
            self.assertNotIn("auth=", quicklinks["Tech"])

            md = (
                "## 🤖 Tech & AI\n\n"
                f"{quicklinks['Tech']}\n\n"
                "- **[RPG News](https://rpgwatch.com/show/newsbit?rwsiteid=1&newsbit=60233)**: Kurzer Text.\n"
            )
            email_html = markdown_to_html_email(
                md,
                use_reader_links=True,
                config={"categories": []},
            )

        # Quicklink stays intact (not wrapped in ?read=) and contains no auth token
        self.assertIn('href="https://newsbot.streamlit.app/?category=Tech"', email_html)
        self.assertNotIn("read=https%3A%2F%2Fnewsbot.streamlit.app", email_html)
        self.assertNotIn("auth=", email_html)
        self.assertNotIn("rsig=", email_html)

        # External article URL with & is properly unescaped before URL-encoding (without auth/rsig)
        expected_target = "https://rpgwatch.com/show/newsbit?rwsiteid=1&newsbit=60233"
        expected_wrapped = build_reader_app_url(
            expected_target,
            streamlit_base_url="https://newsbot.streamlit.app",
            password="test_password",
            include_auth=False,
        )
        self.assertIn(f'href="{html.escape(expected_wrapped, quote=True)}"', email_html)

    def test_email_direct_open_feed_links_directly_to_original_url(self) -> None:
        cfg = {
            "categories": [
                {
                    "name": "Fußball",
                    "feeds": [
                        {
                            "name": "Transfermarkt",
                            "url": "https://www.transfermarkt.de/rss/news",
                            "direct_open": True,
                        },
                        {
                            "name": "Hertha Alert",
                            "url": "https://www.google.de/alerts/feeds/123/456",
                            "direct_open": True,
                        },
                    ],
                },
                {
                    "name": "Tech & AI",
                    "feeds": [
                        {
                            "name": "Heise",
                            "url": "https://www.heise.de/rss/heise-atom.xml",
                            "direct_open": False,
                        }
                    ],
                },
            ]
        }
        news_data = {
            "Fußball": [
                {
                    "title": "Hertha News",
                    "link": "https://www.tagesspiegel.de/sport/hertha-123.html",
                    "source": "Hertha Alert",
                    "source_url": "https://www.google.de/alerts/feeds/123/456",
                },
            ],
            "Tech & AI": [
                {
                    "title": "Heise News",
                    "link": "https://www.heise.de/news/test-1.html",
                    "source": "Heise",
                    "source_url": "https://www.heise.de/rss/heise-atom.xml",
                },
            ],
        }
        md = (
            "## Fußball\n\n"
            "- **[Transfermarkt News](https://www.transfermarkt.de/news/99)**: Direkt per Domain.\n"
            "- **[Hertha News](https://www.tagesspiegel.de/sport/hertha-123.html)**: Direkt per Google-Alert Feed.\n\n"
            "## Tech & AI\n\n"
            "- **[Heise News](https://www.heise.de/news/test-1.html)**: Normal im Lesemodus.\n"
        )
        with patch.dict(
            "os.environ",
            {"STREAMLIT_APP_URL": "https://newsbot.streamlit.app", "APP_PASSWORD": "test_password"},
            clear=False,
        ):
            email_html = markdown_to_html_email(md, use_reader_links=True, news_data=news_data, config=cfg)

        self.assertIn('href="https://www.transfermarkt.de/news/99"', email_html)
        self.assertNotIn("read=https%3A%2F%2Fwww.transfermarkt.de", email_html)
        self.assertIn('href="https://www.tagesspiegel.de/sport/hertha-123.html"', email_html)
        self.assertNotIn("read=https%3A%2F%2Fwww.tagesspiegel.de", email_html)

        expected_heise = build_reader_app_url(
            "https://www.heise.de/news/test-1.html",
            streamlit_base_url="https://newsbot.streamlit.app",
            include_auth=False,
        )
        self.assertIn(f'href="{html.escape(expected_heise, quote=True)}"', email_html)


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
            self.assertEqual(len([b for b in at.button if b.key == "btn_reader_back"]), 0)
            # Clean full-text load hides the reload button and clears the full-screen loading overlay
            self.assertEqual(len([b for b in at.button if b.key == "btn_reader_refresh"]), 0)
            self.assertFalse(any('<div class="nb-reader-loading-screen"' in m.value for m in at.markdown))
            self.assertEqual(len([b for b in at.sidebar.button if b.key == "btn_reader_sidebar_back"]), 1)

            at.sidebar.button(key="btn_reader_sidebar_back").click().run()
            self.assertFalse(at.exception)
            self.assertNotIn("read", dict(at.query_params))
            self.assertNotIn("rsig", dict(at.query_params))

    def test_browser_reader_uses_centered_layout_and_clears_unified_boot_veil(self) -> None:
        webapp_src = (Path(__file__).resolve().parent.parent / "src" / "webapp.py").read_text(encoding="utf-8")
        self.assertIn('layout="centered"', webapp_src)

        target = "https://example.com/reader-browser-test"
        pw = "test_secret_password"
        ro_token = generate_readonly_auth_token(pw)
        rsig = generate_reader_url_signature(target, pw)

        with patch.dict("os.environ", {"APP_PASSWORD": pw}, clear=False), \
             patch("src.ui.auth._is_browser_client", return_value=True), \
             patch("src.ui.reader_view.validate_reader_url", return_value=(True, "")), \
             patch("src.ui.reader_view.load_reader_article", return_value=self._mock_reader_article(target)):
            at = AppTest.from_file(APP_PATH, default_timeout=30)
            at.query_params["read"] = target
            at.query_params["auth"] = ro_token
            at.query_params["rsig"] = rsig
            at.run()

        self.assertFalse(at.exception, f"Unexpected exceptions: {at.exception}")
        self.assertTrue(any("Test Lesemodus Artikel" in t.value for t in at.title))
        self.assertFalse(any('<div id="nb-auth-check-veil"' in m.value for m in at.markdown))
        self.assertFalse(any('<div class="nb-reader-loading-screen"' in m.value for m in at.markdown))
        self.assertEqual(at.session_state["_reader_loaded_key"], f"{target}|0")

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

    def test_dns_error_redirects_to_original_but_unsafe_urls_never_redirect(self) -> None:
        from src.ui.reader_view import (
            _build_redirect_script,
            _can_offer_external_link,
            _select_safe_redirect_url,
        )

        pw = "test_secret_password"
        ro_token = generate_readonly_auth_token(pw)

        bad_domain = "https://www.tages24.de/sport/test-article"
        self.assertTrue(_can_offer_external_link(bad_domain))
        self.assertFalse(_can_offer_external_link("http://127.0.0.1/secret"))
        self.assertFalse(_can_offer_external_link("http://localhost:8501/"))
        self.assertFalse(_can_offer_external_link("file:///etc/passwd"))
        self.assertFalse(_can_offer_external_link("javascript:alert(1)"))

        # Script escaping blocks </script> breakout and checks iframe sandbox before top-navigation
        xss_script = _build_redirect_script("https://example.com/a?</script><script>alert(1)</script>")
        self.assertNotIn("</script>", xss_script)
        self.assertIn("\\u003c/script\\u003e", xss_script)
        self.assertIn("allow-top-navigation", xss_script)
        self.assertIn("nb-reader-redirect-hint", xss_script)

        # Unsafe final_url (e.g. blocked SSRF redirect hop) falls back to safe clean_url
        with patch("src.ui.reader_view.validate_reader_url", return_value=(False, "unsafe_ip")):
            self.assertEqual(
                _select_safe_redirect_url("http://127.0.0.1/secret", "https://example.com/safe"),
                "https://example.com/safe",
            )
            self.assertEqual(_select_safe_redirect_url("http://127.0.0.1/secret", ""), "")

        # DNS error on valid external http(s) URL -> immediate JS redirect + compact fallback button
        with patch.dict("os.environ", {"APP_PASSWORD": pw}, clear=False), \
             patch("src.ui.reader_view.validate_reader_url", return_value=(False, "dns_error")):
            at = AppTest.from_file(APP_PATH, default_timeout=30)
            at.query_params["read"] = bad_domain
            at.query_params["auth"] = ro_token
            at.query_params["rsig"] = generate_reader_url_signature(bad_domain, pw)
            at.run()

        self.assertFalse(at.exception)
        self.assertEqual(len(at.error), 0)
        link_buttons = at.get("link_button")
        self.assertEqual(len(link_buttons), 1)
        self.assertEqual(link_buttons[0].url, bad_domain)
        self.assertTrue(
            any("nb-reader-redirect-card" in m.value and "DNS-Fehler" in m.value for m in at.markdown)
        )
        self.assertTrue(
            any("window.top.location.replace" in h.value and bad_domain in h.value for h in at.get("html"))
        )

        # Loopback / unsafe_ip -> fail closed, ZERO link buttons and ZERO redirect scripts
        with patch.dict("os.environ", {"APP_PASSWORD": pw}, clear=False), \
             patch("src.ui.reader_view.validate_reader_url", return_value=(False, "unsafe_ip")):
            at_ip = AppTest.from_file(APP_PATH, default_timeout=30)
            at_ip.query_params["read"] = "http://127.0.0.1/secret"
            at_ip.query_params["auth"] = ro_token
            at_ip.query_params["rsig"] = generate_reader_url_signature("http://127.0.0.1/secret", pw)
            at_ip.run()

        self.assertFalse(at_ip.exception)
        self.assertEqual(len(at_ip.get("link_button")), 0)
        self.assertFalse(any("127.0.0.1" in h.value for h in at_ip.get("html")))
        self.assertTrue(any("Sicherheitsgründen blockiert" in e.value for e in at_ip.error))

    def test_reader_fallback_and_paywall_redirect_immediately_without_showing_broken_body(self) -> None:
        pw = "test_secret_password"
        ro_token = generate_readonly_auth_token(pw)

        cases = [
            (
                "https://example.com/gated-article",
                ReaderArticle(
                    url="https://example.com/gated-article",
                    final_url="https://example.com/gated-article",
                    title="Gated Artikel",
                    content_markdown="Feed-Vorschau Text der nicht angezeigt werden darf.",
                    published="Sun, 27 Dec 2026 19:30:01 +0100",
                    site_name="transfermarkt.de",
                    extractor_used="rss-fallback",
                    fetcher_used="curl_cffi:chrome",
                    is_fallback=True,
                    notice="Bot-/Captcha-Schutz – Volltext über Originalartikel öffnen <script>x</script>",
                ),
                "Bot-/Captcha-Schutz",
            ),
            (
                "https://example.com/paywall-article",
                ReaderArticle(
                    url="https://example.com/paywall-article",
                    final_url="https://example.com/paywall-article",
                    title="Paywall Artikel",
                    content_markdown="Gekürzter Paywall-Teaser der nicht angezeigt werden darf.",
                    site_name="example.com",
                    extractor_used="trafilatura",
                    fetcher_used="curl_cffi:chrome",
                    is_fallback=False,
                    notice="Gekürzt / Paywall – Volltext über Originalartikel öffnen",
                ),
                "Gekürzt / Paywall",
            ),
        ]

        for target, mock_art, expected_reason in cases:
            with self.subTest(target=target), \
                 patch.dict("os.environ", {"APP_PASSWORD": pw}, clear=False), \
                 patch("src.ui.reader_view.validate_reader_url", return_value=(True, "")), \
                 patch("src.ui.reader_view._is_direct_open_reader_url", return_value=False), \
                 patch("src.ui.reader_view.load_reader_article", return_value=mock_art):
                at = AppTest.from_file(APP_PATH, default_timeout=30)
                at.query_params["read"] = target
                at.query_params["auth"] = ro_token
                at.query_params["rsig"] = generate_reader_url_signature(target, pw)
                at.run()

            self.assertFalse(at.exception)
            # Prominent primary link button to original article
            link_buttons = at.get("link_button")
            self.assertEqual(len(link_buttons), 1)
            self.assertEqual(link_buttons[0].url, target)
            self.assertEqual(link_buttons[0].label, "🔗 Originalartikel öffnen")
            # Compact redirect card rendered with clear title, popup-hint slot, and escaped reason
            redirect_cards = [
                m.value for m in at.markdown
                if '<div class="nb-reader-redirect-card" role="status">' in m.value
            ]
            self.assertEqual(len(redirect_cards), 1)
            self.assertIn("Im Originalartikel weiterlesen", redirect_cards[0])
            self.assertIn('id="nb-reader-redirect-hint"', redirect_cards[0])
            self.assertIn(expected_reason, redirect_cards[0])
            self.assertNotIn("<script>", redirect_cards[0])
            # JS redirect script emitted (sandbox-aware top redirect + window.open + popup hint)
            html_blocks = [h.value for h in at.get("html")]
            self.assertTrue(
                any(
                    "allow-top-navigation" in block
                    and "window.open" in block
                    and "nb-reader-redirect-hint" in block
                    and target in block
                    for block in html_blocks
                )
            )
            # Broken/truncated article body must NOT be rendered
            self.assertFalse(any(mock_art.content_markdown in m.value for m in at.markdown))
            self.assertEqual(len(at.title), 0)

    def test_reader_direct_open_feed_redirects_without_scraping(self) -> None:
        target = "https://www.transfermarkt.de/news/12345"
        pw = "test_secret_password"
        ro_token = generate_readonly_auth_token(pw)
        rsig = generate_reader_url_signature(target, pw)

        with patch.dict("os.environ", {"APP_PASSWORD": pw}, clear=False), \
             patch("src.ui.reader_view.validate_reader_url", return_value=(True, "")), \
             patch("src.ui.reader_view._is_direct_open_reader_url", return_value=True), \
             patch("src.ui.reader_view.load_reader_article") as mock_load:
            at = AppTest.from_file(APP_PATH, default_timeout=30)
            at.query_params["read"] = target
            at.query_params["auth"] = ro_token
            at.query_params["rsig"] = rsig
            at.run()

        self.assertFalse(at.exception)
        mock_load.assert_not_called()
        link_buttons = at.get("link_button")
        self.assertEqual(len(link_buttons), 1)
        self.assertEqual(link_buttons[0].url, target)
        self.assertTrue(
            any("Direkt öffnen (ohne Scraper)" in m.value for m in at.markdown)
        )
        self.assertTrue(
            any("window.top.location.replace" in h.value and target in h.value for h in at.get("html"))
        )


if __name__ == "__main__":
    unittest.main()
