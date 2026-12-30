#!/usr/bin/env python3
"""Juno OS 1.0 Phase 4 — Zen Browser Live Juno Theme Sync (`zen-theme-sync.py`).

Keeps Zen Browser (Flatpak `~/.var/app/app.zen_browser.zen/.zen/*` and native `~/.zen/*`)
visually synchronized with the active theme in `~/.config/juno/shell.toml` across all
10 official Juno themes:
- Enables `toolkit.legacyUserProfileCustomizations.stylesheets = true` in `user.js`
  while preserving all existing user preferences verbatim.
- Generates `chrome/juno-zen-theme.css` (light frosted Window Sill vs. dark smoked glass,
  razor-thin `0.8px` hairline borders, monochrome flat `-`, `[]`, `x` window controls,
  zero bouncy transitions).
- Ensures `chrome/userChrome.css` imports `juno-zen-theme.css` non-destructively at top.
"""

from __future__ import annotations

import argparse
import configparser
import json
import os
from pathlib import Path
import re
import sys
import tomllib
from typing import Any

STYLESHEET_PREF = "toolkit.legacyUserProfileCustomizations.stylesheets"
USER_CHROME_IMPORT = '@import url("juno-zen-theme.css");'
USER_CONTENT_IMPORT = '@import url("juno-zen-content.css");'

