//! Juno OS 1.0 — Native `wlr-layer-shell` Background Wallpaper, 10-Theme Ambient Engine & Grain.
//!
//! Faithfully ports the atmospheric aesthetics of read-only `vendor/juno_v2`
//! (`ambientEngine.ts`, `themes.ts`, and `app.css` `.space-cosmos` / `#auroraLayer` / `#wavesLayer` / `#grainLayer`):
//! - Per-theme animated ambient effects across all 10 official Juno themes:
//!   * `cool` / `mirage`: drifting twinkling starfield (`stars`)
//!   * `paris`: slanted translucent rainfall (`rain`)
//!   * `cherry`: swaying rotating sakura petals (`petals`)
//!   * `lantern`: rising warm glowing paper lanterns (`lanterns`)
//!   * `warm` / `far` / `sill`: sweeping soft aurora ribbons (`aurora`)
//!   * `paul` / `golden`: layered counter-drifting ocean/golden waves (`waves`)
//! - Lightweight cached procedural film/glass grain tile (`create_grain_tile_surface`).
//! - Runs at ~30 FPS (`33ms`) when `full_victus` is active (including live preview in VirtualBox);
//!   automatically drops to a crisp static zero-motion backdrop on `celeron_compact`.
//! - Live-switches ambient animation, palette, and grain when `shell.toml` or Juno v2 changes theme.

use chrono::Local;
use gtk4::glib;
use gtk4::prelude::*;
use gtk4::{
    Align, Application, ApplicationWindow, Box as GtkBox, ContentFit, DrawingArea, Label,
    MediaFile, Orientation, Overlay, Picture,
};
use gtk4_layer_shell::{Edge, KeyboardMode, Layer, LayerShell};
use juno_config::{expand_tilde, ShellConfig};
use juno_theme::{
    create_grain_tile_surface, hex_to_rgba, paint_grain_overlay, theme_by_key, ThemeSpec,
};
use std::cell::RefCell;
use std::f64::consts::{PI, TAU};
use std::rc::Rc;
use std::time::{Duration, Instant};

#[derive(Debug, Clone)]
struct AmbientItem {
    x: f64,     // normalized 0..1
    y: f64,     // normalized 0..1
    vx: f64,    // normalized units / sec
    vy: f64,    // normalized units / sec
    size: f64,  // px (radius or petal rx or rain len)
    size2: f64, // px (petal ry or sway amplitude)
    rot: f64,   // radians
    vrot: f64,  // radians / sec
    phase: f64,
    alpha: f64,
    alt_color: bool,
}

struct AmbientState {
    mode: &'static str,
    items: Vec<AmbientItem>,
    seed: u64,
}

impl AmbientState {
    fn new(mode: &'static str) -> Self {
        let mut s = Self {
            mode,
            items: Vec::new(),
            seed: 0x9E37_79B9_7F4A_7C15,
        };
        s.reseed(mode);
        s
    }

    fn next_f64(&mut self) -> f64 {
        // Deterministic xorshift64*
        let mut x = self.seed;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.seed = x;
        let bits = (x.wrapping_mul(0x2545_F491_4F6C_DD1D)) >> 11;
        (bits as f64) * (1.0 / ((1u64 << 53) as f64))
    }

