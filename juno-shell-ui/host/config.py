"""Juno OS 1.0 Phase 4 — TOML Configuration, Hardware Profile & Live Theme Sync."""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
import importlib.util
import json
import os
from pathlib import Path
import re
import threading
import tomllib
from typing import Any
import urllib.request

DEFAULT_SHELL_TOML = "~/.config/juno/shell.toml"
DEFAULT_BOOT_TOML = "~/.config/juno/boot.toml"
DEFAULT_PROFILE_TOML = "~/.config/juno/profile.toml"
DEFAULT_APP_THEMES_TOML = "~/.config/juno/app-themes.toml"
DEFAULT_CLOCK_WIDGET_TOML = "~/.config/juno/clock-widget.toml"
DEFAULT_DEVIFER_NOTES = "~/.local/share/juno/devifer/notes.toml"

APP_THEME_KEYS: tuple[str, ...] = ("shell", "terminal", "files", "monitor", "devifer")
CLOCK_SURFACES: tuple[str, ...] = ("glass", "blur", "transparent")
CLOCK_ORIENTATIONS: tuple[str, ...] = ("horizontal", "vertical")
DEFAULT_CLOCK_WIDGET_CONFIG: dict[str, Any] = {
    "surface": "transparent",
    "borderEnabled": False,
    "borderWidthPx": 0.8,
    "borderOpacity": 22,
    "borderRadiusPx": 18,
    "fontFamily": "Inter",
    "orientation": "horizontal",
    "scale": 100,
    "xPct": 50.0,
    "yPct": 34.0,
    "locked": True,
    "showDate": True,
    "showSeconds": False,
}
SYSTEM_HW_PROFILE = "/etc/juno/hardware-profile.toml"
USER_HW_PROFILE = "~/.config/juno/hardware-profile.toml"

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

GLASS_DYNAMIC_THEME = "glass_dynamic"
VALID_SHELL_THEMES: tuple[str, ...] = (*VALID_THEMES, GLASS_DYNAMIC_THEME)
GLASS_BLUR_MIN = 0
GLASS_BLUR_MAX = 28
GLASS_BLUR_DEFAULT = 14

UI_SOUND_VOLUME_MIN = 0
UI_SOUND_VOLUME_MAX = 100
UI_SOUND_VOLUME_DEFAULT = 75

VALID_ORIENTATIONS: tuple[str, ...] = ("original", "central", "top_center")
VALID_DOCK_EDGES: tuple[str, ...] = ("bottom", "top", "left", "right")
VALID_ICON_SIZES: tuple[str, ...] = ("small", "medium", "large")
VALID_GRAIN_MODES: tuple[str, ...] = ("auto", "off", "soft", "strong")
VALID_BG_MOTIONS: tuple[str, ...] = (
    "follow",
    "waves",
    "aurora",
    "stars",
    "rain",
    "lanterns",
    "petals",
    "off",
)
VALID_TENSIONS: tuple[str, ...] = ("subtle", "snappy", "deep")
VALID_WAVE_ENERGIES: tuple[str, ...] = ("calm", "liquid", "surge")


def expand_path(raw: str | Path) -> Path:
    return Path(os.path.expanduser(str(raw)))


