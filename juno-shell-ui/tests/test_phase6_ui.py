"""Phase 6.3–6.7 UI, File Manager, Clock Widget Studio, Dynamic Panels & Static Hygiene tests."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UI_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = UI_ROOT / "web"

if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host import config as ui_config  # noqa: E402
from host import juno_files  # noqa: E402


class TestSection63And64WavesAndSlidingAnimation:
    def test_theme_waves_uses_edge_to_edge_integer_segments_and_dpr_transform(self) -> None:
        desktop = (WEB_DIR / "desktop.html").read_text(encoding="utf-8")
        assert "function drawEdgeToEdgeWave(" in desktop
        assert "fxCtx.setTransform(dpr, 0, 0, dpr, 0, 0)" in desktop
        # Old floating-point step bug that caused right-edge diagonal clip at 1920x1080 must be gone
        assert "x += Math.max(24, w / 28)" not in desktop

    def test_juno_v2_glass_sliding_panel_animation_restored(self) -> None:
        glass_css = (WEB_DIR / "shared" / "glass.css").read_text(encoding="utf-8")
        cp_html = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        assert "--juno-slide-ease: cubic-bezier(0.22, 1, 0.36, 1)" in glass_css
        assert ".juno-slide-drawer" in glass_css
        assert ".juno-glass-sweep" in glass_css
        assert "junoGlassSweepUp" in glass_css
        assert 'id="cpGlassSweep"' in cp_html
        assert "triggerGlassSweep(" in cp_html


class TestSection65FileManagerGlassIconsAndPerAppThemes:
    def test_juno_files_backend_listing_folder_rename_trash_and_dry_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "alpha.py").write_text("print(1)\n", encoding="utf-8")
        ok_mk, _ = juno_files.safe_create_folder(tmp_path, "Notes")
        assert ok_mk is True
        assert (tmp_path / "Notes").is_dir()

        # Traversal rejected
        ok_bad, _ = juno_files.safe_create_folder(tmp_path, "../escape")
        assert ok_bad is False

        ok_ren, _ = juno_files.safe_rename_entry(tmp_path / "alpha.py", "beta.py")
        assert ok_ren is True
        assert (tmp_path / "beta.py").is_file()

        listing = juno_files.list_directory_entries(tmp_path)
        assert listing["ok"] is True
        names = [e["name"] for e in listing["entries"]]
        assert names == ["Notes", "beta.py"]

        fake_home = tmp_path / "home"
        fake_home.mkdir()
        ok_tr, _ = juno_files.move_to_trash(tmp_path / "beta.py", home_dir=fake_home)
        assert ok_tr is True
        assert (fake_home / ".local" / "share" / "Trash" / "files" / "beta.py").is_file()

        rc = juno_files.main([str(tmp_path), "--dry-run"])
        assert rc == 0
        out = json.loads(capsys.readouterr().out)
        assert out["app"] == "juno-files"
        assert out["html_exists"] is True

    def test_files_html_preserves_2pane_layout_and_uses_glass_icons_and_local_qr(self) -> None:
        files_html = (WEB_DIR / "files.html").read_text(encoding="utf-8")
        assert 'class="explorer-wrap"' in files_html
        assert 'class="explorer-side"' in files_html
        assert 'class="explorer-main"' in files_html
        assert "shared/glass-icons.js" in files_html
        assert "shared/qr.js" in files_html
        assert 'id="shareDrawer"' in files_html
        assert "junoGlassIconTile" in files_html

        glass_icons = (WEB_DIR / "shared" / "glass-icons.js").read_text(encoding="utf-8")
        assert 'stroke-width="1.5"' in glass_icons
        for kind in ("folder", "pictures", "video", "music", "code", "archive", "drive", "usb"):
            assert f"{kind}:" in glass_icons

    def test_per_app_theme_overrides_persistence_and_resolution(self, tmp_path: Path) -> None:
        p = tmp_path / "app-themes.toml"
        saved = ui_config.save_app_theme_overrides({"files": "paris", "terminal": "cool"}, p)
        assert saved["files"] == "paris"
        assert saved["terminal"] == "cool"
        assert saved["devifer"] == "follow"
        assert ui_config.resolve_app_theme("files", "sill", path=p) == "paris"
        assert ui_config.resolve_app_theme("devifer", "sill", path=p) == "sill"


class TestSection66And67ClockStudioDynamicPanelsAndGpuCards:
    def test_clock_widget_config_persistence_and_desktop_studio_wiring(self, tmp_path: Path) -> None:
        p = tmp_path / "clock-widget.toml"
        saved = ui_config.save_clock_widget_config(
            {
                "surface": "blur",
                "borderEnabled": True,
                "borderWidthPx": 1.2,
                "borderOpacity": 40,
                "borderRadiusPx": 22,
                "fontFamily": "JetBrains Mono",
                "orientation": "vertical",
                "scale": 120,
                "xPct": 72.5,
                "yPct": 28.0,
                "locked": True,
            },
            p,
        )
        reloaded = ui_config.load_clock_widget_config(p)
        assert reloaded == saved
        assert reloaded["surface"] == "blur"
        assert reloaded["orientation"] == "vertical"
        assert reloaded["locked"] is True

        desktop = (WEB_DIR / "desktop.html").read_text(encoding="utf-8")
        assert "clockSnapV" in desktop
        assert "clockSnapH" in desktop
        assert "__junoSetClockEditMode" in desktop
        assert "btnClockLockDone" in desktop

    def test_control_panel_has_wifi_qr_bluetooth_devices_power_wave_and_clock_studio(self) -> None:
        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        assert "shared/qr.js" in cp
        assert 'id="viewWifi"' in cp
        assert 'id="viewBluetooth"' in cp
        assert 'id="viewPower"' in cp
        assert 'id="viewShare"' in cp
        assert "junoRenderQrSvg" in cp
        assert "btnRevealWifiPw" in cp
        assert "power-wave-tank" in cp
        assert "state-charging" in cp
        assert "state-low" in cp
        assert "Per-App Themes" in cp
        assert "Desktop Clock" in cp
        assert "selClockFont" in cp
        assert "swClockLock" in cp

    def test_task_manager_has_gpu_cards_wiring(self) -> None:
        mon = (WEB_DIR / "monitor.html").read_text(encoding="utf-8")
        assert 'id="perfGpuCards"' in mon
        assert "activePerf.startsWith('gpu-')" in mon
        assert "Shared System RAM" in mon


class TestPhase6StaticHygieneGate:
    def test_zero_select_tags_and_zero_external_cdns_in_shell_ui_web(self) -> None:
        select_re = re.compile(r"<\s*select[\s>]", re.IGNORECASE)
        cdn_re = re.compile(r"https?://(?:cdn|unpkg|cdnjs|fonts\.googleapis|esm\.sh)", re.IGNORECASE)
        for path in sorted(WEB_DIR.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in (".html", ".js", ".css"):
                continue
            raw = path.read_bytes()
            assert b"\r\n" not in raw, f"CRLF found in {path}"
            text = raw.decode("utf-8")
            assert not select_re.search(text), f"Native <select> tag forbidden in {path}"
            assert not cdn_re.search(text), f"External CDN URL forbidden in {path}"
