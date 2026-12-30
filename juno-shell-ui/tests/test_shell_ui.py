"""Offline unit tests for Phase 4 `juno-shell-ui/` (runnable without GTK/WebKit)."""

from __future__ import annotations

from pathlib import Path
import importlib.util
import re
import sys
import tempfile
import unittest

UI_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = UI_ROOT / "web"
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.config import (  # noqa: E402
    VALID_THEMES,
    apply_renderer_env_defaults,
    compute_effective_edition,
    load_shell_state,
    resolve_renderer_env_defaults,
    save_shell_updates,
)
from host.ipc import parse_ipc_line  # noqa: E402
from host.pam_auth import verify_pam_passphrase  # noqa: E402


class TestShellUIConfigAndIPC(unittest.TestCase):
    def test_defaults_to_airy_sill_and_preserves_toml_comments(self) -> None:
        self.assertEqual(len(VALID_THEMES), 10)
        with tempfile.TemporaryDirectory() as tmp:
            shell_toml = Path(tmp) / "shell.toml"
            boot_toml = Path(tmp) / "boot.toml"
            hw_toml = Path(tmp) / "hw.toml"

            # Absent shell.toml defaults cleanly to Window Sill + right-side original orientation
            st0 = load_shell_state(shell_toml, boot_toml, hw_toml)
            self.assertEqual(st0.theme, "sill")
            self.assertEqual(st0.orientation, "original")
            self.assertEqual(st0.dock_edge, "bottom")
            self.assertTrue(st0.show_desktop_icons)

            # Comment-preserving atomic TOML updates across shell.toml & boot.toml
            shell_toml.write_text(
                '# Keep header comment\n[appearance]\ntheme = "cool"\nfilm_grain = "auto"\n',
                encoding="utf-8",
            )
            save_shell_updates(
                {
                    "theme": "sill",
                    "orientation": "central",
                    "dockEdge": "left",
                    "ownerDisplayName": "Alex",
                    "finalLandingTheme": "cherry",
                    "slingshotTension": "deep",
                },
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )
            raw_shell = shell_toml.read_text(encoding="utf-8")
            self.assertIn("# Keep header comment", raw_shell)
            self.assertIn('theme = "sill"', raw_shell)

            st1 = load_shell_state(shell_toml, boot_toml, hw_toml)
            self.assertEqual(st1.theme, "sill")
            self.assertEqual(st1.orientation, "central")
            self.assertEqual(st1.dock_edge, "left")
            self.assertEqual(st1.owner_display_name, "Alex")
            self.assertEqual(st1.final_landing_theme, "cherry")
            self.assertEqual(st1.slingshot_tension, "deep")

    def test_hardware_profile_edition_discipline(self) -> None:
        self.assertEqual(compute_effective_edition("celeron_compact", "full_victus"), "celeron_compact")
        self.assertEqual(compute_effective_edition("virtualbox", "full_victus"), "full_victus")
        self.assertEqual(compute_effective_edition("virtualbox", "celeron_compact"), "celeron_compact")
        self.assertEqual(compute_effective_edition("full_victus", "full_victus"), "full_victus")

    def test_profile_aware_wayland_renderer_defaults_and_user_overrides(self) -> None:
        # 1. VirtualBox: Mesa llvmpipe NGL + GTK_A11Y=none + WebKit SHM + non-composited backing store
        vb = resolve_renderer_env_defaults("virtualbox", "full_victus")
        self.assertEqual(
            vb,
            {
                "GTK_A11Y": "none",
                "LIBGL_ALWAYS_SOFTWARE": "1",
                "GSK_RENDERER": "ngl",
                "WEBKIT_DISABLE_DMABUF_RENDERER": "1",
                "WEBKIT_DISABLE_COMPOSITING_MODE": "1",
            },
        )
        # 2. HP Victus (RTX 4050): native hardware GPU NGL at 60fps + GTK_A11Y=none, zero software GL
        fv = resolve_renderer_env_defaults("full_victus", "full_victus")
        self.assertEqual(fv, {"GTK_A11Y": "none", "GSK_RENDERER": "ngl"})
        self.assertNotIn("LIBGL_ALWAYS_SOFTWARE", fv)
        self.assertNotIn("WEBKIT_DISABLE_COMPOSITING_MODE", fv)
        # 3. Intel Celeron (4 GB RAM): native GPU NGL + GTK_A11Y=none + non-composited backing store
        cel = resolve_renderer_env_defaults("celeron_compact", "celeron_compact")
        self.assertEqual(
            cel,
            {
                "GTK_A11Y": "none",
                "GSK_RENDERER": "ngl",
                "WEBKIT_DISABLE_COMPOSITING_MODE": "1",
            },
        )
        self.assertNotIn("LIBGL_ALWAYS_SOFTWARE", cel)
        # Caller-supplied env vars must never be overwritten
        custom_env = {"GSK_RENDERER": "vulkan", "LIBGL_ALWAYS_SOFTWARE": "0"}
        apply_renderer_env_defaults(custom_env, hw_profile="virtualbox", effective_edition="full_victus")
        self.assertEqual(custom_env["GSK_RENDERER"], "vulkan")
        self.assertEqual(custom_env["LIBGL_ALWAYS_SOFTWARE"], "0")
        self.assertEqual(custom_env["GTK_A11Y"], "none")
        self.assertEqual(custom_env["WEBKIT_DISABLE_DMABUF_RENDERER"], "1")
        self.assertEqual(custom_env["WEBKIT_DISABLE_COMPOSITING_MODE"], "1")

    def test_webkit_partial_damage_feature_disabler_helper(self) -> None:
        from host.juno_shell_ui import _disable_webkit_partial_damage

        class FakeFeature:
            def __init__(self, ident: str) -> None:
                self._ident = ident

            def get_identifier(self) -> str:
                return self._ident

        class FakeFeatureList:
            def __init__(self) -> None:
                self._items = [
                    FakeFeature("WebGL"),
                    FakeFeature("UseDamagingInformationForCompositing"),
                    FakeFeature("PropagateDamagingInformation"),
                ]

            def get_length(self) -> int:
                return len(self._items)

            def get(self, idx: int) -> FakeFeature:
                return self._items[idx]

        class FakeWebKit:
            class Settings:
                @staticmethod
                def get_all_features() -> FakeFeatureList:
                    return FakeFeatureList()

        class FakeSettingsInstance:
            def __init__(self) -> None:
                self.toggled: dict[str, bool] = {}

            def set_feature_enabled(self, feat: FakeFeature, enabled: bool) -> None:
                self.toggled[feat.get_identifier()] = enabled

        inst = FakeSettingsInstance()
        disabled = _disable_webkit_partial_damage(FakeWebKit, inst)
        self.assertEqual(
            disabled,
            ["UseDamagingInformationForCompositing", "PropagateDamagingInformation"],
        )
        self.assertEqual(
            inst.toggled,
            {
                "UseDamagingInformationForCompositing": False,
                "PropagateDamagingInformation": False,
            },
        )

    def test_ipc_wire_protocol_matches_rust_juno_shell(self) -> None:
        self.assertEqual(parse_ipc_line("toggle-panel"), ("toggle-panel", {}))
        self.assertEqual(parse_ipc_line("reload-config"), ("reload-config", {}))
        self.assertEqual(
            parse_ipc_line("notify Devifer\tBuild complete"),
            ("notify", {"title": "Devifer", "body": "Build complete"}),
        )
        self.assertIsNone(parse_ipc_line("unknown-cmd"))

    def test_pam_rejects_empty_passphrase(self) -> None:
        ok, msg = verify_pam_passphrase("owner", "")
        self.assertFalse(ok)
        self.assertIn("passphrase", msg.lower())


