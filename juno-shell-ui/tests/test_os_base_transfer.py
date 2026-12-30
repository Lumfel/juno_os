"""Unit tests for os-base USB storage, Android MTP, Bluetooth OBEX, and Windows SSD udev safety."""

from __future__ import annotations

from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
OS_BASE = REPO_ROOT / "os-base"


class TestOsBaseUsbMtpBluetoothObex(unittest.TestCase):
    def test_provision_base_installs_required_packages_and_enables_services(self) -> None:
        raw = (OS_BASE / "scripts" / "provision-base.sh").read_bytes()
        self.assertNotIn(b"\r", raw, "CRLF found in provision-base.sh")
        sh = raw.decode("utf-8")

        for pkg in (
            "udisks2",
            "gvfs-backends",
            "gvfs-fuse",
            "exfatprogs",
            "dosfstools",
            "ntfs-3g",
            "mtp-tools",
            "bluez",
            "bluez-obexd",
            "blueman",
        ):
            self.assertRegex(sh, rf"(?m)^\s*{pkg}\s*$", f"Missing APT package '{pkg}' in provision-base.sh")

        self.assertIn("for svc in seatd NetworkManager bluetooth udisks2; do", sh)
        self.assertIn("systemctl --global enable obex.service", sh)
        self.assertIn("--check-deps", sh)

    def test_udev_windows_ssd_isolation_skips_usb_removable_sd_and_mtp(self) -> None:
        for rel in (
            "udev/99-juno-hide-windows-drives.rules",
            "templates/99-juno-hide-windows-drives.rules.template",
        ):
            raw = (OS_BASE / rel).read_bytes()
            self.assertNotIn(b"\r", raw, f"CRLF found in {rel}")
            rules = raw.decode("utf-8")

            # Must ignore non-block subsystems (so Android MTP over SUBSYSTEM=="usb" is untouched)
            self.assertIn('SUBSYSTEM!="block", GOTO="juno_hide_windows_end"', rules)
            self.assertIn('ENV{DEVTYPE}!="partition", GOTO="juno_hide_windows_end"', rules)

            # Must skip USB-attached drives, USB SD readers, and removable SD/MMC cards BEFORE UDISKS_IGNORE=1
            ignore_pos = rules.index('ENV{UDISKS_IGNORE}="1"')
            for guard in (
                'ENV{ID_BUS}=="usb", GOTO="juno_hide_windows_end"',
                'SUBSYSTEMS=="usb", GOTO="juno_hide_windows_end"',
                'ATTRS{removable}=="1", GOTO="juno_hide_windows_end"',
                'ENV{ID_DRIVE_FLASH_SD}=="1", GOTO="juno_hide_windows_end"',
            ):
                self.assertIn(guard, rules, f"Missing guard {guard!r} in {rel}")
                self.assertLess(
                    rules.index(guard),
                    ignore_pos,
                    f"Guard {guard!r} must appear before UDISKS_IGNORE=1 in {rel}",
                )

            # Internal Windows SSD partitions stay strictly hidden
            for internal_match in (
                'ENV{ID_FS_TYPE}=="ntfs", ENV{UDISKS_IGNORE}="1", ENV{UDISKS_AUTO}="0"',
                'ENV{ID_FS_TYPE}=="BitLocker", ENV{UDISKS_IGNORE}="1", ENV{UDISKS_AUTO}="0"',
                'ENV{ID_PART_ENTRY_TYPE}=="e3c9e316-0b5c-4db8-817d-f92df00215ae", ENV{UDISKS_IGNORE}="1", ENV{UDISKS_AUTO}="0"',
                'ENV{ID_PART_ENTRY_TYPE}=="de94bba4-06d1-4d40-a16a-bfd50179d6ac", ENV{UDISKS_IGNORE}="1", ENV{UDISKS_AUTO}="0"',
                'ENV{ID_PART_ENTRY_TYPE}=="c12a7328-f81f-11d2-ba4b-00a0c93ec93b", ENV{UDISKS_IGNORE}="1", ENV{UDISKS_AUTO}="0"',
            ):
                self.assertIn(internal_match, rules, f"Missing internal Windows SSD rule in {rel}")

    def test_verify_phase1_check_deps_checks_udisksctl_bluetoothctl_obexd_with_vbox_skip(self) -> None:
        raw = (OS_BASE / "scripts" / "verify-phase1.sh").read_bytes()
        self.assertNotIn(b"\r", raw, "CRLF found in verify-phase1.sh")
        sh = raw.decode("utf-8")

        for tok in (
            "--check-deps",
            "udisksctl",
            "bluetoothctl",
            "obexd",
            "/usr/libexec/bluetooth/obexd",
            "is_virtualbox_env",
            "has_bluetooth_adapter",
            "VirtualBox",
            "obex.service",
        ):
            self.assertIn(tok, sh, f"Missing '{tok}' in verify-phase1.sh")

    def test_native_media_viewers_xdg_mime_and_tty1_niri_loop_guard(self) -> None:
        prov_sh = (OS_BASE / "scripts" / "provision-base.sh").read_text(encoding="utf-8")
        setup_sh = (REPO_ROOT / "juno-shell-ui" / "setup-in-vm.sh").read_text(encoding="utf-8")

        for pkg in ("loupe", "celluloid", "mpv"):
            self.assertRegex(prov_sh, rf"(?m)^\s*{pkg}\s*$", f"Missing {pkg} in provision-base.sh")
            self.assertRegex(setup_sh, rf"(?m)^\s*{pkg}\s*$", f"Missing {pkg} in setup-in-vm.sh")

        for script_name, content in (("provision-base.sh", prov_sh), ("setup-in-vm.sh", setup_sh)):
            self.assertIn("org.gnome.Loupe.desktop", content, script_name)
            self.assertIn("io.github.celluloid_player.Celluloid.desktop", content, script_name)
            self.assertIn("xdg-mime default", content, script_name)
            self.assertIn('[ -z "${JUNO_NIRI_STARTING:-}" ]', content, script_name)
            self.assertIn("export JUNO_NIRI_STARTING=1", content, script_name)

    def test_zen_browser_flatpak_download_network_overrides_and_niri_print_screenshot(self) -> None:
        zen_sh = (OS_BASE / "scripts" / "setup-zen-browser.sh").read_text(encoding="utf-8")
        self.assertIn("--filesystem=xdg-download", zen_sh)
        self.assertIn("--share=network", zen_sh)
        self.assertIn("--socket=wayland", zen_sh)
        self.assertIn("--env=MOZ_ENABLE_WAYLAND=1", zen_sh)
        self.assertIn("--env=MOZ_DBUS_REMOTE=1", zen_sh)

        for rel in ("niri/config.kdl", "templates/niri.config.kdl.template"):
            kdl = (OS_BASE / rel).read_text(encoding="utf-8")
            self.assertNotIn('Print { spawn "grim"; }', kdl, rel)
            self.assertIn('$HOME/Pictures/Screenshots', kdl, rel)
            self.assertIn('screenshot-$(date +%Y%m%d-%H%M%S).png', kdl, rel)


if __name__ == "__main__":
    unittest.main()
