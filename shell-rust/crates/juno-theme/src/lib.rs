//! Juno OS 1.0 — Canonical Theme Palette, Real Clam & Pearl Vector SVG,
//! `1.25px` Thin-Line Iconography & Smoked Liquid Glass CSS Generator.
//!
//! All 10 themes match `vendor/juno_v2/frontend/src/lib/themes.ts` verbatim
//! (see `docs/juno_v2_feature_inventory.md` Section 5).
//!
//! Non-negotiable visual invariants (`rules.md`):
//! - Flat, razor-thin `0.8px` translucent Liquid Glass panes and `1.25px` thin line glyphs.
//! - Zero bubbly/bouncy overshoot animations.
//! - Monochrome flat Liquid Glass window controls (`-`, `[]`, `x`) — no macOS 3-color lights.
//! - Authentic Clam & Pearl SVG (`viewBox 0 0 59.11 61.82`, copied read-only from
//!   `vendor/juno_v2/JUNO_logo.svg`) locked to Cool Ambient (`#5a5fd6` pearl, `#b6c0ff` shell)
//!   across all 10 Juno themes.

pub mod icons;

pub use icons::{icon_svg, IconKind};
use serde::{Deserialize, Serialize};

pub const GLASS_BORDER_PX: f64 = 0.8;
pub const ICON_STROKE_PX: f64 = 1.25;
pub const ALLOW_BOUNCY_OVERSHOOT: bool = false;
pub const GOLDEN_RATIO: f64 = 1.618;
pub const MONOCHROME_WINDOW_CONTROLS: [&str; 3] = ["-", "[]", "x"];

/// Locked Cool Ambient Clam & Pearl colors across every Juno theme.
pub const CLAM_PEARL_HEX: &str = "#5a5fd6";
pub const CLAM_SHELL_HEX: &str = "#b6c0ff";
pub const CLAM_VIEWBOX: (f64, f64) = (59.11, 61.82);

/// Authentic vector Clam & Pearl SVG locked to Cool Ambient colors.
pub const CLAM_PEARL_SVG: &str = include_str!("../assets/juno-clam-pearl.svg");

/// Canonical ordering matching `THEME_ORDER` in `vendor/juno_v2/frontend/src/lib/themes.ts`.
pub const THEME_ORDER: [&str; 10] = [
    "paul", "warm", "golden", "far", "cool", "sill", "paris", "mirage", "lantern", "cherry",
];

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct ThemeSpec {
    pub key: &'static str,
    pub name: &'static str,
    pub is_light: bool,
    pub bg: &'static str,
    pub panel: &'static str,
    pub line: &'static str,
    pub ink: &'static str,
    pub muted: &'static str,
    pub accent: &'static str,
    pub brand: &'static str,
    pub brand_ink: &'static str,
    pub star: &'static str,
    pub glow: &'static str,
    pub b1: &'static str,
    pub b2: &'static str,
    pub b3: &'static str,
    pub grain: f64,
    pub bg_mode: &'static str,
}