class TestWebSurfacesVisualParityAndGuardrails(unittest.TestCase):
    def test_zero_external_cdn_links_across_all_web_files(self) -> None:
        web_files = list(WEB_DIR.rglob("*.*"))
        self.assertGreaterEqual(len(web_files), 8)
        for p in web_files:
            txt = p.read_text(encoding="utf-8")
            self.assertNotIn("unpkg.com", txt, f"External CDN found in {p}")
            self.assertNotIn("cdn.jsdelivr.net", txt, f"External CDN found in {p}")
            self.assertNotIn("googleapis.com", txt, f"External CDN found in {p}")

    def test_dock_uses_zen_browser_real_svg_and_zero_settings_button(self) -> None:
        dock = (WEB_DIR / "dock.html").read_text(encoding="utf-8")
        apps = (WEB_DIR / "apps-popover.html").read_text(encoding="utf-8")
        shell_py = (UI_ROOT / "host" / "juno_shell_ui.py").read_text(encoding="utf-8")
        self.assertIn("width: fit-content;", dock)
        self.assertIn("dockTabsWrap", dock)
        self.assertIn('class="dock-icon-btn" id="btnSearch"', dock)
        self.assertNotIn("Search apps, files, jn...", dock)
        self.assertNotIn("Brave", dock)
        self.assertNotIn('data-icon="settings"', dock)
        self.assertIn("junoClamPearlSvg", dock)
        self.assertIn("set_exclusive_zone(win, 72)", shell_py)
        self.assertIn("def ensure_search_window()", shell_py)
        self.assertIn("def ensure_panel_window()", shell_py)
        self.assertIn("def ensure_apps_window()", shell_py)
        self.assertIn("Juno Basic", apps)
        self.assertIn("Juno Studio", apps)
        self.assertIn("Zen Browser", apps)
        self.assertNotIn("backdrop-filter:", apps)
        self.assertNotIn("setInterval(", apps)

    def test_niri_config_uses_rounded_clip_and_hairline_border(self) -> None:
        repo = UI_ROOT.parent
        for rel in ("os-base/niri/config.kdl", "os-base/templates/niri.config.kdl.template"):
            kdl = (repo / rel).read_text(encoding="utf-8")
            self.assertIn("geometry-corner-radius 14", kdl, f"Missing corner radius in {rel}")
            self.assertIn("clip-to-geometry true", kdl, f"Missing clip-to-geometry in {rel}")
            self.assertIn('GTK_A11Y "none"', kdl, f"Missing GTK_A11Y in {rel}")
            self.assertIn(
                'spawn-at-startup "env" "GTK_A11Y=none" "/usr/local/bin/juno-shell-launch"',
                kdl,
                f"Missing juno-shell-launch spawn-at-startup in {rel}",
            )
            self.assertRegex(kdl, r"focus-ring\s*\{\s*off\s*\}")
            self.assertRegex(kdl, r"border\s*\{\s*off\s*\}")

    def test_tty1_autostart_and_windows_safe_clock_sync_in_installers(self) -> None:
        repo = UI_ROOT.parent
        for rel in ("os-base/scripts/provision-base.sh", "juno-shell-ui/setup-in-vm.sh"):
            raw = (repo / rel).read_bytes()
            self.assertNotIn(b"\r", raw, f"CRLF found in {rel}")
            sh = raw.decode("utf-8")
            for tok in (
                "# >>> juno-tty1-niri-session >>>",
                'if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -z "${JUNO_NIRI_STARTING:-}" ] && [ "$(tty 2>/dev/null)" = "/dev/tty1" ]; then',
                "export JUNO_NIRI_STARTING=1",
                "exec niri-session",
                "/etc/skel/.bash_profile",
                "timedatectl set-local-rtc 1 --adjust-system-clock",
                "timedatectl set-ntp true",
                "systemd-timesyncd",
                "--timezone",
                "Asia/Manila",
            ):
                self.assertIn(tok, sh, f"Missing {tok!r} in {rel}")

    def test_clean_desktop_has_zero_shortcut_icons(self) -> None:
        desk = (WEB_DIR / "desktop.html").read_text(encoding="utf-8")
        self.assertNotIn('id="desktopIcons"', desk)
        self.assertNotIn("desk-icon", desk)
        self.assertIn('id="mondClock"', desk)
        self.assertIn('id="filmGrainOverlay"', desk)

    def test_control_panel_fixes_stray_html_bug_and_has_golden_ratio_layout(self) -> None:
        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        # Regression check for stray text bug visible in prototype screenshot
        self.assertNotIn('> title="Cycle Battery Power Mode">', cp)
        self.assertIn('id="gTilePower" title="Power"', cp)
        self.assertIn("1.618fr", cp)
        self.assertIn("Original (Right)", cp)
        self.assertIn("Central", cp)
        self.assertIn("Top Center", cp)
        self.assertIn("__junoPanelPrepareIn", cp)
        self.assertIn("Power Management", cp)
        self.assertIn("Screen off after", cp)
        self.assertIn("Snooze 5m", cp)
        # Seamless 200%-wide SVG waves, overflow/isolation without redundant software clip-path,
        # fixed steady panel height (no mid-transition setPanelExtraHeight), zero JS rAF, zero backdrop-filter
        self.assertIn("width: 200%;", cp)
        self.assertNotIn("clip-path: inset(0 round 20px);", cp)
        self.assertNotIn("setPanelExtraHeight", cp)
        self.assertIn("isolation: isolate;", cp)
        self.assertNotIn("requestAnimationFrame(stepWaves)", cp)
        self.assertNotIn("backdrop-filter:", cp)

    def test_floating_surfaces_zero_backdrop_filter_and_zero_idle_raf(self) -> None:
        for rel in ("shared/glass.css", "dock.html", "spotlight.html"):
            txt = (WEB_DIR / rel).read_text(encoding="utf-8")
            self.assertNotIn("backdrop-filter:", txt, f"backdrop-filter: found in {rel}")
        dock = (WEB_DIR / "dock.html").read_text(encoding="utf-8")
        self.assertNotIn("requestAnimationFrame(", dock)
        self.assertIn("flex-shrink: 0;", dock)
        self.assertIn("animationend", dock)
        desk = (WEB_DIR / "desktop.html").read_text(encoding="utf-8")
        self.assertNotIn("mix-blend-mode: overlay", desk)
        self.assertIn("__junoSetDesktopPaused", desk)
        self.assertEqual(parse_ipc_line("pause-desktop"), ("pause-desktop", {}))
        self.assertEqual(parse_ipc_line("resume-desktop"), ("resume-desktop", {}))

    def test_lock_screen_matches_under_7s_draft_without_dev_subtitle(self) -> None:
        lock = (WEB_DIR / "lock.html").read_text(encoding="utf-8")
        self.assertNotIn("Authenticate via Linux PAM", lock)
        self.assertIn("const T_WAVES_DUR   = 3000;", lock)
        self.assertIn("const T_TOTAL       = 6900;", lock)
        self.assertIn("junoClamPearlSvg", lock)
        self.assertIn("junoLock", lock)

    def test_themes_js_has_all_10_themes_and_real_5_path_clam_pearl_svg(self) -> None:
        themes = (WEB_DIR / "shared" / "themes.js").read_text(encoding="utf-8")
        self.assertIn('viewBox="0 0 59.11 61.82"', themes)
        self.assertIn("#5a5fd6", themes)
        self.assertIn("#b6c0ff", themes)
        self.assertEqual(themes.count("<path fill="), 5)
        for key in VALID_THEMES:
            self.assertRegex(themes, rf"'{key}'")
        # Canonical 1-to-1 hex parity checks against read-only vendor/juno_v2/frontend/src/lib/themes.ts
        for hex_tok in (
            "#0a1329", "#151236", "#070a47", "#12101c", "#0e1030",
            "#c2d3e6", "#070c17", "#0b0b0d", "#110a06", "#1a0c13",
            "#16104d", "#f2b04e", "#e8cfa0", "#b89242", "#d8d8d2", "#f2e3ce",
        ):
            self.assertIn(hex_tok, themes, f"Canonical hex token {hex_tok} missing from themes.js")

    def test_zero_hardcoded_passwords_and_lf_only(self) -> None:
        pw_re = re.compile(r'(?i)(password|passwd|pin_hash|api_key)\s*[:=]\s*["\'][^"\']{3,}["\']')
        for p in UI_ROOT.rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts:
                raw = p.read_bytes()
                self.assertNotIn(b"\r", raw, f"CRLF found in {p}")
                txt = raw.decode("utf-8", errors="ignore")
                self.assertIsNone(pw_re.search(txt), f"Possible hardcoded secret in {p}")


class TestZenBrowserThemeSync(unittest.TestCase):
    @staticmethod
    def _load_mod():
        spec = importlib.util.spec_from_file_location("zen_theme_sync", UI_ROOT / "zen-theme-sync.py")
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_sync_enables_stylesheets_preserves_user_prefs_and_imports_css(self) -> None:
        mod = self._load_mod()
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            shell_toml = fake_home / ".config" / "juno" / "shell.toml"
            shell_toml.parent.mkdir(parents=True, exist_ok=True)
            shell_toml.write_text('[appearance]\ntheme = "sill"\n', encoding="utf-8")

            # Simulated Flatpak Zen profile with existing user.js & userChrome.css
            prof = fake_home / ".var" / "app" / "app.zen_browser.zen" / ".zen" / "abc123.default-release"
            (prof / "chrome").mkdir(parents=True, exist_ok=True)
            (prof / "prefs.js").write_text("// zen prefs\n", encoding="utf-8")
            (prof / "user.js").write_text(
                'user_pref("browser.compactmode.show", true);\n'
                'user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", false);\n',
                encoding="utf-8",
            )
            (prof / "chrome" / "userChrome.css").write_text(
                "/* user custom rule */\n#nav-bar { padding: 2px; }\n",
                encoding="utf-8",
            )

            # Dry-run writes nothing
            dry = mod.sync_zen_profiles(home_dir=fake_home, dry_run=True)
            self.assertEqual(dry["theme"], "sill")
            self.assertEqual(dry["profiles_found"], 1)
            self.assertFalse((prof / "chrome" / "juno-zen-theme.css").exists())

            # Real sync updates user.js, prepends @import, writes juno-zen-theme.css
            res = mod.sync_zen_profiles(home_dir=fake_home, dry_run=False)
            self.assertEqual(res["theme"], "sill")
            self.assertEqual(res["profiles_found"], 1)

            user_js = (prof / "user.js").read_text(encoding="utf-8")
            self.assertIn('user_pref("browser.compactmode.show", true);', user_js)
            self.assertIn('user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);', user_js)
            self.assertIn('user_pref("ui.systemUsesDarkTheme", 0);', user_js)
            self.assertIn('user_pref("browser.theme.toolbar-theme", 1);', user_js)
            self.assertNotIn("stylesheets\", false", user_js)

            user_chrome = (prof / "chrome" / "userChrome.css").read_text(encoding="utf-8")
            self.assertTrue(user_chrome.startswith('@import url("juno-zen-theme.css");'))
            self.assertIn("#nav-bar { padding: 2px; }", user_chrome)

            user_content = (prof / "chrome" / "userContent.css").read_text(encoding="utf-8")
            self.assertIn('@import url("juno-zen-content.css");', user_content)

            theme_css = (prof / "chrome" / "juno-zen-theme.css").read_text(encoding="utf-8")
            self.assertIn("color-scheme: light !important;", theme_css)
            self.assertIn("0.8px solid", theme_css)
            self.assertIn(".titlebar-buttonbox", theme_css)
            self.assertIn(".tabbrowser-tab[selected=\"true\"] .tab-label", theme_css)
            self.assertIn("ease-out", theme_css)

            # Switching from light (sill) to dark (cool) updates Gecko dark-mode prefs so sidebar text stays bright
            res2 = mod.sync_zen_profiles(theme_key="cool", home_dir=fake_home, dry_run=False)
            self.assertEqual(res2["theme"], "cool")
            self.assertTrue(res2["profiles"][0]["user_js_updated"])
            self.assertFalse(res2["profiles"][0]["user_chrome_import_added"])
            self.assertFalse(res2["profiles"][0]["user_content_import_added"])
            user_js2 = (prof / "user.js").read_text(encoding="utf-8")
            self.assertIn('user_pref("ui.systemUsesDarkTheme", 1);', user_js2)
            self.assertIn('user_pref("browser.theme.toolbar-theme", 0);', user_js2)
            theme_css2 = (prof / "chrome" / "juno-zen-theme.css").read_text(encoding="utf-8")
            self.assertIn("color-scheme: dark !important;", theme_css2)
            self.assertIn("#5a5fd6", theme_css2)
            self.assertIn("--lwt-tab-text: #e9ecff !important;", theme_css2)
            content_css2 = (prof / "chrome" / "juno-zen-content.css").read_text(encoding="utf-8")
            self.assertIn('url("about:newtab")', content_css2)
            self.assertIn("#0e1030", content_css2)

            # Re-running with the same dark theme is 100% idempotent on user.js & CSS imports
            res3 = mod.sync_zen_profiles(theme_key="cool", home_dir=fake_home, dry_run=False)
            self.assertFalse(res3["profiles"][0]["user_js_updated"])
            self.assertFalse(res3["profiles"][0]["user_chrome_import_added"])
            self.assertFalse(res3["profiles"][0]["user_content_import_added"])

    def test_all_10_juno_themes_render_valid_zen_css(self) -> None:
        mod = self._load_mod()
        self.assertEqual(set(mod.ZEN_THEMES.keys()), set(VALID_THEMES))
        for key in VALID_THEMES:
            css = mod.render_zen_theme_css(key)
            self.assertIn(f'--juno-theme-key: "{key}";', css)
            self.assertIn("0.8px solid", css)
            self.assertIn("--tab-selected-textcolor:", css)
            self.assertIn(".tabbrowser-tab .tab-close-button", css)
            self.assertNotIn("cubic-bezier", css)
            content_css = mod.render_zen_content_css(key)
            self.assertIn("about:blank", content_css)


