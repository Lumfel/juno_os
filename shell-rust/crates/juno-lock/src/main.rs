//! Juno OS 1.0 — `juno-lock`
//!
//! Faithfully implements `docs/juno_os_boot_start_animation_sequence_draft_under_7s.html`:
//! 1. **6.90s (<7s) 4-Stage Boot Animation** (`--boot` / `--preview-boot`):
//!    - Stage 1 (`0.00–1.30s`): Real Cool Ambient Clam & Pearl vector SVG (`#5a5fd6` pearl,
//!      `#b6c0ff` shell) appear (`0.00–0.35s`), slingshot tension pull-back (`0.35–0.90s`) with
//!      contracting concentric hairline rings & soft pearl aura, and launch/dissolve (`0.90–1.30s`).
//!    - Stage 2 (`1.30–4.30s`, exact `3.00s`): Uncluttered bottom-to-top 10-theme liquid wave
//!      cascade with 6 soft tapered segmented trailing wave lines ending on `final_landing_theme`
//!      (strictly zero logo, wordmark, theme pill, or progress bar on screen).
//!    - Stage 3 (`4.30–6.20s`): Centered sequential typing `"Welcome" -> "To" -> "JUNO" -> [Owner]`
//!      with blinking hairline cursor.
//!    - Stage 4 (`6.20–6.90s`): Smooth fade into the dark smoked-glass Password Screen.
//!
//! 2. **Smoked Liquid Glass PAM Lock Screen** (`--lock` or following Stage 4):
//!    - Strict Linux PAM authentication only (`pam.rs` with `write_volatile` zeroization).
//!    - Zero hardcoded passwords, zero royal-blue/cyan boxes, zero dev subtitles.
//!    - Pearl-dot passphrase feedback, invalid-entry horizontal tremor shimmer, and unlock wave sweep.

mod pam;

use chrono::Local;
use gtk4::glib;
use gtk4::prelude::*;
use gtk4::{
    Align, Application, ApplicationWindow, Box as GtkBox, Button, CssProvider, DrawingArea,
    EventControllerKey, Label, Orientation, Overlay, PasswordEntry, PropagationPhase,
};
use gtk4_layer_shell::{Edge, KeyboardMode, Layer, LayerShell};
use juno_config::{BootConfig, BootTimeline, HardwareProfile, ShellConfig};
use juno_theme::{
    clam_pearl_image, create_grain_tile_surface, generate_liquid_glass_css, hex_to_rgba,
    icon_image, paint_clam_pearl_surface_scaled, paint_grain_overlay, render_clam_pearl_surface,
    theme_by_key, IconKind,
};
use std::cell::{Cell, RefCell};
use std::env;
use std::f64::consts::PI;
use std::process::Command;
use std::rc::Rc;
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum LockMode {
    BootThenLock,
    LockOnly,
    PreviewBootOnly,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum PowerAction {
    Reboot,
    PowerOff,
}

impl PowerAction {
    /// Strict allowlisted `systemctl` argv (zero shell expansion).
    fn argv(self) -> [&'static str; 2] {
        match self {
            PowerAction::Reboot => ["systemctl", "reboot"],
            PowerAction::PowerOff => ["systemctl", "poweroff"],
        }
    }

    fn prompt(self) -> &'static str {
        match self {
            PowerAction::Reboot => "Restart now?",
            PowerAction::PowerOff => "Power off now?",
        }
    }

    fn confirm_label(self) -> &'static str {
        match self {
            PowerAction::Reboot => "Restart",
            PowerAction::PowerOff => "Power Off",
        }
    }

    fn progress_label(self) -> &'static str {
        match self {
            PowerAction::Reboot => "Restarting…",
            PowerAction::PowerOff => "Powering off…",
        }
    }
}

/// Spawn allowlisted `systemctl reboot` / `systemctl poweroff` directly without unlocking.
fn execute_power_action(action: PowerAction) -> Result<&'static str, String> {
    let argv = action.argv();
    Command::new(argv[0])
        .arg(argv[1])
        .spawn()
        .map(|_| action.progress_label())
        .map_err(|e| format!("Failed to run {} {}: {}", argv[0], argv[1], e))
}

#[derive(Debug, Clone, Copy)]
struct BootThemeWave {
    id: &'static str,
    a: &'static str,
    b: &'static str,
    c: &'static str,
    accent: &'static str,
    glow: &'static str,
    light: bool,
}

/// Exact 10-theme wave curtain triplets from `docs/juno_os_boot_start_animation_sequence_draft_under_7s.html`.
const BOOT_WAVES: [BootThemeWave; 10] = [
    BootThemeWave { id: "cool",    a: "#0b0d28", b: "#131845", c: "#212969", accent: "#5a5fd6", glow: "#8e9aff", light: false },
    BootThemeWave { id: "paul",    a: "#071022", b: "#0b1c3a", c: "#0d365c", accent: "#0b72a8", glow: "#5ec2f0", light: false },
    BootThemeWave { id: "warm",    a: "#14102b", b: "#25173d", c: "#4c1e39", accent: "#c9453b", glow: "#f58c82", light: false },
    BootThemeWave { id: "golden",  a: "#070a36", b: "#141954", c: "#3f2e3a", accent: "#e8a117", glow: "#f7c55f", light: false },
    BootThemeWave { id: "far",     a: "#100e1a", b: "#1b1830", c: "#2d2b57", accent: "#4a5cc0", glow: "#98a6ff", light: false },
    BootThemeWave { id: "sill",    a: "#c2d3e6", b: "#d9e5f2", c: "#eef4fa", accent: "#1d5a94", glow: "#6fb3f2", light: true  },
    BootThemeWave { id: "paris",   a: "#060a14", b: "#0c1629", c: "#172e4d", accent: "#286aa4", glow: "#7cb7ed", light: false },
    BootThemeWave { id: "mirage",  a: "#0a0a0c", b: "#141418", c: "#26262c", accent: "#9e9ea8", glow: "#d8d8d2", light: false },
    BootThemeWave { id: "lantern", a: "#120a06", b: "#24140b", c: "#472312", accent: "#a84217", glow: "#f29563", light: false },
    BootThemeWave { id: "cherry",  a: "#1a0c13", b: "#2e1421", c: "#542138", accent: "#b03d59", glow: "#f58ca6", light: false },
];