    fn reseed(&mut self, mode: &'static str) {
        self.mode = mode;
        let mut items = Vec::new();
        match mode {
            "stars" => {
                for i in 0..88 {
                    let x = self.next_f64();
                    let y = self.next_f64();
                    let r = 0.45 + self.next_f64() * 1.45;
                    let vy = -(0.005 + self.next_f64() * 0.016);
                    let ph = self.next_f64() * TAU;
                    let alpha = 0.25 + self.next_f64() * 0.55;
                    items.push(AmbientItem {
                        x,
                        y,
                        vx: 0.0,
                        vy,
                        size: r,
                        size2: 0.0,
                        rot: 0.0,
                        vrot: 0.0,
                        phase: ph,
                        alpha,
                        alt_color: i % 5 == 0,
                    });
                }
            }
            "rain" => {
                for _ in 0..82 {
                    let x = self.next_f64();
                    let y = self.next_f64();
                    let len = 16.0 + self.next_f64() * 22.0;
                    let vx = -(0.045 + self.next_f64() * 0.03);
                    let vy = 0.44 + self.next_f64() * 0.34;
                    let alpha = 0.14 + self.next_f64() * 0.22;
                    let phase = self.next_f64() * TAU;
                    items.push(AmbientItem {
                        x,
                        y,
                        vx,
                        vy,
                        size: len,
                        size2: 0.0,
                        rot: 0.0,
                        vrot: 0.0,
                        phase,
                        alpha,
                        alt_color: false,
                    });
                }
            }
            "petals" => {
                for i in 0..30 {
                    let x = self.next_f64();
                    let y = self.next_f64();
                    let rx = 4.2 + self.next_f64() * 3.6;
                    let ry = 2.2 + self.next_f64() * 2.0;
                    let vx = -(0.014 + self.next_f64() * 0.020);
                    let vy = 0.022 + self.next_f64() * 0.028;
                    let rot = self.next_f64() * TAU;
                    let vrot = (self.next_f64() - 0.5) * 1.1;
                    let phase = self.next_f64() * TAU;
                    let alpha = 0.34 + self.next_f64() * 0.18;
                    items.push(AmbientItem {
                        x,
                        y,
                        vx,
                        vy,
                        size: rx,
                        size2: ry,
                        rot,
                        vrot,
                        phase,
                        alpha,
                        alt_color: i % 3 == 0,
                    });
                }
            }
            "lanterns" => {
                for _ in 0..28 {
                    let x = self.next_f64();
                    let y = self.next_f64();
                    let r = 2.4 + self.next_f64() * 4.6;
                    let vy = -(0.014 + self.next_f64() * 0.026);
                    let sway = 8.0 + self.next_f64() * 14.0;
                    let phase = self.next_f64() * TAU;
                    items.push(AmbientItem {
                        x,
                        y,
                        vx: 0.0,
                        vy,
                        size: r,
                        size2: sway,
                        rot: 0.0,
                        vrot: 0.0,
                        phase,
                        alpha: 0.72,
                        alt_color: false,
                    });
                }
            }
            "aurora" | "waves" => {
                // Subtle floating atmospheric depth motes complementing aurora ribbons / wave curtains
                for i in 0..28 {
                    let x = self.next_f64();
                    let y = self.next_f64();
                    let r = 0.7 + self.next_f64() * 1.3;
                    let vy = -(0.004 + self.next_f64() * 0.010);
                    let vx = (self.next_f64() - 0.5) * 0.006;
                    let phase = self.next_f64() * TAU;
                    let alpha = 0.22 + self.next_f64() * 0.34;
                    items.push(AmbientItem {
                        x,
                        y,
                        vx,
                        vy,
                        size: r,
                        size2: 0.0,
                        rot: 0.0,
                        vrot: 0.0,
                        phase,
                        alpha,
                        alt_color: i % 2 == 0,
                    });
                }
            }
            _ => {}
        }
        self.items = items;
    }

    fn step(&mut self, dt: f64, elapsed: f64) {
        let mode = self.mode;
        for it in &mut self.items {
            match mode {
                "stars" | "aurora" | "waves" => {
                    it.x += it.vx * dt;
                    it.y += it.vy * dt;
                    if it.y < -0.02 {
                        it.y = 1.02;
                    }
                    if it.x < -0.02 {
                        it.x = 1.02;
                    } else if it.x > 1.02 {
                        it.x = -0.02;
                    }
                }
                "rain" => {
                    it.x += it.vx * dt;
                    it.y += it.vy * dt;
                    if it.y > 1.04 {
                        it.y = -0.04;
                        it.x = (it.x + 1.37).fract();
                    }
                    if it.x < -0.04 {
                        it.x += 1.08;
                    }
                }
                "petals" => {
                    it.x += (it.vx + (elapsed * 0.9 + it.phase).sin() * 0.012) * dt;
                    it.y += it.vy * dt;
                    it.rot += it.vrot * dt;
                    if it.y > 1.04 {
                        it.y = -0.03;
                    }
                    if it.x < -0.04 {
                        it.x = 1.04;
                    }
                }
                "lanterns" => {
                    it.y += it.vy * dt;
                    if it.y < -0.05 {
                        it.y = 1.05;
                    }
                }
                _ => {}
            }
        }
    }
}

