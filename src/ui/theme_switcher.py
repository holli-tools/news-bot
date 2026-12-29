"""
Streamlit Components v2 wrapper for the native dual-theme Light/Dark switcher.
Mounts a 0px sync observer and an accessible sidebar radiogroup without Python reruns.
"""

from __future__ import annotations

import logging
from typing import Any

import streamlit as st

from src.ui.theme_switcher_js import (
    THEME_SWITCHER_HTML,
    THEME_SWITCHER_JS,
    THEME_SYNC_BRIDGE_HTML,
    THEME_SYNC_BRIDGE_JS,
)

logger = logging.getLogger(__name__)

VALID_THEMES: frozenset[str] = frozenset({"light", "dark"})
SYNC_BRIDGE_COMPONENT_NAME = "news_bot_theme_sync_bridge"
SIDEBAR_SWITCHER_COMPONENT_NAME = "news_bot_sidebar_theme_switcher"

_sync_bridge_component: Any | None = None
_sidebar_switcher_component: Any | None = None


def _get_v2_component_factory() -> Any | None:
    """Returns st.components.v2.component if available in the active Streamlit version."""
    components = getattr(st, "components", None)
    v2 = getattr(components, "v2", None)
    factory = getattr(v2, "component", None)
    return factory if callable(factory) else None


def _get_sync_bridge_component() -> Any | None:
    """Lazily registers and caches the 0px theme sync observer component."""
    global _sync_bridge_component
    if _sync_bridge_component is not None:
        return _sync_bridge_component
    factory = _get_v2_component_factory()
    if factory is None:
        return None
    _sync_bridge_component = factory(
        SYNC_BRIDGE_COMPONENT_NAME,
        html=THEME_SYNC_BRIDGE_HTML,
        js=THEME_SYNC_BRIDGE_JS,
        isolate_styles=False,
    )
    return _sync_bridge_component


def _get_sidebar_switcher_component() -> Any | None:
    """Lazily registers and caches the sidebar Light/Dark switcher component."""
    global _sidebar_switcher_component
    if _sidebar_switcher_component is not None:
        return _sidebar_switcher_component
    factory = _get_v2_component_factory()
    if factory is None:
        return None
    _sidebar_switcher_component = factory(
        SIDEBAR_SWITCHER_COMPONENT_NAME,
        html=THEME_SWITCHER_HTML,
        js=THEME_SWITCHER_JS,
        isolate_styles=False,
    )
    return _sidebar_switcher_component


def render_theme_sync_bridge() -> bool:
    """Mounts the invisible 0px theme sync observer. Returns True on success."""
    try:
        component = _get_sync_bridge_component()
        if component is None:
            return False
        component(key="nb_theme_sync_bridge")
        return True
    except Exception as exc:  # noqa: BLE001 - AppTest and older Streamlit runtimes must degrade gracefully
        logger.debug("Theme sync bridge could not be mounted: %s", exc)
        return False


def render_sidebar_theme_switcher() -> bool:
    """Mounts the accessible Light/Dark radiogroup in the sidebar without st.button."""
    try:
        component = _get_sidebar_switcher_component()
        if component is None:
            return False
        with st.sidebar:
            component(key="nb_sidebar_theme_switcher")
        return True
    except Exception as exc:  # noqa: BLE001 - AppTest and older Streamlit runtimes must degrade gracefully
        logger.debug("Sidebar theme switcher could not be mounted: %s", exc)
        return False
