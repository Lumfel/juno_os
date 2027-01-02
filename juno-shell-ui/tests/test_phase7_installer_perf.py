#!/usr/bin/env python3
"""Unit tests for Phase 7: Universal Firmware Installer, Hybrid Intel iGPU Pinning,
RAM UI Preloading, and Test Runner Hygiene.
"""

from __future__ import annotations

import configparser
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROVISION_BASE = REPO_ROOT / "os-base" / "scripts" / "provision-base.sh"
INSTALL_JUNO = REPO_ROOT / "scripts" / "install-juno-os.sh"
RUST_BUILD = REPO_ROOT / "shell-rust" / "build-in-vm.sh"
JN_MAIN_RS = REPO_ROOT / "shell-rust" / "crates" / "jn" / "src" / "main.rs"
HYBRID_IGPU_SCRIPT = REPO_ROOT / "os-base" / "scripts" / "configure-hybrid-igpu.sh"
PRELOAD_SCRIPT = REPO_ROOT / "os-base" / "scripts" / "juno-ui-preload.sh"
PRELOAD_SERVICE = REPO_ROOT / "os-base" / "systemd" / "juno-ui-preload.service"
SHELL_UI_SETUP = REPO_ROOT / "juno-shell-ui" / "setup-in-vm.sh"
PYTEST_INI = REPO_ROOT / "pytest.ini"


def find_bash() -> str | None:
    if os.name == "nt":
        for cand in (
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files\Git\usr\bin\bash.exe",
        ):
            if os.path.isfile(cand):
                return cand
        return None
    return shutil.which("bash")


def to_bash_path(path: Path) -> str:
    s = str(path.resolve())
    if os.name == "nt" and len(s) >= 2 and s[1] == ":":
        drive = s[0].lower()
        rest = s[2:].replace("\\", "/")
        return f"/{drive}{rest}"
    return s


BASH_BIN = find_bash()