class TestJunoTerminalAndFootSync(unittest.TestCase):
    @staticmethod
    def _load_foot_mod():
        spec = importlib.util.spec_from_file_location("foot_theme_sync", UI_ROOT / "foot-theme-sync.py")
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_commands_toml_guide_loader_and_cwd_formatting(self) -> None:
        from host.pty_backend import format_display_cwd, load_guide_commands

        with tempfile.TemporaryDirectory() as tmp:
            cmd_toml = Path(tmp) / "commands.toml"
            cmd_toml.write_text(
                'schema_version = 1\n'
                '[[commands]]\n'
                'id = "dev-git"\n'
                'trigger = "jn /dev git"\n'
                'category = "dev"\n'
                'description = "List local git repos"\n'
                '[[commands]]\n'
                'id = "custom-ping"\n'
                'trigger = "jn /ping"\n'
                'category = "custom"\n'
                'description = "Custom user command"\n',
                encoding="utf-8",
            )
            cmds = load_guide_commands(commands_toml=cmd_toml)
            triggers = [c["trigger"] for c in cmds]
            self.assertIn("jn /dev git", triggers)
            self.assertIn("jn /ping", triggers)
            self.assertIn("free -h", triggers)

        self.assertEqual(format_display_cwd("/home/owner", "/home/owner"), "~")
        self.assertEqual(format_display_cwd("/home/owner/Dev/juno_os", "/home/owner"), "~/Dev/juno_os")
        self.assertEqual(format_display_cwd("/etc/juno", "/home/owner"), "/etc/juno")

    def test_terminal_web_surface_and_10_theme_ansi_engine(self) -> None:
        term_html = (WEB_DIR / "terminal.html").read_text(encoding="utf-8")
        engine_js = (WEB_DIR / "shared" / "juno-term-engine.js").read_text(encoding="utf-8")
        self.assertNotIn("backdrop-filter:", term_html)
        self.assertNotIn("term-footer", term_html)
        self.assertIn(">Guide</button>", term_html)
        self.assertIn("JunoTermEngine", term_html)
        self.assertIn("copyClipboard", term_html)
        self.assertIn("requestPaste", term_html)
        for key in VALID_THEMES:
            self.assertRegex(engine_js, rf"\b{key}:\s*\[")

    def test_foot_theme_sync_all_10_themes_and_preserves_user_lines(self) -> None:
        mod = self._load_foot_mod()
        self.assertEqual(set(mod.FOOT_THEMES.keys()), set(VALID_THEMES))
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            foot_ini = fake_home / ".config" / "foot" / "foot.ini"
            foot_ini.parent.mkdir(parents=True, exist_ok=True)
            foot_ini.write_text("[scrollback]\nlines=5000\n", encoding="utf-8")

            dry = mod.sync_foot_config(theme_key="sill", home_dir=fake_home, dry_run=True)
            self.assertEqual(dry["theme"], "sill")
            self.assertNotIn("JUNO OS MANAGED THEME", foot_ini.read_text(encoding="utf-8"))

            res = mod.sync_foot_config(theme_key="sill", home_dir=fake_home, dry_run=False)
            self.assertEqual(res["theme"], "sill")
            txt = foot_ini.read_text(encoding="utf-8")
            self.assertIn("background=121c2c", txt)
            self.assertIn("foreground=eef3ff", txt)
            self.assertIn("lines=5000", txt)

            mod.sync_foot_config(theme_key="cool", home_dir=fake_home, dry_run=False)
            txt2 = foot_ini.read_text(encoding="utf-8")
            self.assertIn("background=0e1030", txt2)
            self.assertIn("lines=5000", txt2)
            self.assertEqual(txt2.count(mod.BEGIN_MARKER), 1)


class TestJunoTaskManagerAndFloatingChrome(unittest.TestCase):
    def test_floating_chrome_covers_all_10_themes(self) -> None:
        from host.floating_window import CHROME_THEMES, build_window_chrome_css

        self.assertEqual(set(CHROME_THEMES.keys()), set(VALID_THEMES))
        for key in VALID_THEMES:
            css = build_window_chrome_css(key)
            self.assertIn(".juno-win-frame", css)
            self.assertIn(".juno-win-controls", css)
            self.assertIn("button.juno-win-btn", css)
        term_css = build_window_chrome_css("sill", variant="terminal")
        self.assertIn("border-bottom: none;", term_css)
        self.assertIn("#121c2c", term_css)
        self.assertIn("min-height: 34px;", term_css)

    def test_end_task_protection_blocks_critical_and_foreign_processes(self) -> None:
        from host.system_monitor import is_protected_process

        self.assertTrue(is_protected_process(1, "systemd", 0, 1000, 5000))
        self.assertTrue(is_protected_process(412, "niri", 1000, 1000, 5000))
        self.assertTrue(is_protected_process(480, "pipewire", 1000, 1000, 5000))
        self.assertTrue(is_protected_process(510, "juno-shell-ui", 1000, 1000, 5000))
        self.assertTrue(is_protected_process(5000, "python3", 1000, 1000, 5000))
        self.assertTrue(is_protected_process(620, "python3", 0, 1000, 5000))
        self.assertFalse(is_protected_process(7777, "sleep", 1000, 1000, 5000))

    def test_startup_app_discovery_parses_niri_autostart_and_systemd(self) -> None:
        from host.system_monitor import read_startup_apps

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            niri_cfg = fake_home / ".config" / "niri" / "config.kdl"
            niri_cfg.parent.mkdir(parents=True, exist_ok=True)
            niri_cfg.write_text(
                '// comment\n'
                'spawn-at-startup "juno-session-autostart"\n'
                'spawn-at-startup "juno-shell-launch"\n',
                encoding="utf-8",
            )

            auto_dir = fake_home / ".config" / "autostart"
            auto_dir.mkdir(parents=True, exist_ok=True)
            (auto_dir / "demo.desktop").write_text(
                "[Desktop Entry]\nName=Demo Helper\nExec=/usr/bin/demo\n",
                encoding="utf-8",
            )

            wants = fake_home / ".config" / "systemd" / "user" / "default.target.wants"
            wants.mkdir(parents=True, exist_ok=True)
            (wants / "juno-bridge.service").write_text("", encoding="utf-8")

            apps = read_startup_apps(home_dir=fake_home)
            names = {(a["source"], a["name"]) for a in apps}
            self.assertIn(("niri", "juno-session-autostart"), names)
            self.assertIn(("niri", "juno-shell-launch"), names)
            self.assertIn(("autostart", "Demo Helper"), names)
            self.assertIn(("systemd-user", "juno-bridge.service"), names)

    def test_monitor_html_has_windows11_tabs_zero_backdrop_filter_and_zero_raf(self) -> None:
        mon = (WEB_DIR / "monitor.html").read_text(encoding="utf-8")
        self.assertNotIn("backdrop-filter:", mon)
        self.assertNotIn("requestAnimationFrame(", mon)
        for label in ("Processes", "Performance", "Startup Apps", "Services", "End task", "Memory"):
            self.assertIn(label, mon)


class TestAlarmsTimerAndNiriWindows(unittest.TestCase):
    def test_alarm_persistence_crud_snooze_and_due_evaluation(self) -> None:
        from datetime import datetime
        from host.alarms import (
            check_due_alarms,
            create_alarm,
            delete_alarm,
            dismiss_alarm,
            load_alarms,
            save_alarms,
            snooze_alarm,
            toggle_alarm,
        )

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "alarms.json"
            alarms: list[dict] = []
            alarms, a1 = create_alarm(alarms, "07:30", "Morning Standup", ["Mon", "Wed"])
            alarms, a2 = create_alarm(alarms, "21:15", "Wrap Up", [])
            save_alarms(alarms, p)

            loaded = load_alarms(p)
            self.assertEqual(len(loaded), 2)
            self.assertEqual(loaded[0]["time"], "07:30")
            self.assertEqual(loaded[0]["days"], ["Mon", "Wed"])

            # Monday 07:30 fires a1 once (second check in same minute does not double-fire)
            fired: set[str] = set()
            mon_730 = datetime(2026, 12, 28, 7, 30, 5)
            due, loaded = check_due_alarms(loaded, now_dt=mon_730, fired_keys=fired)
            self.assertEqual([d["id"] for d in due], [a1["id"]])
            due_again, loaded = check_due_alarms(loaded, now_dt=mon_730, fired_keys=fired)
            self.assertEqual(due_again, [])

            # Snooze a1 for 5 minutes -> fires at 07:35
            loaded = snooze_alarm(loaded, a1["id"], minutes=5, now_ts=mon_730.timestamp())
            due_snooze, loaded = check_due_alarms(
                loaded, now_dt=datetime(2026, 12, 28, 7, 35, 10), fired_keys=fired
            )
            self.assertEqual([d["id"] for d in due_snooze], [a1["id"]])

            # Dismiss one-shot alarm a2 disables it; toggle flips it back on; delete removes it
            loaded = dismiss_alarm(loaded, a2["id"])
            a2_state = next(x for x in loaded if x["id"] == a2["id"])
            self.assertFalse(a2_state["enabled"])
            loaded = toggle_alarm(loaded, a2["id"])
            a2_state = next(x for x in loaded if x["id"] == a2["id"])
            self.assertTrue(a2_state["enabled"])
            loaded = delete_alarm(loaded, a2["id"])
            self.assertEqual(len(loaded), 1)

    def test_drift_free_timer_math(self) -> None:
        from host.alarms import compute_timer_remaining_ms, format_timer_hms

        self.assertEqual(compute_timer_remaining_ms(10_000, 4_250), 5_750)
        self.assertEqual(compute_timer_remaining_ms(10_000, 12_500), 0)
        self.assertEqual(format_timer_hms(5 * 60 * 1000), "05:00")
        self.assertEqual(format_timer_hms(3661 * 1000), "01:01:01")
        self.assertEqual(format_timer_hms(0), "00:00")

    def test_niri_windows_json_parser_and_icon_mapping(self) -> None:
        import json
        from host.niri_windows import (
            parse_niri_windows_json,
            parse_niri_workspaces_json,
            resolve_target_window,
        )

        ws_sample = json.dumps(
            [
                {"id": 1, "idx": 1, "name": None, "output": "Virtual-1", "is_active": True, "is_focused": True},
                {"id": 7, "idx": 2, "name": "juno-minimized", "output": "Virtual-1", "is_active": False, "is_focused": False},
            ]
        )
        ws_list = parse_niri_workspaces_json(ws_sample)
        self.assertEqual(len(ws_list), 2)
        self.assertEqual(ws_list[1]["name"], "juno-minimized")

        sample = json.dumps(
            [
                {"id": 14, "pid": 4100, "title": "Juno Word — Draft", "app_id": "org.junoos.app", "is_focused": False, "is_floating": True, "layout": {"window_size": [1180, 690]}, "workspace_id": 1},
                {"id": 5, "pid": 4200, "title": "Terminal", "app_id": "org.junoos.terminal", "is_focused": True, "is_floating": True, "layout": {"window_size": [840, 520]}, "workspace_id": 1},
                {"id": 9, "pid": 4300, "title": "Task Manager", "app_id": "org.junoos.monitor", "is_focused": False, "workspace_id": 1},
                {"id": 11, "pid": 4400, "title": "Docs — Zen Browser", "app_id": "app.zen_browser.zen", "is_focused": True, "workspace_id": 7},
                {"id": 99, "pid": 4500, "title": "Juno Dock", "app_id": "org.junoos.shell.ui", "is_focused": False, "workspace_id": 1},
            ]
        )
        tabs = parse_niri_windows_json(sample, minimized_workspace_ids={7})
        self.assertEqual([t["id"] for t in tabs], [5, 9, 11, 14])
        self.assertEqual(tabs[0]["icon"], "terminal")
        self.assertTrue(tabs[0]["focused"])
        self.assertFalse(tabs[0]["minimized"])
        self.assertEqual(tabs[0]["windowSize"], [840, 520])
        self.assertEqual(tabs[1]["icon"], "activity")
        self.assertEqual(tabs[2]["icon"], "globe")
        self.assertEqual(tabs[2]["shortTitle"], "Docs")
        # Window on juno-minimized workspace is marked minimized=True and focused=False
        self.assertTrue(tabs[2]["minimized"])
        self.assertFalse(tabs[2]["focused"])
        self.assertEqual(tabs[3]["icon"], "file-text")

        # Target resolution supports integer ID, "focused", and "pid:<pid>"
        self.assertEqual(resolve_target_window(tabs, "focused")["id"], 5)
        self.assertEqual(resolve_target_window(tabs, "pid:4100")["id"], 14)
        self.assertEqual(resolve_target_window(tabs, 11)["id"], 11)