pub const THEMES: [ThemeSpec; 10] = [
    ThemeSpec {
        key: "paul",
        name: "Paul's Blue",
        is_light: false,
        bg: "#0a1329",
        panel: "#0f2342",
        line: "#1a3f6b",
        ink: "#e8f0fb",
        muted: "#9fb9d8",
        accent: "#b9d3ee",
        brand: "#0b72a8",
        brand_ink: "#ffffff",
        star: "#dbe8f8",
        glow: "#0b4c85",
        b1: "#0b4c85",
        b2: "#0b72a8",
        b3: "#1f5f9e",
        grain: 0.0,
        bg_mode: "waves",
    },
    ThemeSpec {
        key: "warm",
        name: "Warm Hue",
        is_light: false,
        bg: "#151236",
        panel: "#221c5a",
        line: "#46399c",
        ink: "#fff1de",
        muted: "#d6bccb",
        accent: "#f8b255",
        brand: "#c9453b",
        brand_ink: "#ffffff",
        star: "#ffd9a6",
        glow: "#e8604f",
        b1: "#5b45c8",
        b2: "#e8604f",
        b3: "#f5a02a",
        grain: 0.0,
        bg_mode: "aurora",
    },
    ThemeSpec {
        key: "golden",
        name: "Golden Shadows",
        is_light: false,
        bg: "#070a47",
        panel: "#10146e",
        line: "#2f35b8",
        ink: "#fff0c2",
        muted: "#dccb92",
        accent: "#f7ba25",
        brand: "#e8a117",
        brand_ink: "#16104d",
        star: "#ffe08a",
        glow: "#f6a825",
        b1: "#241b8b",
        b2: "#f6a825",
        b3: "#0c1074",
        grain: 0.0,
        bg_mode: "waves",
    },
    ThemeSpec {
        key: "far",
        name: "Far Side",
        is_light: false,
        bg: "#12101c",
        panel: "#1d1b33",
        line: "#3b3c70",
        ink: "#e9e6f5",
        muted: "#aaa7c9",
        accent: "#f2b04e",
        brand: "#4a5cc0",
        brand_ink: "#ffffff",
        star: "#d8dbff",
        glow: "#9a4f2a",
        b1: "#363b66",
        b2: "#4a5cc0",
        b3: "#c9702e",
        grain: 0.22,
        bg_mode: "aurora",
    },
    ThemeSpec {
        key: "cool",
        name: "Cool Ambient",
        is_light: false,
        bg: "#0e1030",
        panel: "#181b4a",
        line: "#353a9c",
        ink: "#e9ecff",
        muted: "#aeb4e8",
        accent: "#b6c0ff",
        brand: "#5a5fd6",
        brand_ink: "#ffffff",
        star: "#d6dcff",
        glow: "#5d52cf",
        b1: "#2c3f9f",
        b2: "#5d52cf",
        b3: "#7a62d4",
        grain: 0.0,
        bg_mode: "stars",
    },
    ThemeSpec {
        key: "sill",
        name: "Window Sill",
        is_light: true,
        bg: "#9eb4cc",
        panel: "#b6cbe0",
        line: "#486380",
        ink: "#102033",
        muted: "#293d54",
        accent: "#0f3f6c",
        brand: "#1d5a94",
        brand_ink: "#ffffff",
        star: "#b89242",
        glow: "#bfa778",
        b1: "#7fb0df",
        b2: "#a9c9ea",
        b3: "#e8cfa0",
        grain: 0.0,
        bg_mode: "aurora",
    },
    ThemeSpec {
        key: "paris",
        name: "Raining Paris",
        is_light: false,
        bg: "#070c17",
        panel: "#13233b",
        line: "#365884",
        ink: "#e8f2fc",
        muted: "#94afd0",
        accent: "#82ccfc",
        brand: "#286aa4",
        brand_ink: "#ffffff",
        star: "#f2c572",
        glow: "#286aa4",
        b1: "#1a4270",
        b2: "#286aa4",
        b3: "#82ccfc",
        grain: 0.0,
        bg_mode: "rain",
    },
    ThemeSpec {
        key: "mirage",
        name: "Sleep Mirage",
        is_light: false,
        bg: "#0b0b0d",
        panel: "#17171a",
        line: "#36363d",
        ink: "#f0f0ed",
        muted: "#9e9ea6",
        accent: "#e4e4df",
        brand: "#d8d8d2",
        brand_ink: "#0b0b0d",
        star: "#ffffff",
        glow: "#484850",
        b1: "#2b2b30",
        b2: "#52525a",
        b3: "#888890",
        grain: 0.28,
        bg_mode: "stars",
    },
    ThemeSpec {
        key: "lantern",
        name: "Japanese Lantern",
        is_light: false,
        bg: "#110a06",
        panel: "#21150e",
        line: "#593520",
        ink: "#f2e3ce",
        muted: "#bfa082",
        accent: "#d9883d",
        brand: "#a84217",
        brand_ink: "#f7ebd9",
        star: "#e6b86a",
        glow: "#b8521e",
        b1: "#6e2c10",
        b2: "#b84c1e",
        b3: "#d9883d",
        grain: 0.16,
        bg_mode: "lanterns",
    },
    ThemeSpec {
        key: "cherry",
        name: "Cherry Bough",
        is_light: false,
        bg: "#1a0c13",
        panel: "#2d1521",
        line: "#7d3c50",
        ink: "#fff0eb",
        muted: "#e0b0b8",
        accent: "#ffba8c",
        brand: "#b03d59",
        brand_ink: "#fff6f2",
        star: "#ffe0a8",
        glow: "#e87464",
        b1: "#7d2842",
        b2: "#cf5672",
        b3: "#ffba8c",
        grain: 0.14,
        bg_mode: "petals",
    },
];

/// Look up a theme by canonical key, falling back to `cool` (Cool Ambient).
pub fn theme_by_key(key: &str) -> &'static ThemeSpec {
    let trimmed = key.trim().to_ascii_lowercase();
    THEMES
        .iter()
        .find(|t| t.key == trimmed)
        .unwrap_or(&THEMES[4])
}

/// Returns the locked Cool Ambient Clam & Pearl colors regardless of active theme.
pub fn locked_emblem_colors(_active_theme: &ThemeSpec) -> (&'static str, &'static str) {
    (CLAM_PEARL_HEX, CLAM_SHELL_HEX)
}

/// Parse a `#RRGGBB` hex string into normalized `(r, g, b, a)` floats in `0.0..=1.0`.
pub fn hex_to_rgba(hex: &str, alpha: f64) -> (f64, f64, f64, f64) {
    let clean = hex.trim().trim_start_matches('#');
    if clean.len() != 6 {
        return (0.35, 0.37, 0.84, alpha.clamp(0.0, 1.0));
    }
    let r = u8::from_str_radix(&clean[0..2], 16).unwrap_or(90) as f64 / 255.0;
    let g = u8::from_str_radix(&clean[2..4], 16).unwrap_or(95) as f64 / 255.0;
    let b = u8::from_str_radix(&clean[4..6], 16).unwrap_or(214) as f64 / 255.0;
    (r, g, b, alpha.clamp(0.0, 1.0))
}

fn css_rgba(hex: &str, alpha: f64) -> String {
    let clean = hex.trim().trim_start_matches('#');
    if clean.len() != 6 {
        return format!("rgba(14, 17, 38, {:.3})", alpha);
    }
    let r = u8::from_str_radix(&clean[0..2], 16).unwrap_or(14);
    let g = u8::from_str_radix(&clean[2..4], 16).unwrap_or(17);
    let b = u8::from_str_radix(&clean[4..6], 16).unwrap_or(38);
    format!("rgba({}, {}, {}, {:.3})", r, g, b, alpha.clamp(0.0, 1.0))
}

