"""Juno OS 1.0 Phase 4 — Background Personalization Store (`~/.config/juno/background.json`).

Supports 4 offline background modes with zero bundled stock photos:
  - `dynamic`   (Juno Dynamic — active Juno theme ambient FX or 24h circadian sky)
  - `picture`   (Single user-chosen image with 5-slot recent images strip)
  - `solid`     (Curated swatches from all 10 Juno themes + custom hex color)
  - `slideshow` (User-chosen folder + interval `5m | 15m | 30m | 1h | daily` + shuffle)

And 5 desktop fit modes (`fill`, `fit`, `stretch`, `tile`, `center`).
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

DEFAULT_BACKGROUND_JSON = "~/.config/juno/background.json"
MAX_RECENT_IMAGES = 5
IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})

VALID_BG_MODES: tuple[str, ...] = ("dynamic", "picture", "solid", "slideshow")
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


def resolve_valid_image_path(path_str: str) -> Path | None:
    """Resolve `path_str` and verify the target is a regular file with an allowed image extension.

    Resolves symlinks FIRST so a symlink named `foo.png -> /etc/passwd` or pointing to a FIFO/device
    is rejected, while allowing regular `.png`/`.jpg`/`.jpeg`/`.webp` files anywhere in user folders
    or mounted external drives.
    """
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
    if resolved.suffix.lower() not in IMAGE_EXTENSIONS:
        return None
    return resolved


def is_valid_image_file(path_str: str) -> bool:
    return resolve_valid_image_path(path_str) is not None


def path_to_file_url(path_str: str) -> str:
    resolved = resolve_valid_image_path(path_str)
    if resolved is None:
        return ""
    try:
        return resolved.as_uri()
    except Exception:
        return ""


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
    """Return sorted resolved absolute paths of regular image files inside `folder`."""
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
    if "fit" in patch:
        f = str(patch["fit"]).strip().lower()
        if f in FIT_MODE_CSS:
            cfg["fit"] = f
    if "solidColor" in patch or "solid_color" in patch:
        raw_c = patch.get("solidColor", patch.get("solid_color"))
        cfg["solid_color"] = normalize_hex_color(raw_c, cfg["solid_color"])
    if "slideshowFolder" in patch or "slideshow_folder" in patch:
        raw_dir = str(patch.get("slideshowFolder", patch.get("slideshow_folder")) or "").strip()
        if raw_dir != cfg["slideshow_folder"]:
            cfg["slideshow_folder"] = raw_dir
            cfg["slideshow_current"] = ""
            cfg["slideshow_last_change"] = 0.0
    if "slideshowInterval" in patch or "slideshow_interval" in patch:
        raw_iv = str(patch.get("slideshowInterval", patch.get("slideshow_interval")) or "").strip().lower()
        if raw_iv in SLIDESHOW_INTERVAL_SECONDS:
            cfg["slideshow_interval"] = raw_iv
    if "slideshowShuffle" in patch or "slideshow_shuffle" in patch:
        raw_sh = patch.get("slideshowShuffle", patch.get("slideshow_shuffle"))
        cfg["slideshow_shuffle"] = bool(raw_sh)

    if cfg["mode"] == "slideshow" and cfg["slideshow_folder"]:
        cfg, _ = advance_slideshow(cfg, force=(not cfg["slideshow_current"]), now_ts=now_ts)

    return sanitize_background_config(cfg)


def background_to_frontend(cfg: dict[str, Any]) -> dict[str, Any]:
    """Serialize background state for `desktop.html` & `control-panel.html` (skips missing recent files)."""
    clean = sanitize_background_config(cfg)
    pic_url = path_to_file_url(clean["picture_path"]) if is_valid_image_file(clean["picture_path"]) else ""

    slide_images = list_slideshow_images(clean["slideshow_folder"]) if clean["slideshow_folder"] else []
    slide_cur = clean["slideshow_current"]
    if slide_cur and not is_valid_image_file(slide_cur):
        slide_cur = slide_images[0] if slide_images else ""
    slide_url = path_to_file_url(slide_cur) if slide_cur else ""

    active_url = pic_url if clean["mode"] == "picture" else (slide_url if clean["mode"] == "slideshow" else "")

    recent_out: list[dict[str, str]] = []
    for p_str in clean["recent_images"]:
        if not is_valid_image_file(p_str):
            continue
        url = path_to_file_url(p_str)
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
        "fit": clean["fit"],
        "fitCss": get_fit_css(clean["fit"]),
        "solidColor": clean["solid_color"],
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
