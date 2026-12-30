"""Juno OS 1.0 Phase 4 — Background Personalization & Media Browser (`~/.config/juno/background.json`).

Supports 5 offline background modes with zero bundled stock photos:
  - `dynamic`   (Juno Dynamic — active Juno theme ambient FX or 24h circadian sky)
  - `picture`   (Single user-chosen image/GIF with 5-slot recent images strip)
  - `video`     (Looping muted user-chosen `.mp4` / `.webm` / `.mkv` wallpaper)
  - `solid`     (Curated swatches from all 10 Juno themes + custom hex color)
  - `slideshow` (User-chosen folder + interval `30s | 5m | 15m | 30m | 1h | daily` + shuffle)

And 5 desktop fit modes (`fill`, `fit`, `stretch`, `tile`, `center`), plus a fast, safe
in-DOM directory scanner (`list_media_dir`) and ITU-R BT.709 perceived luminance helpers.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import random
import re
import stat
import time
from typing import Any
from urllib.parse import quote, unquote, urlsplit

DEFAULT_BACKGROUND_JSON = "~/.config/juno/background.json"
JUNO_MEDIA_SCHEME = "juno-media"
MAX_RECENT_IMAGES = 5
MAX_MEDIA_DIR_ENTRIES = 300
LUMINANCE_LIGHT_THRESHOLD = 0.58

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
IMAGE_MIME_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

VIDEO_EXTENSIONS = frozenset({".mp4", ".webm", ".mkv"})
VIDEO_MIME_TYPES: dict[str, str] = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
}

ALL_MEDIA_MIME_TYPES: dict[str, str] = {
    **IMAGE_MIME_TYPES,
    **VIDEO_MIME_TYPES,
}

VALID_BG_MODES: tuple[str, ...] = ("dynamic", "picture", "video", "solid", "slideshow")
VALID_DYNAMIC_STYLES: tuple[str, ...] = ("theme", "cycle_24h")

FIT_MODE_CSS: dict[str, dict[str, str]] = {
    "fill": {
        "label": "Fill",
        "backgroundSize": "cover",
        "backgroundRepeat": "no-repeat",
        "backgroundPosition": "center center",
        "objectFit": "cover",
    },
    "fit": {
        "label": "Fit",
        "backgroundSize": "contain",
        "backgroundRepeat": "no-repeat",
        "backgroundPosition": "center center",
        "objectFit": "contain",
    },
    "stretch": {
        "label": "Stretch",
        "backgroundSize": "100% 100%",
        "backgroundRepeat": "no-repeat",
        "backgroundPosition": "center center",
        "objectFit": "fill",
    },
    "tile": {
        "label": "Tile",
        "backgroundSize": "auto",
        "backgroundRepeat": "repeat",
        "backgroundPosition": "top left",
        "objectFit": "none",
    },
    "center": {
        "label": "Center",
        "backgroundSize": "auto",
        "backgroundRepeat": "no-repeat",
        "backgroundPosition": "center center",
        "objectFit": "none",
    },
}

SLIDESHOW_INTERVAL_SECONDS: dict[str, int] = {
    "30s": 30,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "daily": 86400,
}

# Curated swatches pulled strictly from the 10 canonical Juno themes
JUNO_SOLID_SWATCHES: tuple[dict[str, str], ...] = (
    {"name": "Window Sill",      "hex": "#d9e5f2"},
    {"name": "Cool Ambient",     "hex": "#181b4a"},
    {"name": "Paul's Blue",      "hex": "#0f2342"},
    {"name": "Warm Hue",         "hex": "#221c5a"},
    {"name": "Golden Shadows",   "hex": "#10146e"},
    {"name": "Far Side",         "hex": "#1d1b33"},
    {"name": "Raining Paris",    "hex": "#13233b"},
    {"name": "Sleep Mirage",     "hex": "#17171a"},
    {"name": "Japanese Lantern", "hex": "#21150e"},
    {"name": "Cherry Bough",     "hex": "#2d1521"},
)

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def default_background_path() -> Path:
    return Path(os.path.expanduser(DEFAULT_BACKGROUND_JSON))


def default_background_config() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "mode": "dynamic",
        "dynamic_style": "theme",
        "picture_path": "",
        "video_path": "",
        "fit": "fill",
        "solid_color": "#181b4a",
        "recent_images": [],
        "slideshow_folder": "",
        "slideshow_interval": "15m",
        "slideshow_shuffle": False,
        "slideshow_current": "",
        "slideshow_last_change": 0.0,
    }


def normalize_hex_color(raw: Any, fallback: str = "#181b4a") -> str:
    s = str(raw or "").strip()
    if s and not s.startswith("#") and len(s) == 6:
        s = "#" + s
    if HEX_COLOR_RE.match(s):
        return s.lower()
    return fallback


def perceived_luminance_rgb(r: float, g: float, b: float) -> float:
    """Compute ITU-R BT.709 perceived luminance (`0.2126*R + 0.7152*G + 0.0722*B`) normalized to `0..1`."""
    cr = max(0.0, min(255.0, float(r)))
    cg = max(0.0, min(255.0, float(g)))
    cb = max(0.0, min(255.0, float(b)))
    return (0.2126 * cr + 0.7152 * cg + 0.0722 * cb) / 255.0


def perceived_luminance_hex(hex_color: str) -> float:
    norm = normalize_hex_color(hex_color, "#181b4a").lstrip("#")
    r = int(norm[0:2], 16)
    g = int(norm[2:4], 16)
    b = int(norm[4:6], 16)
    return perceived_luminance_rgb(r, g, b)


def compute_contrast_tokens(
    luminance: float,
    *,
    threshold: float = LUMINANCE_LIGHT_THRESHOLD,
) -> dict[str, Any]:
    """Return deterministic auto-contrast ink & halo tokens for desktop clock and glass overlays."""
    lum = max(0.0, min(1.0, float(luminance)))
    is_light = lum > float(threshold)
    if is_light:
        return {
            "luminance": round(lum, 4),
            "isLight": True,
            "clockInk": "#102033",
            "clockMuted": "rgba(16, 32, 51, 0.78)",
            "clockShadow": "0 1px 12px rgba(255,255,255,0.55)",
            "overlayInk": "#102033",
            "overlayMuted": "rgba(16, 32, 51, 0.78)",
        }
    return {
        "luminance": round(lum, 4),
        "isLight": False,
        "clockInk": "#f5f8ff",
        "clockMuted": "rgba(245, 248, 255, 0.78)",
        "clockShadow": "0 2px 16px rgba(0,0,0,0.45)",
        "overlayInk": "#f5f8ff",
        "overlayMuted": "rgba(245, 248, 255, 0.74)",
    }


def _resolve_regular_file_with_exts(path_str: str, allowed_exts: frozenset[str]) -> Path | None:
    cleaned = str(path_str or "").strip()
    if not cleaned:
        return None
    try:
        resolved = Path(os.path.expanduser(cleaned)).resolve(strict=True)
        st = os.stat(resolved)
    except (OSError, RuntimeError, ValueError):
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    if resolved.suffix.lower() not in allowed_exts:
        return None
    return resolved


def resolve_valid_image_path(path_str: str) -> Path | None:
    """Resolve `path_str` and verify target is a regular `.png`/`.jpg`/`.jpeg`/`.webp`/`.gif` file."""
    return _resolve_regular_file_with_exts(path_str, IMAGE_EXTENSIONS)


def resolve_valid_video_path(path_str: str) -> Path | None:
    """Resolve `path_str` and verify target is a regular `.mp4`/`.webm`/`.mkv` video file."""
    return _resolve_regular_file_with_exts(path_str, VIDEO_EXTENSIONS)


def is_valid_image_file(path_str: str) -> bool:
    return resolve_valid_image_path(path_str) is not None


def is_valid_video_file(path_str: str) -> bool:
    return resolve_valid_video_path(path_str) is not None


def path_to_file_url(path_str: str) -> str:
    resolved = resolve_valid_image_path(path_str)
    if resolved is None:
        return ""
    try:
        return resolved.as_uri()
    except Exception:
        return ""


def path_to_media_url(
    path_str: str,
    *,
    uri_scheme: str = "file",
    allow_video: bool = False,
) -> str:
    """Convert a validated regular image (or video when `allow_video=True`) to `file://` or `juno-media://`."""
    allowed = (IMAGE_EXTENSIONS | VIDEO_EXTENSIONS) if allow_video else IMAGE_EXTENSIONS
    resolved = _resolve_regular_file_with_exts(path_str, allowed)
    if resolved is None:
        return ""
    scheme = (uri_scheme or "file").strip().lower()
    if scheme == JUNO_MEDIA_SCHEME:
        try:
            mtime_ns = os.stat(resolved).st_mtime_ns
        except OSError:
            mtime_ns = 0
        posix_path = resolved.as_posix()
        if not posix_path.startswith("/"):
            posix_path = "/" + posix_path
        encoded = quote(posix_path, safe="/:")
        return f"{JUNO_MEDIA_SCHEME}://wallpaper{encoded}?m={mtime_ns}"
    try:
        return resolved.as_uri()
    except Exception:
        return ""


def resolve_juno_media_uri(uri: str) -> tuple[Path, str] | None:
    """Resolve and validate a `juno-media://wallpaper/...` URI to `(regular_media_path, mime_type)`."""
    raw = str(uri or "").strip()
    if not raw:
        return None
    parts = urlsplit(raw)
    if parts.scheme.lower() != JUNO_MEDIA_SCHEME or parts.netloc.lower() != "wallpaper":
        return None
    decoded_path = unquote(parts.path or "")
    if not decoded_path:
        return None
    # Support Windows drive paths like `/G:/...` during unit tests as well as POSIX `/home/...`
    cand = decoded_path
    if len(cand) >= 4 and cand[0] == "/" and cand[2] == ":":
        cand = cand[1:]
    resolved = _resolve_regular_file_with_exts(cand, IMAGE_EXTENSIONS | VIDEO_EXTENSIONS)
    if resolved is None:
        return None
    mime = ALL_MEDIA_MIME_TYPES.get(resolved.suffix.lower(), "application/octet-stream")
    return resolved, mime


def default_media_start_dir(home_dir: Path | None = None) -> Path:
    """Return `~/Pictures/Wallpapers` if present, falling back to `~/Pictures` then `~`."""
    home = (home_dir or Path.home()).expanduser()
    for candidate in (home / "Pictures" / "Wallpapers", home / "Pictures", home):
        try:
            if candidate.is_dir():
                return candidate.resolve()
        except OSError:
            continue
    return home


def list_media_dir(
    path: str | Path | None = None,
    mode: str = "image",
    *,
    uri_scheme: str = JUNO_MEDIA_SCHEME,
    home_dir: Path | None = None,
) -> dict[str, Any]:
    """Fast, safe directory listing for the in-DOM Liquid Glass media picker.

    - `mode`: `"image"` (`.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`), `"video"` (`.mp4`, `.webm`, `.mkv`),
      or `"folder"` (subdirectories + direct image count & preview thumbnails).
    - Starts in `~/Pictures/Wallpapers` -> `~/Pictures` -> `~` when `path` is empty or missing.
    - Emits WebKitGTK-safe `juno-media://wallpaper/...` URLs (never blocked by `file://` cross-origin rules).
    """
    norm_mode = str(mode or "image").strip().lower()
    if norm_mode == "photo":
        norm_mode = "image"
    if norm_mode not in ("image", "video", "folder"):
        norm_mode = "image"

    fallback_dir = default_media_start_dir(home_dir)
    raw_path = str(path or "").strip()
    target_dir = fallback_dir
    notice = ""

    if raw_path:
        try:
            cand = Path(os.path.expanduser(raw_path)).resolve(strict=True)
            st = os.stat(cand)
            if stat.S_ISDIR(st.st_mode):
                target_dir = cand
            elif stat.S_ISREG(st.st_mode) and cand.parent.is_dir():
                target_dir = cand.parent.resolve()
            else:
                notice = f"Directory unavailable; showing {fallback_dir.name}"
        except (OSError, RuntimeError, ValueError):
            notice = f"Directory not found; showing {fallback_dir.name}"

    parent_path = ""
    if target_dir.parent != target_dir:
        parent_path = str(target_dir.parent)

    # Build clickable breadcrumb chain (compact when under home_dir)
    home_resolved = (home_dir or Path.home()).expanduser()
    try:
        home_resolved = home_resolved.resolve()
    except OSError:
        pass

    breadcrumbs: list[dict[str, str]] = []
    try:
        rel_to_home = target_dir.relative_to(home_resolved)
        breadcrumbs.append({"name": "~", "path": str(home_resolved)})
        cur = home_resolved
        for part in rel_to_home.parts:
            cur = cur / part
            breadcrumbs.append({"name": part, "path": str(cur)})
    except ValueError:
        parts = target_dir.parts
        if parts:
            cur = Path(parts[0])
            breadcrumbs.append({"name": parts[0].rstrip("\\/") or "/", "path": str(cur)})
            for part in parts[1:]:
                cur = cur / part
                breadcrumbs.append({"name": part, "path": str(cur)})

    roots: list[dict[str, str]] = []
    for label, cand_root in (
        ("Wallpapers", home_resolved / "Pictures" / "Wallpapers"),
        ("Pictures", home_resolved / "Pictures"),
        ("Videos", home_resolved / "Videos"),
        ("Home", home_resolved),
    ):
        try:
            if cand_root.is_dir():
                roots.append({"name": label, "path": str(cand_root.resolve())})
        except OSError:
            continue

    folders: list[dict[str, str]] = []
    files: list[dict[str, str]] = []
    direct_image_count = 0

    try:
        with os.scandir(target_dir) as it:
            entries = list(it)
    except OSError as exc:
        return {
            "ok": False,
            "mode": norm_mode,
            "currentPath": str(target_dir),
            "currentName": target_dir.name or str(target_dir),
            "parentPath": parent_path,
            "breadcrumbs": breadcrumbs,
            "roots": roots,
            "folders": [],
            "files": [],
            "imageCount": 0,
            "error": str(exc),
        }

    entries.sort(key=lambda e: e.name.lower())

    for entry in entries:
        if entry.name.startswith("."):
            continue
        full_str = os.path.join(str(target_dir), entry.name)
        try:
            if entry.is_dir(follow_symlinks=True):
                res_dir = Path(full_str).resolve(strict=True)
                if len(folders) < MAX_MEDIA_DIR_ENTRIES:
                    folders.append(
                        {
                            "kind": "dir",
                            "name": entry.name,
                            "path": str(res_dir),
                        }
                    )
                continue
        except OSError:
            continue

        suffix = Path(entry.name).suffix.lower()
        if suffix in IMAGE_EXTENSIONS:
            res_img = resolve_valid_image_path(full_str)
            if res_img is not None:
                direct_image_count += 1
                if norm_mode in ("image", "folder") and len(files) < MAX_MEDIA_DIR_ENTRIES:
                    url = path_to_media_url(str(res_img), uri_scheme=uri_scheme, allow_video=False)
                    if url:
                        files.append(
                            {
                                "kind": "image",
                                "name": entry.name,
                                "path": str(res_img),
                                "url": url,
                                "ext": suffix.lstrip("."),
                            }
                        )
        elif norm_mode == "video" and suffix in VIDEO_EXTENSIONS:
            res_vid = resolve_valid_video_path(full_str)
            if res_vid is not None and len(files) < MAX_MEDIA_DIR_ENTRIES:
                url = path_to_media_url(str(res_vid), uri_scheme=uri_scheme, allow_video=True)
                if url:
                    files.append(
                        {
                            "kind": "video",
                            "name": entry.name,
                            "path": str(res_vid),
                            "url": url,
                            "ext": suffix.lstrip("."),
                        }
                    )

    return {
        "ok": True,
        "mode": norm_mode,
        "currentPath": str(target_dir),
        "currentName": target_dir.name or str(target_dir),
        "parentPath": parent_path,
        "breadcrumbs": breadcrumbs,
        "roots": roots,
        "folders": folders,
        "files": files[:24] if norm_mode == "folder" else files,
        "imageCount": direct_image_count,
        "notice": notice,
    }


def get_fit_css(fit_mode: str) -> dict[str, str]:
    key = str(fit_mode or "fill").strip().lower()
    return dict(FIT_MODE_CSS.get(key, FIT_MODE_CSS["fill"]))


def record_recent_image(
    recent: list[str] | tuple[str, ...],
    new_path: str,
    *,
    limit: int = MAX_RECENT_IMAGES,
) -> list[str]:
    """Insert `new_path` at the front, deduplicating and capping strictly at `limit` items."""
    cleaned = str(new_path or "").strip()
    out: list[str] = []
    seen: set[str] = set()

    def _norm(p: str) -> str:
        expanded = os.path.expanduser(p)
        try:
            return str(Path(expanded).resolve())
        except OSError:
            return expanded

    if cleaned:
        norm_new = _norm(cleaned)
        seen.add(norm_new)
        out.append(norm_new)

    for item in recent:
        s = str(item or "").strip()
        if not s:
            continue
        n = _norm(s)
        if n in seen:
            continue
        seen.add(n)
        out.append(n)
        if len(out) >= limit:
            break

    return out[:limit]


def list_slideshow_images(folder: str) -> list[str]:
    """Return sorted resolved absolute paths of regular image files (`.png/.jpg/.jpeg/.webp/.gif`) in `folder`."""
    cleaned = str(folder or "").strip()
    if not cleaned:
        return []
    root = Path(os.path.expanduser(cleaned))
    if not root.is_dir():
        return []
    found: list[tuple[str, str]] = []
    try:
        for entry in root.iterdir():
            if entry.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            resolved = resolve_valid_image_path(str(entry))
            if resolved is not None:
                found.append((entry.name.lower(), str(resolved)))
    except OSError:
        return []
    found.sort(key=lambda item: item[0])
    seen: set[str] = set()
    out: list[str] = []
    for _sort_key, res_str in found:
        if res_str not in seen:
            seen.add(res_str)
            out.append(res_str)
    return out


def advance_slideshow(
    cfg: dict[str, Any],
    *,
    rng: random.Random | None = None,
    force: bool = False,
    now_ts: float | None = None,
) -> tuple[dict[str, Any], bool]:
    """Advance slideshow frame if due (or `force=True`). Returns `(updated_cfg, changed)`."""
    updated = dict(cfg)
    folder = str(updated.get("slideshow_folder") or "").strip()
    images = list_slideshow_images(folder)
    if not images:
        if updated.get("slideshow_current"):
            updated["slideshow_current"] = ""
            return updated, True
        return updated, False

    now = time.time() if now_ts is None else float(now_ts)
    interval_key = str(updated.get("slideshow_interval") or "15m").strip().lower()
    interval_sec = SLIDESHOW_INTERVAL_SECONDS.get(interval_key, 900)
    last_change = float(updated.get("slideshow_last_change") or 0.0)
    current = str(updated.get("slideshow_current") or "").strip()

    # If current image was deleted/moved or never initialized, pick immediately
    need_init = (not current) or (current not in images)
    due = force or need_init or ((now - last_change) >= interval_sec)
    if not due:
        return updated, False

    if len(images) == 1:
        chosen = images[0]
    elif bool(updated.get("slideshow_shuffle", False)):
        gen = rng or random
        pool = [img for img in images if img != current] or images
        chosen = gen.choice(pool)
    else:
        if current in images:
            idx = (images.index(current) + 1) % len(images)
            chosen = images[idx]
        else:
            chosen = images[0]

    changed = (chosen != current) or need_init or force
    updated["slideshow_current"] = chosen
    updated["slideshow_last_change"] = now
    return updated, changed


def sanitize_background_config(raw: Any) -> dict[str, Any]:
    base = default_background_config()
    if not isinstance(raw, dict):
        return base

    mode = str(raw.get("mode", base["mode"])).strip().lower()
    base["mode"] = mode if mode in VALID_BG_MODES else "dynamic"

    dyn = str(raw.get("dynamic_style", base["dynamic_style"])).strip().lower()
    base["dynamic_style"] = dyn if dyn in VALID_DYNAMIC_STYLES else "theme"

    base["picture_path"] = str(raw.get("picture_path", "") or "").strip()
    base["video_path"] = str(raw.get("video_path", "") or "").strip()

    fit = str(raw.get("fit", base["fit"])).strip().lower()
    base["fit"] = fit if fit in FIT_MODE_CSS else "fill"

    base["solid_color"] = normalize_hex_color(raw.get("solid_color"), base["solid_color"])

    raw_recent = raw.get("recent_images")
    if isinstance(raw_recent, list):
        base["recent_images"] = record_recent_image(raw_recent, "", limit=MAX_RECENT_IMAGES)

    base["slideshow_folder"] = str(raw.get("slideshow_folder", "") or "").strip()
    iv = str(raw.get("slideshow_interval", base["slideshow_interval"])).strip().lower()
    base["slideshow_interval"] = iv if iv in SLIDESHOW_INTERVAL_SECONDS else "15m"
    base["slideshow_shuffle"] = bool(raw.get("slideshow_shuffle", False))
    base["slideshow_current"] = str(raw.get("slideshow_current", "") or "").strip()
    try:
        base["slideshow_last_change"] = float(raw.get("slideshow_last_change", 0.0) or 0.0)
    except (TypeError, ValueError):
        base["slideshow_last_change"] = 0.0

    return base


def load_background_config(path: Path | None = None) -> dict[str, Any]:
    target = path or default_background_path()
    if not target.is_file():
        return default_background_config()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return sanitize_background_config(data)
    except Exception:
        return default_background_config()


def save_background_config(cfg: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    """Atomically persist `background.json` with `0o600` permissions."""
    clean = sanitize_background_config(cfg)
    target = path or default_background_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    payload = (json.dumps(clean, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, target)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return clean


def apply_background_patch(
    current: dict[str, Any],
    patch: dict[str, Any],
    *,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """Apply a camelCase or snake_case UI patch to background config cleanly."""
    cfg = sanitize_background_config(current)
    if not isinstance(patch, dict):
        return cfg

    if "mode" in patch:
        m = str(patch["mode"]).strip().lower()
        if m in VALID_BG_MODES:
            cfg["mode"] = m
    if "dynamicStyle" in patch or "dynamic_style" in patch:
        raw_d = patch.get("dynamicStyle", patch.get("dynamic_style"))
        d = str(raw_d or "").strip().lower()
        if d in VALID_DYNAMIC_STYLES:
            cfg["dynamic_style"] = d
    if "picturePath" in patch or "picture_path" in patch:
        raw_p = str(patch.get("picturePath", patch.get("picture_path")) or "").strip()
        if not raw_p:
            cfg["picture_path"] = ""
        else:
            resolved_pic = resolve_valid_image_path(raw_p)
            if resolved_pic is not None:
                resolved_str = str(resolved_pic)
                cfg["picture_path"] = resolved_str
                cfg["recent_images"] = record_recent_image(
                    cfg["recent_images"], resolved_str, limit=MAX_RECENT_IMAGES
                )
    if "videoPath" in patch or "video_path" in patch:
        raw_v = str(patch.get("videoPath", patch.get("video_path")) or "").strip()
        if not raw_v:
            cfg["video_path"] = ""
        else:
            resolved_vid = resolve_valid_video_path(raw_v)
            if resolved_vid is not None:
                cfg["video_path"] = str(resolved_vid)
    if "fit" in patch:
        f = str(patch["fit"]).strip().lower()
        if f in FIT_MODE_CSS:
            cfg["fit"] = f
    if "solidColor" in patch or "solid_color" in patch:
        raw_c = patch.get("solidColor", patch.get("solid_color"))
        cfg["solid_color"] = normalize_hex_color(raw_c, cfg["solid_color"])
    if "slideshowFolder" in patch or "slideshow_folder" in patch:
        raw_dir = str(patch.get("slideshowFolder", patch.get("slideshow_folder")) or "").strip()
        resolved_dir_str = raw_dir
        if raw_dir:
            try:
                p_dir = Path(os.path.expanduser(raw_dir))
                if p_dir.is_dir():
                    resolved_dir_str = str(p_dir.resolve())
            except OSError:
                pass
        if resolved_dir_str != cfg["slideshow_folder"]:
            cfg["slideshow_folder"] = resolved_dir_str
            cfg["slideshow_current"] = ""
            cfg["slideshow_last_change"] = 0.0
    if "slideshowInterval" in patch or "slideshow_interval" in patch:
        raw_iv = str(patch.get("slideshowInterval", patch.get("slideshow_interval")) or "").strip().lower()
        if raw_iv in SLIDESHOW_INTERVAL_SECONDS:
            cfg["slideshow_interval"] = raw_iv
    if "slideshowShuffle" in patch or "slideshow_shuffle" in patch:
        raw_sh = patch.get("slideshowShuffle", patch.get("slideshow_shuffle"))
        cfg["slideshow_shuffle"] = bool(raw_sh)

    if cfg["mode"] == "slideshow":
        if not cfg["slideshow_folder"]:
            # Auto-seed default wallpaper folder if it contains valid images so Slideshow renders immediately
            def_dir = default_media_start_dir()
            if list_slideshow_images(str(def_dir)):
                cfg["slideshow_folder"] = str(def_dir)
        if cfg["slideshow_folder"]:
            cfg, _ = advance_slideshow(cfg, force=(not cfg["slideshow_current"]), now_ts=now_ts)

    return sanitize_background_config(cfg)


def apply_picked_background_path(
    current: dict[str, Any],
    kind: str,
    chosen_path: str | None,
    *,
    bg_json_path: Path | None = None,
    now_ts: float | None = None,
) -> tuple[bool, dict[str, Any], str]:
    """Handle a file/folder path selected in the media picker (`photo`/`image`, `video`, or `folder`).

    Validates the picked path, updates `mode` + `picture_path` / `video_path` / `slideshow_folder`,
    immediately initializes the first slideshow frame, atomically saves `background.json`, and
    returns `(ok, saved_cfg, error_msg)`.
    """
    raw = str(chosen_path or "").strip()
    if not raw:
        return False, sanitize_background_config(current), ""

    norm_kind = str(kind or "photo").strip().lower()

    if norm_kind == "folder":
        folder_p = Path(os.path.expanduser(raw))
        if not folder_p.is_dir():
            return False, sanitize_background_config(current), f"Folder not found: {raw}"
        resolved_dir = str(folder_p.resolve())
        if not list_slideshow_images(resolved_dir):
            return (
                False,
                sanitize_background_config(current),
                "No PNG, JPEG, WebP, or GIF images found in selected folder.",
            )
        updated = apply_background_patch(
            current,
            {"mode": "slideshow", "slideshowFolder": resolved_dir},
            now_ts=now_ts,
        )
        # Ensure first image is selected immediately even if the same folder was re-picked
        if not updated.get("slideshow_current"):
            updated, _ = advance_slideshow(updated, force=True, now_ts=now_ts)
        saved = save_background_config(updated, path=bg_json_path)
        return True, saved, ""

    if norm_kind == "video":
        resolved_vid = resolve_valid_video_path(raw)
        if resolved_vid is None:
            return (
                False,
                sanitize_background_config(current),
                "Selected file must be a regular MP4, WebM, or MKV video.",
            )
        updated = apply_background_patch(
            current,
            {"mode": "video", "videoPath": str(resolved_vid)},
            now_ts=now_ts,
        )
        saved = save_background_config(updated, path=bg_json_path)
        return True, saved, ""

    resolved_img = resolve_valid_image_path(raw)
    if resolved_img is None:
        return (
            False,
            sanitize_background_config(current),
            "Selected file must be a regular PNG, JPEG, WebP, or GIF image.",
        )
    updated = apply_background_patch(
        current,
        {"mode": "picture", "picturePath": str(resolved_img)},
        now_ts=now_ts,
    )
    saved = save_background_config(updated, path=bg_json_path)
    return True, saved, ""


def background_to_frontend(
    cfg: dict[str, Any],
    *,
    uri_scheme: str = "file",
) -> dict[str, Any]:
    """Serialize background state for `desktop.html` & `control-panel.html` (skips missing recent files)."""
    clean = sanitize_background_config(cfg)
    pic_url = (
        path_to_media_url(clean["picture_path"], uri_scheme=uri_scheme)
        if is_valid_image_file(clean["picture_path"])
        else ""
    )
    vid_url = (
        path_to_media_url(clean["video_path"], uri_scheme=uri_scheme, allow_video=True)
        if is_valid_video_file(clean["video_path"])
        else ""
    )

    slide_images = list_slideshow_images(clean["slideshow_folder"]) if clean["slideshow_folder"] else []
    slide_cur = clean["slideshow_current"]
    if (not slide_cur or not is_valid_image_file(slide_cur)) and slide_images:
        slide_cur = slide_images[0]
    elif slide_cur and not is_valid_image_file(slide_cur):
        slide_cur = ""
    slide_url = path_to_media_url(slide_cur, uri_scheme=uri_scheme) if slide_cur else ""

    active_url = (
        pic_url
        if clean["mode"] == "picture"
        else (slide_url if clean["mode"] == "slideshow" else "")
    )

    recent_out: list[dict[str, str]] = []
    for p_str in clean["recent_images"]:
        if not is_valid_image_file(p_str):
            continue
        url = path_to_media_url(p_str, uri_scheme=uri_scheme)
        if not url:
            continue
        recent_out.append(
            {
                "path": p_str,
                "name": Path(p_str).name,
                "url": url,
            }
        )
        if len(recent_out) >= MAX_RECENT_IMAGES:
            break

    folder_display = ""
    if clean["slideshow_folder"]:
        fp = Path(os.path.expanduser(clean["slideshow_folder"]))
        folder_display = fp.name or str(fp)

    return {
        "mode": clean["mode"],
        "dynamicStyle": clean["dynamic_style"],
        "picturePath": clean["picture_path"],
        "pictureUrl": pic_url,
        "videoPath": clean["video_path"],
        "videoUrl": vid_url,
        "fit": clean["fit"],
        "fitCss": get_fit_css(clean["fit"]),
        "solidColor": clean["solid_color"],
        "solidLuminance": round(perceived_luminance_hex(clean["solid_color"]), 4),
        "swatches": list(JUNO_SOLID_SWATCHES),
        "recentImages": recent_out,
        "slideshowFolder": clean["slideshow_folder"],
        "slideshowFolderName": folder_display,
        "slideshowInterval": clean["slideshow_interval"],
        "slideshowShuffle": clean["slideshow_shuffle"],
        "slideshowCount": len(slide_images),
        "slideshowCurrent": slide_cur,
        "slideshowCurrentName": Path(slide_cur).name if slide_cur else "",
        "slideshowUrl": slide_url,
        "activeImageUrl": active_url,
    }
