"""Configuration, XDG path resolution, hardware profile discipline, and theme sync for juno-bridge.

Zero writes to `vendor/juno_v2`. Zero hardcoded passwords or credentials.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib
from typing import Any

VALID_THEMES: tuple[str, ...] = (
    "paul",
    "warm",
    "golden",
    "far",
    "cool",
    "sill",
    "paris",
    "mirage",
    "lantern",
    "cherry",
)

LOOPBACK_HOSTS: tuple[str, ...] = ("127.0.0.1", "localhost")

DEFAULT_BRIDGE_CONFIG_PATH = "~/.config/juno/bridge.toml"
DEFAULT_SHELL_CONFIG_PATH = "~/.config/juno/shell.toml"
SYSTEM_HARDWARE_PROFILE_PATH = "/etc/juno/hardware-profile.toml"
USER_HARDWARE_PROFILE_PATH = "~/.config/juno/hardware-profile.toml"


def expand_path(raw: str, *, base_dir: Path | None = None) -> Path:
    """Expand `~` and `$ENV` references into an absolute Path."""
    expanded = os.path.expandvars(os.path.expanduser(raw.strip()))
    p = Path(expanded)
    if not p.is_absolute() and base_dir is not None:
        return (base_dir / p).resolve()
    return p.resolve() if p.is_absolute() else p


def resolve_runtime_state_path(raw: str = "$XDG_RUNTIME_DIR/juno-bridge.json") -> Path:
    """Resolve the runtime JSON state path without failing when XDG_RUNTIME_DIR is unset."""
    xdg = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if "$XDG_RUNTIME_DIR" in raw:
        if xdg:
            return Path(raw.replace("$XDG_RUNTIME_DIR", xdg))
        uid = os.getuid() if hasattr(os, "getuid") else 0
        return Path(tempfile.gettempdir()) / f"juno-bridge-{uid}.json"
    return expand_path(raw)


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


@dataclass
class XdgPaths:
    db_path: Path
    dictionary_db_path: Path
    music_dir: Path
    gallery_dir: Path
    media_dir: Path
    receipts_dir: Path
    whisper_dir: Path
    tts_dir: Path
    word_exports_dir: Path
    slides_exports_dir: Path

    def ensure_dirs(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.dictionary_db_path.parent.mkdir(parents=True, exist_ok=True)
        for directory in (
            self.music_dir,
            self.gallery_dir,
            self.media_dir,
            self.receipts_dir,
            self.whisper_dir,
            self.tts_dir,
            self.word_exports_dir,
            self.slides_exports_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def as_dict(self) -> dict[str, str]:
        return {
            "db_path": str(self.db_path),
            "dictionary_db_path": str(self.dictionary_db_path),
            "music_dir": str(self.music_dir),
            "gallery_dir": str(self.gallery_dir),
            "media_dir": str(self.media_dir),
            "receipts_dir": str(self.receipts_dir),
            "whisper_dir": str(self.whisper_dir),
            "tts_dir": str(self.tts_dir),
            "word_exports_dir": str(self.word_exports_dir),
            "slides_exports_dir": str(self.slides_exports_dir),
        }


@dataclass
class BridgeRuntimeConfig:
    repo_root: Path
    vendor_juno_v2_dir: Path
    frontend_dist_dir: Path
    host: str = "127.0.0.1"
    port: int = 8000
    allow_lan: bool = False
    reminder_interval_s: float = 15.0
    runtime_state_file: Path = field(default_factory=resolve_runtime_state_path)
    shell_config_path: Path = field(default_factory=lambda: expand_path(DEFAULT_SHELL_CONFIG_PATH))
    hardware_profile_name: str = "full_victus"
    effective_edition: str = "full_victus"
    active_theme: str = "cool"
    theme_sync_enabled: bool = True
    wal_checkpoint_on_exit: bool = True
    suspend_3d_on_blur: bool = True
    suspend_3d_on_hidden: bool = True
    xdg_paths: XdgPaths = field(
        default_factory=lambda: XdgPaths(
            db_path=expand_path("~/.local/share/juno/data/juno.db"),
            dictionary_db_path=expand_path("~/.local/share/juno/data/dictionary.db"),
            music_dir=expand_path("~/Music/Juno"),
            gallery_dir=expand_path("~/Juno/Gallery"),
            media_dir=expand_path("~/.local/share/juno/media"),
            receipts_dir=expand_path("~/.local/share/juno/receipts"),
            whisper_dir=expand_path("~/.local/share/juno/models/whisper"),
            tts_dir=expand_path("~/.local/share/juno/models/tts"),
            word_exports_dir=expand_path("~/Juno/Word"),
            slides_exports_dir=expand_path("~/Juno/Slides"),
        )
    )

    @property
    def is_compact(self) -> bool:
        return self.effective_edition == "celeron_compact"

    @property
    def is_virtualbox(self) -> bool:
        return self.hardware_profile_name == "virtualbox"

    @property
    def engines_3d_enabled(self) -> bool:
        return not self.is_compact


def validate_loopback_host(host: str, allow_lan: bool = False) -> str:
    """Enforce strict loopback-only host binding by default."""
    cleaned = host.strip().lower()
    if not allow_lan and cleaned not in LOOPBACK_HOSTS:
        raise ValueError(
            f"Refusing non-loopback host '{host}' when allow_lan=False. "
            "Juno OS enforces strict 127.0.0.1 loopback binding by default."
        )
    return cleaned


def load_hardware_profile(
    system_path: Path = Path(SYSTEM_HARDWARE_PROFILE_PATH),
    user_path: Path | None = None,
) -> tuple[str, str]:
    """Return `(detected_profile, edition_name)` from hardware-profile.toml."""
    candidates: list[Path] = []
    if system_path == Path(SYSTEM_HARDWARE_PROFILE_PATH) and user_path is None:
        runtime = os.environ.get("XDG_RUNTIME_DIR", "").strip()
        if runtime and Path(runtime).is_absolute():
            candidates.append(Path(runtime) / "juno" / "hardware-profile.toml")
            candidates.append(Path(runtime) / "hardware-profile.toml")
    candidates.append(system_path)
    if user_path is not None:
        candidates.append(user_path)
    else:
        candidates.append(expand_path(USER_HARDWARE_PROFILE_PATH))

    for path in candidates:
        data = _read_toml(path)
        if data:
            detected = str(data.get("detected", {}).get("profile", "full_victus")).strip().lower()
            edition = str(data.get("edition", {}).get("name", detected)).strip().lower()
            return detected or "full_victus", edition or "full_victus"
    return "full_victus", "full_victus"


def compute_effective_edition(hardware_profile: str, shell_edition: str) -> str:
    """Match Phase 2 hardware-profile discipline:
    - Bare-metal `celeron_compact` always enforces Compact safety.
    - `virtualbox` defaults safely to `celeron_compact` when `shell.toml` is `auto`/unset,
      while honoring an explicit `full_victus` choice in `shell.toml` for live testing.
    - `full_victus` enables Full Edition unless user explicitly picks `celeron_compact`.
    """
    hw = hardware_profile.strip().lower()
    requested = shell_edition.strip().lower()

    if requested == "celeron_compact":
        return "celeron_compact"
    if requested == "full_victus":
        if hw == "celeron_compact":
            return "celeron_compact"
        return "full_victus"
    if hw in ("celeron_compact", "virtualbox"):
        return "celeron_compact"
    return "full_victus"


def read_shell_settings(shell_config_path: Path) -> tuple[str, str]:
    """Read `(theme_key, edition_active)` from `~/.config/juno/shell.toml`."""
    data = _read_toml(shell_config_path)
    raw_theme = str(data.get("appearance", {}).get("theme", "cool")).strip().lower()
    theme = raw_theme if raw_theme in VALID_THEMES else "cool"
    edition = str(data.get("edition", {}).get("active", "auto")).strip().lower()
    return theme, edition


def sync_theme_to_shell_toml(
    theme_key: str,
    shell_config_path: Path | None = None,
    *,
    notify_shell: bool = True,
) -> bool:
    """Atomically sync an active Juno v2 theme key into `~/.config/juno/shell.toml`."""
    cleaned = theme_key.strip().lower()
    if cleaned not in VALID_THEMES:
        return False

    target = shell_config_path or expand_path(DEFAULT_SHELL_CONFIG_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.is_file():
        lines = target.read_text(encoding="utf-8").splitlines()
    else:
        lines = ["schema_version = 1", "", "[appearance]", f'theme = "{cleaned}"']

    out: list[str] = []
    in_appearance = False
    replaced = False
    saw_appearance = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_appearance and not replaced:
                out.append(f'theme = "{cleaned}"')
                replaced = True
            in_appearance = stripped == "[appearance]"
            if in_appearance:
                saw_appearance = True
            out.append(line)
            continue

        if in_appearance and re.match(r'^theme\s*=\s*"[^"]*"', stripped):
            out.append(f'theme = "{cleaned}"')
            replaced = True
            continue
        out.append(line)

    if not saw_appearance:
        out.extend(["", "[appearance]", f'theme = "{cleaned}"'])
    elif not replaced:
        out.append(f'theme = "{cleaned}"')

    payload = "\n".join(out) + "\n"
    tmp = target.with_suffix(".toml.tmp")
    tmp.write_text(payload, encoding="utf-8", newline="\n")
    os.replace(tmp, target)

    if notify_shell:
        try:
            subprocess.Popen(
                ["juno-shell", "--reload-config"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass
    return True


def hardware_profile_settings_patch(effective_edition: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return `(core_settings_patch, gallery_settings_patch)` enforcing 3D engine discipline."""
    if effective_edition == "celeron_compact":
        return (
            {
                "particles_3d_enabled": False,
                "bg_3d_mode": "none",
                "ambient": False,
                "jelly": False,
            },
            {
                "raytrace_enabled": False,
                "default_mode": "CLOSET",
            },
        )
    return (
        {
            "particles_3d_enabled": True,
            "bg_3d_mode": "juno_3d",
            "ambient": True,
            "jelly": False,
        },
        {
            "lod_enabled": True,
        },
    )