# All 10 official Juno themes — 1-to-1 hex parity with read-only vendor/juno_v2/frontend/src/lib/themes.ts
# (with Window Sill using the lighter prototype glass tuple per rules.md)
ZEN_THEMES: dict[str, dict[str, Any]] = {
    "paul": {
        "name": "Paul's Blue",
        "light": False,
        "bg": "#0a1329",
        "surface": "#0f2342",
        "surface_alt": "#1a3f6b",
        "accent": "#0b72a8",
        "accent_text": "#b9d3ee",
        "brand_ink": "#ffffff",
        "accent_soft": "rgba(11, 114, 168, 0.30)",
        "text": "#e8f0fb",
        "muted": "#9fb9d8",
        "border": "rgba(185, 211, 238, 0.16)",
        "border_strong": "rgba(185, 211, 238, 0.28)",
        "hover": "rgba(255, 255, 255, 0.09)",
        "urlbar": "rgba(10, 19, 41, 0.86)",
    },
    "warm": {
        "name": "Warm Hue",
        "light": False,
        "bg": "#151236",
        "surface": "#221c5a",
        "surface_alt": "#46399c",
        "accent": "#c9453b",
        "accent_text": "#f8b255",
        "brand_ink": "#ffffff",
        "accent_soft": "rgba(201, 69, 59, 0.28)",
        "text": "#fff1de",
        "muted": "#d6bccb",
        "border": "rgba(248, 178, 85, 0.18)",
        "border_strong": "rgba(248, 178, 85, 0.30)",
        "hover": "rgba(255, 255, 255, 0.09)",
        "urlbar": "rgba(21, 18, 54, 0.88)",
    },
    "golden": {
        "name": "Golden Shadows",
        "light": False,
        "bg": "#070a47",
        "surface": "#10146e",
        "surface_alt": "#2f35b8",
        "accent": "#e8a117",
        "accent_text": "#f7ba25",
        "brand_ink": "#16104d",
        "accent_soft": "rgba(232, 161, 23, 0.26)",
        "text": "#fff0c2",
        "muted": "#dccb92",
        "border": "rgba(247, 186, 37, 0.18)",
        "border_strong": "rgba(247, 186, 37, 0.30)",
        "hover": "rgba(255, 255, 255, 0.09)",
        "urlbar": "rgba(7, 10, 71, 0.88)",
    },
    "far": {
        "name": "Far Side",
        "light": False,
        "bg": "#12101c",
        "surface": "#1d1b33",
        "surface_alt": "#3b3c70",
        "accent": "#4a5cc0",
        "accent_text": "#f2b04e",
        "brand_ink": "#ffffff",
        "accent_soft": "rgba(74, 92, 192, 0.28)",
        "text": "#e9e6f5",
        "muted": "#aaa7c9",
        "border": "rgba(242, 176, 78, 0.16)",
        "border_strong": "rgba(242, 176, 78, 0.28)",
        "hover": "rgba(255, 255, 255, 0.09)",
        "urlbar": "rgba(18, 16, 28, 0.88)",
    },
    "cool": {
        "name": "Cool Ambient",
        "light": False,
        "bg": "#0e1030",
        "surface": "#181b4a",
        "surface_alt": "#353a9c",
        "accent": "#5a5fd6",
        "accent_text": "#b6c0ff",
        "brand_ink": "#ffffff",
        "accent_soft": "rgba(90, 95, 214, 0.28)",
        "text": "#e9ecff",
        "muted": "#aeb4e8",
        "border": "rgba(182, 192, 255, 0.17)",
        "border_strong": "rgba(182, 192, 255, 0.28)",
        "hover": "rgba(255, 255, 255, 0.09)",
        "urlbar": "rgba(14, 16, 48, 0.88)",
    },
    "sill": {
        "name": "Window Sill",
        "light": True,
        "bg": "#c2d3e6",
        "surface": "#d9e5f2",
        "surface_alt": "#eef4fa",
        "accent": "#1d5a94",
        "accent_text": "#0f3f6c",
        "brand_ink": "#ffffff",
        "accent_soft": "rgba(29, 90, 148, 0.16)",
        "text": "#102033",
        "muted": "#293d54",
        "border": "rgba(16, 32, 51, 0.16)",
        "border_strong": "rgba(16, 32, 51, 0.26)",
        "hover": "rgba(16, 32, 51, 0.075)",
        "urlbar": "rgba(248, 251, 255, 0.92)",
    },
    "paris": {
        "name": "Raining Paris",
        "light": False,
        "bg": "#070c17",
        "surface": "#13233b",
        "surface_alt": "#365884",
        "accent": "#286aa4",
        "accent_text": "#82ccfc",
        "brand_ink": "#ffffff",
        "accent_soft": "rgba(40, 106, 164, 0.28)",
        "text": "#e8f2fc",
        "muted": "#94afd0",
        "border": "rgba(130, 204, 252, 0.16)",
        "border_strong": "rgba(130, 204, 252, 0.28)",
        "hover": "rgba(255, 255, 255, 0.09)",
        "urlbar": "rgba(7, 12, 23, 0.90)",
    },
    "mirage": {
        "name": "Sleep Mirage",
        "light": False,
        "bg": "#0b0b0d",
        "surface": "#17171a",
        "surface_alt": "#36363d",
        "accent": "#d8d8d2",
        "accent_text": "#e4e4df",
        "brand_ink": "#0b0b0d",
        "accent_soft": "rgba(216, 216, 210, 0.20)",
        "text": "#f0f0ed",
        "muted": "#a6a6ae",
        "border": "rgba(228, 228, 223, 0.16)",
        "border_strong": "rgba(228, 228, 223, 0.28)",
        "hover": "rgba(255, 255, 255, 0.085)",
        "urlbar": "rgba(11, 11, 13, 0.90)",
    },
    "lantern": {
        "name": "Japanese Lantern",
        "light": False,
        "bg": "#110a06",
        "surface": "#21150e",
        "surface_alt": "#593520",
        "accent": "#a84217",
        "accent_text": "#d9883d",
        "brand_ink": "#f7ebd9",
        "accent_soft": "rgba(168, 66, 23, 0.28)",
        "text": "#f2e3ce",
        "muted": "#c7a88a",
        "border": "rgba(217, 136, 61, 0.18)",
        "border_strong": "rgba(217, 136, 61, 0.30)",
        "hover": "rgba(255, 255, 255, 0.09)",
        "urlbar": "rgba(17, 10, 6, 0.90)",
    },
    "cherry": {
        "name": "Cherry Bough",
        "light": False,
        "bg": "#1a0c13",
        "surface": "#2d1521",
        "surface_alt": "#7d3c50",
        "accent": "#b03d59",
        "accent_text": "#ffba8c",
        "brand_ink": "#fff6f2",
        "accent_soft": "rgba(176, 61, 89, 0.28)",
        "text": "#fff0eb",
        "muted": "#e0b0b8",
        "border": "rgba(255, 186, 140, 0.17)",
        "border_strong": "rgba(255, 186, 140, 0.28)",
        "hover": "rgba(255, 255, 255, 0.09)",
        "urlbar": "rgba(26, 12, 19, 0.88)",
    },
}


