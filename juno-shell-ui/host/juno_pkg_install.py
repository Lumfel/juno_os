#!/usr/bin/env python3
"""Juno OS lightweight, secure click-to-install handler for .deb and .flatpakref files.

Installed at /usr/local/bin/juno-pkg-install and invoked by juno-pkg-install.desktop
via `juno-terminal -e /usr/local/bin/juno-pkg-install %f`.
Zero shell=True calls; strict local regular-file validation and argv-only execution.
"""

from __future__ import annotations

import argparse
import configparser
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Mapping, Sequence
from urllib.parse import unquote, urlparse

ALLOWED_PACKAGE_EXTS = frozenset({".deb", ".flatpakref"})
APT_LISTS_DEFAULT_DIR = Path("/var/lib/apt/lists")
APT_CACHE_MAX_AGE_SECONDS = 86400  # 24 hours
METADATA_TIMEOUT_SECONDS = 15.0
APT_UPDATE_TIMEOUT_SECONDS = 180.0
PKG_INSTALL_TIMEOUT_SECONDS = 600.0
DESKTOP_REFRESH_TIMEOUT_SECONDS = 15.0
EXIT_TIMEOUT = 124
EXIT_CANCELLED_SIGINT = 130


def _decode_local_path(raw_path: str) -> str:
    """Accept either a plain local path or a local file:// URI."""
    text = (raw_path or "").strip()
    if not text:
        raise ValueError("No package file path was provided.")

    if text.lower().startswith("file://"):
        parsed = urlparse(text)
        if parsed.scheme.lower() != "file":
            raise ValueError(f"Unsupported URI scheme: {parsed.scheme!r}")
        if parsed.netloc and parsed.netloc.lower() not in ("localhost",):
            raise ValueError(
                f"Remote file:// host is not allowed: {parsed.netloc!r}"
            )
        decoded = unquote(parsed.path)
        if not decoded:
            raise ValueError("Empty path in file:// URI.")
        # Handle Windows drive-letter URIs like file:///C:/foo.deb cleanly for tests
        if (
            os.name == "nt"
            and len(decoded) >= 3
            and decoded[0] == "/"
            and decoded[2] == ":"
        ):
            decoded = decoded[1:]
        return decoded

    # Reject any other URI scheme (http://, https://, smb://, etc.)
    if "://" in text:
        raise ValueError(
            "Only local .deb and .flatpakref files are supported (URLs are rejected)."
        )

    return text


def validate_package_path(raw_path: str) -> tuple[Path, str]:
    """Resolve and validate a local .deb or .flatpakref regular file.

    Returns (resolved_abs_path, kind) where kind is "deb" or "flatpakref".
    Raises ValueError for missing, non-regular, or unsupported files.
    """
    decoded = _decode_local_path(raw_path)
    candidate = Path(decoded).expanduser()

    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"Package file not found: {decoded}") from exc

    try:
        st = resolved.stat()
    except OSError as exc:
        raise ValueError(f"Cannot inspect package file: {resolved}") from exc

    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"Path is not a regular file: {resolved}")

    suffix = resolved.suffix.lower()
    if suffix not in ALLOWED_PACKAGE_EXTS:
        raise ValueError(
            f"Unsupported file type {suffix or '(no extension)'!r}. "
            "Only local .deb and .flatpakref files are supported."
        )

    if str(resolved).startswith("-"):
        raise ValueError(f"Refusing path starting with '-': {resolved}")

    kind = "deb" if suffix == ".deb" else "flatpakref"
    return resolved, kind


def parse_deb_control_output(output: str) -> dict[str, str]:
    """Parse RFC822-style key/value output from `dpkg-deb -f`."""
    meta: dict[str, str] = {}
    current_key: str | None = None
    for raw_line in (output or "").splitlines():
        if not raw_line.strip():
            continue
        if raw_line[0] in (" ", "\t") and current_key is not None:
            continuation = raw_line.strip()
            if continuation == ".":
                continue
            prev = meta.get(current_key, "")
            meta[current_key] = f"{prev} {continuation}".strip()
        elif ":" in raw_line:
            key, _, val = raw_line.partition(":")
            clean_key = key.strip()
            if clean_key:
                meta[clean_key] = val.strip()
                current_key = clean_key
    return meta