#[derive(Debug, Clone, Copy)]
struct TensionPreset {
    min_scale: f64,
    pull_y: f64,
    launch_scale: f64,
    push_y: f64,
}

#[derive(Debug, Clone, Copy)]
struct WavePreset {
    amp: f64,
    freq: f64,
    speed: f64,
    sheen: f64,
}

fn tension_preset(name: &str) -> TensionPreset {
    match name.trim().to_ascii_lowercase().as_str() {
        "subtle" => TensionPreset { min_scale: 0.72, pull_y: 16.0, launch_scale: 1.18, push_y: -12.0 },
        "deep"   => TensionPreset { min_scale: 0.40, pull_y: 42.0, launch_scale: 1.46, push_y: -32.0 },
        _        => TensionPreset { min_scale: 0.54, pull_y: 28.0, launch_scale: 1.32, push_y: -22.0 },
    }
}

fn wave_preset(name: &str) -> WavePreset {
    match name.trim().to_ascii_lowercase().as_str() {
        "calm"  => WavePreset { amp: 20.0, freq: 1.8, speed: 3.2, sheen: 0.24 },
        "surge" => WavePreset { amp: 58.0, freq: 2.8, speed: 6.4, sheen: 0.52 },
        _       => WavePreset { amp: 38.0, freq: 2.3, speed: 4.8, sheen: 0.38 },
    }
}

fn clamp01(v: f64) -> f64 {
    v.clamp(0.0, 1.0)
}

fn ease_out_cubic(x: f64) -> f64 {
    let u = 1.0 - clamp01(x);
    1.0 - u * u * u
}

fn ease_in_out_cubic(x: f64) -> f64 {
    let t = clamp01(x);
    if t < 0.5 {
        4.0 * t * t * t
    } else {
        1.0 - (-2.0 * t + 2.0).powi(3) / 2.0
    }
}

fn ease_out_quint(x: f64) -> f64 {
    let u = 1.0 - clamp01(x);
    1.0 - u * u * u * u * u
}

fn ordered_boot_waves(landing_key: &str) -> Vec<BootThemeWave> {
    let target = landing_key.trim().to_ascii_lowercase();
    let mut list: Vec<BootThemeWave> = BOOT_WAVES
        .iter()
        .copied()
        .filter(|t| t.id != target)
        .collect();
    if let Some(found) = BOOT_WAVES.iter().copied().find(|t| t.id == target) {
        list.push(found);
    } else {
        // Fallback: land on Cool Ambient
        list = BOOT_WAVES.iter().copied().filter(|t| t.id != "cool").collect();
        list.push(BOOT_WAVES[0]);
    }
    list
}