def read_active_theme_from_shell_toml(shell_toml: Path | None = None, home_dir: Path | None = None) -> str:
    home = home_dir or Path.home()
    target = shell_toml or (home / ".config" / "juno" / "shell.toml")
    if target.is_file():
        try:
            with target.open("rb") as f:
                data = tomllib.load(f)
            raw = str(data.get("appearance", {}).get("theme", "sill")).strip().lower()
            if raw in ZEN_THEMES:
                return raw
        except Exception:
            pass
    return "sill"


def find_zen_profiles(home_dir: Path | None = None, extra_roots: list[Path] | None = None) -> list[Path]:
    """Discover Zen Browser profile directories across Flatpak and native Linux installs."""
    home = home_dir or Path.home()
    roots = [
        home / ".var" / "app" / "app.zen_browser.zen" / ".zen",
        home / ".zen",
    ]
    if extra_roots:
        roots.extend(extra_roots)

    found: list[Path] = []
    seen: set[Path] = set()

    def add_candidate(p: Path) -> None:
        if not p.is_dir():
            return
        resolved = p.resolve()
        if resolved not in seen:
            seen.add(resolved)
            found.append(resolved)

    for root in roots:
        if not root.is_dir():
            continue

        # 1. Check profiles.ini first
        ini = root / "profiles.ini"
        if ini.is_file():
            cp = configparser.ConfigParser(interpolation=None)
            try:
                cp.read(ini, encoding="utf-8")
                for sec in cp.sections():
                    if cp.has_option(sec, "Path"):
                        raw_p = cp.get(sec, "Path").strip()
                        is_rel = cp.get(sec, "IsRelative", fallback="1").strip() == "1"
                        cand = (root / raw_p) if is_rel else Path(raw_p)
                        add_candidate(cand)
            except Exception:
                pass

        # 2. Also scan direct profile folders (`*.default*` or containing prefs.js / times.json)
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            if (
                ".default" in child.name
                or (child / "prefs.js").is_file()
                or (child / "times.json").is_file()
                or (child / "compatibility.ini").is_file()
                or (child / "chrome").is_dir()
            ):
                add_candidate(child)

    return found


