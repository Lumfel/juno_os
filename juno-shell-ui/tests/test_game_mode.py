"""Offline unit tests for Stage A Juno Game Mode (`host/game_mode.py`, IPC, monitor, UI, jn)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest

UI_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = UI_ROOT / "web"
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.config import load_shell_state, save_shell_updates  # noqa: E402
from host.game_mode import (  # noqa: E402
    SystemOps,
    build_run_invocation,
    detect_hardware_profile,
    enter_game_mode,
    exit_game_mode,
    get_game_mode_status,
    is_game_mode_active,
    profile_capabilities,
    read_state_file,
    run_with_game_mode,
    state_file_path,
)
from host.ipc import parse_ipc_line  # noqa: E402
from host.juno_monitor import should_pause_monitor_polling  # noqa: E402
from host.pty_backend import ensure_game_mode_commands, load_guide_commands  # noqa: E402


class FakeOpsHarness:
    """Deterministic fake OS hooks for Game Mode state-machine tests."""

    def __init__(
        self,
        *,
        profile: str = "full_victus",
        current_power: str | None = "balanced",
        inhibitor_pid: int | None = 42420,
        has_gamemoderun: bool = True,
        ollama_models: list[str] | None = None,
    ) -> None:
        self.profile = profile
        self.current_power = current_power
        self.inhibitor_pid = inhibitor_pid
        self.has_gamemoderun = has_gamemoderun
        self.ollama_models = list(ollama_models or ["llama3.2:3b"])

        self.ipc_calls: list[str] = []
        self.power_set_calls: list[str] = []
        self.inhibitor_starts = 0
        self.inhibitor_stops: list[int] = []
        self.ollama_unloads = 0
        self.monitor_signals: list[bool] = []

    def build(self) -> SystemOps:
        def _send_ipc(cmd: str) -> tuple[bool, str]:
            self.ipc_calls.append(cmd)
            return True, ""

        def _get_power() -> str | None:
            return self.current_power

        def _set_power(prof: str) -> bool:
            self.power_set_calls.append(prof)
            self.current_power = prof
            return True

        def _start_inh() -> int | None:
            self.inhibitor_starts += 1
            return self.inhibitor_pid

        def _stop_inh(pid: int) -> bool:
            self.inhibitor_stops.append(pid)
            return True

        def _unload_ollama() -> list[str]:
            self.ollama_unloads += 1
            return list(self.ollama_models)

        def _sig_mon(pause: bool) -> int:
            self.monitor_signals.append(pause)
            return 1

        def _which(name: str) -> str | None:
            if name == "gamemoderun" and self.has_gamemoderun:
                return "/usr/bin/gamemoderun"
            return None

        return SystemOps(
            send_ipc=_send_ipc,
            get_power_profile=_get_power,
            set_power_profile=_set_power,
            start_inhibitor=_start_inh,
            stop_inhibitor=_stop_inh,
            unload_ollama=_unload_ollama,
            signal_monitors=_sig_mon,
            which=_which,
            now_iso=lambda: "2026-12-29T18:00:00+08:00",
            detect_profile=lambda: self.profile,
        )


class TestGameModeStateAndProfiles(unittest.TestCase):
    def test_full_victus_state_save_restore_and_idempotent_on_off(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "juno-game-mode.json"
            h = FakeOpsHarness(profile="full_victus", current_power="balanced")
            ops = h.build()

            # Enter Game Mode
            res_on = enter_game_mode(keep_bridge=True, hud=True, state_path=st_path, ops=ops)
            self.assertTrue(res_on["ok"])
            self.assertTrue(res_on["active"])
            self.assertFalse(res_on["already_active"])
            self.assertTrue(st_path.is_file())
            self.assertTrue(is_game_mode_active(st_path))

            if os.name == "posix":
                mode = stat.S_IMODE(st_path.stat().st_mode)
                self.assertEqual(mode, 0o600)

            saved = read_state_file(st_path)
            assert saved is not None
            self.assertEqual(saved["profile"], "full_victus")
            self.assertTrue(saved["keep_bridge"])
            self.assertTrue(saved["hud"])
            self.assertEqual(saved["previous"]["power_profile"], "balanced")
            self.assertEqual(saved["inhibitor_pid"], 42420)
            self.assertEqual(saved["ollama_unloaded"], ["llama3.2:3b"])
            self.assertEqual(h.power_set_calls, ["performance"])
            self.assertEqual(h.ipc_calls, ["game-mode-enter"])
            self.assertEqual(h.monitor_signals, [True])
            self.assertEqual(h.inhibitor_starts, 1)
            self.assertEqual(h.ollama_unloads, 1)

            # Second `on` is strictly idempotent (does not overwrite previous="balanced" or spawn second inhibitor)
            res_on2 = enter_game_mode(state_path=st_path, ops=ops)
            self.assertTrue(res_on2["already_active"])
            self.assertEqual(h.inhibitor_starts, 1)
            self.assertEqual(h.power_set_calls, ["performance"])
            self.assertEqual(read_state_file(st_path)["previous"]["power_profile"], "balanced")

            # Status reports active details
            st = get_game_mode_status(state_path=st_path, ops=ops)
            self.assertTrue(st["active"])
            self.assertEqual(st["previous_power_profile"], "balanced")
            self.assertEqual(st["skipped"], [])

            # Exit Game Mode restores previous power profile, stops inhibitor, removes state file
            res_off = exit_game_mode(state_path=st_path, ops=ops)
            self.assertTrue(res_off["ok"])
            self.assertFalse(res_off["active"])
            self.assertFalse(res_off["already_inactive"])
            self.assertTrue(res_off["power_restored"])
            self.assertEqual(res_off["restored_power_profile"], "balanced")
            self.assertTrue(res_off["inhibitor_stopped"])
            self.assertEqual(h.power_set_calls, ["performance", "balanced"])
            self.assertEqual(h.inhibitor_stops, [42420])
            self.assertEqual(h.ipc_calls, ["game-mode-enter", "game-mode-exit"])
            self.assertEqual(h.monitor_signals, [True, False])
            self.assertFalse(st_path.exists())
            self.assertFalse(is_game_mode_active(st_path))

            # Second `off` is strictly idempotent
            res_off2 = exit_game_mode(state_path=st_path, ops=ops)
            self.assertTrue(res_off2["already_inactive"])
            self.assertEqual(len(h.ipc_calls), 2)

    def test_dry_run_performs_zero_side_effects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "juno-game-mode.json"
            h = FakeOpsHarness(profile="full_victus")
            ops = h.build()

            r_on = enter_game_mode(hud=True, dry_run=True, state_path=st_path, ops=ops)
            self.assertTrue(r_on["dry_run"])
            self.assertFalse(st_path.exists())
            self.assertEqual(h.ipc_calls, [])
            self.assertEqual(h.power_set_calls, [])
            self.assertEqual(h.inhibitor_starts, 0)
            self.assertEqual(h.ollama_unloads, 0)
            self.assertEqual(h.monitor_signals, [])

            rc, info = run_with_game_mode(
                ["echo", "hi"], hud=True, dry_run=True, state_path=st_path, ops=ops
            )
            self.assertEqual(rc, 0)
            self.assertTrue(info["dry_run"])
            self.assertEqual(info["argv"], ["/usr/bin/gamemoderun", "echo", "hi"])
            self.assertFalse(st_path.exists())
            self.assertEqual(h.ipc_calls, [])

            # Also verify `off --dry-run` does not remove an existing state file
            enter_game_mode(state_path=st_path, ops=ops)
            r_off = exit_game_mode(dry_run=True, state_path=st_path, ops=ops)
            self.assertTrue(r_off["dry_run"])
            self.assertTrue(st_path.is_file())
            self.assertEqual(h.inhibitor_stops, [])

    def test_hardware_profile_gating_virtualbox_vs_celeron_vs_full_victus(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. VirtualBox: shell quiet only; skip powerprofilesctl, systemd-inhibit, gamemoded, ollama
            vb_path = Path(tmp) / "vb.json"
            h_vb = FakeOpsHarness(profile="virtualbox")
            res_vb = enter_game_mode(state_path=vb_path, ops=h_vb.build())
            self.assertEqual(res_vb["profile"], "virtualbox")
            self.assertEqual(h_vb.ipc_calls, ["game-mode-enter"])
            self.assertEqual(h_vb.power_set_calls, [])
            self.assertEqual(h_vb.inhibitor_starts, 0)
            self.assertEqual(h_vb.ollama_unloads, 0)
            st_vb = get_game_mode_status(state_path=vb_path, ops=h_vb.build())
            for item in ("powerprofilesctl", "gamemoded", "ollama-unload"):
                self.assertIn(item, st_vb["skipped"])

            argv_vb, _, _ = build_run_invocation(
                ["./game"], profile="virtualbox", which_fn=h_vb.build().which
            )
            self.assertEqual(argv_vb, ["./game"])

            # 2. Celeron Compact: shell quiet + systemd-inhibit; skip powerprofilesctl, gamemoded, ollama
            cel_path = Path(tmp) / "cel.json"
            h_cel = FakeOpsHarness(profile="celeron_compact")
            enter_game_mode(state_path=cel_path, ops=h_cel.build())
            self.assertEqual(h_cel.ipc_calls, ["game-mode-enter"])
            self.assertEqual(h_cel.inhibitor_starts, 1)
            self.assertEqual(h_cel.power_set_calls, [])
            self.assertEqual(h_cel.ollama_unloads, 0)
            st_cel = get_game_mode_status(state_path=cel_path, ops=h_cel.build())
            self.assertIn("powerprofilesctl", st_cel["skipped"])
            self.assertIn("ollama-unload", st_cel["skipped"])
            self.assertNotIn("systemd-inhibit", st_cel["skipped"])

            # 3. Hardware profile env file detection precedence
            rt_env = Path(tmp) / "runtime.env"
            etc_env = Path(tmp) / "etc.env"
            etc_env.write_text("JUNO_HARDWARE_PROFILE=full_victus\n", encoding="utf-8")
            rt_env.write_text('export JUNO_HARDWARE_PROFILE="virtualbox"\n', encoding="utf-8")
            self.assertEqual(detect_hardware_profile(env_paths=[rt_env, etc_env]), "virtualbox")
            rt_env.unlink()
            self.assertEqual(detect_hardware_profile(env_paths=[rt_env, etc_env]), "full_victus")

            # Verify capability table sanity
            self.assertFalse(profile_capabilities("virtualbox")["power_profile"])
            self.assertTrue(profile_capabilities("celeron_compact")["sleep_inhibit"])
            self.assertTrue(profile_capabilities("full_victus")["ollama_unload"])

    def test_crash_safe_run_restores_on_nonzero_exit_and_sigint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "run.json"
            h = FakeOpsHarness(profile="full_victus", current_power="balanced")
            ops = h.build()

            captured: dict[str, object] = {}

            def _failing_game(argv: list[str], env: dict[str, str]) -> int:
                # Inside the running game, state file MUST exist and MANGOHUD=1 MUST be set
                captured["active_during_run"] = is_game_mode_active(st_path)
                captured["argv"] = argv
                captured["mangohud"] = env.get("MANGOHUD")
                return 42

            rc, info = run_with_game_mode(
                ["./my-game", "--fullscreen"],
                hud=True,
                keep_bridge=True,
                state_path=st_path,
                ops=ops,
                runner=_failing_game,
            )
            self.assertEqual(rc, 42)
            self.assertTrue(captured["active_during_run"])
            self.assertEqual(captured["argv"], ["/usr/bin/gamemoderun", "./my-game", "--fullscreen"])
            self.assertEqual(captured["mangohud"], "1")
            self.assertTrue(info["restored"])
            # Everything restored after crash / non-zero exit
            self.assertFalse(st_path.exists())
            self.assertEqual(h.power_set_calls, ["performance", "balanced"])
            self.assertEqual(h.inhibitor_stops, [42420])
            self.assertEqual(h.ipc_calls, ["game-mode-enter", "game-mode-exit"])

            # Simulate SIGINT interruption mid-game
            h2 = FakeOpsHarness(profile="full_victus", current_power="power-saver")
            ops2 = h2.build()

            def _interrupted_game(_argv: list[str], _env: dict[str, str]) -> int:
                self.assertTrue(is_game_mode_active(st_path))
                raise KeyboardInterrupt("SIGINT")

            rc2, _ = run_with_game_mode(
                ["./my-game"], state_path=st_path, ops=ops2, runner=_interrupted_game
            )
            self.assertEqual(rc2, 130)
            self.assertFalse(st_path.exists())
            self.assertEqual(h2.power_set_calls, ["performance", "power-saver"])
            self.assertEqual(h2.inhibitor_stops, [42420])
            self.assertEqual(h2.ipc_calls, ["game-mode-enter", "game-mode-exit"])

    def test_state_file_fails_closed_when_xdg_runtime_dir_unset(self) -> None:
        from unittest import mock

        with self.assertRaises(RuntimeError):
            state_file_path(environ={})
        with self.assertRaises(RuntimeError):
            state_file_path(environ={"XDG_RUNTIME_DIR": "relative/dir"})

        with tempfile.TemporaryDirectory() as tmp:
            missing_dir = str((Path(tmp) / "does-not-exist").resolve())
            with self.assertRaises(RuntimeError):
                state_file_path(environ={"XDG_RUNTIME_DIR": missing_dir})

            # Reject runtime dir owned by a foreign UID
            fake_stat = os.stat_result((stat.S_IFDIR | 0o700, 1, 1, 1, 99999, 99999, 0, 0, 0, 0))
            with mock.patch("os.getuid", return_value=1000, create=True), mock.patch(
                "os.lstat", return_value=fake_stat
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    state_file_path(environ={"XDG_RUNTIME_DIR": str(Path(tmp).resolve())})
                self.assertIn("owned by uid 99999", str(ctx.exception))

            # Reject symlinked runtime dir
            fake_symlink = os.stat_result((stat.S_IFLNK | 0o777, 1, 1, 1, 1000, 1000, 0, 0, 0, 0))
            with mock.patch("os.getuid", return_value=1000, create=True), mock.patch(
                "os.lstat", return_value=fake_symlink
            ):
                with self.assertRaises(RuntimeError):
                    state_file_path(environ={"XDG_RUNTIME_DIR": str(Path(tmp).resolve())})

    def test_secure_temp_file_rollback_unlink_errors_killpg_and_stale_recovery(self) -> None:
        import signal
        from unittest import mock
        from host import game_mode
        from host.game_mode import (
            _terminate_child_process_group,
            recover_stale_game_mode,
            remove_state_file,
            write_state_file,
        )

        # Verify source uses O_EXCL + secrets random temp file (never O_TRUNC / fixed .json.tmp)
        gm_src = (UI_ROOT / "host" / "game_mode.py").read_text(encoding="utf-8")
        self.assertIn("os.O_EXCL", gm_src)
        self.assertIn("O_NOFOLLOW", gm_src)
        self.assertNotIn("os.O_TRUNC", gm_src)
        self.assertIn("start_new_session=True", gm_src)

        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "juno-game-mode.json"

            # 1. Initial state is persisted BEFORE mutating power/inhibitor, and mutations roll back on failure
            events: list[str] = []
            h_fail = FakeOpsHarness(profile="full_victus", current_power="balanced", inhibitor_pid=55555)
            base_ops = h_fail.build()

            def _tracked_set_power(prof: str) -> bool:
                events.append(f"power:{prof}:state_exists={st_path.is_file()}")
                return base_ops.set_power_profile(prof)

            def _tracked_start_inh() -> int | None:
                events.append(f"inh_start:state_exists={st_path.is_file()}")
                return base_ops.start_inhibitor()

            def _exploding_unload() -> list[str]:
                raise RuntimeError("simulated mutation failure")

            fail_ops = SystemOps(
                send_ipc=base_ops.send_ipc,
                get_power_profile=base_ops.get_power_profile,
                set_power_profile=_tracked_set_power,
                start_inhibitor=_tracked_start_inh,
                stop_inhibitor=base_ops.stop_inhibitor,
                unload_ollama=_exploding_unload,
                signal_monitors=base_ops.signal_monitors,
                which=base_ops.which,
                now_iso=base_ops.now_iso,
                detect_profile=base_ops.detect_profile,
            )

            with self.assertRaises(RuntimeError):
                enter_game_mode(state_path=st_path, ops=fail_ops)

            # State file existed BEFORE power & inhibitor mutated, and both were rolled back cleanly
            self.assertEqual(events[0], "power:performance:state_exists=True")
            self.assertEqual(events[1], "inh_start:state_exists=True")
            self.assertEqual(events[2], "power:balanced:state_exists=True")
            self.assertEqual(h_fail.inhibitor_stops, [55555])
            self.assertFalse(st_path.exists())

            # 2. Unlink failure is logged and surfaced (never silently swallowed)
            write_state_file(st_path, {"active": True, "previous": {"power_profile": "balanced"}})
            with mock.patch("os.unlink", side_effect=PermissionError("read-only runtime dir")):
                ok_un, err_un = remove_state_file(st_path)
                self.assertFalse(ok_un)
                self.assertIn("read-only runtime dir", err_un)
                ex_err = exit_game_mode(state_path=st_path, ops=FakeOpsHarness().build())
                self.assertFalse(ex_err["ok"])
                self.assertIn("read-only runtime dir", ex_err["unlink_error"])

            # 3. Stale `owner_pid` recovery: live owner is preserved; dead owner restores dock & power profile
            h_rec = FakeOpsHarness(profile="full_victus", current_power="performance")
            ops_rec = h_rec.build()
            write_state_file(
                st_path,
                {
                    "active": True,
                    "owner_pid": 88888,
                    "profile": "full_victus",
                    "previous": {"power_profile": "balanced"},
                    "inhibitor_pid": 42420,
                },
            )
            alive_res = recover_stale_game_mode(
                state_path=st_path, ops=ops_rec, pid_alive_fn=lambda pid: pid == 88888
            )
            self.assertFalse(alive_res["recovered"])
            self.assertEqual(alive_res["reason"], "owner_alive")
            self.assertTrue(st_path.is_file())

            dead_res = recover_stale_game_mode(
                state_path=st_path, ops=ops_rec, pid_alive_fn=lambda _pid: False
            )
            self.assertTrue(dead_res["recovered"])
            self.assertEqual(dead_res["reason"], "dead_owner_pid")
            self.assertFalse(st_path.exists())
            self.assertEqual(h_rec.power_set_calls, ["balanced"])
            self.assertEqual(h_rec.inhibitor_stops, [42420])
            self.assertIn("game-mode-exit", h_rec.ipc_calls)

        # 4. Process-group termination via os.killpg on child spawned with start_new_session=True
        class _FakeChildProc:
            pid = 76543

            def __init__(self) -> None:
                self.waited = False

            def poll(self) -> int | None:
                return 0 if self.waited else None

            def wait(self, timeout: float | None = None) -> int:
                self.waited = True
                return 0

            def terminate(self) -> None:
                self.waited = True

        killpg_calls: list[tuple[int, int]] = []
        fake_child = _FakeChildProc()
        with mock.patch.object(game_mode.os, "killpg", side_effect=lambda pg, sig: killpg_calls.append((pg, sig)), create=True), mock.patch.object(
            game_mode.os, "getpgid", side_effect=lambda pid: pid, create=True
        ):
            _terminate_child_process_group(fake_child)  # type: ignore[arg-type]
        self.assertEqual(killpg_calls, [(76543, signal.SIGTERM)])


class TestGameModeIPCMonitorCommandsAndUI(unittest.TestCase):
    def test_ipc_parses_game_mode_dock_and_dnd_commands(self) -> None:
        self.assertEqual(parse_ipc_line("game-mode-enter"), ("game-mode-enter", {}))
        self.assertEqual(parse_ipc_line("game-mode-exit"), ("game-mode-exit", {}))
        self.assertEqual(parse_ipc_line("set-dock-hidden true"), ("set-dock-hidden", {"value": "true"}))
        self.assertEqual(parse_ipc_line("set-dock-hidden false"), ("set-dock-hidden", {"value": "false"}))
        self.assertEqual(parse_ipc_line("set-dnd on"), ("set-dnd", {"value": "true"}))
        self.assertEqual(parse_ipc_line("set-dnd off"), ("set-dnd", {"value": "false"}))

    def test_monitor_polling_pauses_under_signal_or_state_file(self) -> None:
        self.assertFalse(should_pause_monitor_polling(False, False))
        self.assertTrue(should_pause_monitor_polling(True, False))
        self.assertTrue(should_pause_monitor_polling(False, True))
        self.assertTrue(should_pause_monitor_polling(True, True))

    def test_commands_toml_registration_preserves_user_entries_and_surfaces_in_guide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cmd_toml = Path(tmp) / "commands.toml"
            cmd_toml.write_text(
                'schema_version = 1\n'
                '[[commands]]\n'
                'id = "custom-hello"\n'
                'trigger = "jn /hello"\n'
                'category = "custom"\n'
                'description = "User custom command"\n'
                'show_in_guide = true\n',
                encoding="utf-8",
            )
            added = ensure_game_mode_commands(cmd_toml)
            self.assertEqual(added, ["jn /game on", "jn /game off", "jn /game status", "jn /game run"])

            # Second run is strictly idempotent (zero duplicates)
            added2 = ensure_game_mode_commands(cmd_toml)
            self.assertEqual(added2, [])

            # Existing user command preserved + all 4 Game Mode commands load in `? Guide`
            loaded = load_guide_commands(commands_toml=cmd_toml)
            by_trigger = {c["trigger"]: c for c in loaded}
            self.assertIn("jn /hello", by_trigger)
            for trig in ("jn /game on", "jn /game off", "jn /game status", "jn /game run"):
                self.assertIn(trig, by_trigger)
                self.assertEqual(by_trigger[trig]["category"], "Game Mode")

    def test_shell_toml_persists_game_mode_auto_detect_and_ui_has_hairline_controls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shell_toml = Path(tmp) / "shell.toml"
            boot_toml = Path(tmp) / "boot.toml"
            hw_toml = Path(tmp) / "hw.toml"

            st0 = load_shell_state(shell_toml, boot_toml, hw_toml)
            self.assertFalse(st0.game_mode_auto_detect)

            save_shell_updates(
                {"gameModeAutoDetect": True},
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )
            st1 = load_shell_state(shell_toml, boot_toml, hw_toml)
            self.assertTrue(st1.game_mode_auto_detect)
            self.assertTrue(st1.to_frontend_dict()["gameModeAutoDetect"])

        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        self.assertIn('id="gBtnGameMode"', cp)
        self.assertIn('id="cBtnGameMode"', cp)
        self.assertIn('id="swGameAutoDetect"', cp)
        self.assertIn("Auto-detect Fullscreen Games", cp)
        self.assertIn("Game Mode Active", cp)
        self.assertNotIn("backdrop-filter:", cp)

        setup_sh = (UI_ROOT / "setup-in-vm.sh").read_text(encoding="utf-8")
        self.assertIn("/usr/local/bin/juno-game-mode", setup_sh)
        self.assertIn("ensure_game_mode_commands", setup_sh)


if __name__ == "__main__":
    unittest.main()
