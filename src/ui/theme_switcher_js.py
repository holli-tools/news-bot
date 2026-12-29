"""
Static HTML and ES-module JavaScript assets for the native Light/Dark theme switcher.
Contains no user inputs and enforces a strict 'light' | 'dark' allowlist client-side.
"""

from __future__ import annotations

THEME_SYNC_BRIDGE_HTML = (
    '<div class="nb-theme-sync-bridge" aria-hidden="true"></div>'
)

THEME_SYNC_BRIDGE_JS = r"""
export default function(component) {
    const FALLBACK_KEY = "nb_theme_fallback_v1";
    const APP_SELECTOR = '[data-testid="stApp"]';
    const SWITCHER_SELECTOR = '[data-nb-theme-switcher="true"]';

    function normalizeTheme(value) {
        if (typeof value !== "string") return null;
        const clean = value.trim().toLowerCase();
        if (clean === "light" || clean === "dark") return clean;
        return null;
    }

    function parseLuminanceTheme(bgColor) {
        if (!bgColor || typeof bgColor !== "string") return null;
        const m = bgColor.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([0-9.]+))?\s*\)/i);
        if (!m) return null;
        const alpha = m[4] === undefined ? 1 : parseFloat(m[4]);
        if (!Number.isFinite(alpha) || alpha <= 0) return null;
        const r = Number(m[1]);
        const g = Number(m[2]);
        const b = Number(m[3]);
        const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
        return lum >= 128 ? "light" : "dark";
    }

    function readActiveThemeStorage() {
        try {
            const key = "stActiveTheme-" + window.location.pathname + "-v2";
            const raw = window.localStorage.getItem(key);
            if (!raw) return null;
            const direct = normalizeTheme(raw);
            if (direct) return direct;
            const parsed = JSON.parse(raw);
            if (parsed && typeof parsed === "object") {
                const nameMatch = normalizeTheme(parsed.name || parsed.base || "");
                if (nameMatch) return nameMatch;
            }
        } catch (_err) {
            return null;
        }
        return null;
    }

    function readFallbackStorage() {
        try {
            return normalizeTheme(window.localStorage.getItem(FALLBACK_KEY));
        } catch (_err) {
            return null;
        }
    }

    function detectTheme() {
        const appEl = document.querySelector(APP_SELECTOR);
        if (appEl) {
            const appStyle = window.getComputedStyle(appEl);
            const explicitScheme = normalizeTheme(appStyle.colorScheme);
            if (explicitScheme) return explicitScheme;
            const bgTheme = parseLuminanceTheme(appStyle.backgroundColor);
            if (bgTheme) return bgTheme;
        }
        if (document.body) {
            const bodyBgTheme = parseLuminanceTheme(
                window.getComputedStyle(document.body).backgroundColor
            );
            if (bodyBgTheme) return bodyBgTheme;
        }
        const storedTheme = readActiveThemeStorage();
        if (storedTheme) return storedTheme;
        const fallbackTheme = readFallbackStorage();
        if (fallbackTheme) return fallbackTheme;
        if (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
            return "light";
        }
        return "dark";
    }

    function updateSwitcherWidgets(theme) {
        const groups = document.querySelectorAll(SWITCHER_SELECTOR);
        groups.forEach((group) => {
            const buttons = group.querySelectorAll('[role="radio"][data-theme-option]');
            buttons.forEach((btn) => {
                const option = normalizeTheme(btn.getAttribute("data-theme-option"));
                const isActive = option === theme;
                btn.setAttribute("aria-checked", isActive ? "true" : "false");
                btn.setAttribute("tabindex", isActive ? "0" : "-1");
            });
        });
    }

    function applyThemeState(theme) {
        const valid = normalizeTheme(theme) || "dark";
        const root = document.documentElement;
        const changed = root.dataset.appTheme !== valid;
        root.dataset.appTheme = valid;
        root.style.colorScheme = valid;
        updateSwitcherWidgets(valid);
        if (changed) {
            window.dispatchEvent(new CustomEvent("nb-theme-change", { detail: { theme: valid } }));
        }
    }

    if (window.__nbThemeSync && typeof window.__nbThemeSync.destroy === "function") {
        window.__nbThemeSync.destroy();
    }

    let rafId = null;
    let observer = null;
    let observedAppEl = null;

    function attachAppObserver() {
        if (!observer) return;
        const appEl = document.querySelector(APP_SELECTOR);
        if (appEl && appEl !== observedAppEl) {
            observedAppEl = appEl;
            observer.observe(appEl, {
                attributes: true,
                attributeFilter: ["style", "class", "data-theme"],
            });
        }
    }

    function syncNow() {
        attachAppObserver();
        applyThemeState(detectTheme());
    }

    function scheduleSync() {
        if (rafId !== null) return;
        rafId = window.requestAnimationFrame(() => {
            rafId = null;
            syncNow();
        });
    }

    observer = new MutationObserver(scheduleSync);
    if (document.head) {
        observer.observe(document.head, {
            childList: true,
            subtree: true,
            characterData: true,
        });
    }
    attachAppObserver();

    const mediaQuery = window.matchMedia
        ? window.matchMedia("(prefers-color-scheme: light)")
        : null;
    const onMediaChange = () => scheduleSync();
    const onStorageChange = () => scheduleSync();

    if (mediaQuery && typeof mediaQuery.addEventListener === "function") {
        mediaQuery.addEventListener("change", onMediaChange);
    } else if (mediaQuery && typeof mediaQuery.addListener === "function") {
        mediaQuery.addListener(onMediaChange);
    }
    window.addEventListener("storage", onStorageChange);

    const destroy = () => {
        if (rafId !== null) {
            window.cancelAnimationFrame(rafId);
            rafId = null;
        }
        if (observer) {
            observer.disconnect();
            observer = null;
        }
        if (mediaQuery && typeof mediaQuery.removeEventListener === "function") {
            mediaQuery.removeEventListener("change", onMediaChange);
        } else if (mediaQuery && typeof mediaQuery.removeListener === "function") {
            mediaQuery.removeListener(onMediaChange);
        }
        window.removeEventListener("storage", onStorageChange);
    };

    window.__nbThemeSync = { syncNow, applyThemeState, detectTheme, destroy };

    syncNow();
    window.requestAnimationFrame(syncNow);

    return destroy;
}
"""

