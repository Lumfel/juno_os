#!/usr/bin/env python3
"""Juno OS 1.0 Phase 4 — Foot Terminal Live Juno Theme Sync (`foot-theme-sync.py`).

Keeps `~/.config/foot/foot.ini` visually synchronized with the active theme in
`~/.config/juno/shell.toml` across all 10 official Juno themes so `foot` remains
a crisp, theme-matched lightweight fallback terminal.

Non-destructive: preserves any custom user settings outside the managed Juno block
and uses atomic writes with LF-only line endings.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import tomllib
from typing import Any

BEGIN_MARKER = "# >>> JUNO OS MANAGED THEME START >>>"
END_MARKER = "# <<< JUNO OS MANAGED THEME END <<<"

# All 10 official Juno themes -> Foot hex colors (1-to-1 parity with vendor/juno_v2/frontend/src/lib/themes.ts)
FOOT_THEMES: dict[str, dict[str, Any]] = {
    "paul": {
        "name": "Paul's Blue",
        "alpha": "0.94",
        "bg": "0a1329",
        "fg": "e8f0fb",
        "cursor": "0a1329 b9d3ee",
        "sel_bg": "0b72a8",
        "sel_fg": "ffffff",
        "regular": ["0f2342", "e05b50", "3eb88a", "e8a117", "0b72a8", "6a8fe0", "2a8bd1", "9fb9d8"],
        "bright": ["1a3f6b", "ff7c72", "5ed9ab", "f7c55f", "b9d3ee", "a2b8f5", "6bc4f0", "e8f0fb"],
    },
    "warm": {
        "name": "Warm Hue",
        "alpha": "0.94",
        "bg": "151236",
        "fg": "fff1de",
        "cursor": "151236 f8b255",
        "sel_bg": "c9453b",
        "sel_fg": "ffffff",
        "regular": ["221c5a", "c9453b", "55c595", "f8b255", "5b45c8", "c43f78", "e8604f", "d6bccb"],
        "bright": ["46399c", "ff7a70", "7ee0b4", "ffd9a6", "8d7ae8", "e86ca0", "f5a02a", "fff1de"],
    },
    "golden": {
        "name": "Golden Shadows",
        "alpha": "0.94",
        "bg": "070a47",
        "fg": "fff0c2",
        "cursor": "070a47 f7ba25",
        "sel_bg": "e8a117",
        "sel_fg": "16104d",
        "regular": ["10146e", "e05b50", "4cc48e", "e8a117", "2f3fb5", "7d5df0", "f6a825", "dccb92"],
        "bright": ["2f35b8", "ff8278", "74e0b0", "f7ba25", "5c6ee0", "a58cff", "ffe08a", "fff0c2"],
    },
    "far": {
        "name": "Far Side",
        "alpha": "0.94",
        "bg": "12101c",
        "fg": "e9e6f5",
        "cursor": "12101c f2b04e",
        "sel_bg": "4a5cc0",
        "sel_fg": "ffffff",
        "regular": ["1d1b33", "c9702e", "3d8f9a", "f2b04e", "4a5cc0", "7b5fb0", "a04f86", "aaa7c9"],
        "bright": ["3b3c70", "e89454", "5db8c4", "ffd082", "7d8ff0", "a58ad9", "cc78b0", "e9e6f5"],
    },
    "cool": {
        "name": "Cool Ambient",
        "alpha": "0.94",
        "bg": "0e1030",
        "fg": "e9ecff",
        "cursor": "0e1030 b6c0ff",
        "sel_bg": "5a5fd6",
        "sel_fg": "ffffff",
        "regular": ["181b4a", "e05b70", "4ac4a3", "e8b954", "5a5fd6", "7a62d4", "4a8fd0", "aeb4e8"],
        "bright": ["353a9c", "ff8296", "73e0c2", "ffd780", "b6c0ff", "a896f5", "80c0ff", "e9ecff"],
    },
    "sill": {
        "name": "Window Sill",
        "alpha": "0.94",
        "bg": "121c2c",
        "fg": "eef3ff",
        "cursor": "121c2c 7fc0ff",
        "sel_bg": "1d5a94",
        "sel_fg": "ffffff",
        "regular": ["1f2f45", "f07178", "68d3a8", "e8cfa0", "3b8ad9", "a99cff", "7fc0ff", "d6e3f5"],
        "bright": ["486380", "ff8f94", "8ce8c2", "f5e2ba", "7fc0ff", "c7bdff", "a8d8ff", "eef3ff"],
    },
    "paris": {
        "name": "Raining Paris",
        "alpha": "0.94",
        "bg": "070c17",
        "fg": "e8f2fc",
        "cursor": "070c17 82ccfc",
        "sel_bg": "286aa4",
        "sel_fg": "ffffff",
        "regular": ["13233b", "d95b66", "288a9e", "c9883a", "286aa4", "5868b8", "4488c4", "94afd0"],
        "bright": ["365884", "f5828c", "4ab8cc", "f2c572", "82ccfc", "8c9ce8", "82ccfc", "e8f2fc"],
    },
    "mirage": {
        "name": "Sleep Mirage",
        "alpha": "0.95",
        "bg": "0b0b0d",
        "fg": "f0f0ed",
        "cursor": "0b0b0d e4e4df",
        "sel_bg": "d8d8d2",
        "sel_fg": "0b0b0d",
        "regular": ["17171a", "c97a7a", "7db396", "d9c484", "888890", "a0a0a8", "8ea8b0", "9e9ea6"],
        "bright": ["36363d", "e89c9c", "a0d4b8", "f0dfa6", "bcbcb6", "d8d8d2", "b8cfd6", "f0f0ed"],
    },
    "lantern": {
        "name": "Japanese Lantern",
        "alpha": "0.94",
        "bg": "110a06",
        "fg": "f2e3ce",
        "cursor": "110a06 d9883d",
        "sel_bg": "a84217",
        "sel_fg": "f7ebd9",
        "regular": ["21150e", "b84c1e", "596b3d", "d9883d", "cf762b", "9e5834", "c4923e", "bfa082"],
        "bright": ["593520", "e07042", "849c60", "e6b86a", "f09c54", "c97d56", "e8b864", "f2e3ce"],
    },
    "cherry": {
        "name": "Cherry Bough",
        "alpha": "0.94",
        "bg": "1a0c13",
        "fg": "fff0eb",
        "cursor": "1a0c13 ffba8c",
        "sel_bg": "b03d59",
        "sel_fg": "fff6f2",
        "regular": ["2d1521", "cf5672", "5cc299", "f5ad62", "a83c58", "d97288", "e8826b", "e0b0b8"],
        "bright": ["7d3c50", "f07a96", "82e0ba", "ffe0a8", "ffba8c", "f59cb0", "ffaa94", "fff0eb"],
    },
}


def read_active_theme(shell_toml: Path | None = None, home_dir: Path | None = None) -> str:
    home = home_dir or Path.home()
    target = shell_toml or (home / ".config" / "juno" / "shell.toml")
    if target.is_file():
        try:
            with target.open("rb") as f:
                data = tomllib.load(f)
            raw = str(data.get("appearance", {}).get("theme", "sill")).strip().lower()
            if raw in FOOT_THEMES:
                return raw
        except Exception:
            pass
    return "sill"


def render_foot_theme_block(theme_key: str) -> str:
    key = theme_key if theme_key in FOOT_THEMES else "sill"
    t = FOOT_THEMES[key]
    lines = [
        BEGIN_MARKER,
        f"# Active Juno OS Theme: {t['name']} ({key})",
        "[main]",
        "font=JetBrains Mono:size=10.5",
        "pad=14x12",
        "dpi-aware=yes",
        "",
        "[cursor]",
        "style=beam",
        "blink=yes",
        "",
        "[colors]",
        f"alpha={t['alpha']}",
        f"background={t['bg']}",
        f"foreground={t['fg']}",
        f"selection-background={t['sel_bg']}",
        f"selection-foreground={t['sel_fg']}",
    ]
    for i, col in enumerate(t["regular"]):
        lines.append(f"regular{i}={col}")
    for i, col in enumerate(t["bright"]):
        lines.append(f"bright{i}={col}")
    lines.append(END_MARKER)
    return "\n".join(lines) + "\n"


def sync_foot_config(
    *,
    theme_key: str | None = None,
    home_dir: Path | None = None,
    shell_toml: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    home = home_dir or Path.home()
    resolved_theme = (theme_key or "").strip().lower()
    if resolved_theme not in FOOT_THEMES:
        resolved_theme = read_active_theme(shell_toml=shell_toml, home_dir=home)

    foot_ini = home / ".config" / "foot" / "foot.ini"
    block = render_foot_theme_block(resolved_theme)

    existing = ""
    if foot_ini.is_file():
        existing = foot_ini.read_text(encoding="utf-8", errors="replace")

    if BEGIN_MARKER in existing and END_MARKER in existing:
        before, rest = existing.split(BEGIN_MARKER, 1)
        _, after = rest.split(END_MARKER, 1)
        new_content = before.rstrip("\n")
        if new_content:
            new_content += "\n\n"
        new_content += block.rstrip("\n")
        if after.strip():
            new_content += "\n\n" + after.lstrip("\n")
        new_content = new_content.rstrip("\n") + "\n"
    elif existing.strip():
        new_content = block + "\n" + existing.lstrip("\n")
    else:
        new_content = block

    if not dry_run:
        foot_ini.parent.mkdir(parents=True, exist_ok=True)
        tmp = foot_ini.with_suffix(".ini.tmp")
        tmp.write_text(new_content, encoding="utf-8", newline="\n")
        os.replace(tmp, foot_ini)

    return {
        "theme": resolved_theme,
        "foot_ini": str(foot_ini),
        "dry_run": dry_run,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Juno OS — Live Foot Terminal Theme Sync")
    parser.add_argument("--theme", default="", help="Override theme key (default: read shell.toml)")
    parser.add_argument("--home", default="", help="Override user home directory")
    parser.add_argument("--dry-run", action="store_true", help="Print planned update without writing")
    parser.add_argument("--quiet", action="store_true", help="Suppress stdout summary")
    args = parser.parse_args(argv)

    home = Path(args.home) if args.home else Path.home()
    res = sync_foot_config(
        theme_key=args.theme or None,
        home_dir=home,
        dry_run=args.dry_run,
    )
    if not args.quiet:
        print(f"[juno-foot-theme-sync] theme={res['theme']} path={res['foot_ini']} dry_run={res['dry_run']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