/// Generate true smoked/frosted Liquid Glass GTK4 CSS matching `vendor/juno_v2/frontend/src/app.css`
/// and `docs/juno_os_liquid_glass_desktop_prototype.html`.
pub fn generate_liquid_glass_css(theme: &ThemeSpec, compact: bool) -> String {
    let glass_surface = if theme.is_light {
        "rgba(232, 240, 248, 0.78)".to_string()
    } else {
        css_rgba(theme.bg, 0.74)
    };
    let glass_strong = if theme.is_light {
        "rgba(238, 244, 250, 0.90)".to_string()
    } else {
        css_rgba(theme.bg, 0.88)
    };
    let card_surface = if theme.is_light {
        "rgba(255, 255, 255, 0.42)".to_string()
    } else {
        "rgba(255, 255, 255, 0.038)".to_string()
    };
    let card_elevated = if theme.is_light {
        "rgba(255, 255, 255, 0.62)".to_string()
    } else {
        css_rgba(theme.panel, 0.56)
    };
    let hairline = if theme.is_light {
        "rgba(16, 32, 51, 0.16)"
    } else {
        "rgba(255, 255, 255, 0.13)"
    };
    let hairline_strong = if theme.is_light {
        "rgba(16, 32, 51, 0.28)"
    } else {
        "rgba(255, 255, 255, 0.24)"
    };
    let hover_tint = if theme.is_light {
        "rgba(16, 32, 51, 0.07)"
    } else {
        "rgba(255, 255, 255, 0.08)"
    };
    let active_tint = css_rgba(theme.brand, if theme.is_light { 0.18 } else { 0.28 });
    let active_border = css_rgba(theme.accent, if theme.is_light { 0.42 } else { 0.36 });
    let lock_scrim = if theme.is_light {
        "rgba(235, 243, 252, 0.36)"
    } else {
        "rgba(8, 10, 26, 0.36)"
    };
    let lock_emblem_bg = if theme.is_light {
        "rgba(248, 251, 255, 0.68)"
    } else {
        "rgba(15, 19, 44, 0.48)"
    };
    let lock_pill_bg = if theme.is_light {
        "rgba(248, 251, 255, 0.78)"
    } else {
        "rgba(13, 16, 38, 0.68)"
    };
    let lock_border = if theme.is_light {
        "rgba(16, 32, 51, 0.16)"
    } else {
        "rgba(255, 255, 255, 0.15)"
    };
    let lock_ink = if theme.is_light { "#102033" } else { "#eef1ff" };
    let lock_muted = if theme.is_light {
        "rgba(16, 32, 51, 0.62)"
    } else {
        "rgba(226, 232, 255, 0.64)"
    };
    let lock_owner = if theme.is_light { "#1d5a94" } else { "#b6c0ff" };
    let lock_dot_slot = if theme.is_light {
        "rgba(16, 32, 51, 0.18)"
    } else {
        "rgba(182, 192, 255, 0.22)"
    };
    let transition = if compact {
        "none"
    } else {
        "background-color 140ms ease-out, border-color 140ms ease-out"
    };

    format!(
        r#"
window, window.background {{
    background-color: transparent;
    color: {ink};
    font-family: "Inter", "Noto Sans", "Liberation Sans", sans-serif;
    font-size: 12.5px;
}}

button {{
    box-shadow: none;
    outline: none;
    background-image: none;
    text-shadow: none;
    -gtk-icon-shadow: none;
}}

.juno-bar {{
    background-color: {glass_surface};
    border-bottom: {bpx}px solid {hairline};
    padding: 3px 14px;
    min-height: 32px;
}}

.juno-dock {{
    background-color: {glass_surface};
    border: {bpx}px solid {hairline};
    border-radius: 999px;
    padding: 5px 12px;
}}

.juno-dock-vertical {{
    background-color: {glass_surface};
    border: {bpx}px solid {hairline};
    border-radius: 18px;
    padding: 10px 6px;
}}

.juno-dock-sep {{
    background-color: {hairline};
    min-width: 1px;
    min-height: 18px;
    margin: 4px 4px;
}}

.juno-pane {{
    background-color: {glass_surface};
    border: {bpx}px solid {hairline};
    border-radius: 18px;
}}

.juno-pane-solid {{
    background-color: {glass_strong};
    border: {bpx}px solid {hairline_strong};
    border-radius: 18px;
}}

.juno-card {{
    background-color: {card_surface};
    border: {bpx}px solid {hairline};
    border-radius: 14px;
    padding: 14px 16px;
}}

.juno-hero-card {{
    background-color: {card_elevated};
    border: {bpx}px solid {hairline};
    border-radius: 16px;
    padding: 18px 20px;
}}

.juno-cmd-slab {{
    background-color: {glass_strong};
    border: {bpx}px solid {hairline_strong};
    border-radius: 22px;
    padding: 10px;
}}

.juno-cmd-hero-tile {{
    background-color: {card_elevated};
    border: {bpx}px solid {hairline};
    border-radius: 16px;
    padding: 0px;
}}

.juno-cmd-tile {{
    background-color: {card_surface};
    border: {bpx}px solid {hairline};
    border-radius: 15px;
    padding: 10px 11px;
}}

.juno-cmd-brand {{
    color: {ink};
    font-size: 14px;
    font-weight: 500;
    letter-spacing: 3px;
}}

.juno-cmd-clock {{
    color: {ink};
    font-weight: 300;
    font-size: 38px;
}}

.juno-cmd-day-big {{
    color: {ink};
    font-weight: 300;
    font-size: 24px;
}}

.juno-cmd-weekday {{
    color: {accent};
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 1.6px;
}}

.juno-cmd-month {{
    color: {ink};
    font-size: 12px;
    font-weight: 500;
    letter-spacing: 1.5px;
}}

.juno-cmd-year {{
    color: {muted};
    font-size: 10px;
    letter-spacing: 1.1px;
}}

.juno-cmd-chip {{
    background-color: {card_surface};
    border: {bpx}px solid {hairline};
    border-radius: 9px;
    color: {ink};
    padding: 4px 8px;
    min-height: 24px;
    font-size: 11px;
    transition: {transition};
}}

.juno-cmd-chip:hover {{
    background-color: {hover_tint};
    border-color: {hairline_strong};
}}

.juno-cmd-chip-active {{
    background-color: {active_tint};
    border: {bpx}px solid {active_border};
    border-radius: 9px;
    color: {ink};
    padding: 4px 8px;
    min-height: 24px;
    font-size: 11px;
    transition: {transition};
}}

.juno-hub-tab {{
    background-color: transparent;
    border: {bpx}px solid transparent;
    border-radius: 999px;
    color: {muted};
    padding: 3px 9px;
    min-height: 22px;
    font-size: 11px;
    transition: {transition};
}}

.juno-hub-tab:hover {{
    background-color: {hover_tint};
    color: {ink};
}}

.juno-hub-tab-active {{
    background-color: {active_tint};
    border: {bpx}px solid {active_border};
    border-radius: 999px;
    color: {ink};
    padding: 3px 9px;
    min-height: 22px;
    font-size: 11px;
    transition: {transition};
}}

.juno-subpane {{
    background-color: {card_surface};
    border: {bpx}px solid {hairline};
    border-radius: 12px;
    padding: 12px 14px;
}}

.juno-eyebrow {{
    color: {muted};
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 1.4px;
}}

.juno-pill {{
    background-color: {hover_tint};
    border: {bpx}px solid {hairline};
    border-radius: 999px;
    padding: 2px 9px;
    font-size: 10.5px;
    color: {accent};
}}

.juno-muted {{
    color: {muted};
    font-size: 11px;
}}

.juno-heading {{
    color: {ink};
    font-weight: 500;
    font-size: 13px;
}}

.juno-clock-hero {{
    color: {ink};
    font-weight: 300;
    font-size: 46px;
}}

.juno-mond-weekday {{
    color: {ink};
    font-weight: 300;
    font-size: 32px;
    letter-spacing: 10px;
}}

.juno-mond-date {{
    color: {muted};
    font-weight: 400;
    font-size: 12px;
    letter-spacing: 4px;
}}

.juno-mond-time {{
    color: {ink};
    font-weight: 300;
    font-size: 18px;
    letter-spacing: 5px;
}}

/* Sleek borderless rest state -> frosted hover glass */
.juno-ghost-btn {{
    background-color: transparent;
    border: {bpx}px solid transparent;
    border-radius: 999px;
    color: {ink};
    padding: 4px 10px;
    min-height: 26px;
    transition: {transition};
}}

.juno-ghost-btn:hover {{
    background-color: {hover_tint};
    border-color: {hairline};
}}

.juno-icon-btn {{
    background-color: transparent;
    border: {bpx}px solid transparent;
    border-radius: 10px;
    color: {ink};
    padding: 5px 10px;
    min-height: 28px;
    transition: {transition};
}}

.juno-icon-btn:hover {{
    background-color: {hover_tint};
    border-color: {hairline};
}}

.juno-btn {{
    background-color: {card_surface};
    border: {bpx}px solid {hairline};
    border-radius: 10px;
    color: {ink};
    padding: 5px 11px;
    min-height: 26px;
    transition: {transition};
}}

.juno-btn:hover {{
    background-color: {hover_tint};
    border-color: {hairline_strong};
}}

.juno-btn-active {{
    background-color: {active_tint};
    border: {bpx}px solid {active_border};
    border-radius: 10px;
    color: {ink};
    padding: 5px 11px;
    min-height: 26px;
    transition: {transition};
}}

/* Monochrome flat Liquid Glass window control capsule (-, [], x) — zero traffic lights */
.juno-win-controls {{
    background-color: {card_surface};
    border: {bpx}px solid {hairline};
    border-radius: 999px;
    padding: 2px 4px;
}}

.juno-win-btn {{
    background-color: transparent;
    border: none;
    border-radius: 999px;
    color: {muted};
    min-width: 24px;
    min-height: 20px;
    padding: 2px 5px;
    transition: {transition};
}}

.juno-win-btn:hover {{
    background-color: {hover_tint};
    color: {ink};
}}

.juno-entry {{
    background-color: {card_surface};
    border: {bpx}px solid {hairline};
    border-radius: 10px;
    color: {ink};
    padding: 6px 10px;
    box-shadow: none;
}}

.juno-entry:focus {{
    border-color: {hairline_strong};
}}

.juno-progress trough {{
    background-color: {hover_tint};
    border: {bpx}px solid {hairline};
    border-radius: 999px;
    min-height: 7px;
}}

.juno-progress progress {{
    background-color: {brand};
    border-radius: 999px;
    min-height: 7px;
}}

.juno-toast {{
    background-color: {glass_strong};
    border: {bpx}px solid {hairline_strong};
    border-radius: 14px;
    padding: 12px 15px;
}}

.juno-takeover {{
    background-color: {glass_strong};
    border: {bpx}px solid {hairline};
    border-radius: 16px;
    padding: 18px;
}}

.juno-pearl-dot {{
    background-color: #5a5fd6;
    border: {bpx}px solid #b6c0ff;
    border-radius: 999px;
    min-width: 10px;
    min-height: 10px;
}}

.juno-pearl-slot {{
    background-color: transparent;
    border: {bpx}px solid rgba(182, 192, 255, 0.34);
    border-radius: 999px;
    min-width: 10px;
    min-height: 10px;
}}

/* Smoked Liquid Glass Lock Screen (matches docs/juno_os_boot_start_animation_sequence_draft_under_7s.html) */
.juno-lock-scrim {{
    background-color: {lock_scrim};
}}

.juno-lock-emblem {{
    background-color: {lock_emblem_bg};
    border: {bpx}px solid {lock_border};
    border-radius: 999px;
    min-width: 54px;
    min-height: 54px;
}}

.juno-lock-weekday {{
    color: {lock_ink};
    font-weight: 300;
    font-size: 34px;
    letter-spacing: 10px;
}}

.juno-lock-time {{
    color: {lock_muted};
    font-weight: 400;
    font-size: 16px;
    letter-spacing: 4px;
}}

.juno-lock-owner {{
    color: {lock_owner};
    font-size: 12px;
    font-weight: 500;
    letter-spacing: 2.4px;
}}

.juno-lock-pill {{
    background-color: {lock_pill_bg};
    border: {bpx}px solid {lock_border};
    border-radius: 999px;
    padding: 4px 6px 4px 16px;
    min-height: 44px;
    transition: {transition};
}}

.juno-lock-pill-typing {{
    border-color: rgba(182, 192, 255, 0.48);
}}

.juno-lock-pill-error {{
    border-color: rgba(239, 98, 108, 0.78);
}}

.juno-lock-entry,
.juno-lock-entry:focus,
.juno-lock-entry text {{
    background-color: transparent;
    background-image: none;
    border: none;
    outline: none;
    box-shadow: none;
    color: {lock_ink};
    caret-color: {lock_owner};
    font-size: 13px;
    padding: 0px 4px;
}}

.juno-lock-submit {{
    background-color: #5a5fd6;
    border: none;
    border-radius: 999px;
    color: #ffffff;
    min-width: 32px;
    min-height: 32px;
    padding: 0px;
    font-size: 14px;
    transition: {transition};
}}

.juno-lock-submit:hover {{
    background-color: #6c71e6;
}}

.juno-lock-dot {{
    background-color: {lock_owner};
    border-radius: 999px;
    min-width: 7px;
    min-height: 7px;
}}

.juno-lock-dot-slot {{
    background-color: {lock_dot_slot};
    border-radius: 999px;
    min-width: 7px;
    min-height: 7px;
}}

.juno-lock-hint {{
    color: {lock_muted};
    font-size: 11px;
    letter-spacing: 0.6px;
}}

.juno-lock-power-btn {{
    background-color: transparent;
    border: {bpx}px solid transparent;
    border-radius: 10px;
    min-width: 34px;
    min-height: 34px;
    padding: 0px;
    color: {lock_ink};
    transition: {transition};
}}

.juno-lock-power-btn:hover,
.juno-lock-power-btn:focus {{
    background-color: {hover_tint};
    border-color: {lock_border};
}}

.juno-lock-power-confirm {{
    background-color: {lock_pill_bg};
    border: {bpx}px solid {lock_border};
    border-radius: 12px;
    padding: 5px 8px 5px 12px;
}}

.juno-lock-power-prompt {{
    color: {lock_ink};
    font-size: 12px;
    margin-end: 4px;
}}

.juno-lock-power-cancel {{
    background-color: transparent;
    border: {bpx}px solid {lock_border};
    border-radius: 8px;
    color: {lock_muted};
    font-size: 11.5px;
    padding: 3px 10px;
    min-height: 26px;
    transition: {transition};
}}

.juno-lock-power-cancel:hover {{
    background-color: {hover_tint};
    color: {lock_ink};
}}

.juno-lock-power-ok {{
    background-color: {brand};
    border: {bpx}px solid transparent;
    border-radius: 8px;
    color: {brand_ink};
    font-size: 11.5px;
    font-weight: 500;
    padding: 3px 10px;
    min-height: 26px;
    transition: {transition};
}}

.juno-separator {{
    background-color: {hairline};
    min-height: 1px;
    min-width: 1px;
}}

popover > contents {{
    background-color: {glass_strong};
    border: {bpx}px solid {hairline_strong};
    border-radius: 14px;
    padding: 10px;
    color: {ink};
    box-shadow: none;
}}
"#,
        ink = theme.ink,
        muted = theme.muted,
        accent = theme.accent,
        brand = theme.brand,
        brand_ink = theme.brand_ink,
        glass_surface = glass_surface,
        glass_strong = glass_strong,
        card_surface = card_surface,
        card_elevated = card_elevated,
        hairline = hairline,
        hairline_strong = hairline_strong,
        hover_tint = hover_tint,
        active_tint = active_tint,
        active_border = active_border,
        lock_scrim = lock_scrim,
        lock_emblem_bg = lock_emblem_bg,
        lock_pill_bg = lock_pill_bg,
        lock_border = lock_border,
        lock_ink = lock_ink,
        lock_muted = lock_muted,
        lock_owner = lock_owner,
        lock_dot_slot = lock_dot_slot,
        bpx = GLASS_BORDER_PX,
        transition = transition,
    )
}