def read_deb_metadata(
    pkg_path: Path,
    *,
    timeout: float = METADATA_TIMEOUT_SECONDS,
    run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> dict[str, str]:
    """Inspect .deb metadata using `dpkg-deb -f` (argv-only, shell=False, bounded timeout)."""
    argv = [
        "dpkg-deb",
        "-f",
        str(pkg_path),
        "Package",
        "Version",
        "Architecture",
        "Description",
    ]
    try:
        proc = run_fn(
            argv,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "Package": pkg_path.stem,
            "Version": "unknown",
            "Architecture": "unknown",
            "Description": f"(dpkg-deb metadata inspection timed out after {int(timeout)}s)",
        }
    except OSError as exc:
        return {
            "Package": pkg_path.stem,
            "Version": "unknown",
            "Architecture": "unknown",
            "Description": f"(dpkg-deb unavailable: {exc})",
        }

    parsed = parse_deb_control_output(proc.stdout or "")
    if proc.returncode != 0 or not parsed:
        err = (proc.stderr or "").strip()
        return {
            "Package": parsed.get("Package") or pkg_path.stem,
            "Version": parsed.get("Version") or "unknown",
            "Architecture": parsed.get("Architecture") or "unknown",
            "Description": parsed.get("Description")
            or (f"(metadata unavailable: {err})" if err else "(no description)"),
        }

    return {
        "Package": parsed.get("Package") or pkg_path.stem,
        "Version": parsed.get("Version") or "unknown",
        "Architecture": parsed.get("Architecture") or "unknown",
        "Description": parsed.get("Description") or "(no description)",
    }


def read_flatpakref_metadata(ref_path: Path) -> dict[str, str]:
    """Parse INI metadata from a .flatpakref file."""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        raw_text = ref_path.read_text(encoding="utf-8", errors="replace")
        parser.read_string(raw_text)
    except (OSError, configparser.Error):
        return {
            "Title": ref_path.stem,
            "Name": ref_path.stem,
            "Url": "(unreadable .flatpakref)",
            "RuntimeRepo": "",
            "Comment": "",
        }

    section_name = None
    for sec in parser.sections():
        if sec.strip().lower() == "flatpak ref":
            section_name = sec
            break

    sec_map: Mapping[str, str] = parser[section_name] if section_name else {}
    name = sec_map.get("name", "").strip() or ref_path.stem
    title = sec_map.get("title", "").strip() or name
    return {
        "Title": title,
        "Name": name,
        "Url": sec_map.get("url", "").strip(),
        "RuntimeRepo": sec_map.get("runtimerepo", "").strip(),
        "Comment": sec_map.get("comment", "").strip(),
    }


def apt_update_needed(
    lists_dir: Path = APT_LISTS_DEFAULT_DIR,
    *,
    max_age_seconds: int = APT_CACHE_MAX_AGE_SECONDS,
    now: float | None = None,
) -> bool:
    """Return True if apt package lists are missing, empty, or stale."""
    if not lists_dir.is_dir():
        return True

    latest_mtime: float | None = None
    try:
        for entry in lists_dir.iterdir():
            if not entry.is_file():
                continue
            name = entry.name
            if (
                name.endswith("_Packages")
                or name.endswith("_Packages.lz4")
                or name.endswith("_Packages.gz")
                or name.endswith("_InRelease")
                or name.endswith("_Release")
            ):
                mtime = entry.stat().st_mtime
                if latest_mtime is None or mtime > latest_mtime:
                    latest_mtime = mtime
    except OSError:
        return True

    if latest_mtime is None:
        return True

    current = time.time() if now is None else now
    return (current - latest_mtime) > max_age_seconds


def build_install_commands(
    pkg_path: Path,
    kind: str,
    *,
    need_apt_update: bool = False,
) -> list[list[str]]:
    """Build argv-only command lists for installing a validated package."""
    resolved_str = str(pkg_path)
    if kind == "deb":
        cmds: list[list[str]] = []
        if need_apt_update:
            cmds.append(["sudo", "apt", "update"])
        cmds.append(["sudo", "apt", "install", "-y", resolved_str])
        return cmds
    if kind == "flatpakref":
        return [["flatpak", "install", "--user", "-y", resolved_str]]
    raise ValueError(f"Unsupported package kind: {kind!r}")


def build_desktop_refresh_commands(
    *,
    home: Path | None = None,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> list[list[str]]:
    """Return best-effort argv commands to refresh XDG desktop databases."""
    if not which_fn("update-desktop-database"):
        return []

    cmds: list[list[str]] = []
    user_home = home if home is not None else Path.home()
    user_apps = user_home / ".local" / "share" / "applications"
    if user_apps.is_dir():
        cmds.append(["update-desktop-database", str(user_apps)])

    sys_local_apps = Path("/usr/local/share/applications")
    if sys_local_apps.is_dir() and os.access(sys_local_apps, os.W_OK):
        cmds.append(["update-desktop-database", str(sys_local_apps)])

    return cmds


def prompt_confirm(
    prompt_text: str,
    *,
    input_fn: Callable[[str], str] = input,
) -> bool:
    """Prompt the user with a strict [y/N] confirmation (default No)."""
    try:
        answer = input_fn(f"{prompt_text} [y/N] ")
    except (EOFError, KeyboardInterrupt):
        return False
    return answer.strip().lower() in ("y", "yes")


def _pause_before_close(
    *,
    no_pause: bool,
    dry_run: bool,
    input_fn: Callable[[str], str] = input,
) -> None:
    if no_pause or dry_run:
        return
    try:
        input_fn("\nPress Enter to close...")
    except (EOFError, KeyboardInterrupt):
        pass


def _print_deb_summary(pkg_path: Path, meta: Mapping[str, str]) -> str:
    pkg = meta.get("Package") or pkg_path.stem
    ver = meta.get("Version") or "unknown"
    arch = meta.get("Architecture") or "unknown"
    desc = meta.get("Description") or "(no description)"
    print("Juno Package Installer (.deb)")
    print("-" * 44)
    print(f"File:         {pkg_path}")
    print(f"Package:      {pkg}")
    print(f"Version:      {ver}")
    print(f"Architecture: {arch}")
    print(f"Description:  {desc}")
    print("-" * 44)
    return f"Install {pkg} ({ver})?"


def _print_flatpakref_summary(ref_path: Path, meta: Mapping[str, str]) -> str:
    title = meta.get("Title") or ref_path.stem
    name = meta.get("Name") or ref_path.stem
    url = meta.get("Url") or "(unspecified)"
    runtime_repo = meta.get("RuntimeRepo") or ""
    comment = meta.get("Comment") or ""
    print("Juno Package Installer (.flatpakref)")
    print("-" * 44)
    print(f"File:         {ref_path}")
    print(f"Title:        {title}")
    print(f"App ID:       {name}")
    print(f"Repository:   {url}")
    if runtime_repo:
        print(f"Runtime Repo: {runtime_repo}")
    if comment:
        print(f"Description:  {comment}")
    print("-" * 44)
    return f"Install {title} ({name})?"


def install_package_file(
    raw_path: str,
    *,
    assume_yes: bool = False,
    dry_run: bool = False,
    no_pause: bool = False,
    lists_dir: Path = APT_LISTS_DEFAULT_DIR,
    apt_update_timeout: float = APT_UPDATE_TIMEOUT_SECONDS,
    install_timeout: float = PKG_INSTALL_TIMEOUT_SECONDS,
    refresh_timeout: float = DESKTOP_REFRESH_TIMEOUT_SECONDS,
    input_fn: Callable[[str], str] = input,
    run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> int:
    """Validate, inspect, confirm, and install a local .deb or .flatpakref file."""
    try:
        resolved, kind = validate_package_path(raw_path)
    except ValueError as exc:
        print(f"[juno-pkg-install] Error: {exc}", file=sys.stderr)
        _pause_before_close(no_pause=no_pause, dry_run=dry_run, input_fn=input_fn)
        return 2

    try:
        if kind == "deb":
            meta = read_deb_metadata(resolved, run_fn=run_fn)
            question = _print_deb_summary(resolved, meta)
            need_update = apt_update_needed(lists_dir)
        else:
            meta = read_flatpakref_metadata(resolved)
            question = _print_flatpakref_summary(resolved, meta)
            need_update = False

        commands = build_install_commands(resolved, kind, need_apt_update=need_update)

        if dry_run:
            print("[dry-run] Planned commands:")
            for cmd in commands:
                print("  " + " ".join(cmd))
            return 0

        if not assume_yes and not prompt_confirm(question, input_fn=input_fn):
            print("Installation cancelled.")
            _pause_before_close(no_pause=no_pause, dry_run=dry_run, input_fn=input_fn)
            return 1

        for cmd in commands:
            is_apt_update = cmd[:3] == ["sudo", "apt", "update"]
            cmd_timeout = float(apt_update_timeout if is_apt_update else install_timeout)
            print(f"\n==> Running: {' '.join(cmd)}")
            try:
                proc = run_fn(cmd, shell=False, check=False, timeout=cmd_timeout)
            except subprocess.TimeoutExpired:
                print(
                    f"\n[juno-pkg-install] Timed out after {int(cmd_timeout)}s while running "
                    f"'{' '.join(cmd[:3])}'. Installation aborted.",
                    file=sys.stderr,
                )
                _pause_before_close(no_pause=no_pause, dry_run=dry_run, input_fn=input_fn)
                return EXIT_TIMEOUT
            except KeyboardInterrupt:
                print(
                    "\n[juno-pkg-install] Installation cancelled by user (Ctrl+C).",
                    file=sys.stderr,
                )
                _pause_before_close(no_pause=no_pause, dry_run=dry_run, input_fn=input_fn)
                return EXIT_CANCELLED_SIGINT
            except OSError as exc:
                print(f"[juno-pkg-install] Failed to run {cmd[0]}: {exc}", file=sys.stderr)
                _pause_before_close(no_pause=no_pause, dry_run=dry_run, input_fn=input_fn)
                return 1
            if proc.returncode != 0:
                print(
                    f"[juno-pkg-install] Command exited with status {proc.returncode}.",
                    file=sys.stderr,
                )
                _pause_before_close(no_pause=no_pause, dry_run=dry_run, input_fn=input_fn)
                return int(proc.returncode)

        for refresh_cmd in build_desktop_refresh_commands(which_fn=which_fn):
            try:
                run_fn(
                    refresh_cmd,
                    shell=False,
                    check=False,
                    timeout=float(refresh_timeout),
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
    except KeyboardInterrupt:
        print(
            "\n[juno-pkg-install] Installation cancelled by user (Ctrl+C).",
            file=sys.stderr,
        )
        _pause_before_close(no_pause=no_pause, dry_run=dry_run, input_fn=input_fn)
        return EXIT_CANCELLED_SIGINT

    pkg_label = (
        meta.get("Package") if kind == "deb" else meta.get("Title") or meta.get("Name")
    ) or resolved.stem
    print(f"\nInstalled {pkg_label} successfully. Desktop entries refreshed.")
    _pause_before_close(no_pause=no_pause, dry_run=dry_run, input_fn=input_fn)
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="juno-pkg-install",
        description="Install a local .deb or .flatpakref package safely.",
    )
    parser.add_argument(
        "package_path",
        help="Path (or file:// URI) to a local .deb or .flatpakref file.",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Skip the interactive [y/N] confirmation prompt.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate the package and print planned commands without installing.",
    )
    parser.add_argument(
        "--no-pause",
        action="store_true",
        help="Do not wait for Enter before exiting.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        return install_package_file(
            args.package_path,
            assume_yes=args.yes,
            dry_run=args.dry_run,
            no_pause=args.no_pause,
        )
    except KeyboardInterrupt:
        print(
            "\n[juno-pkg-install] Installation cancelled by user (Ctrl+C).",
            file=sys.stderr,
        )
        return EXIT_CANCELLED_SIGINT


if __name__ == "__main__":
    raise SystemExit(main())