/// Draw a full bottom-to-top liquid wave curtain + luminous crest + 6 soft tapered trailing lines
/// matching `drawWaveCurtain()` in `docs/juno_os_boot_start_animation_sequence_draft_under_7s.html`.
fn draw_wave_curtain(
    cr: &gtk4::cairo::Context,
    theme: BootThemeWave,
    progress: f64,
    time_sec: f64,
    wave_cfg: WavePreset,
    w: f64,
    h: f64,
    draw_trailing: bool,
) {
    if progress <= 0.0 {
        return;
    }
    let p = clamp01(progress);
    let eased = ease_out_cubic(p);
    let margin = wave_cfg.amp * 1.8 + 24.0;
    let base_y = (h + margin) - eased * (h + margin * 2.1);
    let rise_env = (p * PI).sin();
    let amp = wave_cfg.amp * (0.28 + 0.72 * rise_env);

    let (ar, ag, ab, _) = hex_to_rgba(theme.a, 1.0);
    let (br, bg, bb, _) = hex_to_rgba(theme.b, 1.0);
    let (cr_c, cg_c, cb_c, _) = hex_to_rgba(theme.c, 1.0);

    let grad = gtk4::cairo::LinearGradient::new(0.0, (base_y - amp).max(0.0), 0.0, h);
    grad.add_color_stop_rgb(0.0, cr_c, cg_c, cb_c);
    grad.add_color_stop_rgb(0.45, br, bg, bb);
    grad.add_color_stop_rgb(1.0, ar, ag, ab);

    let steps = (w / 24.0).floor().max(36.0) as usize;
    cr.new_path();
    for i in 0..=steps {
        let u = i as f64 / steps as f64;
        let x = u * w;
        let w1 = (u * PI * wave_cfg.freq + time_sec * wave_cfg.speed).sin() * amp;
        let w2 = (u * PI * (wave_cfg.freq * 1.65) - time_sec * (wave_cfg.speed * 0.75)).cos()
            * (amp * 0.36);
        let y = base_y + w1 + w2;
        if i == 0 {
            cr.move_to(x, y);
        } else {
            cr.line_to(x, y);
        }
    }
    cr.line_to(w, h + 10.0);
    cr.line_to(0.0, h + 10.0);
    cr.close_path();
    let _ = cr.set_source(&grad);
    let _ = cr.fill();

    if base_y > -amp && base_y < h + amp {
        let _ = cr.save();
        // Soft crest glow under-stroke + crisp white sheen crest
        let (gr, gg, gb, _) = hex_to_rgba(theme.glow, 1.0);
        for (lw, rgba) in [
            (7.0, (gr, gg, gb, 0.22 * (0.4 + 0.6 * rise_env))),
            (
                2.2,
                (
                    1.0,
                    1.0,
                    1.0,
                    if theme.light {
                        (wave_cfg.sheen + 0.25).min(0.85)
                    } else {
                        wave_cfg.sheen
                    },
                ),
            ),
        ] {
            cr.new_path();
            for i in 0..=steps {
                let u = i as f64 / steps as f64;
                let x = u * w;
                let w1 = (u * PI * wave_cfg.freq + time_sec * wave_cfg.speed).sin() * amp;
                let w2 = (u * PI * (wave_cfg.freq * 1.65) - time_sec * (wave_cfg.speed * 0.75))
                    .cos()
                    * (amp * 0.36);
                let y = base_y + w1 + w2;
                if i == 0 {
                    cr.move_to(x, y);
                } else {
                    cr.line_to(x, y);
                }
            }
            cr.set_line_width(lw);
            cr.set_source_rgba(rgba.0, rgba.1, rgba.2, rgba.3);
            let _ = cr.stroke();
        }

        if draw_trailing {
            struct TrailSpec {
                dy: f64,
                amp_mul: f64,
                phase: f64,
                width: f64,
                alpha: f64,
                use_accent: bool,
                use_white: bool,
                segs: &'static [(f64, f64)],
            }
            const TRAILS: [TrailSpec; 6] = [
                TrailSpec { dy: 18.0,  amp_mul: 0.78, phase: 0.55, width: 1.50, alpha: 0.56, use_accent: false, use_white: false, segs: &[(0.00, 1.00)] },
                TrailSpec { dy: 44.0,  amp_mul: 0.64, phase: 1.15, width: 1.20, alpha: 0.44, use_accent: false, use_white: false, segs: &[(0.06, 0.44), (0.56, 0.94)] },
                TrailSpec { dy: 76.0,  amp_mul: 0.52, phase: 1.85, width: 1.05, alpha: 0.36, use_accent: true,  use_white: false, segs: &[(0.14, 0.58), (0.68, 0.92)] },
                TrailSpec { dy: 114.0, amp_mul: 0.42, phase: 2.55, width: 0.95, alpha: 0.28, use_accent: false, use_white: false, segs: &[(0.04, 0.30), (0.40, 0.74), (0.82, 0.97)] },
                TrailSpec { dy: 158.0, amp_mul: 0.34, phase: 3.25, width: 0.85, alpha: 0.20, use_accent: true,  use_white: false, segs: &[(0.20, 0.52), (0.64, 0.88)] },
                TrailSpec { dy: 208.0, amp_mul: 0.26, phase: 3.95, width: 0.75, alpha: 0.14, use_accent: false, use_white: true,  segs: &[(0.10, 0.36), (0.54, 0.78)] },
            ];
            let (acr, acg, acb, _) = hex_to_rgba(theme.accent, 1.0);
            cr.set_line_cap(gtk4::cairo::LineCap::Round);
            for (r_idx, line) in TRAILS.iter().enumerate() {
                let y_center = base_y + line.dy;
                if y_center < -amp || y_center > h + amp {
                    continue;
                }
                let (lr, lg, lb) = if line.use_white || (r_idx == 1 && theme.light) {
                    (1.0, 1.0, 1.0)
                } else if line.use_accent {
                    (acr, acg, acb)
                } else {
                    (gr, gg, gb)
                };
                let eff_alpha = line.alpha * (0.45 + 0.55 * rise_env);
                for &(u_start, u_end) in line.segs {
                    let seg_steps = ((steps as f64) * (u_end - u_start)).floor().max(12.0) as usize;
                    cr.new_path();
                    for i in 0..=seg_steps {
                        let u = u_start + (i as f64 / seg_steps as f64) * (u_end - u_start);
                        let x = u * w;
                        let w1 = (u * PI * (wave_cfg.freq + r_idx as f64 * 0.16)
                            + time_sec * (wave_cfg.speed * (1.0 - r_idx as f64 * 0.05))
                            + line.phase)
                            .sin()
                            * (amp * line.amp_mul);
                        let w2 = (u * PI * (wave_cfg.freq * 1.6)
                            - time_sec * (wave_cfg.speed * 0.7)
                            + line.phase * 0.7)
                            .cos()
                            * (amp * line.amp_mul * 0.32);
                        let y = y_center + w1 + w2;
                        if i == 0 {
                            cr.move_to(x, y);
                        } else {
                            cr.line_to(x, y);
                        }
                    }
                    let seg_grad =
                        gtk4::cairo::LinearGradient::new(u_start * w, y_center, u_end * w, y_center);
                    seg_grad.add_color_stop_rgba(0.0, lr, lg, lb, 0.0);
                    seg_grad.add_color_stop_rgba(0.18, lr, lg, lb, eff_alpha);
                    seg_grad.add_color_stop_rgba(0.82, lr, lg, lb, eff_alpha);
                    seg_grad.add_color_stop_rgba(1.0, lr, lg, lb, 0.0);
                    cr.set_line_width(line.width);
                    let _ = cr.set_source(&seg_grad);
                    let _ = cr.stroke();
                }
            }
        }
        let _ = cr.restore();
    }
}

/// Paint the dark obsidian radial backdrop matching `renderFrame()` in the draft HTML.
fn paint_obsidian_backdrop(cr: &gtk4::cairo::Context, w: f64, h: f64) {
    let rad = gtk4::cairo::RadialGradient::new(
        w * 0.5,
        h * 0.46,
        10.0,
        w * 0.5,
        h * 0.5,
        w.max(h) * 0.75,
    );
    let (r0, g0, b0, _) = hex_to_rgba("#101438", 1.0);
    let (r1, g1, b1, _) = hex_to_rgba("#070917", 1.0);
    let (r2, g2, b2, _) = hex_to_rgba("#04050c", 1.0);
    rad.add_color_stop_rgb(0.0, r0, g0, b0);
    rad.add_color_stop_rgb(0.55, r1, g1, b1);
    rad.add_color_stop_rgb(1.0, r2, g2, b2);
    let _ = cr.set_source(&rad);
    let _ = cr.paint();
}

/// Paint the settled landing theme vertical gradient (`c` -> `b` -> `a`) behind Stage 3 & Stage 4.
fn paint_settled_theme_backdrop(cr: &gtk4::cairo::Context, theme: BootThemeWave, h: f64) {
    let (ar, ag, ab, _) = hex_to_rgba(theme.a, 1.0);
    let (br, bg, bb, _) = hex_to_rgba(theme.b, 1.0);
    let (cr_c, cg_c, cb_c, _) = hex_to_rgba(theme.c, 1.0);
    let grad = gtk4::cairo::LinearGradient::new(0.0, 0.0, 0.0, h);
    grad.add_color_stop_rgb(0.0, cr_c, cg_c, cb_c);
    grad.add_color_stop_rgb(0.45, br, bg, bb);
    grad.add_color_stop_rgb(1.0, ar, ag, ab);
    let _ = cr.set_source(&grad);
    let _ = cr.paint();
}