class TestRedTeamHardeningGuardrails(unittest.TestCase):
    def test_lockscreen_auth_ok_gate_and_preview_mode(self) -> None:
        from host.juno_lock_ui import can_close_lockscreen

        # unlockComplete is strictly forbidden unless _pam_worker set auth_ok=True
        self.assertFalse(can_close_lockscreen("unlockComplete", mode="lock", auth_ok=False))
        self.assertFalse(can_close_lockscreen("unlockComplete", mode="boot", auth_ok=False))
        self.assertTrue(can_close_lockscreen("unlockComplete", mode="lock", auth_ok=True))
        self.assertTrue(can_close_lockscreen("unlockComplete", mode="boot", auth_ok=True))

        # previewComplete is strictly forbidden in lock/boot modes even if forged from JS
        self.assertFalse(can_close_lockscreen("previewComplete", mode="lock", auth_ok=False))
        self.assertFalse(can_close_lockscreen("previewComplete", mode="boot", auth_ok=True))
        self.assertTrue(can_close_lockscreen("previewComplete", mode="preview", auth_ok=False))
        self.assertFalse(can_close_lockscreen("otherAction", mode="preview", auth_ok=True))

    def test_locked_ipc_rejects_all_commands_except_resume_desktop(self) -> None:
        from host.juno_shell_ui import is_ipc_allowed_while_locked

        for blocked in (
            "toggle-panel",
            "show-panel",
            "hide-panel",
            "open-settings",
            "toggle-search",
            "toggle-suite",
            "reload-config",
            "notify",
            "pause-desktop",
            "minimize-window",
            "restore-window",
            "toggle-maximize",
        ):
            self.assertFalse(
                is_ipc_allowed_while_locked(blocked, True),
                f"Expected {blocked} to be rejected while locked",
            )
            self.assertTrue(is_ipc_allowed_while_locked(blocked, False))
        self.assertTrue(is_ipc_allowed_while_locked("resume-desktop", True))

    def test_ipc_fails_closed_when_xdg_runtime_dir_unset(self) -> None:
        import os
        from unittest import mock
        from host.ipc import is_daemon_running, send_command, socket_path

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("XDG_RUNTIME_DIR", None)
            with self.assertRaises(RuntimeError):
                socket_path()
            self.assertFalse(is_daemon_running())
            ok, err = send_command("toggle-panel")
            self.assertFalse(ok)
            self.assertIn("XDG_RUNTIME_DIR", err)

        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": "relative/path"}, clear=False):
            with self.assertRaises(RuntimeError):
                socket_path()

        with tempfile.TemporaryDirectory() as tmp:
            abs_dir = str(Path(tmp).resolve())
            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": abs_dir}, clear=False):
                self.assertEqual(socket_path(), Path(abs_dir) / "juno-shell.sock")

    def test_pam_end_passes_zero_on_success_and_uses_clean_debian_services(self) -> None:
        from host.pam_auth import PAM_SUCCESS, _authenticate_with_libpam, _select_pam_services

        with tempfile.TemporaryDirectory() as tmp:
            pam_d = Path(tmp)
            (pam_d / "common-auth").write_text("auth required pam_unix.so\n", encoding="utf-8")
            (pam_d / "login").write_text("@include common-auth\n", encoding="utf-8")
            (pam_d / "passwd").write_text("@include common-password\n", encoding="utf-8")
            svcs = _select_pam_services(pam_d)
            self.assertEqual(svcs, [b"common-auth", b"login"])
            self.assertNotIn(b"passwd", svcs)
            self.assertNotIn(b"system-auth", svcs)

            class FakeLibc:
                def calloc(self, _n: int, _sz: int) -> int:
                    return 0

                def strdup(self, _s: bytes) -> int:
                    return 0

            class FakeLibPam:
                def __init__(self, auth_rc: int, acct_rc: int = 0) -> None:
                    self.auth_rc = auth_rc
                    self.acct_rc = acct_rc
                    self.started: list[bytes] = []
                    self.end_statuses: list[int] = []

                def pam_start(self, service: bytes, _user: bytes, _conv: object, handle_ptr: object) -> int:
                    import ctypes

                    self.started.append(service)
                    ctypes.cast(handle_ptr, ctypes.POINTER(ctypes.c_void_p))[0] = 0x1234
                    return PAM_SUCCESS

                def pam_authenticate(self, _handle: object, _flags: int) -> int:
                    return self.auth_rc

                def pam_acct_mgmt(self, _handle: object, _flags: int) -> int:
                    return self.acct_rc

                def pam_end(self, _handle: object, status: int) -> int:
                    self.end_statuses.append(status)
                    return PAM_SUCCESS

            pam_ok = FakeLibPam(auth_rc=0, acct_rc=0)
            ok, msg = _authenticate_with_libpam(pam_ok, FakeLibc(), "owner", "secret-pass", pam_d_dir=pam_d)
            self.assertTrue(ok)
            self.assertEqual(msg, "Unlocked")
            self.assertEqual(pam_ok.started, [b"common-auth"])
            self.assertEqual(pam_ok.end_statuses, [0])

            pam_fail = FakeLibPam(auth_rc=7, acct_rc=0)
            ok2, _ = _authenticate_with_libpam(pam_fail, FakeLibc(), "owner", "wrong-pass", pam_d_dir=pam_d)
            self.assertFalse(ok2)
            # Authoritative auth failure stops after first service and passes non-zero rc to pam_end
            self.assertEqual(pam_fail.started, [b"common-auth"])
            self.assertEqual(pam_fail.end_statuses, [7])

    def test_cmdline_process_protection_and_toctou_starttime_guard(self) -> None:
        import os
        import signal
        from unittest import mock
        from host.system_monitor import is_protected_process, terminate_process

        # Python wrappers whose /proc/<pid>/comm is truncated or "python3"
        self.assertTrue(
            is_protected_process(
                900,
                "python3",
                1000,
                1000,
                5000,
                cmdline=b"/usr/bin/python3\x00/home/owner/juno_os/juno-shell-ui/host/juno_shell_ui.py\x00",
            )
        )
        self.assertTrue(
            is_protected_process(
                901,
                "python3",
                1000,
                1000,
                5000,
                cmdline=b"/usr/bin/python3\x00/home/owner/juno_os/juno-shell-ui/host/juno_lock_ui.py\x00--lock\x00",
            )
        )
        self.assertTrue(
            is_protected_process(
                902,
                "bash",
                1000,
                1000,
                5000,
                cmdline=b"/usr/bin/bash\x00/usr/local/bin/juno-lock-ui\x00--lock\x00",
            )
        )
        # Newly protected Wayland/portal/polkit/idle/clipboard processes (including >15-char comm truncation)
        self.assertTrue(
            is_protected_process(
                903,
                "xdg-desktop-por",
                1000,
                1000,
                5000,
                cmdline=b"/usr/libexec/xdg-desktop-portal-gtk\x00",
            )
        )
        self.assertTrue(
            is_protected_process(
                904,
                "polkit-gnome-au",
                1000,
                1000,
                5000,
                cmdline=b"/usr/libexec/polkit-gnome-authentication-agent-1\x00",
            )
        )
        for critical in ("Xwayland", "swayidle", "wl-paste"):
            self.assertTrue(is_protected_process(905, critical, 1000, 1000, 5000))

        # Regular user python script remains terminable
        self.assertFalse(
            is_protected_process(
                950,
                "python3",
                1000,
                1000,
                5000,
                cmdline=b"/usr/bin/python3\x00/home/owner/scratch/demo.py\x00",
            )
        )

        # Fake /proc tree test for terminate_process cmdline refusal & TOCTOU starttime check
        my_uid = os.getuid() if hasattr(os, "getuid") else 1000

        def _write_fake_proc(root: Path, pid: int, comm: str, cmdline: bytes, starttime: int) -> Path:
            pdir = root / str(pid)
            pdir.mkdir(parents=True, exist_ok=True)
            (pdir / "comm").write_text(comm + "\n", encoding="utf-8")
            (pdir / "cmdline").write_bytes(cmdline)
            (pdir / "status").write_text(f"Name:\t{comm}\nUid:\t{my_uid}\t{my_uid}\t{my_uid}\t{my_uid}\n", encoding="utf-8")
            fields = ["S"] + ["0"] * 18 + [str(starttime), "0", "0"]
            (pdir / "stat").write_text(f"{pid} ({comm}) " + " ".join(fields) + "\n", encoding="utf-8")
            return pdir

        with tempfile.TemporaryDirectory() as tmp:
            proc_root = Path(tmp)
            _write_fake_proc(
                proc_root,
                4242,
                "python3",
                b"/usr/bin/python3\x00/opt/juno/host/juno_shell_ui.py\x00",
                123456,
            )
            with mock.patch("os.kill") as mk_kill:
                ok_prot, msg_prot = terminate_process(4242, proc_root=proc_root)
                self.assertFalse(ok_prot)
                self.assertIn("Protected", msg_prot)
                mk_kill.assert_not_called()

            _write_fake_proc(proc_root, 4343, "sleep", b"/usr/bin/sleep\x0060\x00", 222222)
            with mock.patch("os.kill") as mk_kill:
                ok_term, _ = terminate_process(4343, proc_root=proc_root)
                self.assertTrue(ok_term)
                mk_kill.assert_called_once_with(4343, signal.SIGTERM)

            # Simulate PID-reuse TOCTOU where starttime changes mid-inspection
            with mock.patch(
                "host.system_monitor._read_proc_starttime",
                side_effect=[222222, 999999],
            ), mock.patch("os.kill") as mk_kill:
                ok_race, msg_race = terminate_process(4343, proc_root=proc_root)
                self.assertFalse(ok_race)
                self.assertIn("changed", msg_race)
                mk_kill.assert_not_called()

    def test_portable_usb_hdd_auto_edition_and_runtime_hw_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            shell_toml = base / "shell.toml"
            boot_toml = base / "boot.toml"
            stale_etc_hw = base / "etc-hw.toml"
            runtime_hw = base / "runtime-hw.toml"

            save_shell_updates(
                {"theme": "sill", "edition": "auto"},
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )
            self.assertIn('active = "auto"', shell_toml.read_text(encoding="utf-8"))

            # Stale /etc/juno/hardware-profile.toml from Victus install
            stale_etc_hw.write_text(
                '[detected]\nprofile = "full_victus"\n[edition]\nname = "full_victus"\n',
                encoding="utf-8",
            )

            # Booted on 4 GB Celeron -> $XDG_RUNTIME_DIR/juno/hardware-profile.toml wins!
            runtime_hw.write_text(
                '[detected]\nprofile = "celeron_compact"\n[edition]\nname = "celeron_compact"\n',
                encoding="utf-8",
            )
            st_cel = load_shell_state(shell_toml, boot_toml, stale_etc_hw, hw_runtime_path=runtime_hw)
            self.assertEqual(st_cel.hardware_profile, "celeron_compact")
            self.assertEqual(st_cel.edition, "celeron_compact")
            self.assertTrue(st_cel.is_compact)

            # Moved USB HDD to VirtualBox -> picks virtualbox profile automatically
            runtime_hw.write_text(
                '[detected]\nprofile = "virtualbox"\n[edition]\nname = "celeron_compact"\n',
                encoding="utf-8",
            )
            st_vb = load_shell_state(shell_toml, boot_toml, stale_etc_hw, hw_runtime_path=runtime_hw)
            self.assertEqual(st_vb.hardware_profile, "virtualbox")
            self.assertTrue(st_vb.is_virtualbox)

            # Moved USB HDD back to HP Victus RTX 4050 -> picks full_victus automatically
            runtime_hw.write_text(
                '[detected]\nprofile = "full_victus"\n[edition]\nname = "full_victus"\n',
                encoding="utf-8",
            )
            st_fv = load_shell_state(shell_toml, boot_toml, stale_etc_hw, hw_runtime_path=runtime_hw)
            self.assertEqual(st_fv.hardware_profile, "full_victus")
            self.assertEqual(st_fv.edition, "full_victus")
            self.assertFalse(st_fv.is_compact)
            self.assertFalse(st_fv.is_virtualbox)

    def test_ld_preload_and_vm_flags_stripped_in_spawn_detached_and_pty(self) -> None:
        from unittest import mock
        from host.config import sanitize_child_env
        from host.pty_backend import build_pty_child_env
        from host import system_bridge

        polluted = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "WAYLAND_DISPLAY": "wayland-1",
            "XDG_RUNTIME_DIR": "/run/user/1000",
            "MOZ_ENABLE_WAYLAND": "1",
            "LD_PRELOAD": "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so.0",
            "LIBGL_ALWAYS_SOFTWARE": "1",
            "WEBKIT_DISABLE_DMABUF_RENDERER": "1",
            "WEBKIT_DISABLE_COMPOSITING_MODE": "1",
        }
        clean = sanitize_child_env(polluted)
        self.assertNotIn("LD_PRELOAD", clean)
        self.assertNotIn("LIBGL_ALWAYS_SOFTWARE", clean)
        self.assertNotIn("WEBKIT_DISABLE_DMABUF_RENDERER", clean)
        self.assertNotIn("WEBKIT_DISABLE_COMPOSITING_MODE", clean)
        self.assertEqual(clean["WAYLAND_DISPLAY"], "wayland-1")
        self.assertEqual(clean["MOZ_ENABLE_WAYLAND"], "1")

        pty_env = build_pty_child_env(polluted)
        self.assertNotIn("LD_PRELOAD", pty_env)
        self.assertNotIn("LIBGL_ALWAYS_SOFTWARE", pty_env)
        self.assertNotIn("WEBKIT_DISABLE_COMPOSITING_MODE", pty_env)
        self.assertEqual(pty_env["TERM"], "xterm-256color")

        class FakeProc:
            def __init__(self) -> None:
                self.exited = True

            def poll(self) -> int | None:
                return 0 if self.exited else None

            def wait(self) -> int:
                return 0

        captured_env: dict[str, str] = {}

        def _fake_popen(_argv, **kwargs):
            captured_env.update(kwargs.get("env", {}))
            return FakeProc()

        with mock.patch("shutil.which", return_value="/usr/local/bin/juno-browser"), mock.patch(
            "subprocess.Popen", side_effect=_fake_popen
        ):
            ok = system_bridge._spawn_detached(["juno-browser"], base_env=polluted)
            self.assertTrue(ok)
            self.assertNotIn("LD_PRELOAD", captured_env)
            self.assertNotIn("LIBGL_ALWAYS_SOFTWARE", captured_env)
            self.assertNotIn("WEBKIT_DISABLE_COMPOSITING_MODE", captured_env)
            system_bridge._reap_spawned_children()

        # Verify suspend_system locks session before systemctl suspend
        call_order: list[str] = []
        with mock.patch.object(
            system_bridge,
            "launch_app",
            side_effect=lambda app, arg="": (call_order.append(f"launch:{app}") or True, "ok"),
        ), mock.patch.object(
            system_bridge,
            "_run_quick",
            side_effect=lambda argv, timeout=1.5: (call_order.append(f"run:{argv[0]}:{argv[1]}") or True, ""),
        ), mock.patch("time.sleep"):
            self.assertTrue(system_bridge.suspend_system())
            self.assertEqual(call_order, ["launch:lock", "run:systemctl:suspend"])

    def test_pty_output_coalescer_batches_flood_chunks_into_16ms_frame(self) -> None:
        import base64
        from host.juno_terminal import PtyOutputCoalescer

        scheduled: list[tuple[int, object]] = []
        emitted: list[bytes] = []

        def _fake_timeout(ms: int, cb):
            scheduled.append((ms, cb))
            return len(scheduled)

        def _on_b64(b64: str) -> None:
            emitted.append(base64.b64decode(b64))

        coal = PtyOutputCoalescer(
            schedule_timeout=_fake_timeout,
            push_b64=_on_b64,
            interval_ms=16,
        )
        for i in range(40):
            coal.push(f"line-{i}\n".encode("utf-8"))

        # All 40 rapid chunks coalesce behind a single 16ms timer
        self.assertEqual(len(scheduled), 1)
        self.assertEqual(scheduled[0][0], 16)
        cb = scheduled[0][1]
        keep = cb()
        self.assertFalse(keep)
        self.assertEqual(len(emitted), 1)
        self.assertEqual(
            emitted[0],
            b"".join(f"line-{i}\n".encode("utf-8") for i in range(40)),
        )
        coal.close()