fn resolve_bg_mode(cfg: &ShellConfig, theme: &ThemeSpec) -> &'static str {
    if cfg.is_compact() {
        return "off";
    }
    match cfg.appearance.background_motion.trim().to_ascii_lowercase().as_str() {
        "off" => "off",
        "stars" => "stars",
        "rain" => "rain",
        "petals" => "petals",
        "lanterns" => "lanterns",
        "aurora" => "aurora",
        "waves" => "waves",
        _ => theme.bg_mode,
    }
}

fn resolve_grain_opacity(cfg: &ShellConfig, theme: &ThemeSpec) -> f64 {
    if cfg.is_compact() {
        return 0.0;
    }
    match cfg.appearance.film_grain.trim().to_ascii_lowercase().as_str() {
        "off" => 0.0,
        "on" => (theme.grain * 0.65).clamp(0.11, 0.22),
        _ => {
            // "auto": subtle tactile Liquid Glass grain everywhere + richer film grain on grain themes
            if theme.grain > 0.0 {
                (theme.grain * 0.68).clamp(0.09, 0.20)
            } else {
                0.048
            }
        }
    }
}

fn draw_aurora_ribbons(cr: &gtk4::cairo::Context, theme: &ThemeSpec, w: f64, h: f64, t: f64) {
    let bands = [
        (theme.b1, 0.24, 0.22, 0.44, 0.16, 0.30, 0.22, 0.0),
        (theme.b2, 0.76, 0.48, 0.48, 0.18, 0.28, 0.18, 2.1),
        (theme.b3, 0.44, 0.84, 0.42, 0.15, 0.24, 0.15, 4.2),
    ];
    for (hex, bx, by, rx_f, ry_f, alpha, speed, ph) in bands {
        let (r, g, b, _) = hex_to_rgba(hex, 1.0);
        let cx = w * (bx + 0.09 * (t * speed + ph).sin());
        let cy = h * (by + 0.06 * (t * (speed * 0.8) + ph).cos());
        let rx = w.max(h) * rx_f;
        let ry = w.max(h) * ry_f;
        let eff_a = if theme.is_light { alpha * 0.62 } else { alpha };

        let _ = cr.save();
        cr.translate(cx, cy);
        cr.rotate(0.14 * (t * 0.12 + ph).sin());
        cr.scale(1.0, (ry / rx).max(0.2));
        let rad = gtk4::cairo::RadialGradient::new(0.0, 0.0, 4.0, 0.0, 0.0, rx);
        rad.add_color_stop_rgba(0.0, r, g, b, eff_a);
        rad.add_color_stop_rgba(0.55, r, g, b, eff_a * 0.42);
        rad.add_color_stop_rgba(1.0, r, g, b, 0.0);
        let _ = cr.set_source(&rad);
        cr.arc(0.0, 0.0, rx, 0.0, TAU);
        let _ = cr.fill();
        let _ = cr.restore();
    }
}

fn draw_drifting_waves(cr: &gtk4::cairo::Context, theme: &ThemeSpec, w: f64, h: f64, t: f64) {
    let layers = [
        (theme.glow,   0.78, 22.0, 2.2,  0.42, 0.24),
        (theme.brand,  0.84, 17.0, 2.8, -0.58, 0.22),
        (theme.accent, 0.90, 12.0, 3.4,  0.76, 0.14),
        (theme.bg,     0.95,  8.0, 2.6, -0.45, 0.42),
    ];
    let steps = 48usize;
    let dx = w / steps as f64;
    for (hex, y_frac, amp, freq, speed, alpha) in layers {
        let (r, g, b, _) = hex_to_rgba(hex, 1.0);
        let y_base = h * y_frac;
        cr.new_path();
        cr.move_to(0.0, h);
        for i in 0..=steps {
            let x = i as f64 * dx;
            let u = i as f64 / steps as f64;
            let y = y_base
                + (u * freq * PI + t * speed).sin() * amp
                + (u * (freq * 1.8) * PI - t * speed * 0.7).cos() * (amp * 0.35);
            cr.line_to(x, y);
        }
        cr.line_to(w, h);
        cr.close_path();
        cr.set_source_rgba(r, g, b, alpha);
        let _ = cr.fill();
    }
}

