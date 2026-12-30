"""Unit tests for Juno OS lock-screen Restart & Power Off controls (zero lock bypass)."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

UI_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = UI_ROOT.parent
WEB_DIR = UI_ROOT / "web"
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.ipc import parse_ipc_line  # noqa: E402
from host.juno_lock_ui import can_close_lockscreen, handle_lock_power_message  # noqa: E402
from host.juno_shell_ui import handle_lock_power_ipc, is_ipc_allowed_while_locked  # noqa: E402
from host.system_bridge import LOCK_POWER_COMMANDS, execute_lock_power_action  # noqa: E402


class TestLockScreenPowerExecution(unittest.TestCase):
    def test_execute_lock_power_action_invokes_exact_systemctl_argv_without_shell(self) -> None:
        self.assertEqual(LOCK_POWER_COMMANDS["reboot"], ("systemctl", "reboot"))
        self.assertEqual(LOCK_POWER_COMMANDS["poweroff"], ("systemctl", "poweroff"))

        fake_ok = subprocess.CompletedProcess(args=["systemctl", "reboot"], returncode=0, stdout="", stderr="")
        with mock.patch("host.system_bridge.subprocess.run", return_value=fake_ok) as run_mock:
            ok, msg = execute_lock_power_action("reboot")
            self.assertTrue(ok)
            self.assertIn("Restart", msg)
            run_mock.assert_called_once()
            called_args, called_kwargs = run_mock.call_args
            self.assertEqual(called_args[0], ["systemctl", "reboot"])
            self.assertIs(called_kwargs.get("shell"), False)

        fake_off = subprocess.CompletedProcess(args=["systemctl", "poweroff"], returncode=0, stdout="", stderr="")
        with mock.patch("host.system_bridge.subprocess.run", return_value=fake_off) as run_mock:
            ok, msg = execute_lock_power_action("poweroff")
            self.assertTrue(ok)
            self.assertIn("Power", msg)
            run_mock.assert_called_once()
            called_args, called_kwargs = run_mock.call_args
            self.assertEqual(called_args[0], ["systemctl", "poweroff"])
            self.assertIs(called_kwargs.get("shell"), False)

    def test_execute_lock_power_action_rejects_shell_injection_and_unknown_verbs(self) -> None:
        bad_inputs = [
            "",
            "reboot; rm -rf /",
            "poweroff && id",
            "reboot $(whoami)",
            "systemctl reboot",
            "suspend",
            "unlock",
            "shutdown",
            "--force",
            None,
        ]
        with mock.patch("host.system_bridge.subprocess.run") as run_mock:
            for bad in bad_inputs:
                ok, msg = execute_lock_power_action(bad)  # type: ignore[arg-type]
                self.assertFalse(ok, f"Expected rejection for {bad!r}")
                self.assertTrue(msg)
            run_mock.assert_not_called()

    def test_lock_power_ipc_in_juno_shell_ui_invokes_systemctl_and_never_unlocks(self) -> None:
        # IPC parser accepts exact lock-reboot / lock-poweroff and rejects shell metacharacters
        self.assertEqual(parse_ipc_line("lock-reboot"), ("lock-reboot", {}))
        self.assertEqual(parse_ipc_line("lock-poweroff"), ("lock-poweroff", {}))
        self.assertIsNone(parse_ipc_line("lock-reboot; id"))
        self.assertIsNone(parse_ipc_line("lock-poweroff --force"))

        # Allowed while locked without loosening any other locked IPC guardrails
        self.assertTrue(is_ipc_allowed_while_locked("lock-reboot", True))
        self.assertTrue(is_ipc_allowed_while_locked("lock-poweroff", True))
        self.assertFalse(is_ipc_allowed_while_locked("toggle-panel", True))

        unlock_calls: list[bool] = []
        fake_ok = subprocess.CompletedProcess(args=["systemctl", "reboot"], returncode=0, stdout="", stderr="")
        with mock.patch("host.system_bridge.subprocess.run", return_value=fake_ok) as run_mock:
            ok, _ = handle_lock_power_ipc(
                "lock-reboot",
                locked=True,
                set_session_locked=unlock_calls.append,
            )
            self.assertTrue(ok)
            self.assertEqual(unlock_calls, [])
            called_args, called_kwargs = run_mock.call_args
            self.assertEqual(called_args[0], ["systemctl", "reboot"])
            self.assertIs(called_kwargs.get("shell"), False)

        with mock.patch("host.system_bridge.subprocess.run", return_value=fake_ok) as run_mock:
            ok, _ = handle_lock_power_ipc(
                "lock-poweroff",
                locked=True,
                set_session_locked=unlock_calls.append,
            )
            self.assertTrue(ok)
            self.assertEqual(unlock_calls, [])
            called_args, called_kwargs = run_mock.call_args
            self.assertEqual(called_args[0], ["systemctl", "poweroff"])
            self.assertIs(called_kwargs.get("shell"), False)

        # Non-allowlisted action through handle_lock_power_ipc never executes subprocess or unlocks
        with mock.patch("host.system_bridge.subprocess.run") as run_mock:
            ok, _ = handle_lock_power_ipc(
                "resume-desktop",
                locked=True,
                set_session_locked=unlock_calls.append,
            )
            self.assertFalse(ok)
            self.assertEqual(unlock_calls, [])
            run_mock.assert_not_called()

    def test_juno_lock_ui_message_handler_runs_systemctl_without_triggering_unlock(self) -> None:
        fake_ok = subprocess.CompletedProcess(args=["systemctl", "poweroff"], returncode=0, stdout="", stderr="")
        for mode in ("lock", "boot"):
            for verb, expected_argv in (
                ("reboot", ["systemctl", "reboot"]),
                ("poweroff", ["systemctl", "poweroff"]),
            ):
                with mock.patch("host.system_bridge.subprocess.run", return_value=fake_ok) as run_mock:
                    ok, _ = handle_lock_power_message(verb, mode=mode)
                    self.assertTrue(ok)
                    called_args, called_kwargs = run_mock.call_args
                    self.assertEqual(called_args[0], expected_argv)
                    self.assertIs(called_kwargs.get("shell"), False)
                    # Lockscreen close gate MUST remain closed (auth_ok is still False)
                    self.assertFalse(can_close_lockscreen("unlockComplete", mode=mode, auth_ok=False))

        # Boot preview mode and shell injection must be rejected cleanly
        with mock.patch("host.system_bridge.subprocess.run") as run_mock:
            ok_prev, _ = handle_lock_power_message("reboot", mode="preview")
            self.assertFalse(ok_prev)
            ok_inj, _ = handle_lock_power_message("reboot; cat /etc/shadow", mode="lock")
            self.assertFalse(ok_inj)
            run_mock.assert_not_called()


class TestLockScreenPowerUIAndRustParity(unittest.TestCase):
    def test_lock_html_has_monochrome_controls_2step_confirm_and_escape_handling(self) -> None:
        lock_html = (WEB_DIR / "lock.html").read_text(encoding="utf-8")
        # 1.25px thin-line monochrome controls in bottom-right corner with 0.8px hairline hover
        self.assertIn('id="pwPowerDock"', lock_html)
        self.assertIn('id="btnLockRestart"', lock_html)
        self.assertIn('id="btnLockPoweroff"', lock_html)
        self.assertIn('stroke-width="1.25"', lock_html)
        self.assertIn("0.8px solid", lock_html)
        # Inline 2-step confirmation prompts & buttons
        self.assertIn("Restart now?", lock_html)
        self.assertIn("Power off now?", lock_html)
        self.assertIn('id="btnPowerCancel"', lock_html)
        self.assertIn('id="btnPowerConfirm"', lock_html)
        # Readable contrast across sill, golden, and mirage (light-theme overrides + --brand-ink)
        self.assertIn("#passwordScreen.light-theme .pw-power-btn", lock_html)
        self.assertIn("#passwordScreen.light-theme .pw-power-confirm", lock_html)
        self.assertIn("color: var(--brand-ink, #ffffff);", lock_html)
        # Escape cancels confirmation without unlocking
        self.assertIn("if (state.pendingPowerAction)", lock_html)
        self.assertIn("cancelPowerConfirm();", lock_html)
        self.assertIn("action: 'powerAction'", lock_html)

    def test_rust_juno_lock_has_matching_controls_and_allowlisted_argv(self) -> None:
        rust_lock = (REPO_ROOT / "shell-rust" / "crates" / "juno-lock" / "src" / "main.rs").read_text(
            encoding="utf-8"
        )
        self.assertIn('["systemctl", "reboot"]', rust_lock)
        self.assertIn('["systemctl", "poweroff"]', rust_lock)
        self.assertIn("Restart now?", rust_lock)
        self.assertIn("Power off now?", rust_lock)
        self.assertIn("gtk4::gdk::Key::Escape", rust_lock)
        self.assertIn("IconKind::Restart", rust_lock)
        self.assertIn("IconKind::Power", rust_lock)


if __name__ == "__main__":
    unittest.main()