#[cfg(feature = "gtk")]
fn rasterize_svg_rgba(svg: &str, target_w: u32, target_h: u32) -> Option<Vec<u8>> {
    use resvg::tiny_skia::{Pixmap, Transform};
    use resvg::usvg::{Options, Tree};

    let w = target_w.max(1);
    let h = target_h.max(1);
    let tree = Tree::from_data(svg.as_bytes(), &Options::default()).ok()?;
    let size = tree.size();
    let sx = w as f32 / size.width().max(1.0);
    let sy = h as f32 / size.height().max(1.0);
    let scale = sx.min(sy);
    let tx = (w as f32 - size.width() * scale) * 0.5;
    let ty = (h as f32 - size.height() * scale) * 0.5;

    let mut pixmap = Pixmap::new(w, h)?;
    let transform = Transform::from_scale(scale, scale).post_translate(tx, ty);
    resvg::render(&tree, transform, &mut pixmap.as_mut());
    Some(pixmap.take())
}

/// Rasterize an SVG string into a `gdk4::Texture` using pure-Rust `resvg`.
#[cfg(feature = "gtk")]
pub fn render_svg_to_texture(svg: &str, width: u32, height: u32) -> Option<gtk4::gdk::Texture> {
    use gtk4::prelude::Cast;

    let rgba = rasterize_svg_rgba(svg, width, height)?;
    let bytes = gtk4::glib::Bytes::from_owned(rgba);
    let tex = gtk4::gdk::MemoryTexture::new(
        width as i32,
        height as i32,
        gtk4::gdk::MemoryFormat::R8g8b8a8Premultiplied,
        &bytes,
        (width as usize) * 4,
    );
    Some(tex.upcast())
}

