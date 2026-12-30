"""Unit tests for Phase 5 fresh-user installer, silent tty1 autologin, and user setup."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UI_ROOT = Path(__file__).resolve().parents[1]
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host import config as juno_config  # noqa: E402

AUTOLOGIN_SCRIPT = REPO_ROOT / "os-base" / "setup-autologin.sh"
SETUP_USER_SCRIPT = REPO_ROOT / "scripts" / "juno-setup-user.sh"
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install-juno-os.sh"
VERIFY_SCRIPT = REPO_ROOT / "scripts" / "verify-install.sh"

PHASE5_SCRIPTS = (
    AUTOLOGIN_SCRIPT,
    SETUP_USER_SCRIPT,
    INSTALL_SCRIPT,
    VERIFY_SCRIPT,
)


def _find_bash() -> str:
    if os.name == "nt":
        for cand in (
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files\Git\usr\bin\bash.exe",
            r"C:\Program Files (x86)\Git\bin\bash.exe",
        ):
            if os.path.isfile(cand):
                return cand
    found = shutil.which("bash")
    if found and not found.lower().endswith(r"\system32\bash.exe"):
        return found
    pytest.skip("GNU bash executable not found in this environment")


def _run_bash(
    args: list[str],
    *,
    env_override: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    bash = _find_bash()
    env = os.environ.copy()
    if env_override:
        env.update(env_override)
    return subprocess.run(
        [bash, *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        shell=False,
        check=False,
        env=env,
    )


class TestSyntaxAndHygiene:
    @pytest.mark.parametrize(
        "script_path",
        PHASE5_SCRIPTS,
        ids=lambda p: str(p.relative_to(REPO_ROOT)),
    )
    def test_bash_syntax_and_lf_only(self, script_path: Path) -> None:
        assert script_path.is_file(), f"Missing script: {script_path}"
        raw = script_path.read_bytes()
        assert b"\r\n" not in raw, f"CRLF detected in {script_path}"
        assert raw.startswith(b"#!/usr/bin/env bash\n")

        proc = _run_bash(["-n", str(script_path)])
        assert proc.returncode == 0, f"bash -n failed for {script_path}: {proc.stderr}"


class TestSetupAutologin:
    def test_dry_run_outputs_exact_dropin_and_literal_term(self) -> None:
        proc = _run_bash([str(AUTOLOGIN_SCRIPT), "--dry-run", "alice_01"])
        assert proc.returncode == 0, proc.stderr
        out = proc.stdout
        assert "/etc/systemd/system/getty@tty1.service.d/autologin.conf" in out
        assert "[Service]" in out
        assert "ExecStart=" in out
        assert "ExecStart=-/sbin/agetty --autologin alice_01 --noclear %I $TERM" in out
        assert "systemctl daemon-reload" in out
        assert "do NOT spawn juno-lock-ui --boot" in out

    def test_disable_dry_run(self) -> None:
        proc = _run_bash([str(AUTOLOGIN_SCRIPT), "--disable", "--dry-run"])
        assert proc.returncode == 0, proc.stderr
        assert "rm -f /etc/systemd/system/getty@tty1.service.d/autologin.conf" in proc.stdout
        assert "systemctl daemon-reload" in proc.stdout

    @pytest.mark.parametrize(
        "bad_user",
        [
            "Root",
            "Alice",
            "123user",
            "bad user",
            "user;rm",
            "../etc",
            "root",
            "a" * 33,
            "user$name",
        ],
    )
    def test_rejects_invalid_usernames(self, bad_user: str) -> None:
        proc = _run_bash([str(AUTOLOGIN_SCRIPT), "--dry-run", bad_user])
        assert proc.returncode != 0, f"Expected rejection for invalid username {bad_user!r}"

    def test_rejects_missing_username(self) -> None:
        proc = _run_bash([str(AUTOLOGIN_SCRIPT), "--dry-run"])
        assert proc.returncode != 0


class TestJunoSetupUser:
    def test_dry_run_with_flags(self) -> None:
        proc = _run_bash(
            [
                str(SETUP_USER_SCRIPT),
                "--user",
                "alice",
                "--display-name",
                "Alice Cruz",
                "--timezone",
                "Asia/Manila",
                "--dry-run",
            ]
        )
        assert proc.returncode == 0, proc.stderr
        out = proc.stdout
        assert "chfn -f 'Alice Cruz' 'alice'" in out
        assert "profile.toml" in out
        assert "passwd alice" in out
        assert "timedatectl set-timezone Asia/Manila" in out
        assert "timedatectl set-local-rtc 1 --adjust-system-clock" in out

    def test_dry_run_skip_passwd(self) -> None:
        proc = _run_bash(
            [
                str(SETUP_USER_SCRIPT),
                "--user",
                "alice",
                "--skip-passwd",
                "--dry-run",
            ]
        )
        assert proc.returncode == 0, proc.stderr
        assert "Skip interactive passwd" in proc.stdout

    def test_rejects_plaintext_password_flag(self) -> None:
        proc = _run_bash(
            [
                str(SETUP_USER_SCRIPT),
                "--user",
                "alice",
                "--password",
                "notallowed",
                "--dry-run",
            ]
        )
        assert proc.returncode != 0
        assert "Plaintext password" in proc.stderr or "plaintext password" in proc.stderr

    def test_rejects_invalid_username(self) -> None:
        proc = _run_bash(
            [str(SETUP_USER_SCRIPT), "--user", "BadUser!", "--dry-run"]
        )
        assert proc.returncode != 0


class TestInstallJunoOS:
    def test_bare_metal_dry_run_exact_order(self, tmp_path: Path) -> None:
        wp_dir = tmp_path / "wallpapers"
        wp_dir.mkdir()
        (wp_dir / "lake.jpg").write_bytes(b"jpg")

        proc = _run_bash(
            [
                str(INSTALL_SCRIPT),
                "--user",
                "alice",
                "--display-name",
                "Alice",
                "--timezone",
                "Asia/Manila",
                "--wallpapers",
                str(wp_dir),
                "--dry-run",
            ]
        )
        assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
        out = proc.stdout

        expected_steps = [
            "[STEP 1/12] scripts/juno-setup-user.sh",
            "[STEP 2/12] os-base/scripts/provision-base.sh",
            "[STEP 3/12] os-base/scripts/setup-user-dirs.sh",
            "[STEP 4/12] os-base/scripts/setup-storage-memory.sh",
            "[STEP 5/12] os-base/scripts/setup-fstab-usb-hdd.sh",
            "[STEP 6/12] os-base/scripts/setup-zen-browser.sh",
            "[STEP 7/12] shell-rust/build-in-vm.sh",
            "[STEP 8/12] juno-bridge/setup-in-vm.sh",
            "[STEP 9/12] juno-shell-ui/setup-in-vm.sh",
            "[STEP 10/12] os-base/setup-autologin.sh",
            "[STEP 11/12] Seed /etc/skel/.config/juno/ default TOMLs",
            "[STEP 12/12] Optional Wallpapers Import",
        ]
        positions = [out.find(marker) for marker in expected_steps]
        for marker, pos in zip(expected_steps, positions):
            assert pos != -1, f"Missing expected step marker: {marker}"
        assert positions == sorted(positions), f"Steps out of order: {positions}"

        # Bare-metal runs setup-fstab-usb-hdd.sh and autologin + skel + wallpapers
        assert "Would add 'noatime' to ext4 '/'" in out
        assert "ExecStart=-/sbin/agetty --autologin alice --noclear %I $TERM" in out
        assert "/etc/skel/.config/juno/shell.toml" in out
        assert "Pictures/Wallpapers" in out

    def test_vm_mode_dry_run_skips_usb_hdd_fstab(self) -> None:
        proc = _run_bash(
            [
                str(INSTALL_SCRIPT),
                "--user",
                "alice",
                "--vm",
                "--dry-run",
            ]
        )
        assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
        out = proc.stdout

        expected_steps = [
            "[STEP 1/12] scripts/juno-setup-user.sh",
            "[STEP 2/12] os-base/scripts/provision-base.sh",
            "[STEP 3/12] os-base/scripts/setup-user-dirs.sh",
            "[STEP 4/12] os-base/scripts/setup-storage-memory.sh",
            "[STEP 5/12] Skipping os-base/scripts/setup-fstab-usb-hdd.sh (--vm mode)",
            "[STEP 6/12] os-base/scripts/setup-zen-browser.sh",
            "[STEP 7/12] shell-rust/build-in-vm.sh",
            "[STEP 8/12] juno-bridge/setup-in-vm.sh",
            "[STEP 9/12] juno-shell-ui/setup-in-vm.sh",
            "[STEP 10/12] os-base/setup-autologin.sh",
            "[STEP 11/12] Seed /etc/skel/.config/juno/ default TOMLs",
            "[STEP 12/12] Optional Wallpapers Import",
        ]
        positions = [out.find(marker) for marker in expected_steps]
        for marker, pos in zip(expected_steps, positions):
            assert pos != -1, f"Missing expected VM step marker: {marker}"
        assert positions == sorted(positions), f"Steps out of order: {positions}"
        assert "Skipped physical USB HDD fstab tweaks (--vm)" in out
        assert "Would add 'noatime' to ext4 '/'" not in out


class TestVerifyInstallAndProfileFallback:
    def test_verify_install_help_and_checks_contract(self) -> None:
        proc = _run_bash([str(VERIFY_SCRIPT), "--help"])
        assert proc.returncode == 0, proc.stderr
        text = VERIFY_SCRIPT.read_text(encoding="utf-8")
        for token in (
            "/etc/systemd/system/getty@tty1.service.d/autologin.conf",
            "JUNO_NIRI_STARTING",
            "/etc/skel/.bash_profile",
            "/etc/skel/.config/juno",
            "/usr/local/bin/juno-shell-launch",
            "juno-bridge.service",
            "xdg-download",
            "juno-pkg-install.desktop",
            "application/vnd.debian.binary-package",
            "application/vnd.flatpak.ref",
            "vendor/juno_v2",
        ):
            assert token in text, f"Missing verification check token: {token}"

    def test_config_loads_display_name_from_profile_toml_fallback(
        self, tmp_path: Path
    ) -> None:
        shell_toml = tmp_path / "shell.toml"
        boot_toml = tmp_path / "boot.toml"
        profile_toml = tmp_path / "profile.toml"
        shell_toml.write_text('schema_version = 1\n[appearance]\ntheme = "sill"\n', encoding="utf-8")
        boot_toml.write_text('schema_version = 1\n[boot]\nowner_display_name = ""\n', encoding="utf-8")
        profile_toml.write_text(
            'schema_version = 1\n[profile]\nusername = "alice"\ndisplay_name = "Alice Cruz"\n',
            encoding="utf-8",
        )

        state = juno_config.load_shell_state(
            shell_path=shell_toml,
            boot_path=boot_toml,
            hw_system_path=tmp_path / "missing-hw.toml",
            notes_path=tmp_path / "missing-notes.toml",
        )
        assert state.owner_display_name == "Alice Cruz"

        # Explicit boot.toml owner_display_name still takes precedence
        boot_toml.write_text('schema_version = 1\n[boot]\nowner_display_name = "Custom Name"\n', encoding="utf-8")
        state2 = juno_config.load_shell_state(
            shell_path=shell_toml,
            boot_path=boot_toml,
            hw_system_path=tmp_path / "missing-hw.toml",
            notes_path=tmp_path / "missing-notes.toml",
        )
        assert state2.owner_display_name == "Custom Name"
