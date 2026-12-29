"""
Unit and AppTest render tests for the native dual-theme Light/Dark switcher.
Validates .streamlit/config.toml, requirements.txt, semantic CSS tokens,
accessible Components v2 markup/JS hooks, inline HTML color hygiene, and graceful fallbacks.
"""

from __future__ import annotations

import re
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.auth import generate_reader_url_signature, generate_readonly_auth_token
from src.ui import theme_switcher
from src.ui.theme_switcher_js import (
    THEME_SWITCHER_HTML,
    THEME_SWITCHER_JS,
    THEME_SYNC_BRIDGE_HTML,
    THEME_SYNC_BRIDGE_JS,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_PATH = str(REPO_ROOT / "streamlit_app.py")

MOCK_NEWS = {
    "Tech & AI": [
        {
            "title": "Theme Test Article",
            "link": "https://example.com/theme-1",
            "summary": "Summary text for theme test",
            "source": "Heise Online News",
            "category": "Tech & AI",
            "timestamp": 1728000000.0,
            "feedback": 0,
        }
    ]
}


def _hex_luminance(hex_color: str) -> float:
    clean = hex_color.lstrip("#")
    r, g, b = int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


class TestDualThemeConfig(unittest.TestCase):
    def test_config_toml_dual_theme_valid(self) -> None:
        config_path = REPO_ROOT / ".streamlit" / "config.toml"
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))
        theme = data["theme"]

        self.assertEqual(theme.get("font"), "sans serif")
        for forbidden_key in (
            "primaryColor",
            "backgroundColor",
            "secondaryBackgroundColor",
            "textColor",
            "linkColor",
            "borderColor",
        ):
            self.assertNotIn(forbidden_key, theme, f"[theme] must not contain {forbidden_key}")

        required_palette_keys = (
            "primaryColor",
            "backgroundColor",
            "secondaryBackgroundColor",
            "textColor",
            "linkColor",
            "borderColor",
        )
        for mode in ("dark", "light"):
            self.assertIn(mode, theme, f"Missing [theme.{mode}] section")
            for key in required_palette_keys:
                self.assertIn(key, theme[mode], f"Missing {key} in [theme.{mode}]")

        self.assertLess(_hex_luminance(theme["dark"]["backgroundColor"]), 80)
        self.assertGreater(_hex_luminance(theme["light"]["backgroundColor"]), 200)
        self.assertGreater(_hex_luminance(theme["dark"]["textColor"]), 180)
        self.assertLess(_hex_luminance(theme["light"]["textColor"]), 80)

    def test_requirements_streamlit_version(self) -> None:
        req_text = (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8")
        match = re.search(r"streamlit>=(\d+)\.(\d+)\.(\d+)", req_text)
        self.assertIsNotNone(match, "requirements.txt must pin streamlit>=1.60.0 or higher")
        version_tuple = tuple(int(part) for part in match.groups())
        self.assertGreaterEqual(version_tuple, (1, 60, 0))


class TestThemeCssAndHtmlAudit(unittest.TestCase):
    def test_styles_tokens_and_controls(self) -> None:
        styles_src = (REPO_ROOT / "src" / "ui" / "styles.py").read_text(encoding="utf-8")
        reader_src = (REPO_ROOT / "src" / "ui" / "reader_view.py").read_text(encoding="utf-8")

        self.assertIn(":root {", styles_src)
        self.assertIn(':root[data-app-theme="light"]', styles_src)
        self.assertNotIn("prefers-color-scheme: dark", styles_src)
        self.assertNotIn("prefers-color-scheme: dark", reader_src)

        for snippet in (
            "_EARLY_THEME_INIT_JS",
            "@media (prefers-color-scheme: light)",
            ':root:not([data-app-theme="dark"])',
            "body:has(.nb-boot-veil)",
            ".st-key-nb_boot_veil_slot",
            "html.theme-menu-silenced",
            '[data-testid="stMainMenuPopover"]',
            ".nb-theme-sync-bridge",
            ".nb-theme-switcher",
            "min-height: 34px !important;",
            "min-height: 40px !important;",
            'button[kind="primary"] p',
            "--nb-link: #60A5FA;",
            "--nb-link: #0369A1;",
            "--nb-success-ink: #166534;",
            "--nb-warning-ink: #92400E;",
            "--nb-error-ink: #991B1B;",
            "--nb-info-ink: #0369A1;",
        ):
            self.assertIn(snippet, styles_src, f"Expected CSS snippet missing: {snippet}")

    def test_no_hardcoded_colors_in_inline_html_styles(self) -> None:
        style_attr_re = re.compile(r'style\s*=\s*["\']([^"\']*)["\']', re.IGNORECASE)
        color_re = re.compile(r"(#[0-9a-fA-F]{3,8}\b|rgba?\s*\()", re.IGNORECASE)

        ui_files = list((REPO_ROOT / "src" / "ui").rglob("*.py")) + [
            REPO_ROOT / "src" / "webapp.py"
        ]
        offenders: list[str] = []
        for path in ui_files:
            if path.name == "styles.py":
                continue
            text = path.read_text(encoding="utf-8")
            for match in style_attr_re.finditer(text):
                inline_css = match.group(1)
                if color_re.search(inline_css):
                    offenders.append(f"{path.relative_to(REPO_ROOT)}: style=\"{inline_css}\"")

        self.assertEqual(offenders, [], f"Hardcoded inline style colors found: {offenders}")


class TestThemeSwitcherMarkupAndJs(unittest.TestCase):
    def test_accessible_switcher_markup(self) -> None:
        self.assertIn('class="nb-theme-sync-bridge"', THEME_SYNC_BRIDGE_HTML)
        self.assertIn('role="radiogroup"', THEME_SWITCHER_HTML)
        self.assertIn('aria-label="Color theme"', THEME_SWITCHER_HTML)
        self.assertEqual(THEME_SWITCHER_HTML.count('role="radio"'), 2)
        self.assertIn('data-theme-option="light"', THEME_SWITCHER_HTML)
        self.assertIn('data-theme-option="dark"', THEME_SWITCHER_HTML)
        self.assertIn(">Light<", THEME_SWITCHER_HTML)
        self.assertIn(">Dark<", THEME_SWITCHER_HTML)
        self.assertEqual(THEME_SWITCHER_HTML.count('width="15" height="15"'), 2)

    def test_js_hooks_and_safety_guards(self) -> None:
        for hook in (
            "MutationObserver",
            "requestAnimationFrame",
            "stActiveTheme-",
            "prefers-color-scheme: light",
            "dataset.appTheme",
            "style.colorScheme",
            "0.2126 * r + 0.7152 * g + 0.0722 * b",
            "nb_theme_fallback_v1",
        ):
            self.assertIn(hook, THEME_SYNC_BRIDGE_JS, f"Missing sync bridge hook: {hook}")

        for hook in (
            "ArrowLeft",
            "ArrowRight",
            "Home",
            "End",
            "stMainMenuButton",
            "stMainMenuItem-theme-",
            "stThemeSwitcher",
            "theme-menu-silenced",
            "requestAnimationFrame",
            "600",
            "preventScroll: true",
            "nb_theme_fallback_v1",
            "jobCounter",
        ):
            self.assertIn(hook, THEME_SWITCHER_JS, f"Missing switcher JS hook: {hook}")

    def test_defensive_component_handling(self) -> None:
        wrapper_src = (REPO_ROOT / "src" / "ui" / "theme_switcher.py").read_text(encoding="utf-8")
        self.assertNotIn("st.button(", wrapper_src)
        self.assertNotIn("st.sidebar.button(", wrapper_src)

        with patch.object(theme_switcher, "_get_sync_bridge_component", return_value=None):
            self.assertFalse(theme_switcher.render_theme_sync_bridge())

        with patch.object(theme_switcher, "_get_sidebar_switcher_component", return_value=None):
            self.assertFalse(theme_switcher.render_sidebar_theme_switcher())

        with patch.object(
            theme_switcher,
            "_get_sync_bridge_component",
            side_effect=RuntimeError("boom"),
        ):
            self.assertFalse(theme_switcher.render_theme_sync_bridge())

        with patch.object(
            theme_switcher,
            "_get_sidebar_switcher_component",
            side_effect=RuntimeError("boom"),
        ):
            self.assertFalse(theme_switcher.render_sidebar_theme_switcher())


class TestThemeSwitcherAppRender(unittest.TestCase):
    def _build_app_test(self) -> AppTest:
        at = AppTest.from_file(APP_PATH, default_timeout=30)
        at.session_state["cached_news_data"] = MOCK_NEWS
        at.session_state["cached_rss_registry"] = {
            "all": {"url": "https://example.com/all.xml", "item_count": 1},
            "briefing": {"url": "https://example.com/briefing.xml", "item_count": 1},
        }
        return at

    def test_authenticated_dashboard_renders_without_extra_sidebar_buttons(self) -> None:
        with patch.dict("os.environ", {"APP_PASSWORD": "pw"}, clear=False):
            at = self._build_app_test()
            at.session_state["authenticated"] = True
            at.session_state["auth_role"] = "admin"
            at.run()

        self.assertFalse(at.exception, f"Unexpected exceptions: {at.exception}")
        sidebar_btn_keys = [b.key for b in at.sidebar.button]
        self.assertEqual(sidebar_btn_keys, ["sb_btn_refresh_feeds", "btn_sidebar_logout"])

    def test_logged_out_gate_renders_with_sync_bridge(self) -> None:
        with patch.dict("os.environ", {"APP_PASSWORD": "pw"}, clear=False):
            at = self._build_app_test()
            at.session_state["logged_out"] = True
            at.session_state["authenticated"] = False
            at.run()

        self.assertFalse(at.exception, f"Unexpected exceptions: {at.exception}")
        self.assertTrue(any("Passwort" in (inp.label or "") for inp in at.text_input))

    def test_reader_mode_renders_with_theme_switcher(self) -> None:
        from src.article_reader import ReaderArticle

        target = "https://example.com/reader-theme"
        pw = "pw"
        ro_token = generate_readonly_auth_token(pw)
        rsig = generate_reader_url_signature(target, pw)
        article = ReaderArticle(
            url=target,
            final_url=target,
            title="Reader Theme Test",
            content_markdown="Clean readable body.",
            site_name="example.com",
            extractor_used="trafilatura",
            fetcher_used="requests",
        )

        with (
            patch.dict("os.environ", {"APP_PASSWORD": pw}, clear=False),
            patch("src.ui.reader_view.validate_reader_url", return_value=(True, "")),
            patch("src.ui.reader_view.load_reader_article", return_value=article),
        ):
            at = AppTest.from_file(APP_PATH, default_timeout=30)
            at.query_params["read"] = target
            at.query_params["auth"] = ro_token
            at.query_params["rsig"] = rsig
            at.run()

        self.assertFalse(at.exception, f"Unexpected exceptions: {at.exception}")
        self.assertEqual(
            [b.key for b in at.sidebar.button],
            ["btn_reader_sidebar_back", "btn_sidebar_switch_admin"],
        )

    def test_main_block_container_clears_streamlit_header(self) -> None:
        src = (REPO_ROOT / "src" / "ui" / "styles.py").read_text(encoding="utf-8")
        matches = re.findall(
            r"\.block-container\s*\{[^}]*padding-top:\s*([0-9.]+)rem",
            src,
        )
        self.assertGreaterEqual(len(matches), 2, "Expected both reader and dashboard .block-container padding-top")
        for rem_val in matches:
            self.assertGreaterEqual(
                float(rem_val),
                3.5,
                f".block-container padding-top ({rem_val}rem) must clear fixed 60px stHeader",
            )


if __name__ == "__main__":
    unittest.main()