pub struct WallpaperSurface {
    _win: ApplicationWindow,
    canvas: DrawingArea,
    media_slot: GtkBox,
    mond_box: GtkBox,
    cfg: Rc<RefCell<ShellConfig>>,
    ambient: Rc<RefCell<AmbientState>>,
}

impl WallpaperSurface {
    pub fn new(app: &Application, initial_cfg: ShellConfig) -> Self {
        let init_theme = theme_by_key(&initial_cfg.appearance.theme);
        let init_mode = resolve_bg_mode(&initial_cfg, init_theme);
        let cfg = Rc::new(RefCell::new(initial_cfg));
        let ambient = Rc::new(RefCell::new(AmbientState::new(init_mode)));
        let grain_tile = Rc::new(create_grain_tile_surface(160));
        let start_time = Instant::now();

        let win = ApplicationWindow::builder()
            .application(app)
            .title("Juno Wallpaper")
            .decorated(false)
            .build();

        if gtk4_layer_shell::is_supported() {
            win.init_layer_shell();
            win.set_layer(Layer::Background);
            win.set_anchor(Edge::Top, true);
            win.set_anchor(Edge::Bottom, true);
            win.set_anchor(Edge::Left, true);
            win.set_anchor(Edge::Right, true);
            win.set_keyboard_mode(KeyboardMode::None);
            win.set_exclusive_zone(-1);
        }

        let overlay = Overlay::new();
        overlay.set_hexpand(true);
        overlay.set_vexpand(true);

        // 1. Atmospheric theme backdrop + 10-theme ambient animations + cached film/glass grain
        let canvas = DrawingArea::new();
        canvas.set_hexpand(true);
        canvas.set_vexpand(true);
        {
            let cfg_draw = cfg.clone();
            let amb_draw = ambient.clone();
            let grain_draw = grain_tile.clone();
            canvas.set_draw_func(move |_, cr, width, height| {
                let w = width as f64;
                let h = height as f64;
                let cfg_snap = cfg_draw.borrow();
                let theme = theme_by_key(&cfg_snap.appearance.theme);
                let bg_mode = resolve_bg_mode(&cfg_snap, theme);
                let animated = bg_mode != "off";
                let elapsed = if animated {
                    start_time.elapsed().as_secs_f64()
                } else {
                    0.0
                };

                // Base gradient matching Juno v2 .space-cosmos
                let (bg_r, bg_g, bg_b, _) = hex_to_rgba(theme.bg, 1.0);
                let (pn_r, pn_g, pn_b, _) = hex_to_rgba(theme.panel, 1.0);
                let base_grad = gtk4::cairo::LinearGradient::new(0.0, 0.0, w, h);
                base_grad.add_color_stop_rgb(0.0, bg_r, bg_g, bg_b);
                base_grad.add_color_stop_rgb(0.55, pn_r, pn_g, pn_b);
                base_grad.add_color_stop_rgb(1.0, bg_r, bg_g, bg_b);
                let _ = cr.set_source(&base_grad);
                let _ = cr.paint();

                // Gently drifting radial atmospheric glows (static on Celeron Compact)
                let drift1_x = if animated { 0.05 * (elapsed * 0.19).sin() } else { 0.0 };
                let drift1_y = if animated { 0.04 * (elapsed * 0.15).cos() } else { 0.0 };
                let drift2_x = if animated { 0.05 * (elapsed * 0.14).cos() } else { 0.0 };
                let drift2_y = if animated { 0.04 * (elapsed * 0.18).sin() } else { 0.0 };

                let (gl_r, gl_g, gl_b, _) = hex_to_rgba(theme.glow, 1.0);
                let rad1 = gtk4::cairo::RadialGradient::new(
                    w * (0.72 + drift1_x),
                    h * (0.24 + drift1_y),
                    10.0,
                    w * (0.72 + drift1_x),
                    h * (0.24 + drift1_y),
                    w.max(h) * 0.62,
                );
                rad1.add_color_stop_rgba(
                    0.0,
                    gl_r,
                    gl_g,
                    gl_b,
                    if theme.is_light { 0.30 } else { 0.46 },
                );
                rad1.add_color_stop_rgba(1.0, gl_r, gl_g, gl_b, 0.0);
                let _ = cr.set_source(&rad1);
                let _ = cr.paint();

                let (br_r, br_g, br_b, _) = hex_to_rgba(theme.brand, 1.0);
                let rad2 = gtk4::cairo::RadialGradient::new(
                    w * (0.20 + drift2_x),
                    h * (0.80 + drift2_y),
                    10.0,
                    w * (0.20 + drift2_x),
                    h * (0.80 + drift2_y),
                    w.max(h) * 0.52,
                );
                rad2.add_color_stop_rgba(
                    0.0,
                    br_r,
                    br_g,
                    br_b,
                    if theme.is_light { 0.18 } else { 0.25 },
                );
                rad2.add_color_stop_rgba(1.0, br_r, br_g, br_b, 0.0);
                let _ = cr.set_source(&rad2);
                let _ = cr.paint();

                // Subtle 96px architectural Swiss hairline grid
                let (ac_r, ac_g, ac_b, _) = hex_to_rgba(theme.accent, 1.0);
                cr.set_source_rgba(ac_r, ac_g, ac_b, if theme.is_light { 0.05 } else { 0.04 });
                cr.set_line_width(0.8);
                let step = 96.0;
                let mut gx = step;
                while gx < w {
                    cr.move_to(gx, 0.0);
                    cr.line_to(gx, h);
                    gx += step;
                }
                let mut gy = step;
                while gy < h {
                    cr.move_to(0.0, gy);
                    cr.line_to(w, gy);
                    gy += step;
                }
                let _ = cr.stroke();

                // Per-theme ambient effect (mirrors vendor/juno_v2 ambientEngine.ts + app.css)
                let (st_r, st_g, st_b, _) = hex_to_rgba(theme.star, 1.0);
                let (b2_r, b2_g, b2_b, _) = hex_to_rgba(theme.b2, 1.0);
                let amb = amb_draw.borrow();

                match bg_mode {
                    "stars" => {
                        for s in &amb.items {
                            let sx = s.x * w;
                            let sy = s.y * h;
                            let twinkle = 0.24 + 0.56 * (elapsed * 1.1 + s.phase).sin().powi(2);
                            let (r, g, b) = if s.alt_color {
                                (ac_r, ac_g, ac_b)
                            } else {
                                (st_r, st_g, st_b)
                            };
                            if s.size > 1.45 {
                                cr.set_source_rgba(r, g, b, twinkle * 0.22);
                                cr.arc(sx, sy, s.size * 2.8, 0.0, TAU);
                                let _ = cr.fill();
                            }
                            cr.set_source_rgba(r, g, b, twinkle);
                            cr.arc(sx, sy, s.size, 0.0, TAU);
                            let _ = cr.fill();
                        }
                    }
                    "rain" => {
                        cr.set_line_width(1.0);
                        cr.set_line_cap(gtk4::cairo::LineCap::Round);
                        for d in &amb.items {
                            let rx = d.x * w;
                            let ry = d.y * h;
                            cr.set_source_rgba(ac_r, ac_g, ac_b, d.alpha);
                            cr.move_to(rx, ry);
                            cr.line_to(rx - d.size * 0.18, ry + d.size);
                            let _ = cr.stroke();
                        }
                    }
                    "petals" => {
                        for pt in &amb.items {
                            let px = pt.x * w;
                            let py = pt.y * h;
                            let (r, g, b) = if pt.alt_color {
                                (b2_r, b2_g, b2_b)
                            } else {
                                (ac_r, ac_g, ac_b)
                            };
                            let _ = cr.save();
                            cr.translate(px, py);
                            cr.rotate(pt.rot);
                            cr.scale(1.0, (pt.size2 / pt.size).max(0.25));
                            cr.set_source_rgba(r, g, b, pt.alpha);
                            cr.arc(0.0, 0.0, pt.size, 0.0, TAU);
                            let _ = cr.fill();
                            let _ = cr.restore();
                        }
                    }
                    "lanterns" => {
                        for l in &amb.items {
                            let lx = l.x * w + (elapsed * 0.72 + l.phase).sin() * l.size2;
                            let ly = l.y * h;
                            let glow_r = l.size * 3.4;
                            let pulse = 0.72 + 0.22 * (elapsed * 1.5 + l.phase).sin();
                            let grd = gtk4::cairo::RadialGradient::new(lx, ly, 0.5, lx, ly, glow_r);
                            grd.add_color_stop_rgba(0.0, 1.0, 210.0 / 255.0, 130.0 / 255.0, 0.58 * pulse);
                            grd.add_color_stop_rgba(0.5, 217.0 / 255.0, 136.0 / 255.0, 61.0 / 255.0, 0.22 * pulse);
                            grd.add_color_stop_rgba(1.0, 217.0 / 255.0, 136.0 / 255.0, 61.0 / 255.0, 0.0);
                            let _ = cr.set_source(&grd);
                            cr.arc(lx, ly, glow_r, 0.0, TAU);
                            let _ = cr.fill();
                        }
                    }
                    "aurora" => {
                        draw_aurora_ribbons(cr, theme, w, h, elapsed);
                        for m in &amb.items {
                            let mx = m.x * w;
                            let my = m.y * h;
                            let tw = m.alpha * (0.45 + 0.55 * (elapsed * 0.8 + m.phase).sin().powi(2));
                            let (r, g, b) = if m.alt_color {
                                (ac_r, ac_g, ac_b)
                            } else {
                                (st_r, st_g, st_b)
                            };
                            cr.set_source_rgba(r, g, b, tw);
                            cr.arc(mx, my, m.size, 0.0, TAU);
                            let _ = cr.fill();
                        }
                    }
                    "waves" => {
                        draw_drifting_waves(cr, theme, w, h, elapsed);
                        for m in &amb.items {
                            let mx = m.x * w;
                            let my = m.y * h;
                            let tw = m.alpha * (0.4 + 0.6 * (elapsed * 0.9 + m.phase).sin().powi(2));
                            cr.set_source_rgba(st_r, st_g, st_b, tw);
                            cr.arc(mx, my, m.size, 0.0, TAU);
                            let _ = cr.fill();
                        }
                    }
                    _ => {
                        // Celeron Compact / motion off: delicate static star specks (zero continuous repaints)
                        let specks: [(f64, f64, f64); 10] = [
                            (0.12, 0.18, 1.2),
                            (0.68, 0.42, 0.9),
                            (0.40, 0.80, 1.3),
                            (0.88, 0.14, 1.0),
                            (0.30, 0.55, 1.0),
                            (0.55, 0.10, 0.9),
                            (0.82, 0.74, 1.1),
                            (0.16, 0.86, 0.9),
                            (0.24, 0.34, 0.8),
                            (0.76, 0.58, 1.0),
                        ];
                        cr.set_source_rgba(
                            st_r,
                            st_g,
                            st_b,
                            if theme.is_light { 0.25 } else { 0.48 },
                        );
                        for (fx, fy, r) in specks {
                            cr.arc(w * fx, h * fy, r, 0.0, TAU);
                            let _ = cr.fill();
                        }
                    }
                }

                // Cached procedural film/glass grain overlay (zero per-frame noise allocation)
                let grain_opacity = resolve_grain_opacity(&cfg_snap, theme);
                if grain_opacity > 0.0 {
                    if let Some(tile) = grain_draw.as_ref() {
                        paint_grain_overlay(cr, tile, w, h, grain_opacity);
                    }
                }
            });
        }
        overlay.set_child(Some(&canvas));

        // 30 FPS ambient animation loop (zero work when Celeron Compact or photo/video wallpaper active)
        {
            let cfg_t = cfg.clone();
            let amb_t = ambient.clone();
            let cv_t = canvas.clone();
            let last_tick = RefCell::new(Instant::now());
            glib::timeout_add_local(Duration::from_millis(33), move || {
                let now = Instant::now();
                let dt = now.duration_since(*last_tick.borrow()).as_secs_f64().min(0.1);
                *last_tick.borrow_mut() = now;

                let cfg_snap = cfg_t.borrow();
                if cfg_snap.is_compact() || cfg_snap.wallpaper.mode.trim().eq_ignore_ascii_case("photo")
                    || cfg_snap.wallpaper.mode.trim().eq_ignore_ascii_case("video")
                {
                    return glib::ControlFlow::Continue;
                }
                let theme = theme_by_key(&cfg_snap.appearance.theme);
                let mode = resolve_bg_mode(&cfg_snap, theme);
                if mode == "off" {
                    return glib::ControlFlow::Continue;
                }
                drop(cfg_snap);

                let mut amb = amb_t.borrow_mut();
                if amb.mode != mode {
                    amb.reseed(mode);
                }
                amb.step(dt, start_time.elapsed().as_secs_f64());
                drop(amb);

                cv_t.queue_draw();
                glib::ControlFlow::Continue
            });
        }

        // 2. Optional photo/video media layer
        let media_slot = GtkBox::new(Orientation::Vertical, 0);
        media_slot.set_hexpand(true);
        media_slot.set_vexpand(true);
        media_slot.set_visible(false);
        overlay.add_overlay(&media_slot);

        // 3. Minimalist Mond Desktop Clock (wide-spaced architectural typography)
        let mond_box = GtkBox::new(Orientation::Vertical, 6);
        mond_box.set_halign(Align::Center);
        mond_box.set_valign(Align::Center);
        mond_box.set_margin_bottom(32);

        let weekday_lbl = Label::new(None);
        weekday_lbl.add_css_class("juno-mond-weekday");
        let date_lbl = Label::new(None);
        date_lbl.add_css_class("juno-mond-date");
        let time_lbl = Label::new(None);
        time_lbl.add_css_class("juno-mond-time");
        mond_box.append(&weekday_lbl);
        mond_box.append(&date_lbl);
        mond_box.append(&time_lbl);

        let update_mond = {
            let wd = weekday_lbl.clone();
            let dt = date_lbl.clone();
            let tm = time_lbl.clone();
            let cfg_c = cfg.clone();
            move || {
                let now = Local::now();
                wd.set_text(&now.format("%A").to_string().to_uppercase());
                dt.set_text(&now.format("%d %B %Y").to_string().to_uppercase());
                let fmt = if cfg_c.borrow().command_panel.time_format == "24h" {
                    "%H:%M"
                } else {
                    "%I:%M %p"
                };
                tm.set_text(&now.format(fmt).to_string());
            }
        };
        update_mond();
        glib::timeout_add_seconds_local(15, move || {
            update_mond();
            glib::ControlFlow::Continue
        });

        overlay.add_overlay(&mond_box);
        win.set_child(Some(&overlay));
        win.present();

        let surf = Self {
            _win: win,
            canvas,
            media_slot,
            mond_box,
            cfg,
            ambient,
        };
        let init_snapshot = surf.cfg.borrow().clone();
        surf.refresh(&init_snapshot);
        surf
    }