/// Render the real Cool Ambient Clam & Pearl vector SVG as a crisp HiDPI `gtk4::Image`.
#[cfg(feature = "gtk")]
pub fn clam_pearl_image(size_px: i32) -> gtk4::Image {
    let hi = (size_px.max(8) * 2) as u32;
    let img = if let Some(tex) = render_svg_to_texture(CLAM_PEARL_SVG, hi, hi) {
        gtk4::Image::from_paintable(Some(&tex))
    } else {
        gtk4::Image::new()
    };
    img.set_pixel_size(size_px);
    img
}

/// Render a `1.25px` thin-line monochrome SVG icon as a crisp HiDPI `gtk4::Image`.
#[cfg(feature = "gtk")]
pub fn icon_image(kind: IconKind, stroke_hex: &str, size_px: i32) -> gtk4::Image {
    let hi = (size_px.max(8) * 2) as u32;
    let svg = icon_svg(kind, stroke_hex);
    let img = if let Some(tex) = render_svg_to_texture(&svg, hi, hi) {
        gtk4::Image::from_paintable(Some(&tex))
    } else {
        gtk4::Image::new()
    };
    img.set_pixel_size(size_px);
    img
}

/// Convert premultiplied RGBA `[R, G, B, A]` pixels (as produced by `resvg`/`tiny-skia`)
/// into native-endian Cairo `Format::ARgb32` (`0xAARRGGBB`, i.e. `[B, G, R, A]` on little-endian).
/// Guarantees Cool Ambient `#5a5fd6` pearl and `#b6c0ff` shell channels are never R/B swapped.
pub fn rgba_premul_to_cairo_argb32(rgba: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(rgba.len());
    for px in rgba.chunks_exact(4) {
        let r = px[0] as u32;
        let g = px[1] as u32;
        let b = px[2] as u32;
        let a = px[3] as u32;
        let word = (a << 24) | (r << 16) | (g << 8) | b;
        out.extend_from_slice(&word.to_ne_bytes());
    }
    out
}

