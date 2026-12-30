"""Unit tests for Juno OS click-to-install package handler (juno-pkg-install)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UI_ROOT = Path(__file__).resolve().parents[1]
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host import juno_pkg_install as pkg  # noqa: E402


class TestValidatePackagePath:
    def test_accepts_valid_deb_and_flatpakref(self, tmp_path: Path) -> None:
        deb = tmp_path / "sample_1.0_amd64.deb"
        deb.write_bytes(b"!<arch>\n")
        ref = tmp_path / "org.example.App.flatpakref"
        ref.write_text("[Flatpak Ref]\nName=org.example.App\n", encoding="utf-8")

        resolved_deb, kind_deb = pkg.validate_package_path(str(deb))
        assert resolved_deb == deb.resolve()
        assert kind_deb == "deb"

        resolved_ref, kind_ref = pkg.validate_package_path(str(ref))
        assert resolved_ref == ref.resolve()
        assert kind_ref == "flatpakref"

    def test_accepts_file_uri_with_spaces(self, tmp_path: Path) -> None:
        deb = tmp_path / "My App 1.2.deb"
        deb.write_bytes(b"deb")
        uri = deb.resolve().as_uri()

        resolved, kind = pkg.validate_package_path(uri)
        assert resolved == deb.resolve()
        assert kind == "deb"

    @pytest.mark.parametrize(
        "filename",
        ["payload.sh", "notes.txt", "archive.tar.gz", "noext", "fake.deb.sh"],
    )
    def test_rejects_non_package_extensions(
        self, tmp_path: Path, filename: str
    ) -> None:
        bad = tmp_path / filename
        bad.write_text("hello", encoding="utf-8")
        with pytest.raises(ValueError, match="Unsupported file type"):
            pkg.validate_package_path(str(bad))

    def test_rejects_missing_path(self, tmp_path: Path) -> None:
        missing = tmp_path / "does-not-exist.deb"
        with pytest.raises(ValueError, match="not found"):
            pkg.validate_package_path(str(missing))

    def test_rejects_directory_named_deb(self, tmp_path: Path) -> None:
        fake_dir = tmp_path / "dir.deb"
        fake_dir.mkdir()
        with pytest.raises(ValueError, match="not a regular file"):
            pkg.validate_package_path(str(fake_dir))

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "   ",
            "https://example.com/app.deb",
            "http://127.0.0.1/app.flatpakref",
            "file://evil.example/tmp/app.deb",
        ],
    )
    def test_rejects_empty_and_remote_urls(self, raw: str) -> None:
        with pytest.raises(ValueError):
            pkg.validate_package_path(raw)


class TestMetadataAndCommandConstruction:
    def test_read_deb_metadata_uses_argv_and_parses_multiline(
        self, tmp_path: Path
    ) -> None:
        deb = tmp_path / "demo.deb"
        deb.write_bytes(b"deb")
        calls: list[tuple[list[str], dict]] = []

        def fake_run(argv, **kwargs):
            calls.append((list(argv), kwargs))
            return subprocess.CompletedProcess(
                argv,
                0,
                stdout=(
                    "Package: demo-tool\n"
                    "Version: 2.4.1-1\n"
                    "Architecture: amd64\n"
                    "Description: Lightweight demo utility\n"
                    " More details on the second line.\n"
                ),
                stderr="",
            )

        meta = pkg.read_deb_metadata(deb, run_fn=fake_run)
        assert meta["Package"] == "demo-tool"
        assert meta["Version"] == "2.4.1-1"
        assert meta["Architecture"] == "amd64"
        assert "Lightweight demo utility" in meta["Description"]
        assert "More details" in meta["Description"]

        assert len(calls) == 1
        argv, kwargs = calls[0]
        assert argv == [
            "dpkg-deb",
            "-f",
            str(deb),
            "Package",
            "Version",
            "Architecture",
            "Description",
        ]
        assert kwargs.get("shell") is False

    def test_read_flatpakref_metadata(self, tmp_path: Path) -> None:
        ref = tmp_path / "app.flatpakref"
        ref.write_text(
            "[Flatpak Ref]\n"
            "Title=Obsidian\n"
            "Name=md.obsidian.Obsidian\n"
            "Url=https://dl.flathub.org/repo/\n"
            "RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo\n",
            encoding="utf-8",
        )
        meta = pkg.read_flatpakref_metadata(ref)
        assert meta["Title"] == "Obsidian"
        assert meta["Name"] == "md.obsidian.Obsidian"
        assert meta["Url"] == "https://dl.flathub.org/repo/"

    def test_apt_update_needed_checks_freshness(self, tmp_path: Path) -> None:
        missing_dir = tmp_path / "no-lists"
        assert pkg.apt_update_needed(missing_dir) is True

        empty_dir = tmp_path / "empty-lists"
        empty_dir.mkdir()
        assert pkg.apt_update_needed(empty_dir) is True

        fresh_file = empty_dir / "deb.debian.org_debian_dists_trixie_InRelease"
        fresh_file.write_text("ok", encoding="utf-8")
        now = time.time()
        os.utime(fresh_file, (now - 60, now - 60))
        assert pkg.apt_update_needed(empty_dir, now=now) is False

        # Older than 24h -> needs update
        os.utime(fresh_file, (now - 90000, now - 90000))
        assert pkg.apt_update_needed(empty_dir, now=now) is True

    def test_build_install_commands_argv_safety(self, tmp_path: Path) -> None:
        tricky = tmp_path / "app name; $(id) & whoami.deb"
        tricky.write_bytes(b"deb")
        resolved, kind = pkg.validate_package_path(str(tricky))

        cmds_no_update = pkg.build_install_commands(
            resolved, kind, need_apt_update=False
        )
        assert cmds_no_update == [["sudo", "apt", "install", "-y", str(resolved)]]

        cmds_with_update = pkg.build_install_commands(
            resolved, kind, need_apt_update=True
        )
        assert cmds_with_update == [
            ["sudo", "apt", "update"],
            ["sudo", "apt", "install", "-y", str(resolved)],
        ]

        ref = tmp_path / "my app.flatpakref"
        ref.write_text("[Flatpak Ref]\nName=org.demo.App\n", encoding="utf-8")
        resolved_ref, kind_ref = pkg.validate_package_path(str(ref))
        assert pkg.build_install_commands(resolved_ref, kind_ref) == [
            ["flatpak", "install", "--user", "-y", str(resolved_ref)]
        ]


class TestInstallFlow:
    def test_cancel_prompt_runs_zero_install_commands(
        self, tmp_path: Path
    ) -> None:
        deb = tmp_path / "cancel.deb"
        deb.write_bytes(b"deb")
        executed: list[list[str]] = []

        def fake_run(argv, **kwargs):
            assert kwargs.get("shell") is False
            executed.append(list(argv))
            if argv[0] == "dpkg-deb":
                return subprocess.CompletedProcess(
                    argv, 0, stdout="Package: demo\nVersion: 1.0\n", stderr=""
                )
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        rc = pkg.install_package_file(
            str(deb),
            no_pause=True,
            lists_dir=tmp_path,
            input_fn=lambda _prompt: "",
            run_fn=fake_run,
        )
        assert rc == 1
        assert executed == [
            [
                "dpkg-deb",
                "-f",
                str(deb.resolve()),
                "Package",
                "Version",
                "Architecture",
                "Description",
            ]
        ]

    def test_confirm_deb_install_runs_apt_and_refresh(
        self, tmp_path: Path
    ) -> None:
        deb = tmp_path / "ok.deb"
        deb.write_bytes(b"deb")
        lists_dir = tmp_path / "apt-lists"
        lists_dir.mkdir()
        (lists_dir / "debian_InRelease").write_text("fresh", encoding="utf-8")

        executed: list[list[str]] = []

        def fake_run(argv, **kwargs):
            assert kwargs.get("shell") is False
            executed.append(list(argv))
            if argv[0] == "dpkg-deb":
                return subprocess.CompletedProcess(
                    argv, 0, stdout="Package: coolapp\nVersion: 3.1\n", stderr=""
                )
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        rc = pkg.install_package_file(
            str(deb),
            no_pause=True,
            lists_dir=lists_dir,
            input_fn=lambda _prompt: "y",
            run_fn=fake_run,
            which_fn=lambda _bin: None,
        )
        assert rc == 0
        assert ["sudo", "apt", "install", "-y", str(deb.resolve())] in executed
        assert ["sudo", "apt", "update"] not in executed

    def test_confirm_flatpakref_runs_flatpak_user_install(
        self, tmp_path: Path
    ) -> None:
        ref = tmp_path / "app.flatpakref"
        ref.write_text(
            "[Flatpak Ref]\nTitle=Demo\nName=org.demo.App\n", encoding="utf-8"
        )
        executed: list[list[str]] = []

        def fake_run(argv, **kwargs):
            assert kwargs.get("shell") is False
            executed.append(list(argv))
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        rc = pkg.install_package_file(
            str(ref),
            no_pause=True,
            input_fn=lambda _prompt: "yes",
            run_fn=fake_run,
            which_fn=lambda _bin: None,
        )
        assert rc == 0
        assert executed == [
            ["flatpak", "install", "--user", "-y", str(ref.resolve())]
        ]

    def test_dry_run_skips_execution(self, tmp_path: Path) -> None:
        ref = tmp_path / "dry.flatpakref"
        ref.write_text("[Flatpak Ref]\nName=org.demo.Dry\n", encoding="utf-8")
        executed: list[list[str]] = []

        def fake_run(argv, **kwargs):
            executed.append(list(argv))
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        rc = pkg.install_package_file(
            str(ref),
            dry_run=True,
            run_fn=fake_run,
        )
        assert rc == 0
        assert executed == []

    def test_invalid_file_returns_2(self, tmp_path: Path) -> None:
        rc = pkg.install_package_file(
            str(tmp_path / "missing.deb"),
            no_pause=True,
        )
        assert rc == 2


class TestDesktopAndInstallerWiring:
    def test_desktop_entry_contract(self) -> None:
        desktop = (REPO_ROOT / "os-base" / "xdg" / "juno-pkg-install.desktop").read_text(
            encoding="utf-8"
        )
        assert (
            "Exec=/usr/local/bin/juno-terminal -e /usr/local/bin/juno-pkg-install %f"
            in desktop
        )
        assert "Terminal=false" in desktop
        for mime in (
            "application/vnd.debian.binary-package",
            "application/x-deb",
            "application/vnd.flatpak.ref",
        ):
            assert mime in desktop

    def test_setup_and_provision_scripts_register_pkg_mimes(self) -> None:
        for script_rel in (
            "juno-shell-ui/setup-in-vm.sh",
            "os-base/scripts/provision-base.sh",
        ):
            content = (REPO_ROOT / script_rel).read_text(encoding="utf-8")
            assert "juno-pkg-install.desktop" in content, script_rel
            assert "/usr/local/bin/juno-pkg-install" in content, script_rel
            assert "xdg-mime default" in content, script_rel
            for mime in (
                "application/vnd.debian.binary-package",
                "application/x-deb",
                "application/vnd.flatpak.ref",
            ):
                assert mime in content, f"{mime} missing from {script_rel}"


class TestHardeningTimeoutsInterruptsAndSpecialFilenames:
    def test_bounded_timeouts_and_timeout_expired_and_keyboard_interrupt(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        deb = tmp_path / "timeout_pkg.deb"
        deb.write_bytes(b"deb")
        ref = tmp_path / "interrupt.flatpakref"
        ref.write_text("[Flatpak Ref]\nTitle=InterruptApp\nName=org.demo.Int\n", encoding="utf-8")

        # 1. Verify bounded `timeout` is passed to dpkg-deb, apt update, and apt install
        seen_timeouts: list[tuple[str, float | None]] = []

        def _timeout_recording_run(argv, **kwargs):
            seen_timeouts.append((argv[0], kwargs.get("timeout")))
            if argv[0] == "dpkg-deb":
                return subprocess.CompletedProcess(
                    argv, 0, stdout="Package: timed\nVersion: 1.0\n", stderr=""
                )
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        rc_ok = pkg.install_package_file(
            str(deb),
            assume_yes=True,
            no_pause=True,
            lists_dir=tmp_path / "stale-lists",
            apt_update_timeout=90.0,
            install_timeout=240.0,
            run_fn=_timeout_recording_run,
            which_fn=lambda _b: None,
        )
        assert rc_ok == 0
        assert seen_timeouts == [
            ("dpkg-deb", pkg.METADATA_TIMEOUT_SECONDS),
            ("sudo", 90.0),
            ("sudo", 240.0),
        ]

        # 2. `subprocess.TimeoutExpired` produces clear message and EXIT_TIMEOUT (124)
        def _exploding_timeout_run(argv, **kwargs):
            if argv[0] == "dpkg-deb":
                return subprocess.CompletedProcess(
                    argv, 0, stdout="Package: hung\nVersion: 1.0\n", stderr=""
                )
            raise subprocess.TimeoutExpired(cmd=argv, timeout=kwargs.get("timeout", 30.0))

        rc_to = pkg.install_package_file(
            str(deb),
            assume_yes=True,
            no_pause=True,
            lists_dir=tmp_path / "stale-lists",
            apt_update_timeout=45.0,
            run_fn=_exploding_timeout_run,
        )
        assert rc_to == pkg.EXIT_TIMEOUT
        err_to = capsys.readouterr().err
        assert "Timed out after 45s" in err_to

        # 3. `KeyboardInterrupt` during `flatpak install` produces clear message and EXIT_CANCELLED_SIGINT (130)
        def _sigint_run(_argv, **_kwargs):
            raise KeyboardInterrupt()

        rc_int = pkg.install_package_file(
            str(ref),
            assume_yes=True,
            no_pause=True,
            run_fn=_sigint_run,
        )
        assert rc_int == pkg.EXIT_CANCELLED_SIGINT
        err_int = capsys.readouterr().err
        assert "cancelled by user (Ctrl+C)" in err_int

    @pytest.mark.parametrize(
        ("filename", "kind"),
        [
            ("My App (1).deb", "deb"),
            ("test's & pkg.flatpakref", "flatpakref"),
        ],
    )
    def test_desktop_exec_and_juno_terminal_e_preserve_spaces_and_special_chars(
        self, tmp_path: Path, filename: str, kind: str
    ) -> None:
        import shlex
        from host import juno_terminal

        downloads_dir = tmp_path / "Downloads (2)"
        downloads_dir.mkdir(parents=True, exist_ok=True)
        pkg_file = downloads_dir / filename
        if kind == "deb":
            pkg_file.write_bytes(b"!<arch>\n")
        else:
            pkg_file.write_text(
                "[Flatpak Ref]\nTitle=Special Test\nName=org.demo.Special\n",
                encoding="utf-8",
            )

        # Parse Exec= from juno-pkg-install.desktop and expand %f as a single XDG argv element
        desktop_txt = (REPO_ROOT / "os-base" / "xdg" / "juno-pkg-install.desktop").read_text(
            encoding="utf-8"
        )
        exec_line = next(
            ln.split("=", 1)[1].strip()
            for ln in desktop_txt.splitlines()
            if ln.startswith("Exec=")
        )
        exec_tokens = [str(pkg_file) if tok == "%f" else tok for tok in shlex.split(exec_line)]
        assert exec_tokens[0] == "/usr/local/bin/juno-terminal"

        # Forward argv[1:] through juno_terminal.parse_args (exact path taken by `/usr/local/bin/juno-terminal "$@"`)
        term_ns = juno_terminal.parse_args(exec_tokens[1:])
        assert term_ns.command == ["/usr/local/bin/juno-pkg-install", str(pkg_file)]

        # Also verify child flags (`--dry-run`, `--no-pause`) after `-e` are preserved for child command,
        # never swallowed by juno-terminal's own ArgumentParser!
        term_with_child_flags = juno_terminal.parse_args(
            ["-e", "/usr/local/bin/juno-pkg-install", "--dry-run", "--no-pause", str(pkg_file)]
        )
        assert term_with_child_flags.dry_run is False
        assert term_with_child_flags.command == [
            "/usr/local/bin/juno-pkg-install",
            "--dry-run",
            "--no-pause",
            str(pkg_file),
        ]

        # Feed forwarded child argv[1:] into juno_pkg_install and verify exact unsplit path reaches apt/flatpak
        child_ns = pkg.parse_args(term_ns.command[1:])
        assert child_ns.package_path == str(pkg_file)

        lists_dir = tmp_path / "fresh-lists"
        lists_dir.mkdir(exist_ok=True)
        (lists_dir / "debian_InRelease").write_text("fresh", encoding="utf-8")

        executed_cmds: list[list[str]] = []

        def _capture_run(argv, **kwargs):
            assert kwargs.get("shell") is False
            assert kwargs.get("timeout") is not None
            executed_cmds.append(list(argv))
            if argv[0] == "dpkg-deb":
                return subprocess.CompletedProcess(
                    argv, 0, stdout="Package: special-app\nVersion: 1.2\n", stderr=""
                )
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        rc = pkg.install_package_file(
            child_ns.package_path,
            assume_yes=True,
            no_pause=True,
            lists_dir=lists_dir,
            run_fn=_capture_run,
            which_fn=lambda _b: None,
        )
        assert rc == 0
        if kind == "deb":
            assert ["sudo", "apt", "install", "-y", str(pkg_file.resolve())] in executed_cmds
        else:
            assert ["flatpak", "install", "--user", "-y", str(pkg_file.resolve())] in executed_cmds