def run_bash(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    assert BASH_BIN is not None, "bash not available"
    return subprocess.run(
        [BASH_BIN, to_bash_path(script), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


class Phase7StaticAndBugFixTests(unittest.TestCase):
    def test_phase7_scripts_are_lf_only_and_valid_bash(self) -> None:
        scripts = [
            PROVISION_BASE,
            INSTALL_JUNO,
            RUST_BUILD,
            HYBRID_IGPU_SCRIPT,
            PRELOAD_SCRIPT,
            SHELL_UI_SETUP,
        ]
        for script in scripts:
            raw = script.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {script}")
            if BASH_BIN:
                proc = subprocess.run(
                    [BASH_BIN, "-n", to_bash_path(script)],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, f"bash -n failed for {script}: {proc.stderr}")

        self.assertNotIn(b"\r\n", PRELOAD_SERVICE.read_bytes())
        self.assertNotIn(b"\r\n", PYTEST_INI.read_bytes())

    def test_phase5_bugfixes_present(self) -> None:
        prov_text = PROVISION_BASE.read_text(encoding="utf-8")
        self.assertIn(
            "mkdir -p /usr/local/lib/systemd/user /usr/local/share/wayland-sessions",
            prov_text,
        )
        self.assertIn('RUSTUP_HOME="${RUSTUP_HOME:-/opt/rustup}"', prov_text)
        self.assertIn('CARGO_HOME="${CARGO_HOME:-/opt/cargo}"', prov_text)
        self.assertIn("/opt/cargo/bin:", prov_text)

        install_text = INSTALL_JUNO.read_text(encoding="utf-8")
        self.assertIn('RUSTUP_HOME="${RUSTUP_HOME:-/opt/rustup}"', install_text)
        self.assertIn('CARGO_HOME="${CARGO_HOME:-/opt/cargo}"', install_text)
        self.assertIn("/opt/cargo/bin:", install_text)

        rust_build_text = RUST_BUILD.read_text(encoding="utf-8")
        self.assertIn('RUSTUP_HOME="${RUSTUP_HOME:-/opt/rustup}"', rust_build_text)
        self.assertIn('CARGO_HOME="${CARGO_HOME:-/opt/cargo}"', rust_build_text)

        jn_text = JN_MAIN_RS.read_text(encoding="utf-8")
        self.assertNotIn("is_celeron(", jn_text)
        self.assertIn("hp.is_compact()", jn_text)

    def test_never_installs_nvidia_open_kernel_dkms(self) -> None:
        prov_text = PROVISION_BASE.read_text(encoding="utf-8")
        install_text = INSTALL_JUNO.read_text(encoding="utf-8")
        for line in prov_text.splitlines() + install_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            self.assertNotIn(
                "nvidia-open-kernel-dkms",
                stripped,
                f"Forbidden open kernel module referenced in executable line: {stripped}",
            )

    def test_pytest_ini_excludes_vendor(self) -> None:
        self.assertTrue(PYTEST_INI.is_file())
        cp = configparser.ConfigParser()
        cp.read(PYTEST_INI, encoding="utf-8")
        self.assertIn("pytest", cp)
        norecurse = cp["pytest"].get("norecursedirs", "").split()
        self.assertIn("vendor", norecurse)
        self.assertIn(".git", norecurse)
        self.assertIn("target", norecurse)

    def test_preload_systemd_unit_structure(self) -> None:
        text = PRELOAD_SERVICE.read_text(encoding="utf-8")
        self.assertIn("Type=oneshot", text)
        self.assertIn("ExecStart=/usr/local/lib/juno/juno-ui-preload.sh", text)
        self.assertIn("WantedBy=multi-user.target", text)


@unittest.skipUnless(BASH_BIN is not None, "bash binary required")
class Phase7InstallerFlagTests(unittest.TestCase):
    def test_provision_base_dry_run_universal_firmware_and_nvidia(self) -> None:
        proc = run_bash(PROVISION_BASE, "--dry-run", "--with-nvidia")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        self.assertIn("contrib non-free non-free-firmware", out)
        for pkg in (
            "firmware-linux",
            "firmware-intel-graphics",
            "firmware-iwlwifi",
            "firmware-realtek",
            "firmware-mediatek",
            "firmware-misc-nonfree",
            "firmware-sof-signed",
            "intel-microcode",
            "amd64-microcode",
            "brightnessctl",
        ):
            self.assertIn(pkg, out, f"Missing firmware package in dry-run output: {pkg}")

        self.assertIn("linux-headers-amd64 nvidia-kernel-dkms nvidia-driver nvidia-smi", out)
        self.assertNotIn("nvidia-open-kernel-dkms", out)
        self.assertIn("options nvidia-drm modeset=1 fbdev=1", out)
        self.assertIn("/etc/modprobe.d/nvidia-drm.conf", out)
        self.assertIn("update-initramfs -u", out)
        self.assertIn("configure-hybrid-igpu.sh", out)
        self.assertIn("juno-ui-preload.service", out)

    def test_install_juno_os_with_nvidia_and_with_gaming_dry_run(self) -> None:
        proc = run_bash(
            INSTALL_JUNO,
            "--dry-run",
            "--user",
            "alice",
            "--with-nvidia",
            "--with-gaming",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        self.assertIn("nvidia-kernel-dkms nvidia-driver nvidia-smi", out)
        self.assertNotIn("nvidia-open-kernel-dkms", out)
        self.assertIn("dpkg --add-architecture i386", out)
        for pkg in (
            "gamemode",
            "mangohud",
            "xwayland-satellite",
            "steam-installer",
            "nvidia-driver-libs:i386",
            "com.heroicgameslauncher.hgl",
        ):
            self.assertIn(pkg, out, f"Missing gaming stack item in dry-run output: {pkg}")
        self.assertIn("install: code", out)

    def test_install_juno_os_without_gaming_omits_gaming_step(self) -> None:
        proc = run_bash(INSTALL_JUNO, "--dry-run", "--user", "alice", "--vm")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("[STEP OPTIONAL] Gaming & Dev Stack", proc.stdout)
        self.assertNotIn("steam-installer", proc.stdout)


@unittest.skipUnless(BASH_BIN is not None, "bash binary required")
class Phase7HybridIgpuTests(unittest.TestCase):
    def _make_card(self, drm_root: Path, card_name: str, vendor: str, render_node: str | None = None) -> None:
        dev_dir = drm_root / card_name / "device"
        dev_dir.mkdir(parents=True, exist_ok=True)
        (dev_dir / "vendor").write_text(vendor + "\n", encoding="utf-8")
        if render_node:
            rdir = dev_dir / "drm" / render_node
            rdir.mkdir(parents=True, exist_ok=True)

    def test_hybrid_intel_nvidia_pins_intel_render_node_idempotently(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            drm = tmp / "drm"
            self._make_card(drm, "card0", "0x8086", "renderD128")
            self._make_card(drm, "card1", "0x10de", "renderD129")
            # Add connector subdir that must be ignored
            (drm / "card0-eDP-1").mkdir(parents=True, exist_ok=True)

            cfg = tmp / "config.kdl"
            cfg.write_text('input {\n    keyboard {}\n}\n', encoding="utf-8")

            first = run_bash(
                HYBRID_IGPU_SCRIPT,
                "--drm-root",
                to_bash_path(drm),
                "--niri-config",
                to_bash_path(cfg),
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            content1 = cfg.read_text(encoding="utf-8")
            self.assertIn('render-drm-device "/dev/dri/renderD128"', content1)
            self.assertEqual(content1.count("// >>> juno-hybrid-igpu >>>"), 1)

            # Re-run: must remain idempotent with exactly one block
            second = run_bash(
                HYBRID_IGPU_SCRIPT,
                "--drm-root",
                to_bash_path(drm),
                "--niri-config",
                to_bash_path(cfg),
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            content2 = cfg.read_text(encoding="utf-8")
            self.assertEqual(content1, content2)
            self.assertEqual(content2.count('render-drm-device "/dev/dri/renderD128"'), 1)

    def test_single_gpu_removes_stale_hybrid_block_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            drm = tmp / "drm"
            # Intel Celeron iGPU-only topology
            self._make_card(drm, "card0", "0x8086", "renderD128")

            cfg = tmp / "config.kdl"
            cfg.write_text(
                'input {\n    keyboard {}\n}\n\n'
                '// >>> juno-hybrid-igpu >>>\n'
                'debug {\n    render-drm-device "/dev/dri/renderD128"\n}\n'
                '// <<< juno-hybrid-igpu <<<\n',
                encoding="utf-8",
            )

            proc = run_bash(
                HYBRID_IGPU_SCRIPT,
                "--drm-root",
                to_bash_path(drm),
                "--niri-config",
                to_bash_path(cfg),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            cleaned = cfg.read_text(encoding="utf-8")
            self.assertIn("keyboard {}", cleaned)
            self.assertNotIn("juno-hybrid-igpu", cleaned)
            self.assertNotIn("render-drm-device", cleaned)


@unittest.skipUnless(BASH_BIN is not None, "bash binary required")
class Phase7RamPreloadGatingTests(unittest.TestCase):
    def test_full_victus_16gb_enables_preload(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            meminfo = tmp / "meminfo"
            meminfo.write_text("MemTotal:       16384000 kB\n", encoding="utf-8")
            web_dir = tmp / "web"
            web_dir.mkdir()
            (web_dir / "desktop.html").write_text("<html></html>\n", encoding="utf-8")
            cache_dir = tmp / "cache" / "web"

            proc = run_bash(
                PRELOAD_SCRIPT,
                "--meminfo",
                to_bash_path(meminfo),
                "--profile",
                "full_victus",
                "--web-dir",
                to_bash_path(web_dir),
                "--cache-dir",
                to_bash_path(cache_dir),
                "--dry-run",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("RAM UI preload enabled", proc.stdout)
            self.assertIn("libwebkitgtk-6.0.so*", proc.stdout)
            self.assertIn("Warm web assets and mirror", proc.stdout)

    def test_celeron_compact_skips_preload_even_with_high_ram(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            meminfo = tmp / "meminfo"
            meminfo.write_text("MemTotal:       16384000 kB\n", encoding="utf-8")

            proc = run_bash(
                PRELOAD_SCRIPT,
                "--meminfo",
                to_bash_path(meminfo),
                "--profile",
                "celeron_compact",
                "--dry-run",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Skipping RAM UI preload", proc.stdout)
            self.assertIn("Celeron Compact safe mode", proc.stdout)

    def test_4gb_ram_skips_preload_automatically(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            meminfo = tmp / "meminfo"
            meminfo.write_text("MemTotal:        3980000 kB\n", encoding="utf-8")

            proc = run_bash(
                PRELOAD_SCRIPT,
                "--meminfo",
                to_bash_path(meminfo),
                "--profile",
                "auto",
                "--dry-run",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Skipping RAM UI preload", proc.stdout)
            self.assertRegex(proc.stdout, re.compile(r"ram=\d+MiB < 7168MiB"))


if __name__ == "__main__":
    unittest.main()