def load_bridge_config(
    *,
    repo_root: Path | None = None,
    bridge_config_path: Path | None = None,
    shell_config_path: Path | None = None,
    hardware_profile_path: Path | None = None,
) -> BridgeRuntimeConfig:
    """Load and merge `bridge.toml`, `shell.toml`, and `hardware-profile.toml`."""
    resolved_repo = (
        repo_root.resolve()
        if repo_root is not None
        else Path(
            os.environ.get(
                "JUNO_BRIDGE_REPO_DIR",
                str(Path(__file__).resolve().parents[2]),
            )
        ).resolve()
    )

    schema_fallback = resolved_repo / "juno-bridge" / "schemas" / "bridge.toml"
    cfg_path = bridge_config_path or expand_path(DEFAULT_BRIDGE_CONFIG_PATH)
    data = _read_toml(cfg_path) if cfg_path.is_file() else _read_toml(schema_fallback)

    backend_sec = data.get("backend", {})
    paths_sec = data.get("paths", {})
    perf_sec = data.get("performance", {})

    allow_lan = bool(backend_sec.get("allow_lan", False))
    host = validate_loopback_host(str(backend_sec.get("host", "127.0.0.1")), allow_lan=allow_lan)
    port = int(backend_sec.get("port", 8000))

    vendor_raw = os.environ.get(
        "JUNO_VENDOR_DIR",
        str(backend_sec.get("vendor_juno_v2_dir", "vendor/juno_v2")),
    )
    vendor_dir = expand_path(vendor_raw, base_dir=resolved_repo)

    # Prefer explicit env override, then XDG user dist, then repo juno-bridge/dist/frontend
    env_dist = os.environ.get("JUNO_BRIDGE_FRONTEND_DIST", "").strip()
    xdg_dist = expand_path("~/.local/share/juno/frontend-dist")
    repo_dist = expand_path(
        str(backend_sec.get("frontend_dist_dir", "juno-bridge/dist/frontend")),
        base_dir=resolved_repo,
    )
    if env_dist:
        frontend_dist = expand_path(env_dist, base_dir=resolved_repo)
    elif (xdg_dist / "index.html").is_file():
        frontend_dist = xdg_dist
    else:
        frontend_dist = repo_dist

    resolved_shell_cfg = shell_config_path or expand_path(
        str(perf_sec.get("shell_config_path", DEFAULT_SHELL_CONFIG_PATH))
    )
    theme, shell_edition = read_shell_settings(resolved_shell_cfg)
    hw_profile, _hw_edition = load_hardware_profile(
        system_path=hardware_profile_path or Path(SYSTEM_HARDWARE_PROFILE_PATH)
    )
    effective_edition = compute_effective_edition(hw_profile, shell_edition)

    xdg_paths = XdgPaths(
        db_path=expand_path(str(paths_sec.get("db_path", "~/.local/share/juno/data/juno.db"))),
        dictionary_db_path=expand_path(
            str(paths_sec.get("dictionary_db_path", "~/.local/share/juno/data/dictionary.db"))
        ),
        music_dir=expand_path(str(paths_sec.get("music_dir", "~/Music/Juno"))),
        gallery_dir=expand_path(str(paths_sec.get("gallery_dir", "~/Juno/Gallery"))),
        media_dir=expand_path(str(paths_sec.get("media_dir", "~/.local/share/juno/media"))),
        receipts_dir=expand_path(str(paths_sec.get("receipts_dir", "~/.local/share/juno/receipts"))),
        whisper_dir=expand_path(
            str(paths_sec.get("whisper_dir", "~/.local/share/juno/models/whisper"))
        ),
        tts_dir=expand_path(str(paths_sec.get("tts_dir", "~/.local/share/juno/models/tts"))),
        word_exports_dir=expand_path(str(paths_sec.get("word_exports_dir", "~/Juno/Word"))),
        slides_exports_dir=expand_path(str(paths_sec.get("slides_exports_dir", "~/Juno/Slides"))),
    )

    return BridgeRuntimeConfig(
        repo_root=resolved_repo,
        vendor_juno_v2_dir=vendor_dir,
        frontend_dist_dir=frontend_dist,
        host=host,
        port=port,
        allow_lan=allow_lan,
        reminder_interval_s=float(backend_sec.get("reminder_interval_s", 15.0)),
        runtime_state_file=resolve_runtime_state_path(
            str(backend_sec.get("runtime_state_file", "$XDG_RUNTIME_DIR/juno-bridge.json"))
        ),
        shell_config_path=resolved_shell_cfg,
        hardware_profile_name=hw_profile,
        effective_edition=effective_edition,
        active_theme=theme,
        theme_sync_enabled=bool(backend_sec.get("theme_sync_enabled", True)),
        wal_checkpoint_on_exit=bool(backend_sec.get("wal_checkpoint_on_exit", True)),
        suspend_3d_on_blur=bool(perf_sec.get("suspend_3d_on_blur", True)),
        suspend_3d_on_hidden=bool(perf_sec.get("suspend_3d_on_hidden", True)),
        xdg_paths=xdg_paths,
    )