fn parse_args() -> (LockMode, Option<String>) {
    let mut mode = LockMode::LockOnly;
    let mut theme_override = None;
    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--boot" => mode = LockMode::BootThenLock,
            "--lock" => mode = LockMode::LockOnly,
            "--preview-boot" => mode = LockMode::PreviewBootOnly,
            "--theme" => {
                if let Some(t) = args.next() {
                    theme_override = Some(t);
                }
            }
            "--help" | "-h" => {
                println!("Usage: juno-lock [--boot | --lock | --preview-boot] [--theme <key>]");
                std::process::exit(0);
            }
            _ => {}
        }
    }
    (mode, theme_override)
}

fn apply_css(theme_key: &str, compact: bool) {
    let css = generate_liquid_glass_css(theme_by_key(theme_key), compact);
    let provider = CssProvider::new();
    provider.load_from_string(&css);
    if let Some(display) = gtk4::gdk::Display::default() {
        gtk4::style_context_add_provider_for_display(
            &display,
            &provider,
            gtk4::STYLE_PROVIDER_PRIORITY_APPLICATION,
        );
    }
}

fn build_pearl_dots(container: &GtkBox, count: usize) {
    while let Some(child) = container.first_child() {
        container.remove(&child);
    }
    let filled = count.min(18);
    let slots = filled.clamp(6, 18);
    for i in 0..slots {
        let dot = GtkBox::new(Orientation::Horizontal, 0);
        dot.set_width_request(7);
        dot.set_height_request(7);
        if i < filled {
            dot.add_css_class("juno-lock-dot");
        } else {
            dot.add_css_class("juno-lock-dot-slot");
        }
        container.append(&dot);
    }
}