def read_toml_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _toml_literal(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    escaped = str(val).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def patch_toml_keys(path: Path, updates: dict[str, dict[str, Any]]) -> bool:
    """Atomically patch `[section] key = value` pairs in a TOML file, preserving comments."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        lines = path.read_text(encoding="utf-8").splitlines()
    else:
        lines = ["# Juno OS configuration (auto-created)", "schema_version = 1", ""]

    remaining: dict[str, dict[str, Any]] = {
        sec: dict(kv) for sec, kv in updates.items() if kv
    }
    section_re = re.compile(r"^\s*\[([^\]]+)\]\s*$")
    key_re = re.compile(r"^(\s*)([A-Za-z0-9_-]+)(\s*=\s*)(.*)$")

    out: list[str] = []
    cur_section: str | None = None

    def flush_section(sec: str | None) -> None:
        if sec and sec in remaining and remaining[sec]:
            for k, v in list(remaining[sec].items()):
                out.append(f"{k} = {_toml_literal(v)}")
            remaining.pop(sec, None)

    for line in lines:
        m_sec = section_re.match(line)
        if m_sec:
            flush_section(cur_section)
            cur_section = m_sec.group(1).strip()
            out.append(line)
            continue

        if cur_section and cur_section in remaining:
            m_key = key_re.match(line)
            if m_key and not line.lstrip().startswith("#"):
                k = m_key.group(2)
                if k in remaining[cur_section]:
                    v = remaining[cur_section].pop(k)
                    out.append(f"{m_key.group(1)}{k}{m_key.group(3)}{_toml_literal(v)}")
                    continue
        out.append(line)

    flush_section(cur_section)

    for sec, kv in remaining.items():
        if not kv:
            continue
        if out and out[-1].strip():
            out.append("")
        out.append(f"[{sec}]")
        for k, v in kv.items():
            out.append(f"{k} = {_toml_literal(v)}")

    tmp = path.with_suffix(".toml.tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return True


@dataclass
class HardwareInfo:
    profile: str = "full_victus"
    edition_default: str = "full_victus"
    ram_budget_idle_mb: int = 1200

    @property
    def is_virtualbox(self) -> bool:
        return self.profile == "virtualbox"

    @property
    def is_bare_celeron(self) -> bool:
        return self.profile == "celeron_compact"


def runtime_hardware_profile_paths(
    environ: Mapping[str, str] | None = None,
) -> list[Path]:
    """Return per-session runtime hardware profile paths inside `$XDG_RUNTIME_DIR` (or `/run/user/$UID`)."""
    env = os.environ if environ is None else environ
    runtime = env.get("XDG_RUNTIME_DIR", "").strip()
    if not runtime and hasattr(os, "getuid"):
        fallback_rt = Path(f"/run/user/{os.getuid()}")
        if fallback_rt.is_dir():
            runtime = str(fallback_rt)
    if not runtime:
        return []
    rt_dir = Path(runtime)
    if not rt_dir.is_absolute():
        return []
    return [
        rt_dir / "juno" / "hardware-profile.toml",
        rt_dir / "hardware-profile.toml",
    ]


def parse_env_file_vars(path: Path) -> dict[str, str]:
    """Parse `KEY=VALUE` / `export KEY="VALUE"` lines from a `hardware-profile.env` file."""
    if not path.is_file():
        return {}
    out: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith("export "):
                s = s[len("export ") :].strip()
            if "=" not in s:
                continue
            k, v = s.split("=", 1)
            key = k.strip()
            val = v.strip().strip('"').strip("'")
            if key:
                out[key] = val
    except OSError:
        return {}
    return out


def load_runtime_hardware_env(
    environ: Mapping[str, str] | None = None,
    *,
    env_paths: list[Path] | None = None,
) -> dict[str, str]:
    """Read `$XDG_RUNTIME_DIR/juno/hardware-profile.env` (or `/run/user/$UID/...`, falling back to `/etc/juno/`)."""
    env = os.environ if environ is None else environ
    candidates: list[Path] = []
    if env_paths is not None:
        candidates.extend(env_paths)
    else:
        rt = env.get("XDG_RUNTIME_DIR", "").strip()
        if rt and Path(rt).is_absolute():
            candidates.append(Path(rt) / "juno" / "hardware-profile.env")
        if environ is None:
            if hasattr(os, "getuid"):
                candidates.append(Path(f"/run/user/{os.getuid()}/juno/hardware-profile.env"))
            candidates.append(Path("/etc/juno/hardware-profile.env"))

    for cand in candidates:
        parsed = parse_env_file_vars(cand)
        if parsed:
            return parsed
    return {}


def sanitize_child_env(
    base_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Strip shell-only `LD_PRELOAD` and VM/GTK/WebKit renderer overrides from child app environments."""
    src = os.environ if base_env is None else base_env
    cleaned: dict[str, str] = {}
    for key, val in src.items():
        if key in ("LD_PRELOAD", "LIBGL_ALWAYS_SOFTWARE", "GSK_RENDERER"):
            continue
        if key.startswith("WEBKIT_DISABLE_"):
            continue
        cleaned[key] = val
    return cleaned


def build_child_app_env(
    base_env: Mapping[str, str] | None = None,
    *,
    hw_profile: str | None = None,
    env_paths: list[Path] | None = None,
) -> dict[str, str]:
    """Build sanitized child app environment with profile-correct GTK4 renderer vars.

    - Strips `LD_PRELOAD` and `WEBKIT_DISABLE_*` so layer-shell preloads never leak into apps.
    - `virtualbox`: exports `GSK_RENDERER=cairo`, `LIBGL_ALWAYS_SOFTWARE=1`, and `GTK_A11Y=none`
      so pure GTK4 apps (Nautilus/`Home`, `xdg-desktop-portal-gtk`, Thunar) render visibly instead
      of opening blank solid-white panes on VirtualBox VMSVGA.
    - `full_victus` & `celeron_compact`: exports `GSK_RENDERER=ngl` and `GTK_A11Y=none` WITHOUT
      `LIBGL_ALWAYS_SOFTWARE`, preserving native hardware GPU rendering.
    """
    cleaned = sanitize_child_env(base_env)
    hw_vars = load_runtime_hardware_env(cleaned, env_paths=env_paths)
    for k, v in hw_vars.items():
        cleaned.setdefault(k, v)

    prof = (
        hw_profile
        or hw_vars.get("JUNO_HARDWARE_PROFILE")
        or cleaned.get("JUNO_HARDWARE_PROFILE")
        or (load_hardware_info().profile if env_paths is None and base_env is None else "full_victus")
    ).strip().lower()

    cleaned["GTK_A11Y"] = cleaned.get("GTK_A11Y") or "none"
    if prof == "virtualbox":
        cleaned["LIBGL_ALWAYS_SOFTWARE"] = "1"
        cleaned["GSK_RENDERER"] = "cairo"
    else:
        cleaned.pop("LIBGL_ALWAYS_SOFTWARE", None)
        cleaned["GSK_RENDERER"] = "ngl"
    return cleaned


def load_hardware_info(
    system_path: Path = Path(SYSTEM_HW_PROFILE),
    user_path: Path | None = None,
    runtime_path: Path | None = None,
) -> HardwareInfo:
    candidates: list[Path] = []
    if runtime_path is not None:
        candidates.append(runtime_path)
    elif system_path == Path(SYSTEM_HW_PROFILE):
        candidates.extend(runtime_hardware_profile_paths())
    candidates.append(system_path)
    if user_path is not None:
        candidates.append(user_path)
    elif system_path == Path(SYSTEM_HW_PROFILE):
        candidates.append(expand_path(USER_HW_PROFILE))

    for p in candidates:
        data = read_toml_safe(p)
        if data:
            det = str(data.get("detected", {}).get("profile", "full_victus")).strip().lower()
            ed = str(data.get("edition", {}).get("name", det)).strip().lower()
            ram = int(data.get("edition", {}).get("ram_budget_idle_mb", 1200) or 1200)
            return HardwareInfo(
                profile=det or "full_victus",
                edition_default=ed or "full_victus",
                ram_budget_idle_mb=ram,
            )
    return HardwareInfo()


def compute_effective_edition(hw_profile: str, requested_edition: str) -> str:
    hw = hw_profile.strip().lower()
    req = requested_edition.strip().lower()
    if req == "celeron_compact":
        return "celeron_compact"
    if req == "full_victus":
        if hw == "celeron_compact":
            return "celeron_compact"
        return "full_victus"
    if hw == "celeron_compact":
        return "celeron_compact"
    # VirtualBox allows Full Golden Ratio visuals by default when configured or full_victus;
    # "auto" on VirtualBox stays full_victus for Phase 4 Liquid Glass UI preview unless celeron_compact
    return "full_victus"


def detect_hybrid_intel_nvidia_gpu(
    drm_root: Path = Path("/sys/class/drm"),
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Return True when both Intel (0x8086) and NVIDIA (0x10de) DRM GPUs are present.

    Used on hybrid PRIME/Optimus laptops (e.g., HP Victus Intel UHD + NVIDIA RTX 4050)
    to export `WEBKIT_DISABLE_DMABUF_RENDERER=1` so WebKitGTK 6.0 never drops out across GPUs.
    """
    env = os.environ if environ is None else environ
    override = str(env.get("JUNO_HYBRID_GPU", "")).strip().lower()
    if override in ("1", "true", "yes"):
        return True
    if override in ("0", "false", "no"):
        return False

    if not drm_root.is_dir():
        return False
    has_intel = False
    has_nvidia = False
    try:
        for entry in drm_root.iterdir():
            name = entry.name
            if not name.startswith("card") or "-" in name:
                continue
            vendor_file = entry / "device" / "vendor"
            if not vendor_file.is_file():
                continue
            try:
                vendor = vendor_file.read_text(encoding="utf-8", errors="ignore").strip().lower()
            except OSError:
                continue
            if vendor == "0x8086":
                has_intel = True
            elif vendor == "0x10de":
                has_nvidia = True
            if has_intel and has_nvidia:
                return True
    except OSError:
        return False
    return False


def resolve_renderer_env_defaults(
    hw_profile: str,
    effective_edition: str | None = None,
    *,
    hybrid_gpu: bool | None = None,
) -> dict[str, str]:
    """Return profile-aware GTK4 + WebKitGTK 6.0 Wayland renderer defaults.

    - Always sets `GTK_A11Y=none` so lightweight Wayland sessions without `org.a11y.Bus`
      never emit D-Bus accessibility warnings.
    - Uses GTK 4.18's `ngl` renderer instead of the removed legacy `gl` renderer.
    - `virtualbox`: `LIBGL_ALWAYS_SOFTWARE=1` + `GSK_RENDERER=ngl` +
      `WEBKIT_DISABLE_DMABUF_RENDERER=1` + `WEBKIT_DISABLE_COMPOSITING_MODE=1`
      (avoids VMSVGA `vmwgfx` GL gray screens and GTK4 Cairo + WebKit SHM partial-damage wipes).
    - `celeron_compact`: native GPU `GSK_RENDERER=ngl` (no `LIBGL_ALWAYS_SOFTWARE`) +
      `WEBKIT_DISABLE_COMPOSITING_MODE=1` (saves ~40-80 MB tile-cache RAM and prevents partial-damage wipes).
    - `full_victus`: native GPU `GSK_RENDERER=ngl` at full 60fps hardware compositing;
      automatically adds `WEBKIT_DISABLE_DMABUF_RENDERER=1` when hybrid Intel + NVIDIA GPUs are detected
      so wallpaper, dock, panels, and floating WebKitGTK apps never drop out on boot.
    """
    prof = (hw_profile or "full_victus").strip().lower()
    ed = (effective_edition or "").strip().lower()
    is_hybrid = detect_hybrid_intel_nvidia_gpu() if hybrid_gpu is None else bool(hybrid_gpu)
    if prof == "virtualbox":
        return {
            "GTK_A11Y": "none",
            "LIBGL_ALWAYS_SOFTWARE": "1",
            "GSK_RENDERER": "ngl",
            "WEBKIT_DISABLE_DMABUF_RENDERER": "1",
            "WEBKIT_DISABLE_COMPOSITING_MODE": "1",
        }
    if prof == "celeron_compact" or ed == "celeron_compact":
        out = {
            "GTK_A11Y": "none",
            "GSK_RENDERER": "ngl",
            "WEBKIT_DISABLE_COMPOSITING_MODE": "1",
        }
        if is_hybrid:
            out["WEBKIT_DISABLE_DMABUF_RENDERER"] = "1"
        return out
    out = {
        "GTK_A11Y": "none",
        "GSK_RENDERER": "ngl",
    }
    if is_hybrid:
        out["WEBKIT_DISABLE_DMABUF_RENDERER"] = "1"
    return out


def apply_renderer_env_defaults(
    environ: MutableMapping[str, str] | None = None,
    hw_profile: str | None = None,
    effective_edition: str | None = None,
    *,
    hybrid_gpu: bool | None = None,
) -> dict[str, str]:
    """Apply profile-aware renderer defaults without overwriting caller-provided env vars."""
    env = os.environ if environ is None else environ
    resolved_hw = hw_profile
    if not resolved_hw:
        env_hw = env.get("JUNO_HARDWARE_PROFILE", "").strip().lower()
        resolved_hw = env_hw or load_hardware_info().profile
    is_hybrid = detect_hybrid_intel_nvidia_gpu(environ=env) if hybrid_gpu is None else bool(hybrid_gpu)
    defaults = resolve_renderer_env_defaults(
        resolved_hw,
        effective_edition,
        hybrid_gpu=is_hybrid,
    )
    applied: dict[str, str] = {}
    for key, val in defaults.items():
        if not env.get(key):
            env[key] = val
        applied[key] = env[key]
    return applied


@dataclass
class ShellState:
    theme: str = "sill"
    edition: str = "full_victus"
    hardware_profile: str = "full_victus"
    is_virtualbox: bool = False
    film_grain: str = "auto"
    background_motion: str = "follow"
    wallpaper_mode: str = "theme"
    photo_path: str = ""
    video_path: str = ""
    orientation: str = "original"
    panel_style: str = "liquid_waves"
    time_format: str = "24h"
    live_waves: bool = True
    night_light_enabled: bool = False
    dock_edge: str = "bottom"
    taskbar_style: str = "juno_app_bar"
    show_desktop_icons: bool = True
    icon_size: str = "medium"
    show_desktop_clock: bool = True
    external_monitor_mode: str = "extend"
    power_mode: str = "balanced"
    display_sleep_mins: int = 15
    game_mode_auto_detect: bool = False
    # Liquid Glass Optics ([optics] in ~/.config/juno/shell.toml)
    refraction_enabled: bool = True
    refraction_strength: int = 78
    prism_fringe: int = 68
    caustic_rim: int = 80
    glass_blur: int = GLASS_BLUR_DEFAULT
    # Liquid Glass UI Sound Engine ([sound] in ~/.config/juno/shell.toml)
    ui_sounds_enabled: bool = True
    ui_sound_volume: int = UI_SOUND_VOLUME_DEFAULT
    # Boot settings mirror (~/.config/juno/boot.toml)
    boot_enabled: bool = True
    final_landing_theme: str = "sill"
    owner_display_name: str = ""
    slingshot_tension: str = "snappy"
    wave_energy: str = "liquid"
    boot_notes_takeover: bool = True
    boot_notes: list[dict[str, Any]] = field(default_factory=list)

    @property
    def is_compact(self) -> bool:
        return self.edition == "celeron_compact"

    def to_frontend_dict(self) -> dict[str, Any]:
        return {
            "theme": self.theme,
            "edition": self.edition,
            "isCompact": self.is_compact,
            "hardwareProfile": self.hardware_profile,
            "isVirtualBox": self.is_virtualbox,
            "filmGrain": self.film_grain,
            "backgroundMotion": "off" if self.is_compact else self.background_motion,
            "wallpaperMode": self.wallpaper_mode,
            "photoUrl": _path_to_media_or_file_url(self.photo_path),
            "videoUrl": _path_to_media_or_file_url(self.video_path),
            "photoPath": self.photo_path,
            "videoPath": self.video_path,
            "orientation": self.orientation,
            "panelStyle": self.panel_style,
            "timeFormat": self.time_format,
            "liveWaves": (not self.is_compact) and self.live_waves,
            "nightLight": self.night_light_enabled,
            "dockEdge": self.dock_edge,
            "taskbarStyle": self.taskbar_style,
            "showDesktopIcons": self.show_desktop_icons,
            "iconSize": self.icon_size,
            "showDesktopClock": self.show_desktop_clock,
            "externalMonitorMode": self.external_monitor_mode,
            "powerMode": self.power_mode,
            "displaySleepMins": self.display_sleep_mins,
            "gameModeAutoDetect": self.game_mode_auto_detect,
            "refractionEnabled": (not self.is_compact) and self.refraction_enabled,
            "refractionStrength": self.refraction_strength,
            "prismFringe": self.prism_fringe,
            "causticRim": self.caustic_rim,
            "glassBlur": 0 if self.is_compact else self.glass_blur,
            "isGlassDynamic": (not self.is_compact) and (self.theme == GLASS_DYNAMIC_THEME),
            "uiSoundsEnabled": self.ui_sounds_enabled,
            "uiSoundVolume": self.ui_sound_volume,
            "bootEnabled": self.boot_enabled,
            "finalLandingTheme": self.final_landing_theme,
            "ownerDisplayName": self.owner_display_name,
            "slingshotTension": self.slingshot_tension,
            "waveEnergy": self.wave_energy,
            "bootNotesTakeover": self.boot_notes_takeover,
            "bootNotes": self.boot_notes,
        }


def _path_to_file_url(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    p = expand_path(cleaned)
    if p.is_file():
        return p.resolve().as_uri()
    return ""


def _path_to_media_or_file_url(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    try:
        from host.background import JUNO_MEDIA_SCHEME, path_to_media_url

        murl = path_to_media_url(cleaned, uri_scheme=JUNO_MEDIA_SCHEME, allow_video=True)
        if murl:
            return murl
    except Exception:
        pass
    return _path_to_file_url(cleaned)


def load_boot_takeover_notes(notes_path: Path | None = None) -> list[dict[str, Any]]:
    path = notes_path or expand_path(DEFAULT_DEVIFER_NOTES)
    data = read_toml_safe(path)
    notes = data.get("notes", [])
    if not isinstance(notes, list):
        return []
    active: list[dict[str, Any]] = []
    for item in notes:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status", "active")).strip().lower()
        show = bool(item.get("show_in_boot_takeover", False))
        if status == "active" and show:
            active.append(
                {
                    "id": str(item.get("id", "")),
                    "project_id": str(item.get("project_id", "")),
                    "title": str(item.get("title", "Dev Note")),
                    "body": str(item.get("body", "")),
                    "deadline_at": str(item.get("deadline_at", "")),
                    "priority": str(item.get("priority", "normal")),
                }
            )
    return active[:6]


def load_shell_state(
    shell_path: Path | None = None,
    boot_path: Path | None = None,
    hw_system_path: Path = Path(SYSTEM_HW_PROFILE),
    notes_path: Path | None = None,
    hw_runtime_path: Path | None = None,
) -> ShellState:
    s_path = shell_path or expand_path(DEFAULT_SHELL_TOML)
    b_path = boot_path or expand_path(DEFAULT_BOOT_TOML)

    hw = load_hardware_info(system_path=hw_system_path, runtime_path=hw_runtime_path)
    s_data = read_toml_safe(s_path)
    b_data = read_toml_safe(b_path)

    edition_req = str(s_data.get("edition", {}).get("active", "auto")).strip().lower() or "auto"
    edition = compute_effective_edition(hw.profile, edition_req)

    app_sec = s_data.get("appearance", {})
    wp_sec = s_data.get("wallpaper", {})
    cp_sec = s_data.get("command_panel", {})
    tb_sec = s_data.get("taskbar", {})
    dd_sec = s_data.get("desktop_display", {})
    pw_sec = s_data.get("power", {})
    gm_sec = s_data.get("game_mode", {})
    op_sec = s_data.get("optics", {})
    snd_sec = s_data.get("sound", {})

    def _clamp_pct(val: Any, default_v: int) -> int:
        try:
            return max(0, min(100, int(val)))
        except (TypeError, ValueError):
            return default_v

    def _clamp_range(val: Any, lo: int, hi: int, default_v: int) -> int:
        try:
            return max(lo, min(hi, int(val)))
        except (TypeError, ValueError):
            return default_v

    # Strict Celeron Compact exclusion: never run Glass Dynamic blur or SDF glass refraction on celeron_compact.
    if edition == "celeron_compact":
        refraction_enabled = False
        glass_blur = 0
    else:
        refraction_enabled = bool(op_sec.get("refraction_enabled")) if "refraction_enabled" in op_sec else True
        glass_blur = _clamp_range(op_sec.get("glass_blur", GLASS_BLUR_DEFAULT), GLASS_BLUR_MIN, GLASS_BLUR_MAX, GLASS_BLUR_DEFAULT)
    refraction_strength = _clamp_pct(op_sec.get("refraction_strength", 78), 78)
    prism_fringe = _clamp_pct(op_sec.get("prism_fringe", 68), 68)
    caustic_rim = _clamp_pct(op_sec.get("caustic_rim", 80), 80)

    ui_sounds_enabled = (
        bool(snd_sec.get("ui_sounds_enabled")) if "ui_sounds_enabled" in snd_sec else True
    )
    ui_sound_volume = _clamp_range(
        snd_sec.get("ui_sound_volume", UI_SOUND_VOLUME_DEFAULT),
        UI_SOUND_VOLUME_MIN,
        UI_SOUND_VOLUME_MAX,
        UI_SOUND_VOLUME_DEFAULT,
    )

    raw_power_mode = str(pw_sec.get("mode", "balanced")).strip().lower()
    power_mode = raw_power_mode if raw_power_mode in ("power_saver", "balanced", "performance") else "balanced"
    try:
        sleep_mins = int(pw_sec.get("display_sleep_mins", 15))
    except (TypeError, ValueError):
        sleep_mins = 15
    if sleep_mins not in (0, 5, 15, 30, 60):
        sleep_mins = 15

    raw_theme = str(app_sec.get("theme", "sill")).strip().lower()
    if raw_theme == GLASS_DYNAMIC_THEME:
        # On Celeron Compact fall back cleanly to flat Window Sill without mutating shell.toml
        theme = "sill" if edition == "celeron_compact" else GLASS_DYNAMIC_THEME
    else:
        theme = raw_theme if raw_theme in VALID_THEMES else "sill"

    raw_grain = str(app_sec.get("film_grain", "auto")).strip().lower()
    grain = raw_grain if raw_grain in VALID_GRAIN_MODES else "auto"

    raw_motion = str(app_sec.get("background_motion", "follow")).strip().lower()
    bg_motion = raw_motion if raw_motion in VALID_BG_MOTIONS else "follow"

    raw_orient = str(cp_sec.get("orientation", "original")).strip().lower()
    orient = raw_orient if raw_orient in VALID_ORIENTATIONS else "original"

    raw_dock = str(tb_sec.get("dock_edge", "bottom")).strip().lower()
    dock_edge = raw_dock if raw_dock in VALID_DOCK_EDGES else "bottom"

    raw_size = str(dd_sec.get("icon_size", "medium")).strip().lower()
    icon_size = raw_size if raw_size in VALID_ICON_SIZES else "medium"

    boot_sec = b_data.get("boot", {})
    default_boot_theme = theme if theme in VALID_THEMES else "sill"
    raw_land = str(boot_sec.get("final_landing_theme", default_boot_theme)).strip().lower()
    final_landing = raw_land if raw_land in VALID_THEMES else default_boot_theme

    raw_tension = str(boot_sec.get("slingshot_tension", "snappy")).strip().lower()
    tension = raw_tension if raw_tension in VALID_TENSIONS else "snappy"

    raw_energy = str(boot_sec.get("wave_energy", "liquid")).strip().lower()
    energy = raw_energy if raw_energy in VALID_WAVE_ENERGIES else "liquid"

    takeover_on = bool(b_data.get("boot_notes_takeover", {}).get("enabled", True))
    notes = load_boot_takeover_notes(notes_path) if takeover_on else []

    owner_display_name = str(boot_sec.get("owner_display_name", "")).strip()
    if not owner_display_name:
        p_path = b_path.parent / "profile.toml" if boot_path is not None else expand_path(DEFAULT_PROFILE_TOML)
        p_data = read_toml_safe(p_path)
        owner_display_name = str(p_data.get("profile", {}).get("display_name", "")).strip()

    return ShellState(
        theme=theme,
        edition=edition,
        hardware_profile=hw.profile,
        is_virtualbox=hw.is_virtualbox,
        film_grain=grain,
        background_motion=bg_motion,
        wallpaper_mode=(
            str(wp_sec.get("mode", "theme")).strip().lower()
            if str(wp_sec.get("mode", "theme")).strip().lower() in ("theme", "cycle_24h", "photo", "video")
            else "theme"
        ),
        photo_path=str(wp_sec.get("photo_path", "")).strip(),
        video_path=str(wp_sec.get("video_path", "")).strip(),
        orientation=orient,
        panel_style=str(cp_sec.get("panel_style", "liquid_waves")).strip().lower() or "liquid_waves",
        time_format="12h" if str(cp_sec.get("time_format", "24h")).strip().lower() == "12h" else "24h",
        live_waves=bool(cp_sec.get("live_waves", True)),
        night_light_enabled=bool(cp_sec.get("night_light_enabled", False)),
        dock_edge=dock_edge,
        taskbar_style=str(tb_sec.get("style", "juno_app_bar")).strip().lower() or "juno_app_bar",
        show_desktop_icons=bool(dd_sec.get("show_desktop_icons", True)),
        icon_size=icon_size,
        show_desktop_clock=bool(dd_sec.get("show_desktop_clock", True)),
        external_monitor_mode=str(dd_sec.get("external_monitor_mode", "extend")).strip().lower()
        or "extend",
        power_mode=power_mode,
        display_sleep_mins=sleep_mins,
        game_mode_auto_detect=bool(gm_sec.get("auto_detect_fullscreen", False)),
        refraction_enabled=refraction_enabled,
        refraction_strength=refraction_strength,
        prism_fringe=prism_fringe,
        caustic_rim=caustic_rim,
        glass_blur=glass_blur,
        ui_sounds_enabled=ui_sounds_enabled,
        ui_sound_volume=ui_sound_volume,
        boot_enabled=bool(boot_sec.get("enabled", True)),
        final_landing_theme=final_landing,
        owner_display_name=owner_display_name,
        slingshot_tension=tension,
        wave_energy=energy,
        boot_notes_takeover=takeover_on,
        boot_notes=notes,
    )


def save_shell_updates(
    patch: dict[str, Any],
    shell_path: Path | None = None,
    boot_path: Path | None = None,
    sync_bridge: bool = True,
    sync_zen: bool = True,
) -> tuple[bool, bool]:
    """Persist camelCase frontend settings updates to `shell.toml` and `boot.toml`."""
    s_updates: dict[str, dict[str, Any]] = {}
    b_updates: dict[str, dict[str, Any]] = {}

    def put(target: dict[str, dict[str, Any]], sec: str, key: str, val: Any) -> None:
        target.setdefault(sec, {})[key] = val

    theme_changed: str | None = None

    if "theme" in patch and str(patch["theme"]).strip().lower() in VALID_SHELL_THEMES:
        t = str(patch["theme"]).strip().lower()
        put(s_updates, "appearance", "theme", t)
        theme_changed = t
    if "edition" in patch and str(patch["edition"]).strip().lower() in (
        "auto",
        "full_victus",
        "celeron_compact",
    ):
        ed = str(patch["edition"]).strip().lower()
        put(s_updates, "edition", "active", ed)
        if ed == "full_victus":
            put(s_updates, "command_panel", "live_waves", True)
    if "filmGrain" in patch and str(patch["filmGrain"]).strip().lower() in VALID_GRAIN_MODES:
        put(s_updates, "appearance", "film_grain", str(patch["filmGrain"]).strip().lower())
    if "backgroundMotion" in patch and str(patch["backgroundMotion"]).strip().lower() in VALID_BG_MOTIONS:
        put(
            s_updates,
            "appearance",
            "background_motion",
            str(patch["backgroundMotion"]).strip().lower(),
        )
    if "wallpaperMode" in patch and str(patch["wallpaperMode"]).strip().lower() in (
        "theme",
        "cycle_24h",
        "photo",
        "video",
    ):
        put(s_updates, "wallpaper", "mode", str(patch["wallpaperMode"]).strip().lower())
    if "photoPath" in patch:
        put(s_updates, "wallpaper", "photo_path", str(patch["photoPath"]).strip())
    if "videoPath" in patch:
        put(s_updates, "wallpaper", "video_path", str(patch["videoPath"]).strip())
    if "orientation" in patch and str(patch["orientation"]).strip().lower() in VALID_ORIENTATIONS:
        put(s_updates, "command_panel", "orientation", str(patch["orientation"]).strip().lower())
    if "timeFormat" in patch and str(patch["timeFormat"]).strip().lower() in ("12h", "24h"):
        put(s_updates, "command_panel", "time_format", str(patch["timeFormat"]).strip().lower())
    if "liveWaves" in patch:
        put(s_updates, "command_panel", "live_waves", bool(patch["liveWaves"]))
    if "nightLight" in patch:
        put(s_updates, "command_panel", "night_light_enabled", bool(patch["nightLight"]))
    if "dockEdge" in patch and str(patch["dockEdge"]).strip().lower() in VALID_DOCK_EDGES:
        put(s_updates, "taskbar", "dock_edge", str(patch["dockEdge"]).strip().lower())
    if "showDesktopIcons" in patch:
        put(s_updates, "desktop_display", "show_desktop_icons", bool(patch["showDesktopIcons"]))
    if "iconSize" in patch and str(patch["iconSize"]).strip().lower() in VALID_ICON_SIZES:
        put(s_updates, "desktop_display", "icon_size", str(patch["iconSize"]).strip().lower())
    if "showDesktopClock" in patch:
        put(s_updates, "desktop_display", "show_desktop_clock", bool(patch["showDesktopClock"]))
    if "externalMonitorMode" in patch and str(patch["externalMonitorMode"]).strip().lower() in (
        "extend",
        "mirror",
    ):
        put(
            s_updates,
            "desktop_display",
            "external_monitor_mode",
            str(patch["externalMonitorMode"]).strip().lower(),
        )
    if "powerMode" in patch and str(patch["powerMode"]).strip().lower() in (
        "power_saver",
        "balanced",
        "performance",
    ):
        put(s_updates, "power", "mode", str(patch["powerMode"]).strip().lower())
    if "displaySleepMins" in patch:
        try:
            mins = int(patch["displaySleepMins"])
            if mins in (0, 5, 15, 30, 60):
                put(s_updates, "power", "display_sleep_mins", mins)
        except (TypeError, ValueError):
            pass
    if "gameModeAutoDetect" in patch:
        put(s_updates, "game_mode", "auto_detect_fullscreen", bool(patch["gameModeAutoDetect"]))
    if "refractionEnabled" in patch:
        put(s_updates, "optics", "refraction_enabled", bool(patch["refractionEnabled"]))
    if "refractionStrength" in patch:
        try:
            put(s_updates, "optics", "refraction_strength", max(0, min(100, int(patch["refractionStrength"]))))
        except (TypeError, ValueError):
            pass
    if "prismFringe" in patch:
        try:
            put(s_updates, "optics", "prism_fringe", max(0, min(100, int(patch["prismFringe"]))))
        except (TypeError, ValueError):
            pass
    if "causticRim" in patch:
        try:
            put(s_updates, "optics", "caustic_rim", max(0, min(100, int(patch["causticRim"]))))
        except (TypeError, ValueError):
            pass
    if "glassBlur" in patch:
        try:
            put(
                s_updates,
                "optics",
                "glass_blur",
                max(GLASS_BLUR_MIN, min(GLASS_BLUR_MAX, int(patch["glassBlur"]))),
            )
        except (TypeError, ValueError):
            pass
    if "uiSoundsEnabled" in patch:
        put(s_updates, "sound", "ui_sounds_enabled", bool(patch["uiSoundsEnabled"]))
    if "uiSoundVolume" in patch:
        try:
            put(
                s_updates,
                "sound",
                "ui_sound_volume",
                max(UI_SOUND_VOLUME_MIN, min(UI_SOUND_VOLUME_MAX, int(patch["uiSoundVolume"]))),
            )
        except (TypeError, ValueError):
            pass

    # Boot settings (~/.config/juno/boot.toml) — zero passwords ever stored here
    if "bootEnabled" in patch:
        put(b_updates, "boot", "enabled", bool(patch["bootEnabled"]))
    if "finalLandingTheme" in patch and str(patch["finalLandingTheme"]).strip().lower() in VALID_THEMES:
        put(b_updates, "boot", "final_landing_theme", str(patch["finalLandingTheme"]).strip().lower())
    if "ownerDisplayName" in patch:
        put(b_updates, "boot", "owner_display_name", str(patch["ownerDisplayName"]).strip())
    if "slingshotTension" in patch and str(patch["slingshotTension"]).strip().lower() in VALID_TENSIONS:
        put(b_updates, "boot", "slingshot_tension", str(patch["slingshotTension"]).strip().lower())
    if "waveEnergy" in patch and str(patch["waveEnergy"]).strip().lower() in VALID_WAVE_ENERGIES:
        put(b_updates, "boot", "wave_energy", str(patch["waveEnergy"]).strip().lower())
    if "bootNotesTakeover" in patch:
        put(b_updates, "boot_notes_takeover", "enabled", bool(patch["bootNotesTakeover"]))

    wrote_shell = False
    wrote_boot = False
    if s_updates:
        wrote_shell = patch_toml_keys(shell_path or expand_path(DEFAULT_SHELL_TOML), s_updates)
    if b_updates:
        wrote_boot = patch_toml_keys(boot_path or expand_path(DEFAULT_BOOT_TOML), b_updates)

    if sync_bridge and theme_changed:
        sync_theme_to_bridge_async(theme_changed)
    if sync_zen and theme_changed:
        sync_zen_theme_async(theme_changed)
        sync_foot_theme_async(theme_changed)

    return wrote_shell, wrote_boot


def _bridge_base_url() -> str:
    runtime = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if runtime:
        state_file = Path(runtime) / "juno-bridge.json"
        if state_file.is_file():
            try:
                data = json.loads(state_file.read_text(encoding="utf-8"))
                url = str(data.get("url", "")).strip()
                if url.startswith("http://127.0.0.1:") or url.startswith("http://localhost:"):
                    return url.rstrip("/")
            except Exception:
                pass
    return "http://127.0.0.1:8000"


def sync_theme_to_bridge_async(theme_key: str) -> None:
    """Best-effort loopback theme sync to running `juno-bridge` FastAPI daemon."""
    if theme_key not in VALID_THEMES:
        return

    def _worker() -> None:
        base = _bridge_base_url()
        payload = json.dumps({"value": theme_key}).encode("utf-8")
        req = urllib.request.Request(
            f"{base}/api/settings/theme",
            data=payload,
            method="PUT",
            headers={
                "Content-Type": "application/json",
                "Origin": base,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=1.2):
                pass
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


def _load_zen_sync_module() -> Any | None:
    script = Path(__file__).resolve().parents[1] / "zen-theme-sync.py"
    if not script.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("juno_zen_theme_sync", script)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def sync_zen_theme_now(theme_key: str | None = None) -> bool:
    """Synchronously apply active Juno theme CSS to Zen Browser profile(s)."""
    mod = _load_zen_sync_module()
    if mod is None:
        return False
    try:
        mod.sync_zen_profiles(theme_key=theme_key)
        return True
    except Exception:
        return False


def sync_zen_theme_async(theme_key: str | None = None) -> None:
    """Re-sync Zen Browser theme in the background whenever active Juno theme changes."""
    if theme_key is not None and theme_key not in VALID_THEMES:
        return
    threading.Thread(target=sync_zen_theme_now, args=(theme_key,), daemon=True).start()


def _load_foot_sync_module() -> Any | None:
    script = Path(__file__).resolve().parents[1] / "foot-theme-sync.py"
    if not script.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("juno_foot_theme_sync", script)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def sync_foot_theme_now(theme_key: str | None = None) -> bool:
    """Synchronously apply active Juno theme colors to ~/.config/foot/foot.ini."""
    mod = _load_foot_sync_module()
    if mod is None:
        return False
    try:
        mod.sync_foot_config(theme_key=theme_key)
        return True
    except Exception:
        return False


def sync_foot_theme_async(theme_key: str | None = None) -> None:
    """Re-sync Foot fallback terminal theme whenever active Juno theme changes."""
    if theme_key is not None and theme_key not in VALID_THEMES:
        return
    threading.Thread(target=sync_foot_theme_now, args=(theme_key,), daemon=True).start()


def load_app_theme_overrides(path: Path | None = None) -> dict[str, str]:
    """Load per-app theme overrides from `~/.config/juno/app-themes.toml` (`follow` = system theme)."""
    target = path or expand_path(DEFAULT_APP_THEMES_TOML)
    out = {k: "follow" for k in APP_THEME_KEYS}
    data = read_toml_safe(target)
    sec = data.get("app_themes", {}) if isinstance(data, dict) else {}
    if isinstance(sec, dict):
        for key in APP_THEME_KEYS:
            val = str(sec.get(key, "follow")).strip().lower()
            if val == "follow" or val in VALID_SHELL_THEMES:
                out[key] = val
    return out


def save_app_theme_overrides(
    patch: Mapping[str, Any],
    path: Path | None = None,
) -> dict[str, str]:
    """Persist per-app theme overrides atomically to `~/.config/juno/app-themes.toml`."""
    target = path or expand_path(DEFAULT_APP_THEMES_TOML)
    current = load_app_theme_overrides(target)
    for key in APP_THEME_KEYS:
        if key in patch:
            val = str(patch[key] or "follow").strip().lower()
            if val == "follow" or val in VALID_SHELL_THEMES:
                current[key] = val
    patch_toml_keys(target, {"app_themes": current})
    return current


def resolve_app_theme(
    app_key: str,
    system_theme: str,
    *,
    overrides: Mapping[str, str] | None = None,
    path: Path | None = None,
) -> str:
    """Resolve effective theme for an app (`shell`, `terminal`, `files`, `monitor`, `devifer`)."""
    ov = overrides if overrides is not None else load_app_theme_overrides(path)
    chosen = str(ov.get(app_key, "follow")).strip().lower()
    if chosen and chosen != "follow" and chosen in VALID_SHELL_THEMES:
        return chosen
    return system_theme if system_theme in VALID_SHELL_THEMES else "sill"


def load_clock_widget_config(path: Path | None = None) -> dict[str, Any]:
    """Load Desktop Clock Widget Studio settings & locked coordinates from `~/.config/juno/clock-widget.toml`."""
    target = path or expand_path(DEFAULT_CLOCK_WIDGET_TOML)
    cfg = dict(DEFAULT_CLOCK_WIDGET_CONFIG)
    data = read_toml_safe(target)
    sec = data.get("clock_widget", {}) if isinstance(data, dict) else {}
    if not isinstance(sec, dict):
        return cfg
    surf = str(sec.get("surface", cfg["surface"])).strip().lower()
    if surf in CLOCK_SURFACES:
        cfg["surface"] = surf
    orient = str(sec.get("orientation", cfg["orientation"])).strip().lower()
    if orient in CLOCK_ORIENTATIONS:
        cfg["orientation"] = orient
    if "borderEnabled" in sec:
        cfg["borderEnabled"] = bool(sec["borderEnabled"])
    if "borderWidthPx" in sec:
        try:
            cfg["borderWidthPx"] = round(max(0.5, min(3.0, float(sec["borderWidthPx"]))), 1)
        except (TypeError, ValueError):
            pass
    if "borderOpacity" in sec:
        try:
            cfg["borderOpacity"] = max(0, min(100, int(sec["borderOpacity"])))
        except (TypeError, ValueError):
            pass
    if "borderRadiusPx" in sec:
        try:
            cfg["borderRadiusPx"] = max(0, min(36, int(sec["borderRadiusPx"])))
        except (TypeError, ValueError):
            pass
    if "fontFamily" in sec and str(sec["fontFamily"]).strip():
        cfg["fontFamily"] = str(sec["fontFamily"]).strip()[:48]
    if "scale" in sec:
        try:
            cfg["scale"] = max(60, min(170, int(sec["scale"])))
        except (TypeError, ValueError):
            pass
    if "xPct" in sec:
        try:
            cfg["xPct"] = round(max(4.0, min(96.0, float(sec["xPct"]))), 2)
        except (TypeError, ValueError):
            pass
    if "yPct" in sec:
        try:
            cfg["yPct"] = round(max(4.0, min(92.0, float(sec["yPct"]))), 2)
        except (TypeError, ValueError):
            pass
    if "locked" in sec:
        cfg["locked"] = bool(sec["locked"])
    if "showDate" in sec:
        cfg["showDate"] = bool(sec["showDate"])
    if "showSeconds" in sec:
        cfg["showSeconds"] = bool(sec["showSeconds"])
    return cfg


def save_clock_widget_config(
    patch: Mapping[str, Any],
    path: Path | None = None,
) -> dict[str, Any]:
    """Persist Desktop Clock Widget Studio settings atomically to `~/.config/juno/clock-widget.toml`."""
    target = path or expand_path(DEFAULT_CLOCK_WIDGET_TOML)
    cfg = load_clock_widget_config(target)
    if "surface" in patch and str(patch["surface"]).strip().lower() in CLOCK_SURFACES:
        cfg["surface"] = str(patch["surface"]).strip().lower()
    if "orientation" in patch and str(patch["orientation"]).strip().lower() in CLOCK_ORIENTATIONS:
        cfg["orientation"] = str(patch["orientation"]).strip().lower()
    if "borderEnabled" in patch:
        cfg["borderEnabled"] = bool(patch["borderEnabled"])
    if "borderWidthPx" in patch:
        try:
            cfg["borderWidthPx"] = round(max(0.5, min(3.0, float(patch["borderWidthPx"]))), 1)
        except (TypeError, ValueError):
            pass
    if "borderOpacity" in patch:
        try:
            cfg["borderOpacity"] = max(0, min(100, int(patch["borderOpacity"])))
        except (TypeError, ValueError):
            pass
    if "borderRadiusPx" in patch:
        try:
            cfg["borderRadiusPx"] = max(0, min(36, int(patch["borderRadiusPx"])))
        except (TypeError, ValueError):
            pass
    if "fontFamily" in patch and str(patch["fontFamily"]).strip():
        cfg["fontFamily"] = str(patch["fontFamily"]).strip()[:48]
    if "scale" in patch:
        try:
            cfg["scale"] = max(60, min(170, int(patch["scale"])))
        except (TypeError, ValueError):
            pass
    if "xPct" in patch:
        try:
            cfg["xPct"] = round(max(4.0, min(96.0, float(patch["xPct"]))), 2)
        except (TypeError, ValueError):
            pass
    if "yPct" in patch:
        try:
            cfg["yPct"] = round(max(4.0, min(92.0, float(patch["yPct"]))), 2)
        except (TypeError, ValueError):
            pass
    if "locked" in patch:
        cfg["locked"] = bool(patch["locked"])
    if "showDate" in patch:
        cfg["showDate"] = bool(patch["showDate"])
    if "showSeconds" in patch:
        cfg["showSeconds"] = bool(patch["showSeconds"])
    patch_toml_keys(target, {"clock_widget": cfg})
    return cfg