class TestP0P1UxContrastAndChromePolish(unittest.TestCase):
    def test_panel_margins_respect_all_dock_edges(self) -> None:
        from host.juno_shell_ui import compute_panel_margins

        m_bot = compute_panel_margins("original", "bottom")
        self.assertEqual((m_bot["top"], m_bot["bottom"], m_bot["right"]), (18, 84, 18))
        m_top = compute_panel_margins("original", "top")
        self.assertEqual((m_top["top"], m_top["bottom"], m_top["right"]), (84, 18, 18))
        m_right = compute_panel_margins("original", "right")
        self.assertEqual((m_right["top"], m_right["bottom"], m_right["right"]), (18, 18, 84))
        m_tc_top = compute_panel_margins("top_center", "top")
        self.assertEqual(m_tc_top["top"], 84)

    def test_overlay_keyboard_exclusive_blur_dismiss_and_alarm_queue(self) -> None:
        shell_py = (UI_ROOT / "host" / "juno_shell_ui.py").read_text(encoding="utf-8")
        self.assertIn("LayerShell.KeyboardMode.EXCLUSIVE", shell_py)
        self.assertIn("LayerShell.KeyboardMode.NONE", shell_py)
        self.assertIn("notify::is-active", shell_py)
        self.assertIn("pending_alarms", shell_py)
        self.assertIn("__junoSetTimerCue", shell_py)

    def test_control_panel_input_stability_video_input_timer_alarm_and_microtext(self) -> None:
        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        self.assertIn("function patchLiveNodes()", cp)
        self.assertIn("function isEditingInput()", cp)
        self.assertIn("draggingSlider", cp)
        self.assertIn('id="inpVideoPath"', cp)
        self.assertIn("formatAlarmMeta", cp)
        self.assertIn("action: 'timerCue'", cp)
        self.assertIn("startDisabled ? ' disabled' : ''", cp)
        self.assertNotIn("backdrop-filter:", cp)
        # Weather & battery micro-text >= 9.5px
        self.assertNotIn("font-size: 7.5px", cp)
        self.assertNotIn("font-size: 8px", cp)
        self.assertNotIn("font-size: 8.5px", cp)

    def test_spotlight_and_dock_polish(self) -> None:
        spot = (WEB_DIR / "spotlight.html").read_text(encoding="utf-8")
        self.assertIn("window.addEventListener('keydown'", spot)
        self.assertIn("No matching apps, commands, or files", spot)
        self.assertIn("scrollIntoView", spot)
        self.assertNotIn("backdrop-filter:", spot)

        dock = (WEB_DIR / "dock.html").read_text(encoding="utf-8")
        self.assertIn("position: absolute;", dock)
        self.assertIn("window.__junoSetTimerCue", dock)
        self.assertIn("dockTimerCue", dock)
        self.assertIn("body.dock-vertical .tray-clock", dock)
        self.assertNotIn("backdrop-filter:", dock)

    def test_terminal_monitor_lock_themes_and_rules_polish(self) -> None:
        eng = (WEB_DIR / "shared" / "juno-term-engine.js").read_text(encoding="utf-8")
        self.assertIn("bg = tmp || 'var(--term-ink)'", eng)
        self.assertNotIn("bg = tmp || 'var(--text)'", eng)

        term = (WEB_DIR / "terminal.html").read_text(encoding="utf-8")
        self.assertIn("hasActiveSelection()", term)
        self.assertIn("renderDeferredForSelection", term)
        self.assertIn("window.addEventListener('keydown'", term)
        self.assertIn("ev.shiftKey", term)

        themes = (WEB_DIR / "shared" / "themes.js").read_text(encoding="utf-8")
        self.assertIn("r.setProperty('color-scheme', t.light ? 'light' : 'dark')", themes)

        lock = (WEB_DIR / "lock.html").read_text(encoding="utf-8")
        self.assertIn("color: var(--brand-ink, #ffffff);", lock)
        self.assertIn(".unlocked-banner.light-theme", lock)
        self.assertIn("document.activeElement !== pwInput", lock)

        mon = (WEB_DIR / "monitor.html").read_text(encoding="utf-8")
        self.assertIn("updateSortHeaders", mon)
        self.assertIn("▲", mon)
        self.assertIn("▼", mon)
        mon_py = (UI_ROOT / "host" / "juno_monitor.py").read_text(encoding="utf-8")
        self.assertNotIn("⚡", mon_py)

        rules = (UI_ROOT.parent / "rules.md").read_text(encoding="utf-8")
        self.assertIn("#c2d3e6 / #d9e5f2 / #eef4fa", rules)


