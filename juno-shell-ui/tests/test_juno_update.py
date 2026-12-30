"""Offline unit tests for Juno Cloud Updates (`host/juno_update.py`, `jn /update`, systemd timer, UI)."""

from __future__ import annotations

import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest

UI_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = UI_ROOT / "web"
REPO_ROOT = UI_ROOT.parent
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.juno_update import (  # noqa: E402
    UpdateOps,
    apply_updates,
    build_deploy_plan,
    build_rollback_command,
    check_for_updates,
    detect_changed_layers,
    get_update_status,
    pick_latest_semver_tag,
    read_version_json,
    run_rollback,
    write_version_json,
)
from host.pty_backend import ensure_update_commands, load_guide_commands  # noqa: E402


class TestDiffLayerDetectionAndVersionJson(unittest.TestCase):
    def test_detect_changed_layers_and_selective_deploy_plan(self) -> None:
        paths = [
            "juno-shell-ui/web/control-panel.html",
            "shell-rust/crates/jn/src/main.rs",
            "vendor/juno_v2",
            "os-base/sysctl/99-juno-memory.conf",
            "README.md",
        ]
        layers = detect_changed_layers(paths)
        self.assertEqual(layers["juno-shell-ui"], ["juno-shell-ui/web/control-panel.html"])
        self.assertEqual(layers["shell-rust"], ["shell-rust/crates/jn/src/main.rs"])
        self.assertEqual(layers["juno-bridge"], ["vendor/juno_v2"])
        self.assertEqual(layers["os-base"], ["os-base/sysctl/99-juno-memory.conf"])
        self.assertEqual(layers["other"], ["README.md"])

        # Only UI changed -> ONLY juno-shell-ui deploy step is planned (never cargo or bridge or os-base!)
        ui_only = detect_changed_layers(["juno-shell-ui/web/dock.html", "os-base/niri/config.kdl"])
        plan = build_deploy_plan(ui_only, Path("/opt/juno_os"), with_system=False)
        self.assertEqual([s["layer"] for s in plan], ["juno-shell-ui"])
        self.assertIn("--skip-apt", plan[0]["argv"])

        # `--with-system` appends apt + flatpak steps cleanly
        plan_sys = build_deploy_plan(layers, Path("/opt/juno_os"), with_system=True)
        step_layers = [s["layer"] for s in plan_sys]
        self.assertEqual(
            step_layers,
            [
                "juno-shell-ui",
                "shell-rust",
                "shell-rust-install",
                "juno-bridge",
                "juno-bridge-restart",
                "system-apt",
                "system-flatpak",
            ],
        )

    def test_semver_tag_selection_handles_peeled_annotated_tags(self) -> None:
        raw = (
            "1111111111111111111111111111111111111111\trefs/tags/v1.0.2\n"
            "2222222222222222222222222222222222222222\trefs/tags/v1.0.10\n"
            "3333333333333333333333333333333333333333\trefs/tags/v1.0.10^{}\n"
            "4444444444444444444444444444444444444444\trefs/tags/not-a-semver\n"
        )
        picked = pick_latest_semver_tag(raw)
        self.assertEqual(picked, ("v1.0.10", "3333333333333333333333333333333333333333"))

    def test_version_json_read_write_round_trip_and_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "version.json"
            empty = read_version_json(vpath)
            self.assertEqual(empty["channel"], "stable")
            self.assertFalse(empty["update_available"])

            write_version_json(
                {
                    "version": "v1.0.4",
                    "commit": "abc1234",
                    "channel": "dev",
                    "last_checked": "2026-12-30T09:40:00+08:00",
                    "updated_at": "2026-12-30T09:45:00+08:00",
                    "pre_update_snapshot": "juno-pre-update-abc1234",
                    "update_available": True,
                },
                vpath,
            )
            self.assertTrue(vpath.is_file())
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(vpath.stat().st_mode), 0o600)

            loaded = read_version_json(vpath)
            self.assertEqual(loaded["version"], "v1.0.4")
            self.assertEqual(loaded["commit"], "abc1234")
            self.assertEqual(loaded["channel"], "dev")
            self.assertEqual(loaded["pre_update_snapshot"], "juno-pre-update-abc1234")
            self.assertTrue(loaded["update_available"])