fn build_ui(app: &Application, mode: LockMode, theme_override: Option<String>) {
    let boot_cfg = BootConfig::load_or_default();
    let profile = HardwareProfile::load_or_default();
    let shell_cfg = ShellConfig::load_or_default().effective_for_profile(&profile);
    let is_compact = shell_cfg.is_compact();

    let landing_key = theme_override.unwrap_or_else(|| boot_cfg.boot.final_landing_theme.clone());
    let landing_theme = theme_by_key(&landing_key);
    let ordered_waves = Rc::new(ordered_boot_waves(landing_theme.key));
    let final_wave = *ordered_waves.last().unwrap_or(&BOOT_WAVES[0]);
    apply_css(landing_theme.key, is_compact);

    let window = ApplicationWindow::builder()
        .application(app)
        .title("Juno OS Lock")
        .decorated(false)
        .build();

    if gtk4_layer_shell::is_supported() {
        window.init_layer_shell();
        window.set_layer(Layer::Overlay);
        window.set_anchor(Edge::Top, true);
        window.set_anchor(Edge::Bottom, true);
        window.set_anchor(Edge::Left, true);
        window.set_anchor(Edge::Right, true);
        window.set_keyboard_mode(KeyboardMode::Exclusive);
    } else {
        window.fullscreen();
    }

    let root_overlay = Overlay::new();
    root_overlay.set_hexpand(true);
    root_overlay.set_vexpand(true);

    let show_boot_layer = matches!(mode, LockMode::BootThenLock | LockMode::PreviewBootOnly);
    let animate_boot = match mode {
        LockMode::PreviewBootOnly => true,
        LockMode::BootThenLock => boot_cfg.should_animate(is_compact),
        LockMode::LockOnly => false,
    };

    let timeline = Rc::new(BootTimeline::from_config(&boot_cfg));
    let elapsed_ms = Rc::new(Cell::new(0u64));
    let boot_done = Rc::new(Cell::new(!show_boot_layer));
    let unlock_sweep = Rc::new(Cell::new(0.0f64));
    let emblem_surface = Rc::new(render_clam_pearl_surface(240));
    let grain_tile = Rc::new(create_grain_tile_surface(160));

    let username = pam::current_username();
    let owner_display = {
        let configured = boot_cfg.boot.owner_display_name.trim();
        if configured.is_empty() {
            username.clone()
        } else {
            configured.to_string()
        }
    };

    // === CANVAS LAYER: 6.90s 4-Stage Boot Sequence + Grain + Unlock Wave Sweep ===
    let canvas = DrawingArea::new();
    canvas.set_hexpand(true);
    canvas.set_vexpand(true);

    let bg_elapsed = elapsed_ms.clone();
    let bg_cfg = boot_cfg.clone();
    let bg_waves = ordered_waves.clone();
    let bg_unlock = unlock_sweep.clone();
    let bg_done = boot_done.clone();
    let bg_emblem = emblem_surface.clone();
    let bg_grain = grain_tile.clone();
    let bg_owner = owner_display.clone();

    canvas.set_draw_func(move |_area, cr, width, height| {
        let w = width as f64;
        let h = height as f64;
        let t_ms = bg_elapsed.get() as f64;
        let time_sec = t_ms / 1000.0;
        let tension = tension_preset(&bg_cfg.boot.slingshot_tension);
        let wave_cfg = wave_preset(&bg_cfg.boot.wave_energy);

        // Celeron simplified static splash (only when boot animation disabled)
        if !animate_boot && !bg_done.get() {
            paint_obsidian_backdrop(cr, w, h);
            if let Some(surf) = bg_emblem.as_ref() {
                paint_clam_pearl_surface_scaled(cr, surf, w * 0.5, h * 0.45, 92.0, 1.0, 1.0, 1.0);
            }
            let (ir, ig, ib, _) = hex_to_rgba("#eef1ff", 0.94);
            cr.set_source_rgb(ir, ig, ib);
            cr.select_font_face(
                "Sans",
                gtk4::cairo::FontSlant::Normal,
                gtk4::cairo::FontWeight::Normal,
            );
            cr.set_font_size(24.0);
            if let Ok(ext) = cr.text_extents("J U N O") {
                cr.move_to(w * 0.5 - ext.width() * 0.5, h * 0.59);
                let _ = cr.show_text("J U N O");
            }
            if let Some(tile) = bg_grain.as_ref() {
                paint_grain_overlay(cr, tile, w, h, 0.045);
            }
            return;
        }

        // Settled Lock Screen backdrop (after Stage 4 or --lock mode)
        if bg_done.get() {
            paint_settled_theme_backdrop(cr, final_wave, h);
            if let Some(tile) = bg_grain.as_ref() {
                paint_grain_overlay(cr, tile, w, h, 0.045);
            }
            let sweep = bg_unlock.get();
            if sweep > 0.0 {
                draw_wave_curtain(
                    cr,
                    final_wave,
                    sweep,
                    sweep * 2.4,
                    wave_preset("calm"),
                    w,
                    h,
                    true,
                );
            }
            return;
        }

        // Active 6.90s Timeline (Exact constants from draft HTML)
        const T_APPEAR_END: f64 = 350.0;
        const T_PULL_END: f64 = 900.0;
        const T_LAUNCH_END: f64 = 1300.0;
        const T_WAVES_START: f64 = 1300.0;
        const T_WAVES_DUR: f64 = 3000.0;
        const T_TYPE_START: f64 = 4300.0;
        const T_TYPE_END: f64 = 6200.0;

        // 1. Base Obsidian Backdrop
        paint_obsidian_backdrop(cr, w, h);

        // 2. Stage 1 (0.00–1.30s): Clam & Pearl Slingshot Appear -> Pull-Back -> Launch & Dissolve
        if t_ms < T_LAUNCH_END {
            let (sx, sy, dy, logo_op, aura_op, aura_sc, ro_op, ro_sc, ri_op, ri_sc) =
                if t_ms < T_APPEAR_END {
                    let p = ease_out_cubic(t_ms / T_APPEAR_END);
                    let s = 0.84 + 0.16 * p;
                    (s, s, (1.0 - p) * 14.0, p, p * 0.48, 0.75 + 0.25 * p, 0.0, 1.0, 0.0, 1.0)
                } else if t_ms < T_PULL_END {
                    let raw = clamp01((t_ms - T_APPEAR_END) / (T_PULL_END - T_APPEAR_END));
                    let p = ease_in_out_cubic(raw);
                    let s = 1.0 - (1.0 - tension.min_scale) * p;
                    (
                        s * (1.0 + 0.08 * p),
                        s * (1.0 - 0.07 * p),
                        tension.pull_y * p,
                        1.0,
                        0.48 + 0.44 * p,
                        1.0 - 0.35 * p,
                        (raw * PI).sin() * 0.65,
                        1.55 - 0.88 * p,
                        (raw * PI).sin() * 0.55,
                        1.25 - 0.68 * p,
                    )
                } else {
                    let raw = clamp01((t_ms - T_PULL_END) / (T_LAUNCH_END - T_PULL_END));
                    let p = ease_out_quint(raw);
                    let s = tension.min_scale + (tension.launch_scale - tension.min_scale) * p;
                    let lo = if raw < 0.55 {
                        1.0
                    } else {
                        clamp01(1.0 - (raw - 0.55) / 0.45)
                    };
                    (
                        s * (1.0 - 0.05 * (p * PI).sin()),
                        s * (1.0 + 0.08 * (p * PI).sin()),
                        tension.pull_y + (tension.push_y - tension.pull_y) * p,
                        lo,
                        (1.0 - raw) * 0.95,
                        0.65 + 1.45 * p,
                        (1.0 - raw) * 0.85,
                        0.72 + raw * 2.25,
                        (1.0 - raw * 1.25).max(0.0) * 0.70,
                        0.62 + raw * 1.65,
                    )
                };

            let cx = w * 0.5;
            let cy = h * 0.5 + dy;

            // Soft radial pearl aura (#5a5fd6 -> #b6c0ff -> transparent)
            if aura_op > 0.005 {
                let r_aura = 74.0 * aura_sc;
                let aura = gtk4::cairo::RadialGradient::new(cx, cy, 4.0, cx, cy, r_aura);
                aura.add_color_stop_rgba(0.0, 90.0 / 255.0, 95.0 / 255.0, 214.0 / 255.0, 0.56 * aura_op);
                aura.add_color_stop_rgba(0.44, 182.0 / 255.0, 192.0 / 255.0, 1.0, 0.16 * aura_op);
                aura.add_color_stop_rgba(0.76, 182.0 / 255.0, 192.0 / 255.0, 1.0, 0.0);
                let _ = cr.set_source(&aura);
                cr.arc(cx, cy, r_aura, 0.0, std::f64::consts::TAU);
                let _ = cr.fill();
            }

            // Concentric tension hairline rings
            if ro_op > 0.005 {
                cr.set_line_width(0.9);
                cr.set_source_rgba(182.0 / 255.0, 192.0 / 255.0, 1.0, 0.52 * ro_op);
                cr.arc(cx, cy, 78.0 * ro_sc, 0.0, std::f64::consts::TAU);
                let _ = cr.stroke();
            }
            if ri_op > 0.005 {
                cr.set_line_width(0.9);
                cr.set_source_rgba(90.0 / 255.0, 95.0 / 255.0, 214.0 / 255.0, 0.68 * ri_op);
                cr.arc(cx, cy, 60.0 * ri_sc, 0.0, std::f64::consts::TAU);
                let _ = cr.stroke();
            }

            // Authentic Cool Ambient Clam & Pearl vector SVG
            if logo_op > 0.005 {
                if let Some(surf) = bg_emblem.as_ref() {
                    paint_clam_pearl_surface_scaled(cr, surf, cx, cy, 96.0, sx, sy, logo_op);
                }
            }
        }

        // 3. Stage 2 (1.30–4.30s, exact 3.00s): Uncluttered 10-Theme Liquid Wave Cascade
        // STRICT RULE: zero logo, wordmark, theme pill, or progress bar on screen.
        if t_ms >= T_WAVES_START {
            let rel = t_ms - T_WAVES_START;
            let step_ms = T_WAVES_DUR / bg_waves.len() as f64; // 300ms per theme
            let rise_dur_ms = step_ms * 1.85;

            let mut last_full_idx: isize = -1;
            for i in 0..bg_waves.len() {
                let p = (rel - i as f64 * step_ms) / rise_dur_ms;
                if p >= 1.0 {
                    last_full_idx = i as isize;
                }
            }
            let start_draw = last_full_idx.max(0) as usize;
            for i in start_draw..bg_waves.len() {
                let p = (rel - i as f64 * step_ms) / rise_dur_ms;
                if p > 0.0 {
                    draw_wave_curtain(
                        cr,
                        bg_waves[i],
                        p.min(1.0),
                        time_sec + i as f64 * 0.42,
                        wave_cfg,
                        w,
                        h,
                        bg_cfg.stages.wave_cascade_trailing_lines,
                    );
                }
            }
        }

        // Subtle film grain over waves (matches .grain-layer opacity: 0.04)
        if let Some(tile) = bg_grain.as_ref() {
            paint_grain_overlay(cr, tile, w, h, 0.045);
        }

        // 4. Stage 3 (4.30–6.20s): Centered Typing "Welcome" -> "To" -> "JUNO" -> [Owner Name]
        if (T_TYPE_START..T_TYPE_END).contains(&t_ms) {
            let slots: [(&str, f64, f64, bool); 4] = [
                ("Welcome", 4300.0, 4780.0, false),
                ("To",      4780.0, 5140.0, false),
                ("JUNO",    5140.0, 5640.0, true),
                (bg_owner.as_str(), 5640.0, 6200.0, false),
            ];
            let (word, start_t, end_t, is_brand) = slots
                .iter()
                .copied()
                .find(|&(_, s, e, _)| t_ms >= s && t_ms < e)
                .unwrap_or(slots[3]);

            let dur = end_t - start_t;
            let local = t_ms - start_t;
            let type_frac = clamp01(local / (dur * 0.52));
            let total_chars = word.chars().count().max(1);
            let chars = ((type_frac * total_chars as f64).ceil() as usize).clamp(1, total_chars);
            let shown_raw: String = word.chars().take(chars).collect();
            let shown = if is_brand {
                // Wide-tracked JUNO brand wordmark matching .typing-line.is-brand
                shown_raw
                    .chars()
                    .map(|c| c.to_string())
                    .collect::<Vec<_>>()
                    .join("  ")
            } else {
                shown_raw
            };

            let op = if local < 70.0 {
                local / 70.0
            } else if end_t >= 6200.0 && local > dur - 180.0 {
                clamp01((dur - local) / 180.0)
            } else if local > dur - 65.0 {
                clamp01((dur - local) / 65.0)
            } else {
                1.0
            };

            let (tr, tg, tb) = if final_wave.light {
                (16.0 / 255.0, 32.0 / 255.0, 51.0 / 255.0)
            } else {
                (238.0 / 255.0, 241.0 / 255.0, 1.0)
            };

            cr.select_font_face(
                "Sans",
                gtk4::cairo::FontSlant::Normal,
                if is_brand {
                    gtk4::cairo::FontWeight::Bold
                } else {
                    gtk4::cairo::FontWeight::Normal
                },
            );
            let font_sz = (w * 0.042).clamp(28.0, 46.0);
            cr.set_font_size(font_sz);

            if let Ok(ext) = cr.text_extents(&shown) {
                let cursor_gap = 8.0;
                let total_w = ext.width() + cursor_gap + 2.0;
                let x0 = w * 0.5 - total_w * 0.5;
                let y0 = h * 0.5 + ext.height() * 0.34;

                // Soft text shadow matching draft HTML
                if final_wave.light {
                    cr.set_source_rgba(1.0, 1.0, 1.0, 0.45 * op);
                } else {
                    cr.set_source_rgba(6.0 / 255.0, 8.0 / 255.0, 20.0 / 255.0, 0.45 * op);
                }
                cr.move_to(x0, y0 + 2.0);
                let _ = cr.show_text(&shown);

                cr.set_source_rgba(tr, tg, tb, op);
                cr.move_to(x0, y0);
                let _ = cr.show_text(&shown);

                // Blinking hairline typing cursor
                let blink = if ((t_ms / 360.0) as u64) % 2 == 0 {
                    0.95
                } else {
                    0.18
                };
                let (cr_g, cg_g, cb_g, _) = hex_to_rgba(final_wave.glow, 1.0);
                cr.set_source_rgba(cr_g, cg_g, cb_g, blink * op);
                cr.rectangle(
                    x0 + ext.width() + cursor_gap,
                    h * 0.5 - font_sz * 0.48,
                    2.0,
                    font_sz * 0.96,
                );
                let _ = cr.fill();
            }
        }
    });

    root_overlay.set_child(Some(&canvas));

    // === STAGE 4: SMOKED-GLASS PASSWORD SCREEN (Airy scrim, zero boxy card, zero cyan glow) ===
    let lock_scrim = GtkBox::new(Orientation::Vertical, 0);
    lock_scrim.add_css_class("juno-lock-scrim");
    lock_scrim.set_hexpand(true);
    lock_scrim.set_vexpand(true);
    lock_scrim.set_halign(Align::Fill);
    lock_scrim.set_valign(Align::Fill);
    lock_scrim.set_visible(!show_boot_layer);
    lock_scrim.set_opacity(if show_boot_layer { 0.0 } else { 1.0 });

    let top_sp = GtkBox::new(Orientation::Vertical, 0);
    top_sp.set_vexpand(true);
    lock_scrim.append(&top_sp);

    let lock_col = GtkBox::new(Orientation::Vertical, 16);
    lock_col.set_halign(Align::Center);
    lock_col.set_valign(Align::Center);
    lock_col.set_margin_bottom(48);

    // 1. Circular 54x54 smoked-glass emblem badge with real Cool Ambient Clam & Pearl SVG
    let emblem_badge = GtkBox::new(Orientation::Vertical, 0);
    emblem_badge.add_css_class("juno-lock-emblem");
    emblem_badge.set_halign(Align::Center);
    emblem_badge.set_valign(Align::Center);
    let emblem_img = clam_pearl_image(30);
    emblem_img.set_halign(Align::Center);
    emblem_img.set_valign(Align::Center);
    emblem_img.set_vexpand(true);
    emblem_badge.append(&emblem_img);
    lock_col.append(&emblem_badge);

    // 2. Centered Mond Clock + Owner Name
    let clock_box = GtkBox::new(Orientation::Vertical, 4);
    clock_box.set_halign(Align::Center);

    let weekday_label = Label::new(Some(&Local::now().format("%A").to_string().to_uppercase()));
    weekday_label.add_css_class("juno-lock-weekday");
    clock_box.append(&weekday_label);

    let clock_label = Label::new(Some(&Local::now().format("%H:%M").to_string()));
    clock_label.add_css_class("juno-lock-time");
    clock_box.append(&clock_label);

    let owner_label = Label::new(Some(&owner_display.to_uppercase()));
    owner_label.add_css_class("juno-lock-owner");
    owner_label.set_margin_top(2);
    clock_box.append(&owner_label);
    lock_col.append(&clock_box);

    // 3. Sleek 306px smoked-glass passphrase pill + circular #5a5fd6 submit arrow
    let pill_box = GtkBox::new(Orientation::Horizontal, 8);
    pill_box.add_css_class("juno-lock-pill");
    pill_box.set_width_request(306);
    pill_box.set_halign(Align::Center);

    let entry = PasswordEntry::builder()
        .placeholder_text("Enter passphrase to unlock")
        .show_peek_icon(false)
        .hexpand(true)
        .build();
    entry.add_css_class("juno-lock-entry");
    pill_box.append(&entry);

    let unlock_btn = Button::with_label("→");
    unlock_btn.add_css_class("juno-lock-submit");
    unlock_btn.set_valign(Align::Center);
    pill_box.append(&unlock_btn);
    lock_col.append(&pill_box);

    // 4. Compact pearl-dot passphrase counter + understated status hint
    let pearl_row = GtkBox::new(Orientation::Horizontal, 6);
    pearl_row.set_halign(Align::Center);
    build_pearl_dots(&pearl_row, 0);
    lock_col.append(&pearl_row);

    let status_label = Label::new(Some("Press Enter to unlock"));
    status_label.add_css_class("juno-lock-hint");
    lock_col.append(&status_label);

    lock_scrim.append(&lock_col);

    let bot_sp = GtkBox::new(Orientation::Vertical, 0);
    bot_sp.set_vexpand(true);
    lock_scrim.append(&bot_sp);

    // Bottom-right minimal 1.25px monochrome Restart & Power Off controls with inline 2-step confirm
    let icon_stroke = if final_wave.light { "#102033" } else { "#eef1ff" };
    let power_dock = GtkBox::new(Orientation::Horizontal, 6);
    power_dock.set_halign(Align::End);
    power_dock.set_valign(Align::End);
    power_dock.set_margin_end(24);
    power_dock.set_margin_bottom(22);

    let power_icons = GtkBox::new(Orientation::Horizontal, 4);
    let restart_btn = Button::new();
    restart_btn.set_child(Some(&icon_image(IconKind::Restart, icon_stroke, 16)));
    restart_btn.set_tooltip_text(Some("Restart"));
    restart_btn.add_css_class("juno-lock-power-btn");
    power_icons.append(&restart_btn);

    let poweroff_btn = Button::new();
    poweroff_btn.set_child(Some(&icon_image(IconKind::Power, icon_stroke, 16)));
    poweroff_btn.set_tooltip_text(Some("Power Off"));
    poweroff_btn.add_css_class("juno-lock-power-btn");
    power_icons.append(&poweroff_btn);
    power_dock.append(&power_icons);

    let power_confirm = GtkBox::new(Orientation::Horizontal, 8);
    power_confirm.add_css_class("juno-lock-power-confirm");
    power_confirm.set_visible(false);
    let power_prompt = Label::new(Some("Restart now?"));
    power_prompt.add_css_class("juno-lock-power-prompt");
    power_confirm.append(&power_prompt);
    let power_cancel_btn = Button::with_label("Cancel");
    power_cancel_btn.add_css_class("juno-lock-power-cancel");
    power_confirm.append(&power_cancel_btn);
    let power_ok_btn = Button::with_label("Restart");
    power_ok_btn.add_css_class("juno-lock-power-ok");
    power_confirm.append(&power_ok_btn);
    power_dock.append(&power_confirm);

    lock_scrim.append(&power_dock);

    let pending_power: Rc<Cell<Option<PowerAction>>> = Rc::new(Cell::new(None));
    let cancel_power_confirm = {
        let pending = pending_power.clone();
        let icons = power_icons.clone();
        let confirm = power_confirm.clone();
        let entry_ref = entry.clone();
        Rc::new(move || {
            pending.set(None);
            confirm.set_visible(false);
            icons.set_visible(true);
            let _ = entry_ref.grab_focus();
        })
    };

    let open_power_confirm = {
        let pending = pending_power.clone();
        let icons = power_icons.clone();
        let confirm = power_confirm.clone();
        let prompt = power_prompt.clone();
        let ok_btn = power_ok_btn.clone();
        let cancel_btn = power_cancel_btn.clone();
        Rc::new(move |action: PowerAction| {
            if mode == LockMode::PreviewBootOnly {
                return;
            }
            pending.set(Some(action));
            prompt.set_text(action.prompt());
            ok_btn.set_label(action.confirm_label());
            ok_btn.set_sensitive(true);
            cancel_btn.set_sensitive(true);
            icons.set_visible(false);
            confirm.set_visible(true);
            let _ = cancel_btn.grab_focus();
        })
    };

    {
        let open = open_power_confirm.clone();
        restart_btn.connect_clicked(move |_| open(PowerAction::Reboot));
    }
    {
        let open = open_power_confirm.clone();
        poweroff_btn.connect_clicked(move |_| open(PowerAction::PowerOff));
    }
    {
        let cancel = cancel_power_confirm.clone();
        power_cancel_btn.connect_clicked(move |_| cancel());
    }
    {
        let pending = pending_power.clone();
        let prompt = power_prompt.clone();
        let ok_btn = power_ok_btn.clone();
        let cancel_btn = power_cancel_btn.clone();
        let status = status_label.clone();
        let cancel = cancel_power_confirm.clone();
        power_ok_btn.connect_clicked(move |_| {
            let Some(action) = pending.get() else {
                return;
            };
            ok_btn.set_sensitive(false);
            cancel_btn.set_sensitive(false);
            prompt.set_text(action.progress_label());
            // Execute allowlisted systemctl directly without unlocking or closing lock screen
            if let Err(err) = execute_power_action(action) {
                status.set_text(&err);
                cancel();
            }
        });
    }

    // Esc cancels any open power confirmation while keeping KeyboardMode::Exclusive lock intact
    {
        let key_ctrl = EventControllerKey::new();
        key_ctrl.set_propagation_phase(PropagationPhase::Capture);
        let pending = pending_power.clone();
        let cancel = cancel_power_confirm.clone();
        key_ctrl.connect_key_pressed(move |_, keyval, _, _| {
            if keyval == gtk4::gdk::Key::Escape {
                if pending.get().is_some() {
                    cancel();
                }
                return glib::Propagation::Stop;
            }
            glib::Propagation::Proceed
        });
        window.add_controller(key_ctrl);
    }

    root_overlay.add_overlay(&lock_scrim);
    window.set_child(Some(&root_overlay));

    // Live pearl-dot updates + subtle typing rim pulse
    {
        let dots_ref = pearl_row.clone();
        let pill_ref = pill_box.clone();
        entry.connect_changed(move |e| {
            let len = e.text().chars().count();
            build_pearl_dots(&dots_ref, len);
            pill_ref.remove_css_class("juno-lock-pill-error");
            if len > 0 {
                pill_ref.add_css_class("juno-lock-pill-typing");
            } else {
                pill_ref.remove_css_class("juno-lock-pill-typing");
            }
        });
    }

    // Shared PAM unlock handler (real Linux PAM only, zero hardcoded passwords)
    let attempt_unlock = {
        let entry = entry.clone();
        let status_label = status_label.clone();
        let lock_scrim = lock_scrim.clone();
        let pill_box = pill_box.clone();
        let canvas = canvas.clone();
        let window = window.clone();
        let unlock_sweep = unlock_sweep.clone();
        let username = username.clone();

        Rc::new(move || {
            let pw = entry.text().to_string();
            match pam::verify_passphrase(&username, &pw) {
                Ok(()) => {
                    entry.set_text("");
                    pill_box.remove_css_class("juno-lock-pill-error");
                    status_label.set_text("Unlocking Juno OS…");
                    let sw = unlock_sweep.clone();
                    let cv = canvas.clone();
                    let win = window.clone();
                    let sc = lock_scrim.clone();
                    let start = Instant::now();
                    glib::timeout_add_local(Duration::from_millis(16), move || {
                        let p = (start.elapsed().as_millis() as f64 / 420.0).min(1.0);
                        sw.set(p);
                        sc.set_opacity((1.0 - p * 1.4).max(0.0));
                        cv.queue_draw();
                        if p >= 1.0 {
                            win.close();
                            glib::ControlFlow::Break
                        } else {
                            glib::ControlFlow::Continue
                        }
                    });
                }
                Err(msg) => {
                    entry.set_text("");
                    pill_box.remove_css_class("juno-lock-pill-typing");
                    pill_box.add_css_class("juno-lock-pill-error");
                    status_label.set_text(&msg);
                    if !is_compact && boot_cfg.lock_screen.invalid_tremor_shimmer {
                        let pb = pill_box.clone();
                        let start = Instant::now();
                        glib::timeout_add_local(Duration::from_millis(16), move || {
                            let p = (start.elapsed().as_millis() as f64 / 360.0).min(1.0);
                            let offset = ((p * 6.0 * PI).sin() * (1.0 - p) * 8.0) as i32;
                            pb.set_margin_start(offset.max(0));
                            pb.set_margin_end((-offset).max(0));
                            if p >= 1.0 {
                                pb.set_margin_start(0);
                                pb.set_margin_end(0);
                                glib::ControlFlow::Break
                            } else {
                                glib::ControlFlow::Continue
                            }
                        });
                    }
                }
            }
        })
    };

    let au1 = attempt_unlock.clone();
    unlock_btn.connect_clicked(move |_| au1());
    let au2 = attempt_unlock.clone();
    entry.connect_activate(move |_| au2());

    // Live clock & weekday update
    {
        let clk = clock_label.clone();
        let wdl = weekday_label.clone();
        glib::timeout_add_seconds_local(15, move || {
            let now = Local::now();
            wdl.set_text(&now.format("%A").to_string().to_uppercase());
            clk.set_text(&now.format("%H:%M").to_string());
            glib::ControlFlow::Continue
        });
    }

    // Boot animation timer (6.90s exact timeline, or 1.2s static splash on Celeron)
    if show_boot_layer {
        let start = Instant::now();
        let total = if animate_boot {
            timeline.total_ms
        } else {
            1200
        };
        let cv = canvas.clone();
        let ls = lock_scrim.clone();
        let win = window.clone();
        let el = elapsed_ms.clone();
        let bd = boot_done.clone();
        let tl = timeline.clone();
        let entry_focus = entry.clone();

        glib::timeout_add_local(Duration::from_millis(16), move || {
            let ms = start.elapsed().as_millis() as u64;
            el.set(ms);
            cv.queue_draw();

            if animate_boot && ms >= tl.greeting_end && mode != LockMode::PreviewBootOnly {
                let fade = ease_out_cubic(
                    (ms - tl.greeting_end) as f64
                        / (tl.total_ms - tl.greeting_end).max(1) as f64,
                );
                ls.set_visible(true);
                ls.set_opacity(fade);
            }

            if ms >= total {
                bd.set(true);
                if mode == LockMode::PreviewBootOnly {
                    win.close();
                } else {
                    ls.set_visible(true);
                    ls.set_opacity(1.0);
                    let _ = entry_focus.grab_focus();
                }
                cv.queue_draw();
                return glib::ControlFlow::Break;
            }
            glib::ControlFlow::Continue
        });
    } else {
        let _ = entry.grab_focus();
    }

    window.present();
}

fn main() {
    let (mode, theme_override) = parse_args();
    let app = Application::builder()
        .application_id("org.junoos.lock")
        .build();
    let theme_cell = RefCell::new(theme_override);
    app.connect_activate(move |a| {
        build_ui(a, mode, theme_cell.borrow().clone());
    });
    let _ = app.run_with_args::<&str>(&[]);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn power_actions_use_exact_allowlisted_systemctl_argv() {
        assert_eq!(PowerAction::Reboot.argv(), ["systemctl", "reboot"]);
        assert_eq!(PowerAction::PowerOff.argv(), ["systemctl", "poweroff"]);
        assert_eq!(PowerAction::Reboot.prompt(), "Restart now?");
        assert_eq!(PowerAction::PowerOff.prompt(), "Power off now?");
    }
}