class TestDeviferWorkbenchAndSanitization(unittest.TestCase):
    def test_devifer_backend_discovers_repos_persists_notes_and_blocks_traversal(self) -> None:
        import os
        from unittest import mock
        from host.config import sanitize_child_env
        from host.devifer_backend import (
            inspect_apg_redacted,
            list_project_files,
            load_devifer_store,
            save_devifer_store,
        )

        # GSK_RENDERER must also be stripped from child environments so bash/devifer never get stale gl overrides
        clean = sanitize_child_env(
            {
                "PATH": "/usr/bin",
                "GSK_RENDERER": "gl",
                "LD_PRELOAD": "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so.0",
                "LIBGL_ALWAYS_SOFTWARE": "1",
                "WEBKIT_DISABLE_COMPOSITING_MODE": "1",
            }
        )
        self.assertNotIn("GSK_RENDERER", clean)
        self.assertNotIn("LD_PRELOAD", clean)

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            repo = fake_home / "juno_os"
            (repo / ".git").mkdir(parents=True)
            (repo / ".git" / "HEAD").write_text("ref: refs/heads/phase-4-liquid-glass-ui\n", encoding="utf-8")
            (repo / ".git" / "config").write_text(
                '[remote "origin"]\n\turl = git@github.com:Lumfel/juno_os.git\n',
                encoding="utf-8",
            )
            (repo / "README.md").write_text("# Juno OS\n", encoding="utf-8")
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")

            notes_toml = fake_home / ".local" / "share" / "juno" / "devifer" / "notes.toml"
            cmds_toml = fake_home / ".config" / "juno" / "commands.toml"
            store = load_devifer_store(notes_path=notes_toml, commands_path=cmds_toml, home_dir=fake_home)
            self.assertEqual(len(store["projects"]), 1)
            proj = store["projects"][0]
            self.assertEqual(proj["name"], "juno_os")
            self.assertEqual(proj["branch"], "phase-4-liquid-glass-ui")
            self.assertEqual(proj["git_remote"], "https://github.com/Lumfel/juno_os")

            # Add note & persist atomically -> reload
            store["notes"].append(
                {
                    "id": "note-demo",
                    "project_id": proj["id"],
                    "project_path": proj["path"],
                    "title": "Verify Devifer Live",
                    "body": "Confirm 3-pane Liquid Glass renders in VM",
                    "tags": ["phase4"],
                    "priority": "high",
                    "status": "active",
                    "pinned": True,
                    "show_in_boot_takeover": True,
                    "editor_override": "",
                    "created_at": "2026-12-29T00:00:00Z",
                    "updated_at": "2026-12-29T00:00:00Z",
                    "deadline_at": "2026-12-31T18:00:00Z",
                    "reminder_at": "",
                    "notify_lead_minutes": [1440, 60],
                    "notified_offsets": [],
                }
            )
            save_devifer_store(store, notes_path=notes_toml)
            reloaded = load_devifer_store(notes_path=notes_toml, commands_path=cmds_toml, home_dir=fake_home)
            self.assertEqual(len(reloaded["notes"]), 1)
            self.assertEqual(reloaded["notes"][0]["title"], "Verify Devifer Live")

            # Directory traversal outside project root safely clamps back to root
            trav = list_project_files(proj["path"], "../../etc")
            self.assertTrue(trav["ok"])
            self.assertEqual(trav["subpath"], "")
            names = [e["name"] for e in trav["entries"]]
            self.assertIn("README.md", names)
            self.assertIn("src", names)

            # Secret redaction in jn /apg inspector
            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaSy-SUPER-SECRET-9876"}, clear=False):
                apg = inspect_apg_redacted(["GEMINI_API_KEY"])
                self.assertEqual(apg[0]["status"], "configured")
                self.assertNotIn("SUPER-SECRET", apg[0]["masked"])
                self.assertIn("9876", apg[0]["masked"])

    def test_devifer_html_has_3_panes_zero_backdrop_filter_and_zero_raf(self) -> None:
        html = (WEB_DIR / "devifer.html").read_text(encoding="utf-8")
        self.assertNotIn("backdrop-filter:", html)
        self.assertNotIn("requestAnimationFrame(", html)
        for token in ("Dev Notes", "Open With", "Recently Saved", "Recently Opened", "All Project Folders", "junoClamPearlSvg"):
            self.assertIn(token, html)