def _atomic_write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.endswith("\n"):
        normalized += "\n"
    tmp = path.with_suffix(path.suffix + ".juno.tmp")
    tmp.write_text(normalized, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def _js_pref_literal(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    escaped = str(val).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def ensure_user_js_stylesheets(
    profile_dir: Path,
    *,
    theme_key: str = "sill",
    dry_run: bool = False,
) -> bool:
    """Enable userChrome/userContent stylesheets and align Zen/Firefox light/dark chrome prefs.

    Synchronizing `ui.systemUsesDarkTheme`, `browser.theme.toolbar-theme`, `browser.theme.content-theme`,
    and `layout.css.prefers-color-scheme.content-override` prevents Gecko from painting black light-mode
    tab/sidebar text over dark Juno OS themes when no GNOME appearance portal is active.
    Preserves all unrelated user preferences verbatim.
    """
    user_js = profile_dir / "user.js"
    t = ZEN_THEMES.get((theme_key or "sill").strip().lower(), ZEN_THEMES["sill"])
    is_light = bool(t["light"])

    # Gecko convention:
    # - ui.systemUsesDarkTheme: 0 = light, 1 = dark
    # - browser.theme.toolbar-theme / content-theme / prefers-color-scheme.content-override: 1 = light, 0 = dark
    managed_prefs: list[tuple[str, Any]] = [
        (STYLESHEET_PREF, True),
        ("ui.systemUsesDarkTheme", 0 if is_light else 1),
        ("browser.theme.toolbar-theme", 1 if is_light else 0),
        ("browser.theme.content-theme", 1 if is_light else 0),
        ("layout.css.prefers-color-scheme.content-override", 1 if is_light else 0),
        ("zen.theme.accent-color", t["accent"]),
        ("zen.theme.gradient.show-custom-colors", False),
    ]

    existing = user_js.read_text(encoding="utf-8", errors="replace") if user_js.is_file() else ""
    updated = existing
    to_append: list[str] = []

    for pref_name, pref_val in managed_prefs:
        lit = _js_pref_literal(pref_val)
        pref_line = f'user_pref("{pref_name}", {lit});'
        pat = re.compile(
            rf'^\s*user_pref\(\s*["\']{re.escape(pref_name)}["\']\s*,\s*([^)]+?)\s*\)\s*;?.*$',
            re.MULTILINE,
        )
        m = pat.search(updated)
        if m:
            if m.group(1).strip() != lit:
                updated = pat.sub(pref_line, updated, count=1)
        else:
            to_append.append(pref_line)

    if to_append:
        sep = "\n" if updated and not updated.endswith("\n") else ""
        header = (
            ""
            if "// Juno OS Live Theme Sync" in updated
            else "\n// Juno OS Live Theme Sync (auto-managed; preserves user prefs)\n"
        )
        block = header + "\n".join(to_append) + "\n"
        updated = (updated + sep + block) if updated else block.lstrip("\n")

    if updated == existing:
        return False

    if not dry_run:
        _atomic_write_lf(user_js, updated)
    return True


def render_zen_theme_css(theme_key: str) -> str:
    """Generate `chrome/juno-zen-theme.css` for any of the 10 official Juno themes."""
    key = (theme_key or "sill").strip().lower()
    t = ZEN_THEMES.get(key, ZEN_THEMES["sill"])
    scheme = "light" if t["light"] else "dark"
    win_ctrl_bg = "rgba(255, 255, 255, 0.56)" if t["light"] else "rgba(255, 255, 255, 0.06)"
    sidebar_bg = (
        f"linear-gradient(175deg, {t['surface_alt']} 0%, {t['surface']} 54%, {t['bg']} 100%)"
        if t["light"]
        else f"linear-gradient(175deg, {t['surface']} 0%, {t['bg']} 68%, {t['bg']} 100%)"
    )
    tab_rest_bg = "rgba(255, 255, 255, 0.34)" if t["light"] else "rgba(255, 255, 255, 0.035)"
    popup_bg = "#f3f7fc" if t["light"] else t["bg"]

    return f"""/* Juno OS 1.0 — Auto-generated Zen Browser Live Theme ({t['name']} / {key})
 * Generated by juno-shell-ui/zen-theme-sync.py from ~/.config/juno/shell.toml.
 * Enforces Juno OS Visual Discipline:
 * - Light frosted Window Sill vs. dark smoked Liquid Glass across all 10 official themes
 * - Guaranteed high-contrast foreground text/icons in sidebar, tabs, URL bar, popups & tooltips
 * - Razor-thin 0.8px hairline borders and framed rounded web content surface
 * - Monochrome flat (-, [], x) Liquid Glass window controls (zero macOS traffic lights)
 * - Zero bouncy/overshoot transitions (flat ease-out only)
 */

:root,
#main-window,
#navigator-toolbox,
#browser {{
  color-scheme: {scheme} !important;
  --juno-theme-key: "{key}";
  --juno-bg: {t['bg']};
  --juno-surface: {t['surface']};
  --juno-surface-alt: {t['surface_alt']};
  --juno-accent: {t['accent']};
  --juno-accent-text: {t['accent_text']};
  --juno-brand-ink: {t['brand_ink']};
  --juno-accent-soft: {t['accent_soft']};
  --juno-text: {t['text']};
  --juno-muted: {t['muted']};
  --juno-border: {t['border']};
  --juno-border-strong: {t['border_strong']};
  --juno-hover: {t['hover']};
  --juno-urlbar: {t['urlbar']};
  --juno-popup-bg: {popup_bg};

  /* Native Zen Browser 1.x & Firefox chrome palette tokens */
  --zen-primary-color: {t['accent']} !important;
  --zen-themed-toolbar-bg: {t['surface']} !important;
  --zen-themed-toolbar-bg-transparent: {t['bg']} !important;
  --zen-main-browser-background: {sidebar_bg} !important;
  --zen-main-browser-background-toolbar: {sidebar_bg} !important;
  --zen-colors-primary: {t['surface']} !important;
  --zen-colors-secondary: {t['surface_alt']} !important;
  --zen-colors-tertiary: {t['bg']} !important;
  --zen-colors-border: {t['border']} !important;
  --zen-colors-border-contrast: {t['border_strong']} !important;
  --zen-colors-input-bg: {t['urlbar']} !important;
  --zen-toolbar-element-bg: {tab_rest_bg} !important;
  --zen-dialog-background: {popup_bg} !important;
  --zen-branding-bg: {t['bg']} !important;

  --lwt-accent-color: {t['bg']} !important;
  --lwt-text-color: {t['text']} !important;
  --lwt-tab-text: {t['text']} !important;
  --toolbox-textcolor: {t['text']} !important;
  --toolbox-textcolor-inactive: {t['muted']} !important;
  --toolbar-bgcolor: {t['surface']} !important;
  --toolbar-color: {t['text']} !important;
  --toolbarbutton-icon-fill: {t['text']} !important;
  --toolbarbutton-hover-background: {t['hover']} !important;
  --toolbarbutton-active-background: {t['accent_soft']} !important;
  --toolbar-field-background-color: {t['urlbar']} !important;
  --toolbar-field-color: {t['text']} !important;
  --toolbar-field-border-color: {t['border']} !important;
  --toolbar-field-focus-background-color: {t['urlbar']} !important;
  --toolbar-field-focus-color: {t['text']} !important;
  --toolbar-field-focus-border-color: {t['border_strong']} !important;
  --tab-selected-bgcolor: {t['accent_soft']} !important;
  --tab-selected-textcolor: {t['text']} !important;
  --tab-hover-background-color: {t['hover']} !important;
  --chrome-content-separator-color: {t['border']} !important;
  --arrowpanel-background: {popup_bg} !important;
  --arrowpanel-color: {t['text']} !important;
  --arrowpanel-border-color: {t['border_strong']} !important;
  --panel-background: {popup_bg} !important;
  --panel-color: {t['text']} !important;
  --sidebar-background-color: {t['bg']} !important;
  --sidebar-text-color: {t['text']} !important;
  --sidebar-border-color: {t['border']} !important;
}}

/* Main window, sidebar & Liquid Glass frame */
#main-window,
#browser,
#navigator-toolbox,
#zen-sidebar-top-buttons,
#zen-sidebar-foot-buttons,
#zen-tabs-wrapper,
#zen-appcontent-wrapper,
#zen-tabbox-wrapper {{
  background: var(--zen-main-browser-background) !important;
  color: var(--juno-text) !important;
}}

#navigator-toolbox {{
  border-inline-end: 0.8px solid var(--juno-border) !important;
}}

/* Rounded architectural web content frame matching Juno OS floating panes */
#tabbrowser-tabbox,
#tabbrowser-tabpanels {{
  background-color: var(--juno-bg) !important;
  border-color: var(--juno-border) !important;
}}

.browserStack,
.browserContainer {{
  border-radius: 12px !important;
  border: 0.8px solid var(--juno-border) !important;
  overflow: hidden !important;
}}

/* Guaranteed high-contrast text & icons across Zen vertical sidebar, workspaces & toolbar */
#navigator-toolbox,
#navigator-toolbox label,
#navigator-toolbox description,
#navigator-toolbox toolbarbutton,
#navigator-toolbox .toolbarbutton-text,
#navigator-toolbox .toolbarbutton-icon,
#zen-sidebar-top-buttons toolbarbutton,
#zen-sidebar-foot-buttons toolbarbutton,
#zen-workspaces-button,
#zen-current-workspace-indicator,
#zen-current-workspace-indicator-name,
#zen-essentials-container toolbarbutton,
#tabs-newtab-button,
#new-tab-button,
.tabs-newtab-button {{
  color: var(--juno-text) !important;
  fill: var(--juno-text) !important;
}}

#zen-current-workspace-indicator {{
  border-bottom: 0.8px solid var(--juno-border) !important;
  color: var(--juno-accent-text) !important;
}}

/* Tabs: flat 0.8px Liquid Glass pills with guaranteed readable labels & close buttons */
.tabbrowser-tab {{
  color: var(--juno-muted) !important;
  fill: var(--juno-muted) !important;
}}

.tabbrowser-tab .tab-label,
.tabbrowser-tab .tab-text,
.tabbrowser-tab .tab-label-container,
.tabbrowser-tab .tab-secondary-label {{
  color: var(--juno-muted) !important;
  text-shadow: none !important;
}}

.tabbrowser-tab .tab-close-button,
.tabbrowser-tab .tab-icon-sound,
.tabbrowser-tab .tab-reset-button {{
  color: var(--juno-muted) !important;
  fill: var(--juno-muted) !important;
  stroke: var(--juno-muted) !important;
  border-radius: 999px !important;
}}

.tabbrowser-tab .tab-background {{
  background-color: {tab_rest_bg} !important;
  border-radius: 10px !important;
  border: 0.8px solid transparent !important;
  box-shadow: none !important;
  transition: background-color 140ms ease-out, border-color 140ms ease-out !important;
}}

.tabbrowser-tab:hover .tab-background {{
  background-color: var(--juno-hover) !important;
  border-color: var(--juno-border) !important;
}}

.tabbrowser-tab:hover,
.tabbrowser-tab:hover .tab-label,
.tabbrowser-tab:hover .tab-text,
.tabbrowser-tab:hover .tab-close-button,
.tabbrowser-tab[selected="true"],
.tabbrowser-tab[selected="true"] .tab-label,
.tabbrowser-tab[selected="true"] .tab-text,
.tabbrowser-tab[selected="true"] .tab-close-button {{
  color: var(--juno-text) !important;
  fill: var(--juno-text) !important;
  stroke: var(--juno-text) !important;
}}

.tabbrowser-tab[selected="true"] .tab-background {{
  background-color: var(--juno-accent-soft) !important;
  border: 0.8px solid var(--juno-border-strong) !important;
  box-shadow: inset 2px 0 0 var(--juno-accent) !important;
}}

.tabbrowser-tab .tab-close-button:hover {{
  background-color: var(--juno-hover) !important;
  color: var(--juno-text) !important;
  fill: var(--juno-text) !important;
}}

/* URL Bar: Juno Liquid Glass input pill */
#urlbar,
#urlbar-input,
.urlbar-input,
#urlbar-input-container {{
  color: var(--juno-text) !important;
  fill: var(--juno-text) !important;
}}

#urlbar-input::placeholder {{
  color: var(--juno-muted) !important;
  opacity: 0.85 !important;
}}

#urlbar-background {{
  background-color: var(--juno-urlbar) !important;
  border: 0.8px solid var(--juno-border) !important;
  border-radius: 11px !important;
  box-shadow: none !important;
  transition: border-color 140ms ease-out, background-color 140ms ease-out !important;
}}

#urlbar[focused="true"] > #urlbar-background,
#urlbar[open] > #urlbar-background {{
  border: 0.8px solid var(--juno-border-strong) !important;
  box-shadow: none !important;
}}

.urlbarView {{
  background-color: var(--juno-popup-bg) !important;
  color: var(--juno-text) !important;
  border-top: 0.8px solid var(--juno-border) !important;
}}

.urlbarView-row {{
  color: var(--juno-text) !important;
  border-radius: 8px !important;
}}

.urlbarView-row[selected],
.urlbarView-row:hover {{
  background-color: var(--juno-accent-soft) !important;
  color: var(--juno-text) !important;
}}

.urlbarView-url {{
  color: var(--juno-accent-text) !important;
}}

/* Tooltips, Context Menus & Popups — crisp 0.8px Liquid Glass */
tooltip,
menupopup,
panel {{
  background-color: var(--juno-popup-bg) !important;
  color: var(--juno-text) !important;
  border: 0.8px solid var(--juno-border-strong) !important;
  border-radius: 10px !important;
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.34) !important;
}}

menuitem,
menu {{
  color: var(--juno-text) !important;
}}

menuitem[_moz-menuactive="true"],
menu[_moz-menuactive="true"] {{
  background-color: var(--juno-accent-soft) !important;
  color: var(--juno-text) !important;
  border-radius: 6px !important;
}}

/* Monochrome flat Liquid Glass window controls (-, [], x) — zero 3-color traffic lights */
.titlebar-buttonbox-container {{
  align-items: center !important;
}}

.titlebar-buttonbox {{
  background-color: {win_ctrl_bg} !important;
  border: 0.8px solid var(--juno-border) !important;
  border-radius: 999px !important;
  padding: 2px 4px !important;
  gap: 2px !important;
  margin-inline: 6px !important;
}}

.titlebar-button {{
  appearance: none !important;
  -moz-appearance: none !important;
  min-width: 24px !important;
  min-height: 22px !important;
  padding: 3px 6px !important;
  border-radius: 999px !important;
  border: none !important;
  background-color: transparent !important;
  color: var(--juno-muted) !important;
  fill: var(--juno-muted) !important;
  transition: background-color 140ms ease-out, color 140ms ease-out !important;
}}

.titlebar-button:hover,
.titlebar-close:hover {{
  background-color: var(--juno-hover) !important;
  color: var(--juno-text) !important;
  fill: var(--juno-text) !important;
}}

/* Zero bouncy/overshoot transitions across Zen chrome */
#navigator-toolbox *,
.tabbrowser-tab,
toolbarbutton {{
  transition-timing-function: ease-out !important;
}}
"""


def render_zen_content_css(theme_key: str) -> str:
    """Generate `chrome/juno-zen-content.css` so blank/new-tab Zen pages match the active Juno theme."""
    key = (theme_key or "sill").strip().lower()
    t = ZEN_THEMES.get(key, ZEN_THEMES["sill"])
    scheme = "light" if t["light"] else "dark"
    page_grad = (
        f"linear-gradient(155deg, {t['surface_alt']} 0%, {t['surface']} 55%, {t['bg']} 100%)"
        if t["light"]
        else f"linear-gradient(155deg, {t['surface']} 0%, {t['bg']} 68%, {t['bg']} 100%)"
    )
    return f"""/* Juno OS 1.0 — Auto-generated Zen Browser New Tab & Blank Page Theme ({t['name']} / {key}) */
@-moz-document url("about:blank"), url("about:newtab"), url("about:home"), url("about:privatebrowsing") {{
  :root,
  html,
  body {{
    color-scheme: {scheme} !important;
    background: {page_grad} !important;
    background-color: {t['bg']} !important;
    color: {t['text']} !important;
    --newtab-background-color: {t['bg']} !important;
    --newtab-background-color-secondary: {t['surface']} !important;
    --newtab-text-primary-color: {t['text']} !important;
    --newtab-text-secondary-color: {t['muted']} !important;
    --newtab-primary-action-background: {t['accent']} !important;
    --newtab-primary-element-text-color: {t['brand_ink']} !important;
  }}

  .search-wrapper .search-inner-wrapper input,
  .top-site-outer .tile {{
    background-color: {t['urlbar']} !important;
    color: {t['text']} !important;
    border: 0.8px solid {t['border']} !important;
    border-radius: 12px !important;
    box-shadow: none !important;
  }}
}}
"""


def _ensure_css_import(css_file: Path, import_line: str, regex: str, *, dry_run: bool = False) -> bool:
    existing = css_file.read_text(encoding="utf-8", errors="replace") if css_file.is_file() else ""
    if re.search(regex, existing):
        return False

    if not existing.strip():
        updated = (
            "/* Juno OS Live Theme Sync — preserves custom user rules below */\n"
            f"{import_line}\n"
        )
    else:
        lines = existing.splitlines()
        insert_at = 0
        # Keep any leading @charset declaration as line 0 per CSS spec
        if lines and lines[0].lstrip().lower().startswith("@charset"):
            insert_at = 1
        lines.insert(insert_at, import_line)
        updated = "\n".join(lines) + "\n"

    if not dry_run:
        _atomic_write_lf(css_file, updated)
    return True


def ensure_user_chrome_import(profile_dir: Path, *, dry_run: bool = False) -> bool:
    """Ensure `chrome/userChrome.css` imports `juno-zen-theme.css` at top, preserving user rules."""
    return _ensure_css_import(
        profile_dir / "chrome" / "userChrome.css",
        USER_CHROME_IMPORT,
        r'@import\s+url\(\s*["\']?juno-zen-theme\.css["\']?\s*\)\s*;',
        dry_run=dry_run,
    )


def ensure_user_content_import(profile_dir: Path, *, dry_run: bool = False) -> bool:
    """Ensure `chrome/userContent.css` imports `juno-zen-content.css` at top, preserving user rules."""
    return _ensure_css_import(
        profile_dir / "chrome" / "userContent.css",
        USER_CONTENT_IMPORT,
        r'@import\s+url\(\s*["\']?juno-zen-content\.css["\']?\s*\)\s*;',
        dry_run=dry_run,
    )


def sync_zen_profiles(
    *,
    theme_key: str | None = None,
    shell_toml: Path | None = None,
    home_dir: Path | None = None,
    extra_roots: list[Path] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Sync active Juno theme into every discovered Zen Browser profile."""
    resolved_theme = (
        theme_key.strip().lower()
        if theme_key and theme_key.strip().lower() in ZEN_THEMES
        else read_active_theme_from_shell_toml(shell_toml=shell_toml, home_dir=home_dir)
    )
    profiles = find_zen_profiles(home_dir=home_dir, extra_roots=extra_roots)
    css_content = render_zen_theme_css(resolved_theme)
    content_css = render_zen_content_css(resolved_theme)

    updated_profiles: list[dict[str, Any]] = []
    for prof in profiles:
        user_js_changed = ensure_user_js_stylesheets(
            prof,
            theme_key=resolved_theme,
            dry_run=dry_run,
        )
        theme_css_path = prof / "chrome" / "juno-zen-theme.css"
        content_css_path = prof / "chrome" / "juno-zen-content.css"
        if not dry_run:
            _atomic_write_lf(theme_css_path, css_content)
            _atomic_write_lf(content_css_path, content_css)
        user_chrome_changed = ensure_user_chrome_import(prof, dry_run=dry_run)
        user_content_changed = ensure_user_content_import(prof, dry_run=dry_run)
        updated_profiles.append(
            {
                "profile": str(prof),
                "user_js_updated": user_js_changed,
                "user_chrome_import_added": user_chrome_changed,
                "user_content_import_added": user_content_changed,
                "theme_css": str(theme_css_path),
                "content_css": str(content_css_path),
            }
        )

    return {
        "ok": True,
        "dry_run": dry_run,
        "theme": resolved_theme,
        "theme_name": ZEN_THEMES[resolved_theme]["name"],
        "profiles_found": len(profiles),
        "profiles": updated_profiles,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Juno OS Phase 4 — Zen Browser Live Juno Theme Sync"
    )
    parser.add_argument("--theme", type=str, default=None, help="Override theme key (default: read shell.toml)")
    parser.add_argument("--shell-toml", type=Path, default=None, help="Path to ~/.config/juno/shell.toml")
    parser.add_argument("--home", type=Path, default=None, help="Target user home directory")
    parser.add_argument("--dry-run", action="store_true", help="Inspect profiles & theme without writing files")
    parser.add_argument("--quiet", action="store_true", help="Suppress JSON output on stdout")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    result = sync_zen_profiles(
        theme_key=args.theme,
        shell_toml=args.shell_toml,
        home_dir=args.home,
        dry_run=args.dry_run,
    )
    if not args.quiet:
        print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