/// Generate a deterministic tileable dual-polarity film/glass grain RGBA buffer
/// mirroring Juno v2's `#grainLayer` (light highlights + subtle dark micro-grain).
pub fn generate_grain_tile_rgba(tile_size: u32) -> Vec<u8> {
    let side = tile_size.max(32) as usize;
    let mut rgba = vec![0u8; side * side * 4];
    let mut state: u32 = 0x5A5F_D6B6;
    for i in 0..(side * side) {
        // Deterministic xorshift32 PRNG
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        let v = (state & 0xFF) as u8;
        let off = i * 4;
        if v > 176 {
            // Subtle light grain highlight (premultiplied white)
            let a = ((v - 176) as u16 * 220 / 79).min(220) as u8;
            rgba[off] = a;
            rgba[off + 1] = a;
            rgba[off + 2] = a;
            rgba[off + 3] = a;
        } else if v < 74 {
            // Subtle dark grain speck (premultiplied black)
            let a = ((74 - v) as u16 * 195 / 74).min(195) as u8;
            rgba[off] = 0;
            rgba[off + 1] = 0;
            rgba[off + 2] = 0;
            rgba[off + 3] = a;
        }
    }
    rgba
}

/// Build a cached tileable Cairo `ImageSurface` for lightweight film/glass grain overlays.
#[cfg(feature = "gtk")]
pub fn create_grain_tile_surface(tile_size: u32) -> Option<gtk4::cairo::ImageSurface> {
    let side = tile_size.max(32);
    let rgba = generate_grain_tile_rgba(side);
    let argb = rgba_premul_to_cairo_argb32(&rgba);
    gtk4::cairo::ImageSurface::create_for_data(
        argb,
        gtk4::cairo::Format::ARgb32,
        side as i32,
        side as i32,
        (side as i32) * 4,
    )
    .ok()
}