class Test24hCycleAndOpticalRefraction(unittest.TestCase):
    def test_24h_cycle_samples_all_10_themes_smoothly_with_wraparound(self) -> None:
        from host.optics import CYCLE_24H_STOPS, sample_24h_cycle

        # All 10 official Juno themes appear in the circadian schedule
        scheduled_ids = {s["id"] for s in CYCLE_24H_STOPS}
        self.assertEqual(scheduled_ids, set(VALID_THEMES))

        # Key stops: midnight mirage (dark), 09:30 sill (light), 12:12 high noon sill (light),
        # 14:30 paris rain (dark), 17:00 golden (dark), 22:30 cool (dark)
        s_mid = sample_24h_cycle(0.0)
        self.assertEqual(s_mid["dominantId"], "mirage")
        self.assertFalse(s_mid["isLight"])
        self.assertAlmostEqual(sum(s_mid["fxWeights"].values()), 1.0, places=3)

        s_morn = sample_24h_cycle(9.5 * 60)
        self.assertEqual(s_morn["dominantId"], "sill")
        self.assertTrue(s_morn["isLight"])
        self.assertGreater(s_morn["avgLum"], 0.56)

        s_noon = sample_24h_cycle(12.2 * 60)
        self.assertEqual(s_noon["dominantId"], "sill")
        self.assertTrue(s_noon["isLight"])

        s_rain = sample_24h_cycle(14.5 * 60)
        self.assertEqual(s_rain["dominantId"], "paris")
        self.assertFalse(s_rain["isLight"])
        self.assertAlmostEqual(s_rain["fxWeights"].get("rain", 0.0), 1.0, places=3)

        s_gold = sample_24h_cycle(17.0 * 60)
        self.assertEqual(s_gold["dominantId"], "golden")
        self.assertFalse(s_gold["isLight"])

        s_late = sample_24h_cycle(22.5 * 60)
        self.assertEqual(s_late["dominantId"], "cool")
        self.assertFalse(s_late["isLight"])

        # Mid-transition crossfade sums strictly to 1.0 and wraps cleanly across 23:55 -> 00:05
        s_blend = sample_24h_cycle(10.75 * 60)
        self.assertAlmostEqual(sum(s_blend["fxWeights"].values()), 1.0, places=3)
        s_wrap = sample_24h_cycle(23.75 * 60)
        self.assertIn(s_wrap["currId"], ("cool",))
        self.assertEqual(s_wrap["nextId"], "mirage")
        self.assertAlmostEqual(sum(s_wrap["fxWeights"].values()), 1.0, places=3)

    def test_optical_payload_sanitization_and_shell_toml_persistence(self) -> None:
        from host.optics import (
            MAX_OPTICAL_DATAURL_BYTES,
            build_default_optical_payload,
            sanitize_optical_payload,
        )

        # Clamps out-of-range coordinates, RGB, luminance & rejects oversized / non-image dataUrls
        bad = {
            "source": "photo",
            "lightX": 9.5,
            "lightY": -2.0,
            "lightRgb": [300, -10, 128.4],
            "avgLum": 1.8,
            "dataUrl": "data:text/html;base64,PHNjcmlwdD4=",
        }
        clean = sanitize_optical_payload(bad, fallback_theme="cool")
        self.assertEqual(clean["lightX"], 1.0)
        self.assertEqual(clean["lightY"], 0.0)
        self.assertEqual(clean["lightRgb"], [255, 0, 128])
        self.assertEqual(clean["avgLum"], 1.0)
        self.assertEqual(clean["dataUrl"], "")

        oversized = {"dataUrl": "data:image/jpeg;base64," + ("A" * (MAX_OPTICAL_DATAURL_BYTES + 100))}
        self.assertEqual(sanitize_optical_payload(oversized)["dataUrl"], "")

        valid_img = "data:image/jpeg;base64,/9j/4AAQSkZJRg=="
        ok_pay = sanitize_optical_payload({"source": "photo", "dataUrl": valid_img, "avgLum": 0.42})
        self.assertEqual(ok_pay["dataUrl"], valid_img)
        self.assertFalse(ok_pay["isLight"])

        # Default payload for cycle_24h produces valid light source & hex palette
        p24 = build_default_optical_payload("sill", wallpaper_mode="cycle_24h", minutes=10.0 * 60)
        self.assertEqual(p24["source"], "cycle_24h")
        self.assertTrue(p24["isLight"])

        # Round-trip [wallpaper] mode="cycle_24h" and [optics] sliders through shell.toml
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            shell_toml = base / "shell.toml"
            boot_toml = base / "boot.toml"
            hw_victus = base / "hw-victus.toml"
            hw_celeron = base / "hw-celeron.toml"
            hw_victus.write_text('[detected]\nprofile = "full_victus"\n', encoding="utf-8")
            hw_celeron.write_text('[detected]\nprofile = "celeron_compact"\n', encoding="utf-8")

            save_shell_updates(
                {
                    "wallpaperMode": "cycle_24h",
                    "refractionEnabled": True,
                    "refractionStrength": 92,
                    "prismFringe": 44,
                    "causticRim": 65,
                },
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )
            st_v = load_shell_state(shell_toml, boot_toml, hw_victus)
            self.assertEqual(st_v.wallpaper_mode, "cycle_24h")
            self.assertTrue(st_v.refraction_enabled)
            self.assertEqual(st_v.refraction_strength, 92)
            self.assertEqual(st_v.prism_fringe, 44)
            self.assertEqual(st_v.caustic_rim, 65)
            fe_v = st_v.to_frontend_dict()
            self.assertEqual(fe_v["wallpaperMode"], "cycle_24h")
            self.assertTrue(fe_v["refractionEnabled"])

            # Strict Celeron Compact exclusion: refraction and Glass Dynamic blur are ALWAYS disabled on celeron_compact
            empty_shell_toml = base / "shell-default-celeron.toml"
            st_c_default = load_shell_state(empty_shell_toml, boot_toml, hw_celeron)
            self.assertTrue(st_c_default.is_compact)
            self.assertFalse(st_c_default.to_frontend_dict()["refractionEnabled"])

            st_c_forced_off = load_shell_state(shell_toml, boot_toml, hw_celeron)
            self.assertTrue(st_c_forced_off.is_compact)
            self.assertFalse(st_c_forced_off.to_frontend_dict()["refractionEnabled"])

            # Selecting `glass_dynamic` + `glass_blur` persists & clamps cleanly on full_victus / virtualbox
            # and strictly disables blur & refraction on celeron_compact
            save_shell_updates(
                {"theme": "glass_dynamic", "refractionEnabled": True, "glassBlur": 22},
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )
            raw_after = shell_toml.read_text(encoding="utf-8")
            self.assertIn('theme = "glass_dynamic"', raw_after)
            self.assertIn("glass_blur = 22", raw_after)

            st_v_gd = load_shell_state(shell_toml, boot_toml, hw_victus)
            self.assertEqual(st_v_gd.theme, "glass_dynamic")
            self.assertEqual(st_v_gd.glass_blur, 22)
            self.assertEqual(st_v_gd.to_frontend_dict()["glassBlur"], 22)
            self.assertTrue(st_v_gd.to_frontend_dict()["isGlassDynamic"])
            self.assertTrue(st_v_gd.to_frontend_dict()["refractionEnabled"])

            # Clamping bounds: < 0 clamps to 0, > 28 clamps to 28, default when unset is 14
            self.assertEqual(load_shell_state(empty_shell_toml, boot_toml, hw_victus).glass_blur, 14)
            save_shell_updates(
                {"glassBlur": 99},
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )
            self.assertEqual(load_shell_state(shell_toml, boot_toml, hw_victus).glass_blur, 28)
            save_shell_updates(
                {"glassBlur": -5},
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )
            self.assertEqual(load_shell_state(shell_toml, boot_toml, hw_victus).glass_blur, 0)
            save_shell_updates(
                {"glassBlur": 18},
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )

            hw_vbox = base / "hw-vbox.toml"
            hw_vbox.write_text('[detected]\nprofile = "virtualbox"\n', encoding="utf-8")
            st_vb_gd = load_shell_state(shell_toml, boot_toml, hw_vbox)
            self.assertEqual(st_vb_gd.theme, "glass_dynamic")
            self.assertEqual(st_vb_gd.glass_blur, 18)
            self.assertTrue(st_vb_gd.to_frontend_dict()["isGlassDynamic"])

            st_c_gd = load_shell_state(shell_toml, boot_toml, hw_celeron)
            self.assertTrue(st_c_gd.is_compact)
            self.assertEqual(st_c_gd.theme, "sill")
            self.assertEqual(st_c_gd.glass_blur, 0)
            self.assertEqual(st_c_gd.to_frontend_dict()["glassBlur"], 0)
            self.assertFalse(st_c_gd.to_frontend_dict()["isGlassDynamic"])
            self.assertFalse(st_c_gd.to_frontend_dict()["refractionEnabled"])
            # All 10 canonical Juno themes remain untouched
            self.assertEqual(len(VALID_THEMES), 10)
            self.assertNotIn("glass_dynamic", VALID_THEMES)

    def test_optics_js_and_surfaces_have_zero_backdrop_filter_zero_raf_and_zero_bundled_paintings(self) -> None:
        optics_js = (WEB_DIR / "shared" / "optics.js").read_text(encoding="utf-8")
        self.assertNotIn("backdrop-filter:", optics_js)
        self.assertNotIn("requestAnimationFrame(", optics_js)
        self.assertNotIn("data:image/jpeg;base64,", optics_js)
        self.assertNotIn("coral_sunset", optics_js)
        self.assertNotIn("aurora_sea", optics_js)
        self.assertIn("getPanelField", optics_js)
        self.assertIn("analyzeLightSource", optics_js)
        self.assertIn("junoRenderOpticalPanel", optics_js)

        for fname in ("dock.html", "control-panel.html", "spotlight.html"):
            txt = (WEB_DIR / fname).read_text(encoding="utf-8")
            self.assertIn("shared/optics.js", txt, f"Missing optics.js include in {fname}")
            self.assertIn("refract-bg", txt, f"Missing .refract-bg canvas in {fname}")
            self.assertIn("__junoSyncOptics", txt, f"Missing __junoSyncOptics in {fname}")
            self.assertNotIn("backdrop-filter:", txt, f"backdrop-filter found in {fname}")

        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        self.assertIn("24h Cycle", cp)
        self.assertIn('class="set-sec-head">Glass</div>', cp)
        self.assertIn("Edge glow", cp)
        self.assertIn("Rim light", cp)

        desk = (WEB_DIR / "desktop.html").read_text(encoding="utf-8")
        self.assertIn("cycle_24h", desk)
        self.assertIn("opticalSnapshot", desk)
        self.assertIn("junoSample24hCycle", desk)

    def test_settings_redesign_uses_minimal_hairline_rows_switches_segments_and_zero_pill_clutter(self) -> None:
        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        # Grouped hairline layout primitives & General Settings sections
        for tok in (
            'class="set-sec-head">Power Management</div>',
            'class="set-sec-head">Display</div>',
            'class="set-sec-head">System</div>',
            'class="set-group"',
            'class="set-row-item"',
            'class="juno-switch',
            'class="juno-seg',
            'renderJunoDropdown(',
            'class="set-action-bar"',
            'id="btnGenLock"',
            'id="btnGenSuspend"',
            'id="btnGenReboot"',
            'id="btnGenShutdown"',
        ):
            self.assertIn(tok, cp, f"Missing redesigned Settings element: {tok}")

        # Zero pill-btn clutter and zero native <select> popups anywhere inside renderSettingsTab()
        start = cp.index("function renderSettingsTab()")
        end = cp.index("function renderTakeover()")
        settings_fn = cp[start:end]
        self.assertNotIn("pill-btn", settings_fn)
        self.assertNotIn("set-card", settings_fn)
        self.assertNotIn("<select", cp)

    def test_battery_ring_clean_timer_unclipped_in_dom_dropdowns_and_minimize_ipc(self) -> None:
        from unittest import mock
        from host import niri_windows

        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        # 1. Battery ring shows ONLY clean centered percentage (zero lightning bolt, zero redundant labels)
        self.assertNotIn('<div class="g-power-lbl">BATTERY</div>', cp)
        self.assertNotIn('id="gPowerStatus"', cp)
        self.assertNotIn('id="gPowerBolt"', cp)
        self.assertIn('id="gPowerPct"', cp)

        # 1b. Glass Dynamic UI, Blur slider (0..28px), Celeron Compact gating, filename ellipsis,
        # overlay clock dimming, Apps Pop-out auto-contrast, mediaPickerModal solid surface, and 48px lock logo
        self.assertIn('data-t="glass_dynamic"', cp)
        self.assertIn("Glass Dynamic", cp)
        self.assertIn("Off in Compact", cp)
        self.assertIn('id="slOptBlur"', cp)
        self.assertIn('min="0" max="28"', cp)
        self.assertIn("media-picker-open", cp)
        self.assertIn("rgba(242, 246, 252, 0.97)", cp)
        self.assertIn("rgba(14, 18, 34, 0.97)", cp)
        self.assertIn("text-overflow: ellipsis;", cp)
        self.assertIn("white-space: nowrap;", cp)

        themes_js = (WEB_DIR / "shared" / "themes.js").read_text(encoding="utf-8")
        self.assertIn("junoApplyGlassDynamic", themes_js)
        self.assertIn("glass_dynamic", themes_js)

        optics_js = (WEB_DIR / "shared" / "optics.js").read_text(encoding="utf-8")
        self.assertIn("gaussianLikeBlurRgba", optics_js)
        self.assertIn("junoRegionForAppsPopover", optics_js)
        self.assertIn("onRegionLuminance", optics_js)

        glass_css = (WEB_DIR / "shared" / "glass.css").read_text(encoding="utf-8")
        self.assertIn("body.theme-glass-dynamic", glass_css)

        apps_html = (WEB_DIR / "apps-popover.html").read_text(encoding="utf-8")
        self.assertIn("shared/optics.js", apps_html)
        self.assertIn("appsOpticsCanvas", apps_html)
        self.assertIn("junoApplyWallpaperContrast", apps_html)
        self.assertIn("junoApplyGlassDynamic", apps_html)
        self.assertNotIn("backdrop-filter:", apps_html)

        desk_html = (WEB_DIR / "desktop.html").read_text(encoding="utf-8")
        self.assertIn("__junoSetClockOverlayDim", desk_html)
        self.assertIn("overlay-dim", desk_html)

        shell_py = (UI_ROOT / "host" / "juno_shell_ui.py").read_text(encoding="utf-8")
        self.assertIn('("dock", "panel", "search", "apps")', shell_py)
        self.assertIn("_sync_desktop_clock_dim", shell_py)

        lock_html = (WEB_DIR / "lock.html").read_text(encoding="utf-8")
        self.assertIn("window.junoClamPearlSvg(48)", lock_html)
        # 2. Timer presets + Start/Reset grid rows prevent bottom clipping; live countdown helpers exist
        self.assertIn('class="timer-presets"', cp)
        self.assertIn("function computeAlarmRemainingMs(", cp)
        self.assertIn("function formatRemainingShort(", cp)
        self.assertIn("function scheduleReminderRefresh(", cp)
        self.assertIn('id="cpAlarmChip"', cp)
        self.assertIn('id="clockLiveLine"', cp)
        # 3. Reusable shared in-DOM Liquid Glass dropdown portal + interaction-guarded blur debounce
        self.assertIn("shared/dropdown.js", cp)
        self.assertIn("function renderJunoDropdown(", cp)
        self.assertIn("function bindJunoDropdown(", cp)
        self.assertIn("action: 'panelInteract'", cp)
        dd_js = (WEB_DIR / "shared" / "dropdown.js").read_text(encoding="utf-8")
        self.assertIn("junoDropdownPortal", dd_js)
        self.assertIn("role", dd_js)
        self.assertIn("listbox", dd_js)
        self.assertIn('role="option"', dd_js)
        self.assertIn("ev.stopPropagation()", dd_js)
        # Zero native <select tags anywhere across all of juno-shell-ui/web/
        for web_file in WEB_DIR.rglob("*.*"):
            wtxt = web_file.read_text(encoding="utf-8")
            self.assertNotIn("<select", wtxt.lower(), f"Native <select> tag remaining in {web_file}")

        shell_py = (UI_ROOT / "host" / "juno_shell_ui.py").read_text(encoding="utf-8")
        self.assertIn("GLib.timeout_add(220, _confirm_blur_dismiss)", shell_py)
        self.assertIn("panel_last_interaction_ts", shell_py)
        self.assertIn("window.csd", shell_py)
        self.assertIn("outline: none;", shell_py)
        self.assertIn("STYLE_PROVIDER_PRIORITY_USER", shell_py)

        # 3b. Crisp 0.8px hairline border only (zero inset rim glow, zero milky whiteBoost/half-res SDF corner halo, unclipped shadow padding)
        themes_js = (WEB_DIR / "shared" / "themes.js").read_text(encoding="utf-8")
        self.assertIn("rgba(16, 32, 51, 0.14)", themes_js)
        self.assertIn("rgba(255, 255, 255, 0.22)", themes_js)
        self.assertIn("--panel-hairline", themes_js)
        optics_js = (WEB_DIR / "shared" / "optics.js").read_text(encoding="utf-8")
        self.assertNotIn("whiteBoost", optics_js)
        self.assertNotIn("maskArr[idx] = 0", optics_js)
        for surf in ("shared/glass.css", "control-panel.html", "spotlight.html", "apps-popover.html", "dock.html"):
            stxt = (WEB_DIR / surf).read_text(encoding="utf-8")
            self.assertNotIn("inset 0 1px 0", stxt, f"Inset rim glow found in {surf}")
        for overlay_html in ("control-panel.html", "spotlight.html", "apps-popover.html"):
            otxt = (WEB_DIR / overlay_html).read_text(encoding="utf-8")
            self.assertIn("padding: 18px 22px 26px;", otxt)
            self.assertIn("0.8px solid var(--panel-hairline)", otxt)

        # 4 & 5. IPC wire commands for minimize-to-tab, restore, and maximize/restore
        self.assertEqual(
            parse_ipc_line("minimize-window pid:1234"),
            ("minimize-window", {"target": "pid:1234"}),
        )
        self.assertEqual(
            parse_ipc_line("restore-window 42"),
            ("restore-window", {"target": "42"}),
        )
        self.assertEqual(
            parse_ipc_line("toggle-maximize"),
            ("toggle-maximize", {"target": "focused"}),
        )

        # Verify minimize_niri_window -> restore_niri_window & niri v25.02 floating toggle_maximize fallback
        fake_ws = [
            {"id": 1, "idx": 1, "name": None, "output": "Virtual-1", "is_active": True, "is_focused": True},
            {"id": 8, "idx": 2, "name": "juno-minimized", "output": "Virtual-1", "is_active": False, "is_focused": False},
        ]
        fake_wins = [
            {
                "id": 21,
                "pid": 7788,
                "appId": "org.junoos.terminal",
                "title": "Terminal",
                "shortTitle": "Terminal",
                "icon": "terminal",
                "focused": True,
                "minimized": False,
                "isFloating": True,
                "windowSize": [840, 520],
                "workspaceId": 1,
            }
        ]
        dispatched: list[list[str]] = []

        def _fake_action(args: list[str], timeout: float = 0.8) -> bool:
            dispatched.append(args)
            if args and args[0] == "maximize-window-to-edges":
                return False  # Simulate niri v25.02 without maximize-window-to-edges
            return True

        tracked_min: dict[int, object] = {}
        tracked_max: dict[int, tuple[int, int]] = {}
        with mock.patch.object(niri_windows, "query_niri_workspaces", return_value=fake_ws), mock.patch.object(
            niri_windows, "query_niri_windows", return_value=fake_wins
        ), mock.patch.object(niri_windows, "_run_niri_action", side_effect=_fake_action), mock.patch.object(
            niri_windows, "focus_niri_window", return_value=True
        ):
            self.assertTrue(niri_windows.minimize_niri_window("pid:7788", tracked_min))
            self.assertIn(21, tracked_min)
            self.assertIn(
                ["move-window-to-workspace", "--window-id", "21", "--focus", "false", "juno-minimized"],
                dispatched,
            )

            # If move-window-to-workspace fails during restore, window MUST stay in tracked_min and NOT focus
            with mock.patch.object(niri_windows, "_run_niri_action", return_value=False), mock.patch.object(
                niri_windows, "focus_niri_window"
            ) as mk_focus_fail:
                self.assertFalse(niri_windows.restore_niri_window(21, tracked_min))
                self.assertIn(21, tracked_min)
                mk_focus_fail.assert_not_called()

            self.assertTrue(niri_windows.restore_niri_window(21, tracked_min))
            self.assertNotIn(21, tracked_min)
            self.assertIn(
                ["move-window-to-workspace", "--window-id", "21", "--focus", "false", "1"],
                dispatched,
            )

            # First toggle_maximize saves (840, 520) and tiles+maximizes column above dock
            self.assertTrue(niri_windows.toggle_maximize_niri_window("pid:7788", tracked_max))
            self.assertEqual(tracked_max[21], (840, 520))
            self.assertIn(["move-window-to-tiling", "--id", "21"], dispatched)
            self.assertIn(["maximize-column"], dispatched)

            # Second toggle_maximize restores floating (840, 520) centered
            self.assertTrue(niri_windows.toggle_maximize_niri_window("pid:7788", tracked_max))
            self.assertNotIn(21, tracked_max)
            self.assertIn(["move-window-to-floating", "--id", "21"], dispatched)
            self.assertIn(["set-window-width", "--id", "21", "840"], dispatched)
            self.assertIn(["set-window-height", "--id", "21", "520"], dispatched)
            self.assertIn(["center-window", "--id", "21"], dispatched)