    pub fn refresh(&self, next: &ShellConfig) {
        *self.cfg.borrow_mut() = next.clone();
        self.mond_box
            .set_visible(next.desktop_display.show_desktop_clock);

        let theme = theme_by_key(&next.appearance.theme);
        let next_mode = resolve_bg_mode(next, theme);
        {
            let mut amb = self.ambient.borrow_mut();
            if amb.mode != next_mode {
                amb.reseed(next_mode);
            }
        }
        self.canvas.queue_draw();

        while let Some(child) = self.media_slot.first_child() {
            self.media_slot.remove(&child);
        }

        let mode = next.wallpaper.mode.trim().to_ascii_lowercase();
        if mode == "photo" && !next.wallpaper.photo_path.trim().is_empty() {
            let path = expand_tilde(&next.wallpaper.photo_path);
            if path.is_file() {
                let pic = Picture::for_filename(&path);
                pic.set_content_fit(ContentFit::Cover);
                pic.set_hexpand(true);
                pic.set_vexpand(true);
                self.media_slot.append(&pic);
                self.media_slot.set_visible(true);
                return;
            }
        } else if mode == "video"
            && !next.is_compact()
            && !next.wallpaper.video_path.trim().is_empty()
        {
            let path = expand_tilde(&next.wallpaper.video_path);
            if path.is_file() {
                let media = MediaFile::for_filename(&path);
                media.set_loop(true);
                media.set_muted(next.wallpaper.mute_video);
                media.play();
                let pic = Picture::for_paintable(&media);
                pic.set_content_fit(ContentFit::Cover);
                pic.set_hexpand(true);
                pic.set_vexpand(true);
                self.media_slot.append(&pic);
                self.media_slot.set_visible(true);
                return;
            }
        }
        self.media_slot.set_visible(false);
    }
}