THEME_SWITCHER_HTML = (
    '<div class="nb-theme-switcher" data-nb-theme-switcher="true" '
    'role="radiogroup" aria-label="Color theme">'
    '<button type="button" class="nb-theme-btn" role="radio" '
    'data-theme-option="light" aria-checked="false" tabindex="-1">'
    '<svg class="nb-theme-icon" width="15" height="15" viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true">'
    '<circle cx="12" cy="12" r="4"></circle>'
    '<path d="M12 2v2"></path><path d="M12 20v2"></path>'
    '<path d="m4.93 4.93 1.41 1.41"></path>'
    '<path d="m17.66 17.66 1.41 1.41"></path>'
    '<path d="M2 12h2"></path><path d="M20 12h2"></path>'
    '<path d="m6.34 17.66-1.41 1.41"></path>'
    '<path d="m19.07 4.93-1.41 1.41"></path>'
    '</svg><span>Light</span></button>'
    '<button type="button" class="nb-theme-btn" role="radio" '
    'data-theme-option="dark" aria-checked="true" tabindex="0">'
    '<svg class="nb-theme-icon" width="15" height="15" viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true">'
    '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"></path>'
    '</svg><span>Dark</span></button>'
    '</div>'
)

THEME_SWITCHER_JS = r"""
export default function(component) {
    const FALLBACK_KEY = "nb_theme_fallback_v1";
    const SILENCE_CLASS = "theme-menu-silenced";
    const MAX_POLL_FRAMES = 12;
    const SAFETY_TIMEOUT_MS = 600;

    const rootEl = component && component.parentElement ? component.parentElement : null;
    if (!rootEl) return;
    const group = rootEl.querySelector('[data-nb-theme-switcher="true"]');
    if (!group) return;
    const buttons = Array.from(group.querySelectorAll('[role="radio"][data-theme-option]'));
    if (buttons.length === 0) return;

    function normalizeTheme(value) {
        if (typeof value !== "string") return null;
        const clean = value.trim().toLowerCase();
        if (clean === "light" || clean === "dark") return clean;
        return null;
    }

    function getSwitchState() {
        if (!window.__nbThemeSwitchState) {
            window.__nbThemeSwitchState = { jobCounter: 0, safetyTimer: null };
        }
        return window.__nbThemeSwitchState;
    }

    function setCheckedUI(theme) {
        const valid = normalizeTheme(theme) || "dark";
        buttons.forEach((btn) => {
            const opt = normalizeTheme(btn.getAttribute("data-theme-option"));
            const isActive = opt === valid;
            btn.setAttribute("aria-checked", isActive ? "true" : "false");
            btn.setAttribute("tabindex", isActive ? "0" : "-1");
        });
    }

    function applyFallbackTheme(theme) {
        const valid = normalizeTheme(theme);
        if (!valid) return;
        document.documentElement.dataset.appTheme = valid;
        document.documentElement.style.colorScheme = valid;
        try {
            window.localStorage.setItem(FALLBACK_KEY, valid);
        } catch (_err) {
            // Storage may be unavailable in restricted contexts.
        }
        setCheckedUI(valid);
        if (window.__nbThemeSync && typeof window.__nbThemeSync.applyThemeState === "function") {
            window.__nbThemeSync.applyThemeState(valid);
        }
    }

    function findMenuButton() {
        return (
            document.querySelector('[data-testid="stMainMenuButton"]') ||
            document.querySelector('[data-testid="stMainMenu"] button')
        );
    }

    function findThemeMenuItem(targetTheme) {
        const cap = targetTheme === "light" ? "Light" : "Dark";
        const direct = document.querySelector(`[data-testid="stMainMenuItem-theme-${cap}"]`);
        if (direct) return direct;

        const switcherItems = document.querySelectorAll(
            '[data-testid="stThemeSwitcher"] [role="menuitemradio"]'
        );
        for (const el of switcherItems) {
            const txt = (el.textContent || "").trim().toLowerCase();
            if (txt === targetTheme || txt.includes(targetTheme)) return el;
        }

        const popover = document.querySelector('[data-testid="stMainMenuPopover"]');
        if (popover) {
            const fallbackItems = popover.querySelectorAll(
                '[role="menuitemradio"], [role="menuitem"], button'
            );
            for (const el of fallbackItems) {
                const txt = (el.textContent || "").trim().toLowerCase();
                if (txt === targetTheme) return el;
            }
        }
        return null;
    }

    function restoreFocus(triggerEl) {
        if (triggerEl && triggerEl.isConnected && typeof triggerEl.focus === "function") {
            triggerEl.focus({ preventScroll: true });
        }
    }

    function finishSilence(state, jobId, triggerEl) {
        if (jobId !== state.jobCounter) return;
        if (state.safetyTimer !== null) {
            window.clearTimeout(state.safetyTimer);
            state.safetyTimer = null;
        }
        document.documentElement.classList.remove(SILENCE_CLASS);
        if (window.__nbThemeSync && typeof window.__nbThemeSync.syncNow === "function") {
            window.__nbThemeSync.syncNow();
        }
        restoreFocus(triggerEl);
    }

    function switchTheme(rawTarget, triggerEl) {
        const targetTheme = normalizeTheme(rawTarget);
        if (!targetTheme) return;

        const state = getSwitchState();
        state.jobCounter += 1;
        const jobId = state.jobCounter;
        if (state.safetyTimer !== null) {
            window.clearTimeout(state.safetyTimer);
            state.safetyTimer = null;
        }

        document.documentElement.classList.add(SILENCE_CLASS);
        state.safetyTimer = window.setTimeout(() => {
            if (jobId === state.jobCounter) {
                document.documentElement.classList.remove(SILENCE_CLASS);
                state.safetyTimer = null;
            }
        }, SAFETY_TIMEOUT_MS);

        const menuBtn = findMenuButton();
        if (!menuBtn) {
            applyFallbackTheme(targetTheme);
            finishSilence(state, jobId, triggerEl);
            return;
        }

        const wasOpen = Boolean(document.querySelector('[data-testid="stMainMenuPopover"]'));
        if (!wasOpen) {
            menuBtn.click();
        }

        let frames = 0;
        const pollMenuItem = () => {
            if (jobId !== state.jobCounter) return;
            const targetItem = findThemeMenuItem(targetTheme);
            if (targetItem) {
                targetItem.click();
                applyFallbackTheme(targetTheme);
                window.requestAnimationFrame(() => {
                    if (jobId !== state.jobCounter) return;
                    if (!wasOpen && document.querySelector('[data-testid="stMainMenuPopover"]')) {
                        menuBtn.click();
                    }
                    window.requestAnimationFrame(() => {
                        finishSilence(state, jobId, triggerEl);
                    });
                });
                return;
            }
            frames += 1;
            if (frames < MAX_POLL_FRAMES) {
                window.requestAnimationFrame(pollMenuItem);
                return;
            }
            if (!wasOpen && document.querySelector('[data-testid="stMainMenuPopover"]')) {
                menuBtn.click();
            }
            applyFallbackTheme(targetTheme);
            finishSilence(state, jobId, triggerEl);
        };
        window.requestAnimationFrame(pollMenuItem);
    }

    const onClick = (evt) => {
        const btn = evt.target && evt.target.closest
            ? evt.target.closest('[role="radio"][data-theme-option]')
            : null;
        if (!btn || !group.contains(btn)) return;
        const option = normalizeTheme(btn.getAttribute("data-theme-option"));
        if (!option) return;
        switchTheme(option, btn);
    };

    const onKeyDown = (evt) => {
        const idx = buttons.indexOf(document.activeElement);
        if (idx === -1) return;
        let nextIdx = -1;
        if (evt.key === "ArrowRight" || evt.key === "ArrowDown") {
            nextIdx = (idx + 1) % buttons.length;
        } else if (evt.key === "ArrowLeft" || evt.key === "ArrowUp") {
            nextIdx = (idx - 1 + buttons.length) % buttons.length;
        } else if (evt.key === "Home") {
            nextIdx = 0;
        } else if (evt.key === "End") {
            nextIdx = buttons.length - 1;
        } else if (evt.key === "Enter" || evt.key === " ") {
            evt.preventDefault();
            const opt = normalizeTheme(buttons[idx].getAttribute("data-theme-option"));
            if (opt) switchTheme(opt, buttons[idx]);
            return;
        }
        if (nextIdx !== -1) {
            evt.preventDefault();
            const targetBtn = buttons[nextIdx];
            targetBtn.focus({ preventScroll: true });
            const opt = normalizeTheme(targetBtn.getAttribute("data-theme-option"));
            if (opt) switchTheme(opt, targetBtn);
        }
    };

    const onThemeChange = (evt) => {
        const t = evt && evt.detail ? normalizeTheme(evt.detail.theme) : null;
        if (t) setCheckedUI(t);
    };

    group.addEventListener("click", onClick);
    group.addEventListener("keydown", onKeyDown);
    window.addEventListener("nb-theme-change", onThemeChange);

    const initialTheme =
        normalizeTheme(document.documentElement.dataset.appTheme) ||
        (window.__nbThemeSync && typeof window.__nbThemeSync.detectTheme === "function"
            ? window.__nbThemeSync.detectTheme()
            : "dark");
    setCheckedUI(initialTheme);

    return () => {
        group.removeEventListener("click", onClick);
        group.removeEventListener("keydown", onKeyDown);
        window.removeEventListener("nb-theme-change", onThemeChange);
    };
}
"""
