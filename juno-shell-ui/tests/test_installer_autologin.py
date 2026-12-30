"""Unit tests for Phase 5 fresh-user installer, silent tty1 autologin, and user setup."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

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


def _write_exec_stub(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8", newline="\n")
    path.chmod(0o755)


def _build_valid_verify_fixture(tmp_path: Path, user: str = "alice") -> tuple[Path, Path]:
    """Construct a complete sysroot + temporary git repo passing all 8 verify-install.sh checks."""
    sysroot = tmp_path / "sysroot"
    repo_dir = tmp_path / "repo"

    # 1. getty@tty1 autologin drop-in with consecutive blank ExecStart= reset + exact agetty line
    dropin = sysroot / "etc/systemd/system/getty@tty1.service.d/autologin.conf"
    dropin.parent.mkdir(parents=True, exist_ok=True)
    dropin.write_text(
        f"[Service]\nExecStart=\nExecStart=-/sbin/agetty --autologin {user} --noclear %I $TERM\n",
        encoding="utf-8",
        newline="\n",
    )

    # 2. JUNO_NIRI_STARTING guard in user + skel .bash_profile
    profile_body = (
        "# >>> juno-tty1-niri-session >>>\n"
        'if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -z "${JUNO_NIRI_STARTING:-}" ] && [ "$(tty 2>/dev/null)" = "/dev/tty1" ]; then\n'
        "    export JUNO_NIRI_STARTING=1\n"
        "    exec niri-session\n"
        "fi\n"
        "# <<< juno-tty1-niri-session <<<\n"
    )
    for prof in (
        sysroot / "home" / user / ".bash_profile",
        sysroot / "etc/skel/.bash_profile",
    ):
        prof.parent.mkdir(parents=True, exist_ok=True)
        prof.write_text(profile_body, encoding="utf-8", newline="\n")

    # 3. /etc/skel/.config/juno seeded TOMLs
    skel_juno = sysroot / "etc/skel/.config/juno"
    skel_juno.mkdir(parents=True, exist_ok=True)
    for fname in ("shell.toml", "boot.toml", "commands.toml", "bridge.toml"):
        (skel_juno / fname).write_text("schema_version = 1\n", encoding="utf-8", newline="\n")

    # 4 & 5. juno-shell-launch, juno-bridge.service, juno-bridge-daemon
    _write_exec_stub(sysroot / "usr/local/bin/juno-shell-launch")
    _write_exec_stub(sysroot / "usr/local/bin/juno-bridge-daemon")
    bridge_unit = sysroot / "usr/local/lib/systemd/user/juno-bridge.service"
    bridge_unit.parent.mkdir(parents=True, exist_ok=True)
    bridge_unit.write_text("[Unit]\nDescription=Juno Bridge\n", encoding="utf-8", newline="\n")

    # 6. Zen Browser xdg-download override
    zen_ov = sysroot / "var/lib/flatpak/overrides/app.zen_browser.zen"
    zen_ov.parent.mkdir(parents=True, exist_ok=True)
    zen_ov.write_text("[Context]\nfilesystems=xdg-download;\nshared=network;\n", encoding="utf-8", newline="\n")

    # 7. juno-pkg-install binary, desktop entry & MIME defaults
    _write_exec_stub(sysroot / "usr/local/bin/juno-pkg-install")
    pkg_desktop = sysroot / "usr/local/share/applications/juno-pkg-install.desktop"
    pkg_desktop.parent.mkdir(parents=True, exist_ok=True)
    pkg_desktop.write_text("[Desktop Entry]\nName=Juno Package Installer\n", encoding="utf-8", newline="\n")

    mimeapps = sysroot / "home" / user / ".config/mimeapps.list"
    mimeapps.parent.mkdir(parents=True, exist_ok=True)
    mimeapps.write_text(
        "[Default Applications]\n"
        "application/vnd.debian.binary-package=juno-pkg-install.desktop\n"
        "application/x-deb=juno-pkg-install.desktop\n"
        "application/vnd.flatpak.ref=juno-pkg-install.desktop\n",
        encoding="utf-8",
        newline="\n",
    )

    # 8. Clean git checkout at repo/vendor/juno_v2
    vendor_dir = repo_dir / "vendor/juno_v2"
    vendor_dir.mkdir(parents=True, exist_ok=True)
    (vendor_dir / "README.md").write_text("# Juno v2 read-only fixture\n", encoding="utf-8", newline="\n")
    subprocess.run(["git", "init"], cwd=str(vendor_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@juno.local"], cwd=str(vendor_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Juno Test"], cwd=str(vendor_dir), check=True, capture_output=True)
    subprocess.run(["git", "add", "README.md"], cwd=str(vendor_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=str(vendor_dir), check=True, capture_output=True)

    return sysroot, repo_dir


class TestCounterAuditBehavioralVerifierAndInstaller:
    def test_verify_install_passes_on_valid_fixture(self, tmp_path: Path) -> None:
        sysroot, repo_dir = _build_valid_verify_fixture(tmp_path, user="alice")
        proc = _run_bash(
            [
                str(VERIFY_SCRIPT),
                "--root",
                str(sysroot),
                "--repo-dir",
                str(repo_dir),
                "--user",
                "alice",
            ]
        )
        assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        assert "0 WARN, 0 FAIL" in proc.stdout

    def test_verify_install_fails_when_blank_execstart_reset_missing_or_non_consecutive(
        self, tmp_path: Path
    ) -> None:
        sysroot, repo_dir = _build_valid_verify_fixture(tmp_path, user="alice")
        dropin = sysroot / "etc/systemd/system/getty@tty1.service.d/autologin.conf"

        # Case 1: Missing blank `ExecStart=` reset line entirely
        dropin.write_text(
            "[Service]\nExecStart=-/sbin/agetty --autologin alice --noclear %I $TERM\n",
            encoding="utf-8",
            newline="\n",
        )
        proc1 = _run_bash(
            [str(VERIFY_SCRIPT), "--root", str(sysroot), "--repo-dir", str(repo_dir), "--user", "alice"]
        )
        assert proc1.returncode == 1
        assert "[FAIL] getty@tty1 autologin drop-in" in proc1.stdout

        # Case 2: Non-consecutive `ExecStart=` reset line
        dropin.write_text(
            "[Service]\nExecStart=\nType=idle\nExecStart=-/sbin/agetty --autologin alice --noclear %I $TERM\n",
            encoding="utf-8",
            newline="\n",
        )
        proc2 = _run_bash(
            [str(VERIFY_SCRIPT), "--root", str(sysroot), "--repo-dir", str(repo_dir), "--user", "alice"]
        )
        assert proc2.returncode == 1
        assert "[FAIL] getty@tty1 autologin drop-in" in proc2.stdout

    def test_verify_install_fails_on_wrong_autologin_user(self, tmp_path: Path) -> None:
        sysroot, repo_dir = _build_valid_verify_fixture(tmp_path, user="alice")
        dropin = sysroot / "etc/systemd/system/getty@tty1.service.d/autologin.conf"
        dropin.write_text(
            "[Service]\nExecStart=\nExecStart=-/sbin/agetty --autologin bob --noclear %I $TERM\n",
            encoding="utf-8",
            newline="\n",
        )
        proc = _run_bash(
            [str(VERIFY_SCRIPT), "--root", str(sysroot), "--repo-dir", str(repo_dir), "--user", "alice"]
        )
        assert proc.returncode == 1
        assert "[FAIL] getty@tty1 autologin drop-in" in proc.stdout

    def test_verify_install_fails_closed_on_dirty_missing_corrupt_vendor_or_missing_git(
        self, tmp_path: Path
    ) -> None:
        sysroot, repo_dir = _build_valid_verify_fixture(tmp_path, user="alice")
        vendor_dir = repo_dir / "vendor/juno_v2"

        # 1. Dirty vendor/juno_v2 (untracked file)
        dirty_file = vendor_dir / "untracked.txt"
        dirty_file.write_text("dirty\n", encoding="utf-8")
        proc_dirty = _run_bash(
            [str(VERIFY_SCRIPT), "--root", str(sysroot), "--repo-dir", str(repo_dir), "--user", "alice"]
        )
        assert proc_dirty.returncode == 1
        assert "[FAIL] vendor/juno_v2 has local modifications" in proc_dirty.stdout
        dirty_file.unlink()

        # 2. Missing git binary -> hard FAIL (not WARN)
        proc_no_git = _run_bash(
            [str(VERIFY_SCRIPT), "--root", str(sysroot), "--repo-dir", str(repo_dir), "--user", "alice"],
            env_override={"JUNO_GIT_BIN": "juno-nonexistent-git-binary"},
        )
        assert proc_no_git.returncode == 1
        assert "[FAIL] git binary" in proc_no_git.stdout

        # 3. Missing vendor/juno_v2/.git -> hard FAIL (not WARN)
        (vendor_dir / ".git").rename(vendor_dir / ".git_hidden")
        proc_no_dotgit = _run_bash(
            [str(VERIFY_SCRIPT), "--root", str(sysroot), "--repo-dir", str(repo_dir), "--user", "alice"]
        )
        assert proc_no_dotgit.returncode == 1
        assert "[FAIL] vendor/juno_v2/.git missing" in proc_no_dotgit.stdout

        # 4. Corrupt vendor/juno_v2/.git causing non-zero `git status` exit -> hard FAIL
        (vendor_dir / ".git").write_text("gitdir: /nonexistent/broken/gitdir\n", encoding="utf-8")
        proc_broken_git = _run_bash(
            [str(VERIFY_SCRIPT), "--root", str(sysroot), "--repo-dir", str(repo_dir), "--user", "alice"]
        )
        assert proc_broken_git.returncode == 1
        assert "[FAIL] git status failed" in proc_broken_git.stdout

    @pytest.mark.parametrize(
        "bad_user",
        ["Root", "root", "../etc", "bad user", "123user", "user;id", "a" * 33],
    )
    def test_verify_install_rejects_invalid_user_before_resolving_home(
        self, tmp_path: Path, bad_user: str
    ) -> None:
        proc = _run_bash([str(VERIFY_SCRIPT), "--user", bad_user])
        assert proc.returncode == 2
        assert "=== Juno OS Post-Install Verification" not in proc.stdout
        assert "[FAIL]" in proc.stderr

    def test_juno_setup_user_rejects_skip_passwd_for_new_user_and_writes_valid_toml_with_quotes_and_backslashes(
        self, tmp_path: Path
    ) -> None:
        # 1. Direct invocation (no --root) for a non-existent user with --skip-passwd -> rejected
        proc_direct = _run_bash(
            [str(SETUP_USER_SCRIPT), "--user", "juno_nonexistent_newuser_99", "--skip-passwd"]
        )
        assert proc_direct.returncode == 2
        assert "Refusing --skip-passwd" in proc_direct.stderr

        # 2. Sandboxed --root invocation where 'newdev' is absent from /etc/passwd -> rejected
        sysroot = tmp_path / "sysroot"
        (sysroot / "etc").mkdir(parents=True)
        (sysroot / "etc/passwd").write_text(
            "alice:x:1000:1000:Alice:/home/alice:/bin/bash\n",
            encoding="utf-8",
            newline="\n",
        )
        proc_new = _run_bash(
            [
                str(SETUP_USER_SCRIPT),
                "--root",
                str(sysroot),
                "--user",
                "newdev",
                "--skip-passwd",
            ]
        )
        assert proc_new.returncode == 2
        assert "Refusing --skip-passwd" in proc_new.stderr
        assert not (sysroot / "home/newdev/.config/juno/profile.toml").exists()

        # 3. Existing user 'alice' WITH --skip-passwd and display name containing quotes & backslashes
        boot_dir = sysroot / "home/alice/.config/juno"
        boot_dir.mkdir(parents=True, exist_ok=True)
        boot_toml = boot_dir / "boot.toml"
        boot_toml.write_text(
            'schema_version = 1\n\n[boot]\nowner_display_name = ""\nlanding_theme = "sill"\n',
            encoding="utf-8",
            newline="\n",
        )

        tricky_name = r'Alex "Ace" \ Dev'
        proc_ok = _run_bash(
            [
                str(SETUP_USER_SCRIPT),
                "--root",
                str(sysroot),
                "--user",
                "alice",
                "--display-name",
                tricky_name,
                "--timezone",
                "Asia/Manila",
                "--skip-passwd",
            ]
        )
        assert proc_ok.returncode == 0, f"stderr:\n{proc_ok.stderr}\nstdout:\n{proc_ok.stdout}"

        profile_toml = boot_dir / "profile.toml"
        assert profile_toml.is_file()
        parsed_profile = tomllib.loads(profile_toml.read_text(encoding="utf-8"))
        assert parsed_profile["schema_version"] == 1
        assert parsed_profile["profile"]["username"] == "alice"
        assert parsed_profile["profile"]["display_name"] == tricky_name
        assert parsed_profile["profile"]["timezone"] == "Asia/Manila"

        parsed_boot = tomllib.loads(boot_toml.read_text(encoding="utf-8"))
        assert parsed_boot["boot"]["owner_display_name"] == tricky_name

    def test_sudo_package_and_group_guaranteed_across_provision_and_installer(self) -> None:
        prov_text = (REPO_ROOT / "os-base/scripts/provision-base.sh").read_text(encoding="utf-8")
        assert "\n    sudo\n" in prov_text
        assert "local groups=(sudo _seatd" in prov_text

        proc = _run_bash([str(INSTALL_SCRIPT), "--user", "alice", "--vm", "--dry-run"])
        assert proc.returncode == 0, proc.stderr
        assert "apt-get install -y --no-install-recommends sudo " in proc.stdout
        assert "usermod -aG sudo alice" in proc.stdout

    def test_wallpaper_copy_handles_spaces_quotes_ampersands_and_special_chars(
        self, tmp_path: Path
    ) -> None:
        sysroot = tmp_path / "sysroot"
        sysroot.mkdir()
        src_wp = tmp_path / "usb wallpapers & photos (1)"
        nested = src_wp / "Sub Folder (2)"
        nested.mkdir(parents=True)

        special_files = {
            "My Beach (1) & Sun.png": b"\x89PNG-beach-bytes",
            "Cafe 'Night' $HOME [4K].webp": b"RIFF-webp-bytes",
            "-leading-dash wallpaper.jpg": b"\xff\xd8\xff-jpg-bytes",
        }
        for name, payload in special_files.items():
            (src_wp / name).write_bytes(payload)

        nested_name = "Aurora (2) & 'Stars'.MP4"
        nested_bytes = b"\x00\x00\x00\x18ftypmp42"
        (nested / nested_name).write_bytes(nested_bytes)
        (src_wp / "README & Notes (ignore).txt").write_text("not media\n", encoding="utf-8")

        proc = _run_bash(
            [
                str(INSTALL_SCRIPT),
                "--root",
                str(sysroot),
                "--user",
                "alice",
                "--wallpapers",
                str(src_wp),
                "--import-wallpapers-only",
            ]
        )
        assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"

        dst_wp = sysroot / "home/alice/Pictures/Wallpapers"
        for name, payload in special_files.items():
            copied = dst_wp / name
            assert copied.is_file(), f"Missing copied wallpaper: {name}"
            assert copied.read_bytes() == payload
        assert (dst_wp / nested_name).read_bytes() == nested_bytes
        assert not (dst_wp / "README & Notes (ignore).txt").exists()