/// Paint a cached procedural film/glass grain tile over `(0, 0, w, h)` at `opacity`.
#[cfg(feature = "gtk")]
pub fn paint_grain_overlay(
    cr: &gtk4::cairo::Context,
    tile: &gtk4::cairo::ImageSurface,
    w: f64,
    h: f64,
    opacity: f64,
) {
    let a = opacity.clamp(0.0, 0.35);
    if a <= 0.001 || w <= 0.0 || h <= 0.0 {
        return;
    }
    let _ = cr.save();
    let pat = gtk4::cairo::SurfacePattern::create(tile);
    pat.set_extend(gtk4::cairo::Extend::Repeat);
    pat.set_filter(gtk4::cairo::Filter::Fast);
    cr.rectangle(0.0, 0.0, w, h);
    cr.clip();
    let _ = cr.set_source(&pat);
    let _ = cr.paint_with_alpha(a);
    let _ = cr.restore();
}

/// Pre-rasterize the real Cool Ambient Clam & Pearl vector SVG into a Cairo `ImageSurface`
/// for smooth 60 FPS rendering in `juno-lock`'s 6.90s boot slingshot.
#[cfg(feature = "gtk")]
pub fn render_clam_pearl_surface(size_px: u32) -> Option<gtk4::cairo::ImageSurface> {
    let side = size_px.max(16);
    let rgba = rasterize_svg_rgba(CLAM_PEARL_SVG, side, side)?;
    let argb = rgba_premul_to_cairo_argb32(&rgba);
    gtk4::cairo::ImageSurface::create_for_data(
        argb,
        gtk4::cairo::Format::ARgb32,
        side as i32,
        side as i32,
        (side as i32) * 4,
    )
    .ok()
}

/// Paint a pre-rendered real Clam & Pearl SVG surface centered at `(cx, cy)` with uniform `size` & `alpha`.
#[cfg(feature = "gtk")]
pub fn paint_clam_pearl_surface(
    cr: &gtk4::cairo::Context,
    surface: &gtk4::cairo::ImageSurface,
    cx: f64,
    cy: f64,
    size: f64,
    alpha: f64,
) {
    paint_clam_pearl_surface_scaled(cr, surface, cx, cy, size, 1.0, 1.0, alpha);
}

/// Paint a pre-rendered real Clam & Pearl SVG surface centered at `(cx, cy)` with non-uniform slingshot scale.
#[cfg(feature = "gtk")]
#[allow(clippy::too_many_arguments)]
pub fn paint_clam_pearl_surface_scaled(
    cr: &gtk4::cairo::Context,
    surface: &gtk4::cairo::ImageSurface,
    cx: f64,
    cy: f64,
    base_size: f64,
    scale_x: f64,
    scale_y: f64,
    alpha: f64,
) {
    let sw = surface.width().max(1) as f64;
    let sh = surface.height().max(1) as f64;
    let base = base_size / sw.max(sh);
    let sx = (base * scale_x).max(0.01);
    let sy = (base * scale_y).max(0.01);
    let _ = cr.save();
    cr.translate(cx - (sw * sx) * 0.5, cy - (sh * sy) * 0.5);
    cr.scale(sx, sy);
    let _ = cr.set_source_surface(surface, 0.0, 0.0);
    let _ = cr.paint_with_alpha(alpha.clamp(0.0, 1.0));
    let _ = cr.restore();
}