class TestCloudUpdateApplyDryRunAndRollback(unittest.TestCase):
    def _make_fake_ops(
        self,
        *,
        diff_files: list[str],
        local_sha: str = "aaaaaaa",
        remote_sha: str = "bbbbbbb",
        tags_list: str = "v1.0.0\nv1.0.5\n",
        has_timeshift: bool = True,
    ) -> tuple[UpdateOps, list[list[str]]]:
        calls: list[list[str]] = []
        state = {"merged": False}

        def _run_cmd(argv: list[str], _cwd: Path | None, _timeout: float) -> tuple[int, str, str]:
            calls.append(list(argv))
            if argv[:3] == ["git", "rev-parse", "--short=7"]:
                return 0, (remote_sha[:7] if state["merged"] else local_sha[:7]), ""
            if argv[:2] == ["git", "rev-parse"] and argv[2] == "HEAD":
                return 0, ((remote_sha * 6)[:40] if state["merged"] else (local_sha * 6)[:40]), ""
            if argv[:3] == ["git", "rev-parse", "--abbrev-ref"]:
                return 0, "phase-4-liquid-glass-ui", ""
            if argv[:2] == ["git", "describe"]:
                return 0, ("v1.0.5" if state["merged"] else "v1.0.0"), ""
            if argv[:2] == ["git", "status"]:
                return 0, "", ""
            if argv[:2] == ["git", "ls-remote"]:
                return 0, f"{(remote_sha * 6)[:40]}\trefs/tags/v1.0.5\n{(remote_sha * 6)[:40]}\trefs/heads/phase-4-liquid-glass-ui\n", ""
            if argv[:2] == ["git", "fetch"]:
                return 0, "", ""
            if argv[:2] == ["git", "tag"]:
                return 0, tags_list, ""
            if argv[:3] == ["git", "diff", "--name-only"]:
                return 0, "\n".join(diff_files), ""
            if argv[:3] == ["git", "merge", "--ff-only"]:
                state["merged"] = True
                return 0, "Fast-forward", ""
            return 0, "ok", ""

        ops = UpdateOps(
            run_cmd=_run_cmd,
            check_bridge_health=lambda: True,
            check_shell_health=lambda: True,
            which=lambda name: f"/usr/bin/{name}" if (name != "timeshift" or has_timeshift) else None,
            now_iso=lambda: "2026-12-30T09:50:00+08:00",
        )
        return ops, calls

    def test_dry_run_check_apply_and_rollback_make_zero_mutations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "version.json"
            ops, calls = self._make_fake_ops(
                diff_files=["juno-shell-ui/web/desktop.html", "os-base/niri/config.kdl"]
            )

            chk = check_for_updates(channel="stable", dry_run=True, repo_root=Path(tmp), version_path=vpath, ops=ops)
            self.assertTrue(chk["ok"])
            self.assertTrue(chk["update_available"])
            self.assertEqual(chk["target_ref"], "v1.0.5")
            self.assertFalse(vpath.exists())

            app = apply_updates(channel="stable", dry_run=True, repo_root=Path(tmp), version_path=vpath, ops=ops)
            self.assertTrue(app["ok"])
            self.assertTrue(app["dry_run"])
            self.assertEqual(app["snapshot_planned"], "juno-pre-update-aaaaaaa")
            self.assertEqual(app["os_base_review"], ["os-base/niri/config.kdl"])
            self.assertEqual([s["layer"] for s in app["planned_steps"]], ["juno-shell-ui"])
            self.assertFalse(vpath.exists())
            # Ensure neither timeshift nor git merge ran during dry-run
            self.assertFalse(any(c[:2] == ["git", "merge"] for c in calls))
            self.assertFalse(any("timeshift" in c for c in calls))

    def test_apply_snapshots_first_merges_and_stamps_version_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "version.json"
            ops, calls = self._make_fake_ops(
                diff_files=["juno-bridge/daemon/server.py", "os-base/ufw/setup-ufw.sh"]
            )

            res = apply_updates(channel="stable", dry_run=False, repo_root=Path(tmp), version_path=vpath, ops=ops)
            self.assertTrue(res["ok"])
            self.assertEqual(res["pre_update_snapshot"], "juno-pre-update-aaaaaaa")
            self.assertEqual(res["os_base_review"], ["os-base/ufw/setup-ufw.sh"])
            self.assertEqual([s["layer"] for s in res["executed_steps"]], ["juno-bridge", "juno-bridge-restart"])
            self.assertTrue(res["health"]["shell_ui"])
            self.assertTrue(res["health"]["bridge_api"])

            # Verify Timeshift snapshot ran strictly BEFORE git merge --ff-only
            ts_idx = next(i for i, c in enumerate(calls) if "timeshift" in c)
            merge_idx = next(i for i, c in enumerate(calls) if c[:3] == ["git", "merge", "--ff-only"])
            self.assertLess(ts_idx, merge_idx)

            # Verify version.json stamped cleanly and status reads it back
            st = get_update_status(repo_root=Path(tmp), version_path=vpath, ops=ops)
            self.assertEqual(st["version"], "v1.0.5")
            self.assertEqual(st["commit"], "bbbbbbb")
            self.assertEqual(st["preUpdateSnapshot"], "juno-pre-update-aaaaaaa")
            self.assertFalse(st["updateAvailable"])

    def test_rollback_command_generation_and_confirm_gate(self) -> None:
        cmd = build_rollback_command("juno-pre-update-abc1234")
        self.assertEqual(cmd, ["sudo", "timeshift", "--restore", "--snapshot", "juno-pre-update-abc1234", "--yes"])

        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "version.json"
            write_version_json({"pre_update_snapshot": "juno-pre-update-abc1234"}, vpath)
            ops, calls = self._make_fake_ops(diff_files=[])

            # Without --confirm: previews command, executes NOTHING
            prev_res = run_rollback(confirm=False, version_path=vpath, ops=ops)
            self.assertTrue(prev_res["ok"])
            self.assertFalse(prev_res["executed"])
            self.assertTrue(prev_res["confirm_required"])
            self.assertEqual(prev_res["command"], cmd)
            self.assertEqual(calls, [])

            # With --confirm: executes exact timeshift --restore command
            exec_res = run_rollback(confirm=True, version_path=vpath, ops=ops)
            self.assertTrue(exec_res["ok"])
            self.assertTrue(exec_res["executed"])
            self.assertEqual(calls, [cmd])


