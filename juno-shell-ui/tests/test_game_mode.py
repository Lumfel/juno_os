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


class TestDualAuditGameModeHardening(unittest.TestCase):
    @staticmethod
    def _write_fake_proc(
        root: Path,
        pid: int,
        comm: str,
        argv: list[str] | None,
        starttime: int | None,
    ) -> Path:
        pdir = root / str(pid)
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "comm").write_text(comm + "\n", encoding="utf-8")
        if argv is not None:
            raw_cmd = b"\x00".join(a.encode("utf-8") for a in argv) + b"\x00"
            (pdir / "cmdline").write_bytes(raw_cmd)
        if starttime is not None:
            # Field 1=pid, Field 2=(comm), Field 3=state (rest[0]) ... Field 22=starttime (rest[19])
            rest = ["S"] + ["0"] * 18 + [str(starttime), "0", "0"]
            (pdir / "stat").write_text(f"{pid} ({comm}) " + " ".join(rest) + "\n", encoding="utf-8")
        return pdir

    def test_manual_on_survives_recover_while_dead_run_recovers(self) -> None:
        from host.game_mode import recover_game_mode

        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "juno-game-mode.json"
            h = FakeOpsHarness(profile="full_victus", current_power="balanced")
            ops = h.build()

            # 1. Manual `on` stores mode="manual", owner_pid=None, owner_start_time=None
            res_on = enter_game_mode(mode="manual", state_path=st_path, ops=ops)
            self.assertTrue(res_on["ok"])
            saved = read_state_file(st_path)
            assert saved is not None
            self.assertEqual(saved["mode"], "manual")
            self.assertIsNone(saved["owner_pid"])
            self.assertIsNone(saved["owner_start_time"])

            # Shell restart invokes `recover_game_mode`: manual session MUST survive untouched
            rec_manual = recover_game_mode(state_path=st_path, ops=ops)
            self.assertTrue(rec_manual["ok"])
            self.assertFalse(rec_manual["recovered"])
            self.assertEqual(rec_manual["reason"], "manual_mode")
            self.assertTrue(st_path.is_file())
            self.assertEqual(h.inhibitor_stops, [])
            self.assertEqual(h.power_set_calls, ["performance"])

            # Cleanly exit manual session
            self.assertTrue(exit_game_mode(state_path=st_path, ops=ops)["ok"])

            # 2. `run` mode stores mode="run", owner_pid, and owner_start_time
            h_run = FakeOpsHarness(profile="full_victus", current_power="balanced")
            base_run_ops = h_run.build()
            run_ops = SystemOps(
                send_ipc=base_run_ops.send_ipc,
                get_power_profile=base_run_ops.get_power_profile,
                set_power_profile=base_run_ops.set_power_profile,
                start_inhibitor=base_run_ops.start_inhibitor,
                stop_inhibitor=base_run_ops.stop_inhibitor,
                unload_ollama=base_run_ops.unload_ollama,
                signal_monitors=base_run_ops.signal_monitors,
                which=base_run_ops.which,
                now_iso=base_run_ops.now_iso,
                detect_profile=base_run_ops.detect_profile,
                read_pid_start_time=lambda pid: 777111 if pid == 91234 else 888222,
            )
            enter_game_mode(mode="run", owner_pid=91234, state_path=st_path, ops=run_ops)
            saved_run = read_state_file(st_path)
            assert saved_run is not None
            self.assertEqual(saved_run["mode"], "run")
            self.assertEqual(saved_run["owner_pid"], 91234)
            self.assertEqual(saved_run["owner_start_time"], 777111)
            self.assertEqual(saved_run["inhibitor_start_time"], 888222)

            rec_dead = recover_game_mode(
                state_path=st_path, ops=run_ops, pid_alive_fn=lambda _pid, _st: False
            )
            self.assertTrue(rec_dead["recovered"])
            self.assertEqual(rec_dead["reason"], "dead_owner_pid")
            self.assertFalse(st_path.exists())
            self.assertEqual(h_run.power_set_calls, ["performance", "balanced"])

    def test_pid_reuse_rejection_via_start_time_and_inhibitor_cmdline_verification(self) -> None:
        from unittest import mock
        from host.game_mode import (
            _default_is_pid_alive,
            _default_start_inhibitor,
            _default_stop_inhibitor,
        )

        with tempfile.TemporaryDirectory() as tmp:
            proc_root = Path(tmp)
            # 1. Owner PID check: exact start time + python3 matches; start-time mismatch or wrong exe rejected
            self._write_fake_proc(
                proc_root,
                5150,
                "python3",
                ["/usr/bin/python3", "/opt/juno/host/game_mode.py", "run", "--", "./game"],
                starttime=314159,
            )
            self.assertTrue(
                _default_is_pid_alive(
                    5150, 314159, expected_exe="python3", proc_root=proc_root
                )
            )
            # PID reused by a newer python3 process (starttime changed) -> MUST return False
            self.assertFalse(
                _default_is_pid_alive(
                    5150, 111111, expected_exe="python3", proc_root=proc_root
                )
            )
            # PID reused by unrelated binary -> MUST return False
            self.assertFalse(
                _default_is_pid_alive(
                    5150, 314159, expected_exe="firefox", proc_root=proc_root
                )
            )

            # 2. Inhibitor stop check:
            # Generic `sleep 60` MUST NEVER match (previously `"sleep" in raw` matched any user sleep!)
            self._write_fake_proc(
                proc_root,
                6001,
                "sleep",
                ["/usr/bin/sleep", "60"],
                starttime=500000,
            )
            killed: list[tuple[str, int, int]] = []
            self.assertFalse(
                _default_stop_inhibitor(
                    6001,
                    500000,
                    proc_root=proc_root,
                    killpg_fn=lambda pg, sig: killed.append(("killpg", pg, sig)),
                    kill_fn=lambda p, sig: killed.append(("kill", p, sig)),
                )
            )
            self.assertEqual(killed, [])

            # Missing `/proc/<pid>/cmdline` MUST NEVER fall through to killpg/kill
            self._write_fake_proc(proc_root, 6002, "systemd-inhibit", None, starttime=500000)
            self.assertFalse(
                _default_stop_inhibitor(
                    6002,
                    500000,
                    proc_root=proc_root,
                    killpg_fn=lambda pg, sig: killed.append(("killpg", pg, sig)),
                    kill_fn=lambda p, sig: killed.append(("kill", p, sig)),
                )
            )
            self.assertEqual(killed, [])

            # Exact `systemd-inhibit` argv[0] basename WITH wrong start time -> REJECTED
            self._write_fake_proc(
                proc_root,
                6003,
                "systemd-inhibit",
                ["/usr/bin/systemd-inhibit", "--what=idle:sleep", "sleep", "infinity"],
                starttime=999999,
            )
            self.assertFalse(
                _default_stop_inhibitor(
                    6003,
                    500000,
                    proc_root=proc_root,
                    killpg_fn=lambda pg, sig: killed.append(("killpg", pg, sig)),
                    kill_fn=lambda p, sig: killed.append(("kill", p, sig)),
                )
            )
            self.assertEqual(killed, [])

            # Exact `systemd-inhibit` argv[0] basename WITH matching start time -> ALLOWED
            self.assertTrue(
                _default_stop_inhibitor(
                    6003,
                    999999,
                    proc_root=proc_root,
                    killpg_fn=lambda pg, sig: killed.append(("killpg", pg, sig)),
                    kill_fn=lambda p, sig: killed.append(("kill", p, sig)),
                )
            )
            self.assertEqual(len(killed), 1)
            self.assertEqual(killed[0][1], 6003)

            # 3. `_default_start_inhibitor` returns None if systemd-inhibit dies immediately after spawn
            class _DeadInhibitorProc:
                pid = 6099

                def poll(self) -> int | None:
                    return 1

                def wait(self, timeout: float | None = None) -> int:
                    return 1

            with mock.patch("shutil.which", return_value="/usr/bin/systemd-inhibit"), mock.patch(
                "sys.platform", "linux"
            ), mock.patch("subprocess.Popen", return_value=_DeadInhibitorProc()):
                self.assertIsNone(_default_start_inhibitor(settle_sec=0.0))

    def test_safe_signal_monitors_ignores_vim_pytest_and_untrusted_paths(self) -> None:
        from host.game_mode import (
            MONITOR_SCRIPT_PATH,
            _default_signal_monitors,
            is_juno_monitor_cmdline,
        )

        # Direct unit checks on argv classifier
        self.assertTrue(
            is_juno_monitor_cmdline(["/usr/bin/python3", str(MONITOR_SCRIPT_PATH)])
        )
        self.assertTrue(
            is_juno_monitor_cmdline(["python3.13", "-B", "-u", str(MONITOR_SCRIPT_PATH)])
        )
        # Dangerous false-positive cases that previously received lethal SIGUSR1:
        self.assertFalse(is_juno_monitor_cmdline(["vim", str(MONITOR_SCRIPT_PATH)]))
        self.assertFalse(is_juno_monitor_cmdline(["/usr/bin/nvim", "juno_monitor.py"]))
        self.assertFalse(
            is_juno_monitor_cmdline(["/usr/bin/python3", "-m", "pytest", str(MONITOR_SCRIPT_PATH)])
        )
        self.assertFalse(
            is_juno_monitor_cmdline(["/usr/bin/python3", "-c", f"open({str(MONITOR_SCRIPT_PATH)!r})"])
        )
        self.assertFalse(
            is_juno_monitor_cmdline(["/usr/bin/python3", str(MONITOR_SCRIPT_PATH), "--dry-run"])
        )
        self.assertFalse(
            is_juno_monitor_cmdline(["/usr/bin/python3", "/tmp/untrusted/juno_monitor.py"])
        )

        # Full /proc directory scan test
        with tempfile.TemporaryDirectory() as tmp:
            proc_root = Path(tmp)
            self._write_fake_proc(
                proc_root, 2001, "vim", ["vim", str(MONITOR_SCRIPT_PATH)], 100
            )
            self._write_fake_proc(
                proc_root,
                2002,
                "python3",
                ["/usr/bin/python3", "-m", "pytest", "tests/test_juno_monitor.py"],
                101,
            )
            self._write_fake_proc(
                proc_root,
                2003,
                "python3",
                ["/usr/bin/python3", "/tmp/juno_monitor.py"],
                102,
            )
            self._write_fake_proc(
                proc_root,
                2004,
                "python3",
                ["/usr/bin/python3", "-B", str(MONITOR_SCRIPT_PATH)],
                103,
            )

            signaled_pids: list[int] = []
            count = _default_signal_monitors(
                True,
                proc_root=proc_root,
                expected_script=MONITOR_SCRIPT_PATH,
                kill_fn=lambda pid, _sig: signaled_pids.append(pid),
            )
            self.assertEqual(count, 1)
            self.assertEqual(signaled_pids, [2004])

    def test_flock_serialization_prevents_concurrent_power_profile_corruption(self) -> None:
        import threading
        import time
        from host.game_mode import game_mode_lock, lock_file_path_for

        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "juno-game-mode.json"

            # 1. Verify `game_mode_lock` acquires & releases flock on `juno-game-mode.lock` and supports re-entry
            flock_ops: list[int] = []
            with game_mode_lock(st_path, flock_fn=lambda _fd, op: flock_ops.append(op)) as lpath:
                self.assertEqual(lpath, lock_file_path_for(st_path))
                self.assertTrue(lpath.is_file())
                # Re-entrant acquisition in same thread (used by recover -> exit_game_mode) must not deadlock
                with game_mode_lock(st_path, flock_fn=lambda _fd, op: flock_ops.append(op)):
                    pass
            self.assertEqual(len(flock_ops), 2)  # 1 LOCK_EX + 1 LOCK_UN

            # 2. Concurrent threads calling `enter_game_mode` simultaneously must serialize cleanly
            # and NEVER overwrite `previous.power_profile` ("balanced") with `"performance"`.
            shared_power = {"cur": "balanced"}
            enter_results: list[dict[str, object]] = []
            barrier = threading.Barrier(2)

            def _slow_set_power(prof: str) -> bool:
                time.sleep(0.03)
                shared_power["cur"] = prof
                return True

            def _worker() -> None:
                h = FakeOpsHarness(profile="full_victus")
                base = h.build()
                ops = SystemOps(
                    send_ipc=base.send_ipc,
                    get_power_profile=lambda: shared_power["cur"],
                    set_power_profile=_slow_set_power,
                    start_inhibitor=base.start_inhibitor,
                    stop_inhibitor=base.stop_inhibitor,
                    unload_ollama=base.unload_ollama,
                    signal_monitors=base.signal_monitors,
                    which=base.which,
                    now_iso=base.now_iso,
                    detect_profile=base.detect_profile,
                )
                barrier.wait()
                enter_results.append(enter_game_mode(state_path=st_path, ops=ops))

            t1 = threading.Thread(target=_worker)
            t2 = threading.Thread(target=_worker)
            t1.start()
            t2.start()
            t1.join()
            t2.join()

            self.assertEqual(len(enter_results), 2)
            already_flags = sorted(bool(r["already_active"]) for r in enter_results)
            self.assertEqual(already_flags, [False, True])
            saved = read_state_file(st_path)
            assert saved is not None
            self.assertEqual(saved["previous"]["power_profile"], "balanced")

    def test_corrupt_wrong_type_state_files_runtime_perms_base_exception_rollback_and_exit_failure(self) -> None:
        from unittest import mock
        from host.game_mode import _format_human_status, main, recover_game_mode

        with tempfile.TemporaryDirectory() as tmp:
            # 1. Runtime dir with group/world write bits (`0o720` / `0o777`) MUST be rejected
            gw_stat = os.stat_result((stat.S_IFDIR | 0o720, 1, 1, 1, 1000, 1000, 0, 0, 0, 0))
            with mock.patch("os.getuid", return_value=1000, create=True), mock.patch(
                "os.lstat", return_value=gw_stat
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    state_file_path(environ={"XDG_RUNTIME_DIR": str(Path(tmp).resolve())})
                self.assertIn("group/world write", str(ctx.exception))

            st_path = Path(tmp) / "juno-game-mode.json"
            ops = FakeOpsHarness(profile="full_victus").build()

            # 2. Truncated/corrupt JSON is distinguished from clean inactive and cleaned by `recover` / `off`
            st_path.write_text("{corrupt-json", encoding="utf-8")
            st_corrupt = get_game_mode_status(state_path=st_path, ops=ops)
            self.assertFalse(st_corrupt["active"])
            self.assertTrue(st_corrupt["corrupt"])
            self.assertIn("Corrupt JSON", st_corrupt["warning"])
            self.assertIn("Warning:", _format_human_status(st_corrupt))

            rec_corrupt = recover_game_mode(state_path=st_path, ops=ops)
            self.assertTrue(rec_corrupt["recovered"])
            self.assertTrue(rec_corrupt["corrupt"])
            self.assertFalse(st_path.exists())

            # 3. Wrong-type fields in JSON NEVER raise TypeError in `get_game_mode_status` / `_format_human_status`
            st_path.write_text(
                json.dumps(
                    {
                        "active": True,
                        "mode": 999,
                        "profile": ["bad"],
                        "previous": "not-a-dict",
                        "inhibitor_pid": "not-an-int",
                        "ollama_unloaded": 42,
                        "skipped": {"wrong": True},
                        "command": 12345,
                    }
                ),
                encoding="utf-8",
            )
            st_types = get_game_mode_status(state_path=st_path, ops=ops)
            self.assertTrue(st_types["active"])
            self.assertTrue(st_types["corrupt"])
            rendered = _format_human_status(st_types)
            self.assertIn("Juno Game Mode: ACTIVE", rendered)
            self.assertIn("Warning:", rendered)
            self.assertTrue(exit_game_mode(state_path=st_path, ops=ops)["ok"])
            self.assertFalse(st_path.exists())

            # 4. `KeyboardInterrupt` (`BaseException`) mid-`enter_game_mode` rolls back inhibitor & power
            h_kb = FakeOpsHarness(profile="full_victus", current_power="balanced", inhibitor_pid=64646)
            base_kb = h_kb.build()

            def _ctrl_c_unload() -> list[str]:
                raise KeyboardInterrupt("Ctrl-C during enter")

            kb_ops = SystemOps(
                send_ipc=base_kb.send_ipc,
                get_power_profile=base_kb.get_power_profile,
                set_power_profile=base_kb.set_power_profile,
                start_inhibitor=base_kb.start_inhibitor,
                stop_inhibitor=base_kb.stop_inhibitor,
                unload_ollama=_ctrl_c_unload,
                signal_monitors=base_kb.signal_monitors,
                which=base_kb.which,
                now_iso=base_kb.now_iso,
                detect_profile=base_kb.detect_profile,
            )
            with self.assertRaises(KeyboardInterrupt):
                enter_game_mode(state_path=st_path, ops=kb_ops)
            self.assertEqual(h_kb.inhibitor_stops, [64646])
            self.assertEqual(h_kb.power_set_calls, ["performance", "balanced"])
            self.assertFalse(st_path.exists())

            # 5. Power-profile restoration failure in `exit_game_mode` sets `ok=False`, warning, and non-zero CLI rc
            enter_game_mode(state_path=st_path, ops=FakeOpsHarness(current_power="balanced").build())
            fail_restore_ops = SystemOps(
                send_ipc=lambda _c: (True, ""),
                get_power_profile=lambda: "performance",
                set_power_profile=lambda _p: False,
                start_inhibitor=lambda: None,
                stop_inhibitor=lambda _pid: True,
                unload_ollama=lambda: [],
                signal_monitors=lambda _p: 0,
                which=lambda _n: None,
                now_iso=lambda: "2026-12-30T15:00:00+08:00",
                detect_profile=lambda: "full_victus",
            )
            ex_fail = exit_game_mode(state_path=st_path, ops=fail_restore_ops)
            self.assertFalse(ex_fail["ok"])
            self.assertTrue(any("Failed to restore previous power profile" in w for w in ex_fail["warnings"]))

            with mock.patch("host.game_mode.exit_game_mode", return_value=ex_fail):
                self.assertEqual(main(["off"]), 1)

    def test_run_sighup_permission_error_and_negative_signal_exit_codes(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "run-signals.json"

            # 1. Negative subprocess signal exit code (`-9` SIGKILL -> `137`, `-15` SIGTERM -> `143`)
            h1 = FakeOpsHarness(profile="virtualbox")
            rc_sig9, _ = run_with_game_mode(
                ["./game"],
                state_path=st_path,
                ops=h1.build(),
                runner=lambda _a, _e: -9,
            )
            self.assertEqual(rc_sig9, 137)
            self.assertFalse(st_path.exists())

            # 2. `PermissionError` returns POSIX 126 and restores Game Mode cleanly
            h2 = FakeOpsHarness(profile="full_victus", current_power="balanced")

            def _perm_denied(_a: list[str], _e: dict[str, str]) -> int:
                raise PermissionError("Permission denied")

            rc_perm, _ = run_with_game_mode(
                ["./non-exec-game"],
                state_path=st_path,
                ops=h2.build(),
                runner=_perm_denied,
            )
            self.assertEqual(rc_perm, 126)
            self.assertFalse(st_path.exists())
            self.assertEqual(h2.power_set_calls, ["performance", "balanced"])

            # 3. `SIGHUP` handler registration & cleanup (when SIGHUP exists or is simulated)
            gm_src = (UI_ROOT / "host" / "game_mode.py").read_text(encoding="utf-8")
            self.assertIn('"SIGHUP"', gm_src)
            self.assertIn('"SIGQUIT"', gm_src)

            h3 = FakeOpsHarness(profile="full_victus", current_power="balanced")
            registered_sigs: list[int] = []
            installed_handlers: dict[int, object] = {}
            sig_mod = __import__("signal")
            orig_signal_fn = sig_mod.signal

            def _spy_getsignal(sig_num: int) -> object:
                return sig_mod.SIG_DFL

            def _spy_signal(sig_num: int, handler: object):
                registered_sigs.append(int(sig_num))
                installed_handlers[int(sig_num)] = handler
                if int(sig_num) in (1, 3) and not hasattr(sig_mod, "SIGHUP"):
                    return sig_mod.SIG_DFL
                return orig_signal_fn(sig_num, handler)

            def _sighup_runner(_a: list[str], _e: dict[str, str]) -> int:
                # Simulate SIGHUP firing while the game is running (e.g. closing Terminal)
                hup_handler = installed_handlers[1]
                assert callable(hup_handler)
                hup_handler(1, None)
                return 0

            with mock.patch("host.game_mode.signal.SIGHUP", 1, create=True), mock.patch(
                "host.game_mode.signal.SIGQUIT", 3, create=True
            ), mock.patch("host.game_mode.signal.getsignal", side_effect=_spy_getsignal), mock.patch(
                "host.game_mode.signal.signal", side_effect=_spy_signal
            ):
                rc_hup, _ = run_with_game_mode(
                    ["./game"],
                    state_path=st_path,
                    ops=h3.build(),
                    runner=_sighup_runner,
                )
            # SIGHUP exits with 128 + 1 = 129 and restores power profile + removes state file
            self.assertEqual(rc_hup, 129)
            self.assertFalse(st_path.exists())
            self.assertEqual(h3.power_set_calls, ["performance", "balanced"])
            self.assertIn(1, registered_sigs)
            self.assertIn(3, registered_sigs)

    def test_ollama_unload_enforces_total_2_5s_deadline_and_bypasses_proxy(self) -> None:
        from unittest import mock
        from host.game_mode import _default_unload_ollama

        fake_clock = {"t": 100.0}
        seen_calls: list[tuple[str, float]] = []

        class _FakeResp:
            def __init__(self, body: bytes) -> None:
                self._body = body

            def read(self) -> bytes:
                return self._body

            def __enter__(self) -> "_FakeResp":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

        class _FakeOpener:
            def open(self, req: object, timeout: float = 1.0) -> _FakeResp:
                url = getattr(req, "full_url", "")
                seen_calls.append((url, float(timeout)))
                if url.endswith("/api/ps"):
                    fake_clock["t"] += 0.5
                    payload = {
                        "models": [
                            {"name": "model-a:7b"},
                            {"name": "model-b:13b"},
                            {"name": "model-c:70b"},
                        ]
                    }
                    return _FakeResp(json.dumps(payload).encode("utf-8"))
                # First unload takes 2.1s -> total elapsed becomes 2.6s (> 2.5s budget), so models b & c are skipped!
                fake_clock["t"] += 2.1
                return _FakeResp(b"{}")

        with mock.patch.dict(os.environ, {"HTTP_PROXY": "http://192.0.2.99:8080"}, clear=False):
            unloaded = _default_unload_ollama(
                max_budget_sec=2.5,
                clock_fn=lambda: fake_clock["t"],
                opener=_FakeOpener(),
            )
        self.assertEqual(unloaded, ["model-a:7b"])
        # Only /api/ps + first model /api/generate were called before the 2.5s wall-clock budget expired
        self.assertEqual(len(seen_calls), 2)
        self.assertLessEqual(seen_calls[0][1], 0.6)
        self.assertLessEqual(seen_calls[1][1], 2.0)

        # Verify source explicitly installs ProxyHandler({}) so HTTP_PROXY cannot intercept loopback
        gm_src = (UI_ROOT / "host" / "game_mode.py").read_text(encoding="utf-8")
        self.assertIn("ProxyHandler({})", gm_src)

    def test_shell_startup_unlock_resync_and_serialized_ui_toggle(self) -> None:
        from host.juno_shell_ui import (
            is_ipc_allowed_while_locked,
            reconcile_shell_game_mode_state,
        )

        # 1. `game-mode-enter` and `game-mode-exit` are permitted while screen is locked so exiting a game
        # under lock never leaves the shell desynced (while overlays/panel remain strictly blocked).
        self.assertTrue(is_ipc_allowed_while_locked("game-mode-enter", True))
        self.assertTrue(is_ipc_allowed_while_locked("game-mode-exit", True))
        self.assertFalse(is_ipc_allowed_while_locked("toggle-panel", True))

        # 2. `reconcile_shell_game_mode_state` syncs shell dock/FX/DND state on startup and unlock
        applied_states: list[bool] = []
        self.assertTrue(
            reconcile_shell_game_mode_state(
                lambda active: applied_states.append(active),
                active_check_fn=lambda: True,
            )
        )
        self.assertFalse(
            reconcile_shell_game_mode_state(
                lambda active: applied_states.append(active),
                active_check_fn=lambda: False,
            )
        )
        self.assertEqual(applied_states, [True, False])

        # 3. Verify Control Panel serializes Game Mode toggles without optimistic state inversion
        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        self.assertIn("function requestGameModeToggle(targetVal)", cp)
        self.assertIn("if (ui.gameModeBusy) return;", cp)
        self.assertIn("payload.gameModeBusy", cp)
        self.assertNotIn("ui.gameMode = !ui.gameMode;", cp)

    def test_game_mode_dock_hover_reveal_toggle_cli_and_niri_super_shift_g(self) -> None:
        from host.game_mode import toggle_game_mode
        from host.juno_shell_ui import _apply_dock_game_mode_geometry, is_ipc_allowed_while_locked

        # 1. `toggle_game_mode` atomically flips manual Game Mode ON then OFF
        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "toggle.json"
            h = FakeOpsHarness(profile="full_victus", current_power="balanced")
            ops = h.build()

            r1 = toggle_game_mode(state_path=st_path, ops=ops)
            self.assertTrue(r1["ok"])
            self.assertTrue(r1["active"])
            self.assertTrue(is_game_mode_active(st_path))

            r2 = toggle_game_mode(state_path=st_path, ops=ops)
            self.assertTrue(r2["ok"])
            self.assertFalse(r2["active"])
            self.assertFalse(is_game_mode_active(st_path))

        # 2. `_apply_dock_game_mode_geometry` sets `exclusive_zone=0` + compact `88x12` hover strip when
        # collapsed in Game Mode, expands to `1140x64` (`exclusive_zone=0`) when hovered, and restores
        # `exclusive_zone=72` when exiting Game Mode.
        class _FakeDockWin:
            def __init__(self) -> None:
                self.default_size = (0, 0)
                self.size_req = (0, 0)

            def set_default_size(self, w: int, h: int) -> None:
                self.default_size = (w, h)

            def set_size_request(self, w: int, h: int) -> None:
                self.size_req = (w, h)

        class _FakeLS:
            class Edge:
                TOP = "top"
                BOTTOM = "bottom"
                LEFT = "left"
                RIGHT = "right"

            def __init__(self) -> None:
                self.exclusive_zone: int | None = None
                self.margins: dict[str, int] = {}

            def is_supported(self) -> bool:
                return True

            def set_anchor(self, _w: object, _e: str, _v: bool) -> None:
                pass

            def set_margin(self, _w: object, edge: str, val: int) -> None:
                self.margins[edge] = val

            def set_exclusive_zone(self, _w: object, zone: int) -> None:
                self.exclusive_zone = zone

        dwin = _FakeDockWin()
        ls = _FakeLS()
        _apply_dock_game_mode_geometry(dwin, ls, "bottom", game_mode=True, revealed=False)
        self.assertEqual(ls.exclusive_zone, 0)
        self.assertEqual(dwin.default_size, (88, 12))
        self.assertEqual(ls.margins["bottom"], 0)

        _apply_dock_game_mode_geometry(dwin, ls, "bottom", game_mode=True, revealed=True)
        self.assertEqual(ls.exclusive_zone, 0)
        self.assertEqual(dwin.default_size, (1140, 64))
        self.assertEqual(ls.margins["bottom"], 8)

        _apply_dock_game_mode_geometry(dwin, ls, "bottom", game_mode=False, revealed=False)
        self.assertEqual(ls.exclusive_zone, 72)
        self.assertEqual(dwin.default_size, (1140, 64))

        # 3. `Super` (`toggle-panel`) IPC stays allowed when unlocked (including during Game Mode)
        self.assertTrue(is_ipc_allowed_while_locked("toggle-panel", False))

        # 4. Verify `dock.html` (`36px` x `4px` hover handle + `Game Mode · Exit`) & `config.kdl` (`Super+Shift+G`)
        dock_html = (WEB_DIR / "dock.html").read_text(encoding="utf-8")
        self.assertIn('id="dockGameHandle"', dock_html)
        self.assertIn("width: 36px;", dock_html)
        self.assertIn("height: 4px;", dock_html)
        self.assertIn("Game Mode · Exit", dock_html)
        self.assertIn("setDockGameReveal", dock_html)
        self.assertIn("ev.key === 'Escape' && dockGameMode && dockGameRevealed", dock_html)
        self.assertIn("setDockRevealedInGameMode(false)", dock_html)

        niri_kdl = (UI_ROOT.parent / "os-base" / "niri" / "config.kdl").read_text(encoding="utf-8")
        self.assertIn('Super+Shift+G { spawn "juno-game-mode" "toggle"; }', niri_kdl)


if __name__ == "__main__":
    unittest.main()