class TestVirtualBoxVsNativeAppAndPortalEnvironment(unittest.TestCase):
    def test_virtualbox_vs_native_child_app_and_portal_env_propagation(self) -> None:
        from unittest import mock
        from host.config import build_child_app_env
        from host import system_bridge

        base_shell_env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "WAYLAND_DISPLAY": "wayland-1",
            "XDG_RUNTIME_DIR": "/run/user/1000",
            "LD_PRELOAD": "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so.0",
            "WEBKIT_DISABLE_DMABUF_RENDERER": "1",
            "WEBKIT_DISABLE_COMPOSITING_MODE": "1",
        }

        with tempfile.TemporaryDirectory() as tmp:
            vbox_env_file = Path(tmp) / "vbox-hw.env"
            vbox_env_file.write_text(
                'JUNO_HARDWARE_PROFILE="virtualbox"\nJUNO_DEFAULT_EDITION="celeron_compact"\n',
                encoding="utf-8",
            )
            victus_env_file = Path(tmp) / "victus-hw.env"
            victus_env_file.write_text(
                'JUNO_HARDWARE_PROFILE="full_victus"\nJUNO_DEFAULT_EDITION="full_victus"\n',
                encoding="utf-8",
            )
            celeron_env_file = Path(tmp) / "celeron-hw.env"
            celeron_env_file.write_text(
                'JUNO_HARDWARE_PROFILE="celeron_compact"\nJUNO_DEFAULT_EDITION="celeron_compact"\n',
                encoding="utf-8",
            )

            # 1. VirtualBox child app environment (Nautilus / Home / GTK4 apps):
            # MUST export GSK_RENDERER=cairo, LIBGL_ALWAYS_SOFTWARE=1, GTK_A11Y=none, without LD_PRELOAD or WEBKIT_DISABLE_*
            vbox_child = build_child_app_env(base_shell_env, env_paths=[vbox_env_file])
            self.assertEqual(vbox_child["GSK_RENDERER"], "cairo")
            self.assertEqual(vbox_child["LIBGL_ALWAYS_SOFTWARE"], "1")
            self.assertEqual(vbox_child["GTK_A11Y"], "none")
            self.assertNotIn("LD_PRELOAD", vbox_child)
            self.assertNotIn("WEBKIT_DISABLE_DMABUF_RENDERER", vbox_child)
            self.assertNotIn("WEBKIT_DISABLE_COMPOSITING_MODE", vbox_child)

            # 2. Native hardware GPU profiles (`full_victus` & `celeron_compact`):
            # MUST export GSK_RENDERER=ngl, GTK_A11Y=none, and MUST NOT set LIBGL_ALWAYS_SOFTWARE
            polluted_from_vm = dict(base_shell_env, LIBGL_ALWAYS_SOFTWARE="1", GSK_RENDERER="cairo")
            for hw_file in (victus_env_file, celeron_env_file):
                native_child = build_child_app_env(polluted_from_vm, env_paths=[hw_file])
                self.assertEqual(native_child["GSK_RENDERER"], "ngl")
                self.assertEqual(native_child["GTK_A11Y"], "none")
                self.assertNotIn("LIBGL_ALWAYS_SOFTWARE", native_child)
                self.assertNotIn("LD_PRELOAD", native_child)

            # 3. Verify `_spawn_detached(["nautilus", ...])` forwards VirtualBox cairo+software GL env
            class FakeProc:
                def poll(self) -> int | None:
                    return 0

                def wait(self) -> int:
                    return 0

            spawned_env: dict[str, str] = {}

            def _capture_popen(_argv, **kwargs):
                spawned_env.update(kwargs.get("env", {}))
                return FakeProc()

            rt_dir = Path(tmp) / "run_vbox"
            (rt_dir / "juno").mkdir(parents=True)
            (rt_dir / "juno" / "hardware-profile.env").write_text(
                'JUNO_HARDWARE_PROFILE="virtualbox"\n', encoding="utf-8"
            )
            vbox_runtime_base = dict(base_shell_env, XDG_RUNTIME_DIR=str(rt_dir))
            with mock.patch("shutil.which", return_value="/usr/bin/nautilus"), mock.patch(
                "subprocess.Popen", side_effect=_capture_popen
            ):
                self.assertTrue(
                    system_bridge._spawn_detached(["nautilus", "/home/lumineye"], base_env=vbox_runtime_base)
                )
                self.assertEqual(spawned_env["GSK_RENDERER"], "cairo")
                self.assertEqual(spawned_env["LIBGL_ALWAYS_SOFTWARE"], "1")
                self.assertEqual(spawned_env["GTK_A11Y"], "none")
                self.assertNotIn("LD_PRELOAD", spawned_env)
                system_bridge._reap_spawned_children()

        # 4. Verify `systemd --user` + D-Bus + `xdg-desktop-portal-gtk.service` activation plan
        vbox_cmds: list[list[str]] = []
        vbox_envs: list[dict[str, str]] = []
        vbox_plan = system_bridge.sync_session_activation_env(
            "virtualbox",
            run_fn=lambda argv, env: (vbox_cmds.append(argv) or vbox_envs.append(dict(env)) or 0),
        )
        self.assertEqual(
            vbox_plan["env_set"],
            {"GSK_RENDERER": "cairo", "LIBGL_ALWAYS_SOFTWARE": "1", "GTK_A11Y": "none"},
        )
        self.assertEqual(vbox_plan["env_unset"], [])
        self.assertTrue(all(e.get("GSK_RENDERER") == "cairo" for e in vbox_envs))
        self.assertTrue(all(e.get("LIBGL_ALWAYS_SOFTWARE") == "1" for e in vbox_envs))
        self.assertIn(
            [
                "systemctl",
                "--user",
                "set-environment",
                "GSK_RENDERER=cairo",
                "LIBGL_ALWAYS_SOFTWARE=1",
                "GTK_A11Y=none",
            ],
            vbox_cmds,
        )
        self.assertIn(
            [
                "dbus-update-activation-environment",
                "--systemd",
                "GSK_RENDERER",
                "LIBGL_ALWAYS_SOFTWARE",
                "GTK_A11Y",
            ],
            vbox_cmds,
        )
        self.assertIn(
            ["systemctl", "--user", "try-restart", "xdg-desktop-portal-gtk.service"],
            vbox_cmds,
        )

        native_cmds: list[list[str]] = []
        native_envs: list[dict[str, str]] = []
        native_plan = system_bridge.sync_session_activation_env(
            "full_victus",
            run_fn=lambda argv, env: (native_cmds.append(argv) or native_envs.append(dict(env)) or 0),
        )
        self.assertEqual(native_plan["env_set"], {"GSK_RENDERER": "ngl", "GTK_A11Y": "none"})
        self.assertEqual(native_plan["env_unset"], ["LIBGL_ALWAYS_SOFTWARE"])
        self.assertTrue(all("LIBGL_ALWAYS_SOFTWARE" not in e for e in native_envs))
        self.assertIn(
            ["systemctl", "--user", "unset-environment", "LIBGL_ALWAYS_SOFTWARE"],
            native_cmds,
        )
        self.assertIn(
            [
                "dbus-update-activation-environment",
                "--systemd",
                "GSK_RENDERER",
                "GTK_A11Y",
            ],
            native_cmds,
        )
        self.assertNotIn(
            ["systemctl", "--user", "try-restart", "xdg-desktop-portal-gtk.service"],
            native_cmds,
        )

        # 5. Verify session startup scripts in `os-base/` and `setup-in-vm.sh` export portal env too
        repo_root = UI_ROOT.parent
        for rel in ("os-base/scripts/provision-base.sh", "juno-shell-ui/setup-in-vm.sh"):
            txt = (repo_root / rel).read_text(encoding="utf-8")
            self.assertIn("dbus-update-activation-environment --systemd", txt, rel)
            self.assertIn("systemctl --user import-environment", txt, rel)
            self.assertIn("xdg-desktop-portal-gtk.service", txt, rel)
            self.assertIn("GSK_RENDERER=cairo", txt, rel)


if __name__ == "__main__":
    unittest.main()
