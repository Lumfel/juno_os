"""Juno OS 1.0 Phase 4 — 24-Hour Circadian Theme Engine & Optical Light-Payload Helpers.

Pure Python reference math matching `juno-shell-ui/web/shared/themes.js` and
`juno-shell-ui/web/shared/optics.js` (zero bundled sample paintings; works dynamically
across all 10 official Juno themes and user-chosen Photo/Video wallpapers).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

# Canonical 24-hour circadian schedule across all 10 official Juno themes
CYCLE_24H_STOPS: tuple[dict[str, Any], ...] = (
    {"id": "mirage",  "name": "Sleep Mirage",     "mood": "Quiet Midnight",   "hour": 0.0,  "a": "#0b0b0d", "b": "#17171a", "c": "#36363d", "accent": "#d8d8d2", "fx": "mist"},
    {"id": "far",     "name": "Far Side",         "mood": "Deep Night",       "hour": 2.5,  "a": "#12101c", "b": "#1d1b33", "c": "#3b3c70", "accent": "#4a5cc0", "fx": "stars"},
    {"id": "paul",    "name": "Paul's Blue",      "mood": "Blue Hour",        "hour": 5.0,  "a": "#0a1329", "b": "#0f2342", "c": "#1a3f6b", "accent": "#0b72a8", "fx": "horizon"},
    {"id": "cherry",  "name": "Cherry Bough",     "mood": "Rosy Dawn",        "hour": 7.0,  "a": "#1a0c13", "b": "#2d1521", "c": "#7d3c50", "accent": "#b03d59", "fx": "petals"},
    {"id": "sill",    "name": "Window Sill",      "mood": "Morning Light",    "hour": 9.5,  "a": "#c2d3e6", "b": "#d9e5f2", "c": "#eef4fa", "accent": "#1d5a94", "fx": "sunbeams"},
    {"id": "sill",    "name": "Window Sill",      "mood": "High Noon",        "hour": 12.2, "a": "#c7d8ea", "b": "#dde8f4", "c": "#f2f7fc", "accent": "#1d5a94", "fx": "sunbeams"},
    {"id": "paris",   "name": "Raining Paris",    "mood": "Afternoon Shower", "hour": 14.5, "a": "#070c17", "b": "#13233b", "c": "#365884", "accent": "#286aa4", "fx": "rain"},
    {"id": "golden",  "name": "Golden Shadows",   "mood": "Golden Hour",      "hour": 17.0, "a": "#070a47", "b": "#10146e", "c": "#2f35b8", "accent": "#e8a117", "fx": "golden"},
    {"id": "warm",    "name": "Warm Hue",         "mood": "Crimson Dusk",     "hour": 19.0, "a": "#151236", "b": "#221c5a", "c": "#46399c", "accent": "#c9453b", "fx": "embers"},
    {"id": "lantern", "name": "Japanese Lantern", "mood": "Lantern Evening",  "hour": 20.5, "a": "#110a06", "b": "#21150e", "c": "#593520", "accent": "#a84217", "fx": "lanterns"},
    {"id": "cool",    "name": "Cool Ambient",     "mood": "Late Night Wave",  "hour": 22.5, "a": "#0e1030", "b": "#181b4a", "c": "#353a9c", "accent": "#5a5fd6", "fx": "aurora"},
)

# Dominant procedural light defaults per theme before desktop.html sends its first 240x150 snapshot
THEME_DEFAULT_OPTICS: dict[str, dict[str, Any]] = {
    "paul":    {"bgA": "#0a1329", "bgB": "#0f2342", "bgC": "#1a3f6b", "lightX": 0.28, "lightY": 0.24, "lightRgb": [185, 211, 238], "avgLum": 0.16},
    "warm":    {"bgA": "#151236", "bgB": "#221c5a", "bgC": "#46399c", "lightX": 0.72, "lightY": 0.76, "lightRgb": [248, 178, 85],  "avgLum": 0.20},
    "golden":  {"bgA": "#070a47", "bgB": "#10146e", "bgC": "#2f35b8", "lightX": 0.24, "lightY": 0.76, "lightRgb": [247, 186, 37],  "avgLum": 0.21},
    "far":     {"bgA": "#12101c", "bgB": "#1d1b33", "bgC": "#3b3c70", "lightX": 0.76, "lightY": 0.26, "lightRgb": [242, 176, 78],  "avgLum": 0.15},
    "cool":    {"bgA": "#0e1030", "bgB": "#181b4a", "bgC": "#353a9c", "lightX": 0.26, "lightY": 0.24, "lightRgb": [182, 192, 255], "avgLum": 0.17},
    "sill":    {"bgA": "#c2d3e6", "bgB": "#d9e5f2", "bgC": "#eef4fa", "lightX": 0.28, "lightY": 0.20, "lightRgb": [255, 248, 232], "avgLum": 0.85},
    "paris":   {"bgA": "#070c17", "bgB": "#13233b", "bgC": "#365884", "lightX": 0.68, "lightY": 0.22, "lightRgb": [130, 204, 252], "avgLum": 0.16},
    "mirage":  {"bgA": "#0b0b0d", "bgB": "#17171a", "bgC": "#36363d", "lightX": 0.50, "lightY": 0.30, "lightRgb": [228, 228, 223], "avgLum": 0.12},
    "lantern": {"bgA": "#110a06", "bgB": "#21150e", "bgC": "#593520", "lightX": 0.62, "lightY": 0.72, "lightRgb": [230, 184, 106], "avgLum": 0.15},
    "cherry":  {"bgA": "#1a0c13", "bgB": "#2d1521", "bgC": "#7d3c50", "lightX": 0.72, "lightY": 0.76, "lightRgb": [255, 186, 140], "avgLum": 0.19},
    "glass_dynamic": {"bgA": "#c2d3e6", "bgB": "#d9e5f2", "bgC": "#eef4fa", "lightX": 0.28, "lightY": 0.20, "lightRgb": [255, 248, 232], "avgLum": 0.85},
}

MAX_OPTICAL_DATAURL_BYTES = 96_000
LUMINANCE_LIGHT_THRESHOLD = 0.58


def hex_to_rgb(raw: str) -> tuple[int, int, int]:
    clean = (raw or "#0e1030").strip().lstrip("#")
    if len(clean) != 6:
        return (14, 16, 48)
    return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16))


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{max(0, min(255, rgb[0])):02x}{max(0, min(255, rgb[1])):02x}{max(0, min(255, rgb[2])):02x}"


def _smoothstep(t: float) -> float:
    c = max(0.0, min(1.0, float(t)))
    return c * c * (3.0 - 2.0 * c)


def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def sample_24h_cycle(minutes: float | None = None) -> dict[str, Any]:
    """Interpolate all 10 Juno themes & ambient FX weights smoothly over a 24h cycle (0..1440m)."""
    if minutes is None:
        now = datetime.now()
        minutes = now.hour * 60.0 + now.minute + now.second / 60.0
    m = ((float(minutes) % 1440.0) + 1440.0) % 1440.0

    idx = len(CYCLE_24H_STOPS) - 1
    for i, stop in enumerate(CYCLE_24H_STOPS):
        if m >= stop["hour"] * 60.0:
            idx = i

    curr = CYCLE_24H_STOPS[idx]
    nxt = CYCLE_24H_STOPS[(idx + 1) % len(CYCLE_24H_STOPS)]
    curr_min = curr["hour"] * 60.0
    nxt_min = nxt["hour"] * 60.0
    if nxt_min <= curr_min:
        nxt_min += 1440.0
    span = max(1.0, nxt_min - curr_min)
    elapsed = (m - curr_min) if m >= curr_min else (m + 1440.0 - curr_min)
    t = _smoothstep(elapsed / span)

    rgb_a = _lerp_rgb(hex_to_rgb(curr["a"]), hex_to_rgb(nxt["a"]), t)
    rgb_b = _lerp_rgb(hex_to_rgb(curr["b"]), hex_to_rgb(nxt["b"]), t)
    rgb_c = _lerp_rgb(hex_to_rgb(curr["c"]), hex_to_rgb(nxt["c"]), t)
    rgb_acc = _lerp_rgb(hex_to_rgb(curr["accent"]), hex_to_rgb(nxt["accent"]), t)

    lum = (0.2126 * rgb_b[0] + 0.7152 * rgb_b[1] + 0.0722 * rgb_b[2]) / 255.0
    is_light = lum > LUMINANCE_LIGHT_THRESHOLD

    fx_weights: dict[str, float] = {}
    fx_weights[curr["fx"]] = round(fx_weights.get(curr["fx"], 0.0) + (1.0 - t), 4)
    fx_weights[nxt["fx"]] = round(fx_weights.get(nxt["fx"], 0.0) + t, 4)

    dominant = nxt if t >= 0.55 else curr
    return {
        "minutes": round(m, 2),
        "currId": curr["id"],
        "nextId": nxt["id"],
        "dominantId": dominant["id"],
        "dominantName": dominant["name"],
        "mood": dominant["mood"],
        "t": round(t, 4),
        "bgA": rgb_to_hex(rgb_a),
        "bgB": rgb_to_hex(rgb_b),
        "bgC": rgb_to_hex(rgb_c),
        "accent": rgb_to_hex(rgb_acc),
        "avgLum": round(lum, 4),
        "isLight": is_light,
        "fxWeights": fx_weights,
    }


def build_default_optical_payload(
    theme_key: str,
    *,
    wallpaper_mode: str = "theme",
    minutes: float | None = None,
) -> dict[str, Any]:
    """Return an immediate procedural optical light payload before desktop.html captures a bitmap."""
    if (wallpaper_mode or "").strip().lower() == "cycle_24h":
        cyc = sample_24h_cycle(minutes)
        light_rgb = [255, 248, 232] if cyc["isLight"] else list(hex_to_rgb(cyc["accent"]))
        return {
            "source": "cycle_24h",
            "bgA": cyc["bgA"],
            "bgB": cyc["bgB"],
            "bgC": cyc["bgC"],
            "lightX": 0.30 if cyc["isLight"] else 0.70,
            "lightY": 0.22 if cyc["isLight"] else 0.74,
            "lightRgb": light_rgb,
            "avgLum": cyc["avgLum"],
            "clockLum": cyc["avgLum"],
            "panelLum": cyc["avgLum"],
            "dockLum": cyc["avgLum"],
            "isLight": cyc["isLight"],
            "fit": "fill",
            "solidColor": "",
            "imageUrl": "",
            "dataUrl": "",
        }
    base = THEME_DEFAULT_OPTICS.get((theme_key or "sill").strip().lower(), THEME_DEFAULT_OPTICS["sill"])
    base_lum = float(base["avgLum"])
    return {
        "source": "theme",
        "bgA": base["bgA"],
        "bgB": base["bgB"],
        "bgC": base["bgC"],
        "lightX": float(base["lightX"]),
        "lightY": float(base["lightY"]),
        "lightRgb": list(base["lightRgb"]),
        "avgLum": base_lum,
        "clockLum": base_lum,
        "panelLum": base_lum,
        "dockLum": base_lum,
        "isLight": bool(base_lum > LUMINANCE_LIGHT_THRESHOLD),
        "fit": "fill",
        "solidColor": "",
        "imageUrl": "",
        "dataUrl": "",
    }


def sanitize_optical_payload(raw: Any, fallback_theme: str = "sill") -> dict[str, Any]:
    """Validate & clamp an optical light snapshot emitted by `desktop.html`."""
    default = build_default_optical_payload(fallback_theme)
    if not isinstance(raw, dict):
        return default

    def _clamp01(v: Any, d: float) -> float:
        try:
            f = float(v)
            return max(0.0, min(1.0, f))
        except (TypeError, ValueError):
            return d

    rgb_in = raw.get("lightRgb")
    if isinstance(rgb_in, (list, tuple)) and len(rgb_in) == 3:
        try:
            rgb = [max(0, min(255, int(round(float(c))))) for c in rgb_in]
        except (TypeError, ValueError):
            rgb = default["lightRgb"]
    else:
        rgb = default["lightRgb"]

    data_url = str(raw.get("dataUrl") or "").strip()
    if data_url:
        valid_prefix = data_url.startswith(("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,"))
        if not valid_prefix or len(data_url) > MAX_OPTICAL_DATAURL_BYTES:
            data_url = ""

    image_url = str(raw.get("imageUrl") or "").strip()
    if image_url and not image_url.startswith(("juno-media://wallpaper/", "file://")):
        image_url = ""
    if len(image_url) > 4096:
        image_url = ""

    fit = str(raw.get("fit") or "fill").strip().lower()
    if fit not in ("fill", "fit", "stretch", "tile", "center"):
        fit = "fill"

    solid_col = str(raw.get("solidColor") or "").strip()
    if len(solid_col) > 16:
        solid_col = ""

    avg_lum = _clamp01(raw.get("avgLum"), default["avgLum"])
    clock_lum = _clamp01(raw.get("clockLum"), avg_lum)
    panel_lum = _clamp01(raw.get("panelLum"), avg_lum)
    dock_lum = _clamp01(raw.get("dockLum"), avg_lum)
    return {
        "source": str(raw.get("source") or "theme")[:24],
        "bgA": str(raw.get("bgA") or default["bgA"])[:24],
        "bgB": str(raw.get("bgB") or default["bgB"])[:24],
        "bgC": str(raw.get("bgC") or default["bgC"])[:24],
        "lightX": round(_clamp01(raw.get("lightX"), default["lightX"]), 4),
        "lightY": round(_clamp01(raw.get("lightY"), default["lightY"]), 4),
        "lightRgb": rgb,
        "avgLum": round(avg_lum, 4),
        "clockLum": round(clock_lum, 4),
        "panelLum": round(panel_lum, 4),
        "dockLum": round(dock_lum, 4),
        "isLight": bool(raw.get("isLight", avg_lum > LUMINANCE_LIGHT_THRESHOLD)),
        "fit": fit,
        "solidColor": solid_col,
        "imageUrl": image_url,
        "dataUrl": data_url,
    }
