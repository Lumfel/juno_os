"""Phase 6.1 & 6.2 regression and unit tests (dock focus, hybrid GPU, Devifer, juno-bridge APIs)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import urllib.request

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UI_ROOT = Path(__file__).resolve().parents[1]
BRIDGE_ROOT = REPO_ROOT / "juno-bridge"

for p in (str(UI_ROOT), str(BRIDGE_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from host import config as ui_config  # noqa: E402
from host import juno_devifer  # noqa: E402
from host import niri_windows  # noqa: E402
from daemon import hardware_api as hw_api  # noqa: E402


class TestSection61BareMetalShellDockAndDevifer:
    def test_hybrid_intel_nvidia_gpu_detection_and_dmabuf_export(self, tmp_path: Path) -> None:
        # iGPU only (Intel Celeron) -> False
        drm_intel = tmp_path / "drm_intel"
        (drm_intel / "card0" / "device").mkdir(parents=True)
        (drm_intel / "card0" / "device" / "vendor").write_text("0x8086\n", encoding="utf-8")
        assert ui_config.detect_hybrid_intel_nvidia_gpu(drm_root=drm_intel, environ={}) is False

        # Hybrid Intel + NVIDIA (HP Victus RTX 4050) -> True
        drm_hybrid = tmp_path / "drm_hybrid"
        (drm_hybrid / "card0" / "device").mkdir(parents=True)
        (drm_hybrid / "card0" / "device" / "vendor").write_text("0x8086\n", encoding="utf-8")
        (drm_hybrid / "card1" / "device").mkdir(parents=True)
        (drm_hybrid / "card1" / "device" / "vendor").write_text("0x10de\n", encoding="utf-8")
        assert ui_config.detect_hybrid_intel_nvidia_gpu(drm_root=drm_hybrid, environ={}) is True

        # Renderer defaults export WEBKIT_DISABLE_DMABUF_RENDERER=1 on hybrid GPU
        env_hybrid = ui_config.resolve_renderer_env_defaults("full_victus", "full_victus", hybrid_gpu=True)
        assert env_hybrid["WEBKIT_DISABLE_DMABUF_RENDERER"] == "1"
        assert env_hybrid["GSK_RENDERER"] == "ngl"

        env_single = ui_config.resolve_renderer_env_defaults("full_victus", "full_victus", hybrid_gpu=False)
        assert "WEBKIT_DISABLE_DMABUF_RENDERER" not in env_single

        # Setup wrappers export WEBKIT_DISABLE_DMABUF_RENDERER on hybrid Intel+NVIDIA
        setup_sh = (UI_ROOT / "setup-in-vm.sh").read_text(encoding="utf-8")
        assert setup_sh.count("0x8086") >= 4
        assert setup_sh.count("0x10de") >= 4
        assert "WEBKIT_DISABLE_DMABUF_RENDERER" in setup_sh

    def test_dock_tab_click_focuses_and_raises_window(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[list[str]] = []

        def fake_run(argv, **kwargs):
            calls.append(list(argv))
            return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")

        monkeypatch.setattr(niri_windows, "resolve_niri_binary", lambda: "/usr/local/bin/niri")
        monkeypatch.setattr(niri_windows, "resolve_niri_env", lambda: {})
        monkeypatch.setattr(niri_windows.subprocess, "run", fake_run)

        ok = niri_windows.focus_or_raise_niri_window(42, tracked_minimized={})
        assert ok is True
        assert ["/usr/local/bin/niri", "msg", "action", "focus-window", "--id", "42"] in calls

        # Dock HTML single-click on open tab always sends focusWindow (never minimizes on single click)
        dock_html = (UI_ROOT / "web" / "dock.html").read_text(encoding="utf-8")
        assert "action: 'focusWindow', id: w.id" in dock_html
        assert "Clicking any open app tab immediately focuses & raises it to the front" in dock_html

    def test_devifer_focuses_existing_window_and_dry_run_includes_renderer_env(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # 1. Dry-run returns clean JSON with renderer_env & devifer.html present
        monkeypatch.setenv("JUNO_HYBRID_GPU", "1")
        rc = juno_devifer.main(["--dry-run"])
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["app"] == "juno-devifer"
        assert payload["html_exists"] is True
        assert payload["renderer_env"]["WEBKIT_DISABLE_DMABUF_RENDERER"] == "1"

        # 2. Single-instance focus when already open in niri
        focused_ids: list[int] = []
        monkeypatch.setattr(
            juno_devifer,
            "find_window_by_app_id",
            lambda _ids: {"id": 77, "appId": "org.junoos.devifer", "minimized": False},
        )
        monkeypatch.setattr(
            juno_devifer,
            "focus_or_raise_niri_window",
            lambda wid: focused_ids.append(wid) or True,
        )
        assert juno_devifer.try_focus_existing_devifer() is True
        assert focused_ids == [77]


class TestSection62BridgeHardwareEndpoints:
    def test_gpu_telemetry_hybrid_and_igpu_only_fallback(self, tmp_path: Path) -> None:
        drm = tmp_path / "drm"
        card0 = drm / "card0"
        (card0 / "device" / "hwmon" / "hwmon0").mkdir(parents=True)
        (card0 / "device" / "vendor").write_text("0x8086\n", encoding="utf-8")
        (card0 / "device" / "uevent").write_text("DRIVER=i915\n", encoding="utf-8")
        (card0 / "gt_min_freq_mhz").write_text("300\n", encoding="utf-8")
        (card0 / "gt_max_freq_mhz").write_text("1300\n", encoding="utf-8")
        (card0 / "gt_act_freq_mhz").write_text("800\n", encoding="utf-8")
        (card0 / "device" / "hwmon" / "hwmon0" / "temp1_input").write_text("47000\n", encoding="utf-8")

        def fake_nvidia(argv, **kwargs):
            return subprocess.CompletedProcess(
                argv, 0, stdout="NVIDIA GeForce RTX 4050 Laptop GPU, 34, 1420, 6144, 52, 24.5, 1890\n", stderr=""
            )

        res = hw_api.read_gpu_telemetry(drm_root=drm, run_fn=fake_nvidia)
        assert res["ok"] is True
        assert res["hybrid"] is True
        assert res["count"] == 2
        assert res["gpus"][0]["slot"] == "GPU 0"
        assert res["gpus"][0]["vendor"] == "intel"
        assert res["gpus"][0]["utilizationPct"] == 50.0
        assert res["gpus"][0]["tempC"] == 47.0
        assert res["gpus"][1]["slot"] == "GPU 1"
        assert res["gpus"][1]["vendor"] == "nvidia"
        assert "RTX 4050" in res["gpus"][1]["name"]
        assert res["gpus"][1]["vramTotalMb"] == 6144.0

        # iGPU-only Celeron fallback (nvidia-smi missing/non-zero)
        def no_nvidia(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 127, stdout="", stderr="not found")

        igpu = hw_api.read_gpu_telemetry(drm_root=drm, run_fn=no_nvidia)
        assert igpu["hybrid"] is False
        assert igpu["count"] == 1
        assert igpu["gpus"][0]["slot"] == "GPU 0"

    def test_wifi_scan_connect_and_local_qr_payload(self) -> None:
        def fake_nmcli(argv, **kwargs):
            assert kwargs.get("shell") is False
            if argv[:3] == ["nmcli", "radio", "wifi"]:
                return subprocess.CompletedProcess(argv, 0, stdout="enabled\n", stderr="")
            if "list" in argv:
                return subprocess.CompletedProcess(
                    argv,
                    0,
                    stdout="*:HomeWifi:82:WPA2:5180 MHz:433 Mbit/s:AA\\:BB\\:CC\\:11\\:22\\:33\n :Cafe:55:--:2412 MHz:54 Mbit/s:11\\:22\\:33\\:44\\:55\\:66\n",
                    stderr="",
                )
            if argv[:5] == ["nmcli", "-t", "-f", "NAME,TYPE,AUTOCONNECT", "connection"]:
                return subprocess.CompletedProcess(argv, 0, stdout="HomeWifi:802-11-wireless:yes\n", stderr="")
            if argv[:4] == ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION"]:
                return subprocess.CompletedProcess(argv, 0, stdout="wlan0:wifi:connected:HomeWifi\n", stderr="")
            if "802-11-wireless-security.psk" in argv:
                return subprocess.CompletedProcess(argv, 0, stdout="s3cret;pass\n", stderr="")
            if "802-11-wireless-security.key-mgmt" in argv:
                return subprocess.CompletedProcess(argv, 0, stdout="wpa-psk\n", stderr="")
            return subprocess.CompletedProcess(argv, 0, stdout="ok\n", stderr="")

        scan = hw_api.wifi_scan(run_fn=fake_nmcli)
        assert scan["ok"] is True
        assert scan["enabled"] is True
        assert len(scan["networks"]) == 2
        assert scan["networks"][0]["ssid"] == "HomeWifi"
        assert scan["networks"][0]["active"] is True
        assert scan["networks"][0]["band"] == "5 GHz"
        assert scan["networks"][0]["autoconnect"] is True

        share = hw_api.wifi_share_credentials(run_fn=fake_nmcli)
        assert share["ok"] is True
        assert share["ssid"] == "HomeWifi"
        assert share["wifiQrPayload"] == r"WIFI:T:WPA;S:HomeWifi;P:s3cret\;pass;;"

    def test_bluetooth_validation_and_windows_ssd_isolation_in_usb_list(self) -> None:
        # Invalid MAC rejected
        bad = hw_api.bluetooth_device_action("not-a-mac;rm", "connect")
        assert bad["ok"] is False

        # Windows SSD (nvme) + UDISKS_IGNORE=1 must NEVER appear in removable USB drives
        lsblk_json = json.dumps(
            {
                "blockdevices": [
                    {
                        "name": "nvme0n1",
                        "path": "/dev/nvme0n1",
                        "tran": "nvme",
                        "rm": False,
                        "hotplug": False,
                        "children": [
                            {"name": "nvme0n1p3", "path": "/dev/nvme0n1p3", "fstype": "ntfs", "label": "Windows"}
                        ],
                    },
                    {
                        "name": "sdb",
                        "path": "/dev/sdb",
                        "tran": "usb",
                        "rm": True,
                        "hotplug": True,
                        "model": "SanDisk Ultra",
                        "children": [
                            {"name": "sdb1", "path": "/dev/sdb1", "fstype": "exfat", "label": "SANDISK", "size": "32G", "mountpoint": "/media/alice/SANDISK"}
                        ],
                    },
                ]
            }
        )

        def fake_lsblk(argv, **kwargs):
            if argv[0] == "lsblk":
                return subprocess.CompletedProcess(argv, 0, stdout=lsblk_json, stderr="")
            if argv[0] == "udevadm":
                return subprocess.CompletedProcess(argv, 0, stdout="ID_BUS=usb\n", stderr="")
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        drives = hw_api.list_removable_usb_drives(run_fn=fake_lsblk)
        assert len(drives) == 1
        assert drives[0]["device"] == "/dev/sdb1"
        assert drives[0]["name"] == "SANDISK"

        # Attempting to eject internal Windows SSD is rejected
        rej = hw_api.safe_eject_usb_drive("/dev/nvme0n1p3", run_fn=fake_lsblk)
        assert rej["ok"] is False

    def test_power_telemetry_and_ephemeral_lan_share_and_config_persistence(self, tmp_path: Path) -> None:
        # 1. Power supply telemetry
        ps = tmp_path / "power_supply"
        bat = ps / "BAT0"
        bat.mkdir(parents=True)
        (bat / "type").write_text("Battery\n", encoding="utf-8")
        (bat / "capacity").write_text("18\n", encoding="utf-8")
        (bat / "status").write_text("Discharging\n", encoding="utf-8")
        (bat / "energy_now").write_text("10000000\n", encoding="utf-8")
        (bat / "power_now").write_text("10000000\n", encoding="utf-8")

        def fake_pp(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 0, stdout="power-saver\n", stderr="")

        pw = hw_api.read_power_telemetry(power_supply_root=ps, run_fn=fake_pp)
        assert pw["percentage"] == 18
        assert pw["low"] is True
        assert pw["status"] == "discharging"
        assert pw["profile"] == "power_saver"
        assert pw["timeRemainingLabel"] == "1h 00m"

        # 2. Ephemeral LAN file drop start / upload / download / stop
        drop_dir = tmp_path / "drop"
        sample = tmp_path / "hello.txt"
        sample.write_text("juno-share-ok", encoding="utf-8")
        mgr = hw_api.EphemeralLanShareManager(drop_dir=drop_dir)
        st = mgr.start([str(sample)], bind_host="127.0.0.1")
        try:
            assert st["active"] is True
            assert st["url"].startswith("http://127.0.0.1:")
            with urllib.request.urlopen(st["url"] + "download/0/hello.txt", timeout=2.0) as r:
                assert r.read().decode("utf-8") == "juno-share-ok"
            req = urllib.request.Request(
                st["url"] + "upload/incoming.txt",
                data=b"uploaded-bytes",
                method="POST",
                headers={"Content-Length": "14"},
            )
            with urllib.request.urlopen(req, timeout=2.0) as r:
                assert json.loads(r.read().decode("utf-8"))["ok"] is True
            assert (drop_dir / "incoming.txt").read_bytes() == b"uploaded-bytes"
        finally:
            stopped = mgr.stop()
            assert stopped["active"] is False

        # 3. Config persistence for app-themes.toml and clock-widget.toml
        at_path = tmp_path / "app-themes.toml"
        saved_at = hw_api.save_app_theme_overrides({"files": "paris", "terminal": "cool"}, at_path)
        assert saved_at["files"] == "paris"
        assert saved_at["terminal"] == "cool"
        assert saved_at["devifer"] == "follow"
        assert hw_api.load_app_theme_overrides(at_path) == saved_at

        cw_path = tmp_path / "clock-widget.toml"
        saved_cw = hw_api.save_clock_widget_config(
            {"surface": "glass", "orientation": "vertical", "xPct": 22.5, "yPct": 60.0, "locked": False, "scale": 125},
            cw_path,
        )
        assert saved_cw["surface"] == "glass"
        assert saved_cw["orientation"] == "vertical"
        assert saved_cw["locked"] is False
        assert hw_api.load_clock_widget_config(cw_path)["scale"] == 125

    def test_phase6_routes_registered_before_spa_catchall(self) -> None:
        class _FakeRoute:
            def __init__(self, path: str) -> None:
                self.path = path

        class _FakeApp:
            def __init__(self) -> None:
                self.router = type("R", (), {"routes": [_FakeRoute("/{full_path:path}")]})()

            def add_api_route(self, path: str, endpoint: object, methods: list[str] | None = None) -> None:
                self.router.routes.append(_FakeRoute(path))

        app = _FakeApp()
        hw_api.register_phase6_bridge_routes(app)
        paths = [r.path for r in app.router.routes]
        spa_idx = paths.index("/{full_path:path}")
        for required in (
            "/api/bridge/gpu",
            "/api/bridge/wifi/scan",
            "/api/bridge/wifi/share",
            "/api/bridge/bluetooth/status",
            "/api/bridge/devices/eject",
            "/api/bridge/power",
            "/api/bridge/share/start",
            "/api/bridge/config/app-themes",
            "/api/bridge/config/clock-widget",
        ):
            assert required in paths
            assert paths.index(required) < spa_idx