class TestUpdateCommandsSystemdAndSettingsUI(unittest.TestCase):
    def test_commands_toml_registration_systemd_timer_and_hairline_ui(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cmd_toml = Path(tmp) / "commands.toml"
            cmd_toml.write_text(
                'schema_version = 1\n[[commands]]\nid = "user-cmd"\ntrigger = "jn /mine"\ncategory = "custom"\ndescription = "Keep me"\nshow_in_guide = true\n',
                encoding="utf-8",
            )
            added = ensure_update_commands(cmd_toml)
            self.assertEqual(
                added,
                ["jn /update check", "jn /update apply", "jn /update status", "jn /update rollback"],
            )
            # Idempotent second pass
            self.assertEqual(ensure_update_commands(cmd_toml), [])

            loaded = load_guide_commands(commands_toml=cmd_toml)
            by_trig = {c["trigger"]: c for c in loaded}
            self.assertIn("jn /mine", by_trig)
            for trig in ("jn /update check", "jn /update apply", "jn /update status", "jn /update rollback"):
                self.assertIn(trig, by_trig)
                self.assertEqual(by_trig[trig]["category"], "System Updates")

        # Verify systemd user timer & service units exist and use LF-only
        svc = (REPO_ROOT / "os-base" / "systemd" / "juno-update-check.service").read_bytes()
        tmr = (REPO_ROOT / "os-base" / "systemd" / "juno-update-check.timer").read_bytes()
        self.assertNotIn(b"\r", svc)
        self.assertNotIn(b"\r", tmr)
        self.assertIn(b"/usr/local/bin/juno-update check", svc)
        self.assertIn(b"OnCalendar=daily", tmr)

        # Verify Settings -> General -> Updates UI controls & zero pill clutter
        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        for tok in (
            'class="set-sec-head">Updates</div>',
            'id="btnCheckUpdates"',
            'id="btnApplyUpdates"',
            "Check for Updates",
            "Update Now",
            "Update available",
            "Rollback Snapshot",
        ):
            self.assertIn(tok, cp, f"Missing Updates UI token: {tok}")

        setup_sh = (UI_ROOT / "setup-in-vm.sh").read_text(encoding="utf-8")
        self.assertIn("/usr/local/bin/juno-update", setup_sh)
        self.assertIn("juno-update-check.timer", setup_sh)
        self.assertIn("ensure_update_commands", setup_sh)

    def test_channel_allowlist_and_shell_false_argv_execution_blocks_injection(self) -> None:
        from unittest import mock
        from host import system_bridge

        self.assertEqual(system_bridge.validate_update_channel("stable"), "stable")
        self.assertEqual(system_bridge.validate_update_channel(" dev "), "dev")

        for payload in (
            "stable; id",
            "dev && touch /tmp/pwn",
            "$(whoami)",
            "`id`",
            "nightly",
            "",
            None,
            123,
        ):
            with self.assertRaises(ValueError):
                system_bridge.validate_update_channel(payload)
            ok_bad, err_bad = system_bridge.run_juno_update_apply(payload)  # type: ignore[arg-type]
            self.assertFalse(ok_bad)
            self.assertIn("Invalid update channel", err_bad)

        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "juno-update"
            fake_bin.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
            captured: dict[str, object] = {}

            class _FakeCompleted:
                returncode = 0
                stdout = "Updated Juno OS to v1.0.6 (abcdef1).\n"
                stderr = ""

            def _fake_run(argv, **kwargs):
                captured["argv"] = argv
                captured["shell"] = kwargs.get("shell")
                return _FakeCompleted()

            with mock.patch("subprocess.run", side_effect=_fake_run):
                ok_good, msg_good = system_bridge.run_juno_update_apply(
                    "stable", juno_update_bin=str(fake_bin)
                )
            self.assertTrue(ok_good)
            self.assertIn("v1.0.6", msg_good)
            self.assertEqual(
                captured["argv"],
                [str(fake_bin), "apply", "--channel", "stable"],
            )
            self.assertIs(captured["shell"], False)

        # Ensure juno_shell_ui.py never interpolates update channel into run_terminal_command / bash -lc
        shell_py = (UI_ROOT / "host" / "juno_shell_ui.py").read_text(encoding="utf-8")
        self.assertNotIn('f"juno-update apply --channel', shell_py)
        self.assertIn("run_juno_update_apply(channel)", shell_py)
        self.assertIn("validate_update_channel(raw_ch)", shell_py)

    def test_timeshift_snapshot_failure_aborts_before_merge_unless_allow_no_snapshot(self) -> None:
        from host.juno_update import parse_args

        parsed = parse_args(["apply", "--channel", "dev", "--allow-no-snapshot"])
        self.assertTrue(parsed.allow_no_snapshot)

        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "version.json"
            calls: list[list[str]] = []
            ts_err_box = {"stderr": "E: Backup device not specified (First Run)"}

            def _run_cmd(argv: list[str], _cwd: Path | None, _timeout: float) -> tuple[int, str, str]:
                calls.append(list(argv))
                if argv[:3] == ["git", "rev-parse", "--short=7"]:
                    return 0, "aaaaaaa", ""
                if argv[:2] == ["git", "rev-parse"] and argv[2] == "HEAD":
                    return 0, "a" * 40, ""
                if argv[:3] == ["git", "rev-parse", "--abbrev-ref"]:
                    return 0, "main", ""
                if argv[:2] == ["git", "describe"]:
                    return 0, "v1.0.0", ""
                if argv[:2] == ["git", "status"]:
                    return 0, "", ""
                if argv[:2] == ["git", "fetch"]:
                    return 0, "", ""
                if argv[:2] == ["git", "tag"]:
                    return 0, "v1.0.0\nv1.0.5\n", ""
                if argv[:3] == ["git", "diff", "--name-only"]:
                    return 0, "juno-shell-ui/web/dock.html\n", ""
                if "timeshift" in argv:
                    return 1, "", ts_err_box["stderr"]
                if argv[:3] == ["git", "merge", "--ff-only"]:
                    return 0, "Fast-forward", ""
                return 0, "ok", ""

            ops = UpdateOps(
                run_cmd=_run_cmd,
                check_bridge_health=lambda: True,
                check_shell_health=lambda: True,
                which=lambda name: f"/usr/bin/{name}",
                now_iso=lambda: "2026-12-30T10:30:00+08:00",
            )

            # 1. Default live apply MUST abort before `git merge` when timeshift snapshot fails
            aborted = apply_updates(
                channel="stable",
                dry_run=False,
                allow_no_snapshot=False,
                repo_root=Path(tmp),
                version_path=vpath,
                ops=ops,
            )
            self.assertFalse(aborted["ok"])
            self.assertTrue(aborted["snapshot_failed"])
            self.assertTrue(aborted["timeshift_unconfigured"])
            self.assertIn("--allow-no-snapshot", aborted["error"])
            self.assertFalse(any(c[:2] == ["git", "merge"] for c in calls))
            self.assertFalse(vpath.exists())

            # 2. Non-VM generic Timeshift failure also aborts cleanly before `git merge`
            calls.clear()
            ts_err_box["stderr"] = "rsync target disk full"
            aborted2 = apply_updates(
                channel="stable",
                dry_run=False,
                allow_no_snapshot=False,
                repo_root=Path(tmp),
                version_path=vpath,
                ops=ops,
            )
            self.assertFalse(aborted2["ok"])
            self.assertTrue(aborted2["snapshot_failed"])
            self.assertFalse(aborted2["timeshift_unconfigured"])
            self.assertFalse(any(c[:2] == ["git", "merge"] for c in calls))

            # 3. Explicit `allow_no_snapshot=True` overrides snapshot failure and completes merge
            calls.clear()
            override_res = apply_updates(
                channel="stable",
                dry_run=False,
                allow_no_snapshot=True,
                repo_root=Path(tmp),
                version_path=vpath,
                ops=ops,
            )
            self.assertTrue(override_res["ok"])
            self.assertTrue(any(c[:3] == ["git", "merge", "--ff-only"] for c in calls))
            self.assertTrue(any("--allow-no-snapshot" in w for w in override_res["warnings"]))

    def test_vendor_juno_v2_touch_aborts_immediately_and_never_runs_submodule_update(self) -> None:
        from host.juno_update import find_vendor_juno_v2_paths

        self.assertEqual(
            find_vendor_juno_v2_paths(
                [
                    "juno-shell-ui/web/dock.html",
                    "vendor/juno_v2",
                    "./vendor/juno_v2/backend/api/server.py",
                    r"vendor\juno_v2\frontend\src\App.svelte",
                ]
            ),
            [
                "vendor/juno_v2",
                "vendor/juno_v2/backend/api/server.py",
                "vendor/juno_v2/frontend/src/App.svelte",
            ],
        )

        # Ensure source never invokes `git submodule update` on `vendor/juno_v2`
        upd_src = (UI_ROOT / "host" / "juno_update.py").read_text(encoding="utf-8")
        self.assertNotIn('"submodule"', upd_src)

        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "version.json"
            calls: list[list[str]] = []

            def _run_cmd(argv: list[str], _cwd: Path | None, _timeout: float) -> tuple[int, str, str]:
                calls.append(list(argv))
                if argv[:3] == ["git", "rev-parse", "--short=7"]:
                    return 0, "aaaaaaa", ""
                if argv[:2] == ["git", "rev-parse"] and argv[2] == "HEAD":
                    return 0, "a" * 40, ""
                if argv[:3] == ["git", "rev-parse", "--abbrev-ref"]:
                    return 0, "phase-4-liquid-glass-ui", ""
                if argv[:2] == ["git", "describe"]:
                    return 0, "v1.0.0", ""
                if argv[:2] == ["git", "status"]:
                    return 0, "", ""
                if argv[:2] == ["git", "fetch"]:
                    return 0, "", ""
                if argv[:2] == ["git", "tag"]:
                    return 0, "v1.0.0\nv1.0.6\n", ""
                if argv[:3] == ["git", "diff", "--name-only"]:
                    return 0, "juno-shell-ui/web/dock.html\nvendor/juno_v2/backend/api/server.py\n", ""
                return 0, "ok", ""

            ops = UpdateOps(
                run_cmd=_run_cmd,
                check_bridge_health=lambda: True,
                check_shell_health=lambda: True,
                which=lambda name: f"/usr/bin/{name}",
                now_iso=lambda: "2026-12-30T19:45:00+08:00",
            )

            for dry_flag in (False, True):
                calls.clear()
                res = apply_updates(
                    channel="stable",
                    dry_run=dry_flag,
                    allow_no_snapshot=True,
                    repo_root=Path(tmp),
                    version_path=vpath,
                    ops=ops,
                )
                self.assertFalse(res["ok"])
                self.assertTrue(res["vendor_violation"])
                self.assertEqual(res["vendor_paths"], ["vendor/juno_v2/backend/api/server.py"])
                self.assertIn("vendor/juno_v2", res["error"])
                # Must abort BEFORE creating a Timeshift snapshot or running git merge / submodule
                self.assertFalse(any("timeshift" in c for c in calls))
                self.assertFalse(any(c[:2] == ["git", "merge"] for c in calls))
                self.assertFalse(any("submodule" in c for c in calls))

    def test_missing_timeshift_aborts_unless_allow_no_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "version.json"
            calls: list[list[str]] = []

            def _run_cmd(argv: list[str], _cwd: Path | None, _timeout: float) -> tuple[int, str, str]:
                calls.append(list(argv))
                if argv[:3] == ["git", "rev-parse", "--short=7"]:
                    return 0, "aaaaaaa", ""
                if argv[:2] == ["git", "rev-parse"] and argv[2] == "HEAD":
                    return 0, "a" * 40, ""
                if argv[:3] == ["git", "rev-parse", "--abbrev-ref"]:
                    return 0, "main", ""
                if argv[:2] == ["git", "describe"]:
                    return 0, "v1.0.0", ""
                if argv[:2] == ["git", "status"]:
                    return 0, "", ""
                if argv[:2] == ["git", "fetch"]:
                    return 0, "", ""
                if argv[:2] == ["git", "tag"]:
                    return 0, "v1.0.0\nv1.0.5\n", ""
                if argv[:3] == ["git", "diff", "--name-only"]:
                    return 0, "juno-shell-ui/web/dock.html\n", ""
                return 0, "ok", ""

            ops_no_ts = UpdateOps(
                run_cmd=_run_cmd,
                check_bridge_health=lambda: True,
                check_shell_health=lambda: True,
                which=lambda name: None if name == "timeshift" else f"/usr/bin/{name}",
                now_iso=lambda: "2026-12-30T19:45:00+08:00",
            )

            # Default (`allow_no_snapshot=False`) MUST hard-abort when timeshift binary is missing
            res_abort = apply_updates(
                channel="stable",
                dry_run=False,
                allow_no_snapshot=False,
                repo_root=Path(tmp),
                version_path=vpath,
                ops=ops_no_ts,
            )
            self.assertFalse(res_abort["ok"])
            self.assertTrue(res_abort["snapshot_failed"])
            self.assertTrue(res_abort["timeshift_missing"])
            self.assertIn("--allow-no-snapshot", res_abort["error"])
            self.assertFalse(any(c[:2] == ["git", "merge"] for c in calls))

            # Explicit `allow_no_snapshot=True` bypasses missing timeshift with a warning
            calls.clear()
            res_ok = apply_updates(
                channel="stable",
                dry_run=False,
                allow_no_snapshot=True,
                repo_root=Path(tmp),
                version_path=vpath,
                ops=ops_no_ts,
            )
            self.assertTrue(res_ok["ok"])
            self.assertTrue(any(c[:3] == ["git", "merge", "--ff-only"] for c in calls))
            self.assertTrue(any("timeshift not installed" in w for w in res_ok["warnings"]))

    def test_post_snapshot_failure_triggers_automatic_timeshift_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "version.json"
            calls: list[list[str]] = []
            sim = {"fail_merge": True, "fail_deploy": False, "fail_restore": False}

            def _run_cmd(argv: list[str], _cwd: Path | None, _timeout: float) -> tuple[int, str, str]:
                calls.append(list(argv))
                if argv[:3] == ["git", "rev-parse", "--short=7"]:
                    return 0, "aaaaaaa", ""
                if argv[:2] == ["git", "rev-parse"] and argv[2] == "HEAD":
                    return 0, "a" * 40, ""
                if argv[:3] == ["git", "rev-parse", "--abbrev-ref"]:
                    return 0, "main", ""
                if argv[:2] == ["git", "describe"]:
                    return 0, "v1.0.0", ""
                if argv[:2] == ["git", "status"]:
                    return 0, "", ""
                if argv[:2] == ["git", "fetch"]:
                    return 0, "", ""
                if argv[:2] == ["git", "tag"]:
                    return 0, "v1.0.0\nv1.0.6\n", ""
                if argv[:3] == ["git", "diff", "--name-only"]:
                    return 0, "juno-shell-ui/web/dock.html\n", ""
                if argv[:3] == ["sudo", "timeshift", "--create"]:
                    return 0, "Snapshot created", ""
                if argv[:3] == ["git", "merge", "--ff-only"]:
                    if sim["fail_merge"]:
                        return 1, "", "fatal: Not possible to fast-forward, aborting."
                    return 0, "Fast-forward", ""
                if "setup-in-vm.sh" in " ".join(argv):
                    if sim["fail_deploy"]:
                        return 2, "", "deploy script failed"
                    return 0, "deployed", ""
                if argv[:3] == ["sudo", "timeshift", "--restore"]:
                    if sim["fail_restore"]:
                        return 1, "", "restore I/O error"
                    return 0, "Restored", ""
                return 0, "ok", ""

            ops = UpdateOps(
                run_cmd=_run_cmd,
                check_bridge_health=lambda: True,
                check_shell_health=lambda: True,
                which=lambda name: f"/usr/bin/{name}",
                now_iso=lambda: "2026-12-30T19:50:00+08:00",
            )

            expected_restore_cmd = [
                "sudo",
                "timeshift",
                "--restore",
                "--snapshot",
                "juno-pre-update-aaaaaaa",
                "--yes",
            ]

            # 1. Post-snapshot `git merge --ff-only` failure triggers automatic Timeshift restore
            res_merge_fail = apply_updates(
                channel="stable", repo_root=Path(tmp), version_path=vpath, ops=ops
            )
            self.assertFalse(res_merge_fail["ok"])
            self.assertIn(expected_restore_cmd, calls)
            self.assertTrue(res_merge_fail["rollback"]["attempted"])
            self.assertTrue(res_merge_fail["rollback"]["ok"])
            self.assertIn(
                "Automatic Timeshift rollback to 'juno-pre-update-aaaaaaa' succeeded.",
                res_merge_fail["error"],
            )

            # 2. Post-snapshot deploy step failure triggers automatic Timeshift restore
            calls.clear()
            sim["fail_merge"] = False
            sim["fail_deploy"] = True
            res_deploy_fail = apply_updates(
                channel="stable", repo_root=Path(tmp), version_path=vpath, ops=ops
            )
            self.assertFalse(res_deploy_fail["ok"])
            self.assertIn(expected_restore_cmd, calls)
            self.assertTrue(res_deploy_fail["rollback"]["attempted"])
            self.assertTrue(res_deploy_fail["rollback"]["ok"])
            self.assertIn("succeeded", res_deploy_fail["error"])

            # 3. If automatic restore itself fails, error output reports CRITICAL restore failure clearly
            calls.clear()
            sim["fail_restore"] = True
            res_rb_fail = apply_updates(
                channel="stable", repo_root=Path(tmp), version_path=vpath, ops=ops
            )
            self.assertFalse(res_rb_fail["ok"])
            self.assertTrue(res_rb_fail["rollback"]["attempted"])
            self.assertFalse(res_rb_fail["rollback"]["ok"])
            self.assertIn("CRITICAL: Automatic Timeshift rollback", res_rb_fail["error"])
            self.assertIn("restore I/O error", res_rb_fail["error"])


if __name__ == "__main__":
    unittest.main()