/// Draw a flat, smooth liquid wave band (zero bounce/overshoot) with optional trailing wave lines.
#[cfg(feature = "gtk")]
#[allow(clippy::too_many_arguments)]
pub fn draw_liquid_wave_band(
    cr: &gtk4::cairo::Context,
    w: f64,
    h: f64,
    y_level: f64,
    phase: f64,
    amp: f64,
    rgb: (f64, f64, f64),
    alpha: f64,
    trailing_lines: bool,
) {
    use std::f64::consts::PI;

    let steps = 48usize;
    let dx = w / steps as f64;

    cr.move_to(0.0, h);
    for i in 0..=steps {
        let x = i as f64 * dx;
        let t = x / w.max(1.0);
        let y = y_level
            + (t * 2.4 * PI + phase).sin() * amp
            + (t * 4.8 * PI - phase * 0.65).cos() * (amp * 0.32);
        cr.line_to(x, y);
    }
    cr.line_to(w, h);
    cr.close_path();
    cr.set_source_rgba(rgb.0, rgb.1, rgb.2, alpha.clamp(0.0, 1.0));
    let _ = cr.fill();

    if trailing_lines {
        cr.set_line_width(0.95);
        for band in 1..=3 {
            let offset = band as f64 * (10.0 + amp * 0.45);
            let line_alpha = (alpha * (0.42 - band as f64 * 0.10)).max(0.04);
            cr.set_source_rgba(rgb.0, rgb.1, rgb.2, line_alpha);
            for seg in 0..4 {
                let start = (seg as f64 * 0.27 + (band as f64 * 0.05) + phase * 0.02) % 1.0;
                let x0 = start * w;
                let len = w * 0.14;
                let x1 = (x0 + len).min(w);
                if x1 <= x0 + 6.0 {
                    continue;
                }
                let mut first = true;
                let mut x = x0;
                while x <= x1 {
                    let t = x / w.max(1.0);
                    let y = y_level
                        + offset
                        + (t * 2.4 * PI + phase - band as f64 * 0.35).sin() * (amp * 0.72);
                    if first {
                        cr.move_to(x, y);
                        first = false;
                    } else {
                        cr.line_to(x, y);
                    }
                    x += 8.0;
                }
                let _ = cr.stroke();
            }
        }
    }
}

/// ViewBox aspect ratio of the authentic Clam & Pearl emblem (`59.11 / 61.82`).
pub fn clam_viewbox_aspect() -> f64 {
    CLAM_VIEWBOX.0 / CLAM_VIEWBOX.1
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn has_all_10_canonical_themes_in_order() {
        assert_eq!(THEMES.len(), 10);
        for (idx, key) in THEME_ORDER.iter().enumerate() {
            assert_eq!(THEMES[idx].key, *key);
        }
    }

    #[test]
    fn clam_pearl_svg_embedded_and_locked_to_cool_ambient() {
        assert!(CLAM_PEARL_SVG.contains("viewBox=\"0 0 59.11 61.82\""));
        assert!(CLAM_PEARL_SVG.contains("#5a5fd6"));
        assert!(CLAM_PEARL_SVG.contains("#b6c0ff"));
        for t in &THEMES {
            let (pearl, shell) = locked_emblem_colors(t);
            assert_eq!(pearl, "#5a5fd6");
            assert_eq!(shell, "#b6c0ff");
        }
    }

    #[test]
    fn thin_icons_use_1_25px_stroke() {
        let svg = icon_svg(IconKind::CommandPanel, "#eef1ff");
        assert!(svg.contains("stroke-width=\"1.25\""));
        assert!(svg.contains("stroke=\"#eef1ff\""));
    }

    #[test]
    fn visual_discipline_constants_enforced() {
        assert!((GLASS_BORDER_PX - 0.8).abs() < f64::EPSILON);
        assert!((ICON_STROKE_PX - 1.25).abs() < f64::EPSILON);
        assert!(!ALLOW_BOUNCY_OVERSHOOT);
        assert_eq!(MONOCHROME_WINDOW_CONTROLS, ["-", "[]", "x"]);
        assert!((GOLDEN_RATIO - 1.618).abs() < 0.001);
    }

    #[test]
    fn css_contains_razor_thin_border_and_rounded_progress() {
        let css = generate_liquid_glass_css(theme_by_key("cool"), false);
        assert!(css.contains("0.8px solid"));
        assert!(css.contains("border-radius: 999px"));
        assert!(css.contains("#5a5fd6"));
        assert!(css.contains("#b6c0ff"));
        assert!(!css.contains("cubic-bezier"));
    }

    #[test]
    fn compact_css_disables_transitions() {
        let css = generate_liquid_glass_css(theme_by_key("sill"), true);
        assert!(css.contains("transition: none"));
    }

    #[test]
    fn rgba_premul_to_cairo_argb32_preserves_cool_ambient_channels() {
        // Cool Ambient pearl #5a5fd6 (0x5A, 0x5F, 0xD6, 0xFF) and shell #b6c0ff (0xB6, 0xC0, 0xFF, 0xFF)
        let rgba = [0x5Au8, 0x5F, 0xD6, 0xFF, 0xB6, 0xC0, 0xFF, 0xFF];
        let argb = rgba_premul_to_cairo_argb32(&rgba);
        assert_eq!(argb.len(), 8);
        let p0 = u32::from_ne_bytes([argb[0], argb[1], argb[2], argb[3]]);
        let p1 = u32::from_ne_bytes([argb[4], argb[5], argb[6], argb[7]]);
        assert_eq!(p0, 0xFF5A_5FD6);
        assert_eq!(p1, 0xFFB6_C0FF);
    }

    #[test]
    fn grain_tile_rgba_is_non_empty_and_deterministic() {
        let g1 = generate_grain_tile_rgba(64);
        let g2 = generate_grain_tile_rgba(64);
        assert_eq!(g1.len(), 64 * 64 * 4);
        assert_eq!(g1, g2);
        assert!(g1.iter().any(|&b| b > 0));
    }
}
