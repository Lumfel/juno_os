//! Juno OS 1.0 — `juno-lock`
//!
//! 1. Finalized **6.90s (<7s) 4-Stage Boot Animation** (`--boot` / `--preview-boot`):
//!    - Stage 1 (`0.00–1.30s`): Authentic Cool Ambient Clam & Pearl vector SVG (`#5a5fd6`/`#b6c0ff`)
//!      slingshot appear, tension pull-back (`subtle | snappy | deep`), and launch off-screen.
//!    - Stage 2 (`1.30–4.30s`, exact `3.0s`): Uncluttered bottom-to-top 10-theme liquid wave
//!      cascade with soft segmented trailing wave lines ending on `final_landing_theme`
//!      (strictly zero logo, wordmark, theme pill, or progress bar on screen).
//!    - Stage 3 (`4.30–6.20s`): Centered sequential typing `"Welcome" -> "To" -> "JUNO"`
//!      (`-> [owner_display_name]` when configured).
//!    - Stage 4 (`6.20–6.90s`): Smooth fade into the smoked Liquid Glass PAM lock screen.
//!
//! 2. **Liquid Glass PAM Lock Screen** (`--lock` or following Stage 4):
//!    - Strict Linux PAM authentication only (`pam.rs`). Zero hardcoded passwords or backdoors.
//!    - Animated pearl-dot passphrase slots, subtle horizontal tremor shimmer (zero bounce),
//!      and liquid wave unlock sweep.

mod pam;

use chrono::Local;
use gtk4::glib;
use gtk4::prelude::*;
use gtk4::{
    Align, Application, ApplicationWindow, Box as GtkBox, Button, CssProvider, DrawingArea, Label,
    Orientation, Overlay, PasswordEntry,
};
use gtk4_layer_shell::{Edge, KeyboardMode, Layer, LayerShell};
use juno_config::{BootConfig, BootStage, BootTimeline, HardwareProfile, ShellConfig};
use juno_theme::{
    clam_pearl_image, draw_liquid_wave_band, generate_liquid_glass_css, hex_to_rgba,
    paint_clam_pearl_surface, render_clam_pearl_surface, theme_by_key, THEME_ORDER,
};
use std::cell::{Cell, RefCell};
use std::env;
use std::f64::consts::PI;
use std::rc::Rc;
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum LockMode {
    BootThenLock,
    LockOnly,
    PreviewBootOnly,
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

fn tension_pull(preset: &str) -> f64 {
    match preset {
        "subtle" => 26.0,
        "deep" => 64.0,
        _ => 44.0,
    }
}

fn wave_amp_for_energy(preset: &str) -> f64 {
    match preset {
        "calm" => 10.0,
        "surge" => 26.0,
        _ => 17.0,
    }
}

fn ease_out_cubic(t: f64) -> f64 {
    let u = 1.0 - t.clamp(0.0, 1.0);
    1.0 - u * u * u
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
    let slots = count.clamp(8, 18);
    for i in 0..slots {
        let dot = GtkBox::new(Orientation::Horizontal, 0);
        dot.set_width_request(10);
        dot.set_height_request(10);
        if i < count {
            dot.add_css_class("juno-pearl-dot");
        } else {
            dot.add_css_class("juno-pearl-slot");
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

    // Explicit --preview-boot always plays the full 6.90s 4-stage animation so it can be previewed in VM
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
    let emblem_surface = Rc::new(render_clam_pearl_surface(220));

    // Order the 10 themes so the cascade lands cleanly on `final_landing_theme`
    let mut cascade_themes: Vec<&'static str> = THEME_ORDER
        .iter()
        .copied()
        .filter(|k| *k != landing_theme.key)
        .collect();
    cascade_themes.push(landing_theme.key);
    let cascade_themes = Rc::new(cascade_themes);

    // Canvas layer: 6.90s real-SVG boot animation + atmospheric backdrop + unlock sweep
    let canvas = DrawingArea::new();
    canvas.set_hexpand(true);
    canvas.set_vexpand(true);

    let bg_elapsed = elapsed_ms.clone();
    let bg_tl = timeline.clone();
    let bg_cfg = boot_cfg.clone();
    let bg_themes = cascade_themes.clone();
    let bg_unlock = unlock_sweep.clone();
    let bg_done = boot_done.clone();
    let bg_emblem = emblem_surface.clone();

    canvas.set_draw_func(move |_area, cr, width, height| {
        let w = width as f64;
        let h = height as f64;
        let (br, bg, bb, _) = hex_to_rgba(landing_theme.bg, 1.0);
        let (pr_bg, pg_bg, pb_bg, _) = hex_to_rgba(landing_theme.panel, 1.0);
        let grad = gtk4::cairo::LinearGradient::new(0.0, 0.0, w, h);
        grad.add_color_stop_rgb(0.0, br, bg, bb);
        grad.add_color_stop_rgb(0.6, pr_bg, pg_bg, pb_bg);
        grad.add_color_stop_rgb(1.0, br, bg, bb);
        let _ = cr.set_source(&grad);
        let _ = cr.paint();

        if !animate_boot && !bg_done.get() {
            // Simplified static Cool Ambient Clam & Pearl splash for Celeron Compact
            if let Some(surf) = bg_emblem.as_ref() {
                paint_clam_pearl_surface(cr, surf, w * 0.5, h * 0.44, 86.0, 1.0);
            }
            let (ir, ig, ib, _) = hex_to_rgba(landing_theme.ink, 0.92);
            cr.set_source_rgb(ir, ig, ib);
            cr.select_font_face(
                "Sans",
                gtk4::cairo::FontSlant::Normal,
                gtk4::cairo::FontWeight::Normal,
            );
            cr.set_font_size(24.0);
            let title = "JUNO";
            if let Ok(ext) = cr.text_extents(title) {
                cr.move_to(w * 0.5 - ext.width() * 0.5, h * 0.58);
                let _ = cr.show_text(title);
            }
            return;
        }

        if bg_done.get() {
            let (b1r, b1g, b1b, _) = hex_to_rgba(landing_theme.b1, 1.0);
            draw_liquid_wave_band(cr, w, h, h * 0.74, 0.4, 13.0, (b1r, b1g, b1b), 0.26, false);
            let sweep = bg_unlock.get();
            if sweep > 0.0 {
                let (pr, pg, pb, _) = hex_to_rgba(landing_theme.brand, 1.0);
                let y = h * (1.0 - ease_out_cubic(sweep));
                draw_liquid_wave_band(cr, w, h, y, sweep * 3.0, 18.0, (pr, pg, pb), 0.72, true);
            }
            return;
        }

        let snap = bg_tl.sample(bg_elapsed.get());
        match snap.stage {
            BootStage::Slingshot => {
                // Stage 1 (0.00-1.30s): Real Clam & Pearl vector SVG appear -> pull back -> launch
                let p = snap.stage_progress;
                let pull = tension_pull(&bg_cfg.boot.slingshot_tension);
                let (alpha, cy, scale) = if p < 0.30 {
                    let t = ease_out_cubic(p / 0.30);
                    (t, h * 0.50, 0.85 + 0.15 * t)
                } else if p < 0.70 {
                    let t = (p - 0.30) / 0.40;
                    (1.0, h * 0.50 + pull * t * t, 1.0 - 0.08 * t)
                } else {
                    let t = (p - 0.70) / 0.30;
                    let launch = t * t * h * 0.95;
                    (
                        (1.0 - t * 0.85).max(0.0),
                        h * 0.50 + pull - launch,
                        0.92 + 0.14 * t,
                    )
                };
                if let Some(surf) = bg_emblem.as_ref() {
                    paint_clam_pearl_surface(cr, surf, w * 0.5, cy, 96.0 * scale, alpha);
                }
            }
            BootStage::WaveCascade => {
                // Stage 2 (1.30-4.30s, exact 3.0s): Uncluttered 10-theme bottom-to-top wave cascade.
                // STRICT RULE: zero logo, wordmark, theme pill, or progress bar on screen.
                let p = snap.stage_progress;
                let amp = wave_amp_for_energy(&bg_cfg.boot.wave_energy);
                let count = bg_themes.len() as f64;
                for (idx, key) in bg_themes.iter().enumerate() {
                    let start = (idx as f64) / (count + 1.0);
                    let local = ((p - start) * (count * 0.45)).clamp(0.0, 1.0);
                    if local <= 0.0 {
                        continue;
                    }
                    let t_spec = theme_by_key(key);
                    let (wr, wg, wb, _) = hex_to_rgba(t_spec.b2, 1.0);
                    let eased = ease_out_cubic(local);
                    let y = h * (1.08 - eased * 1.18);
                    let phase = p * 5.2 * PI + idx as f64 * 0.65;
                    draw_liquid_wave_band(
                        cr,
                        w,
                        h,
                        y,
                        phase,
                        amp,
                        (wr, wg, wb),
                        0.96,
                        bg_cfg.stages.wave_cascade_trailing_lines,
                    );
                }
            }
            BootStage::Greeting => {
                // Stage 3 (4.30-6.20s): Centered sequential typing "Welcome" -> "To" -> "JUNO" -> [Owner]
                let mut tokens = bg_cfg.stages.greeting_tokens.clone();
                if bg_cfg.stages.greeting_append_owner_name {
                    let owner = bg_cfg.boot.owner_display_name.trim();
                    if !owner.is_empty() {
                        tokens.push(owner.to_string());
                    }
                }
                if tokens.is_empty() {
                    tokens.push("JUNO".to_string());
                }
                let idx = ((snap.stage_progress * tokens.len() as f64).floor() as usize)
                    .min(tokens.len() - 1);
                let seg_p =
                    (snap.stage_progress * tokens.len() as f64 - idx as f64).clamp(0.0, 1.0);
                let word = &tokens[idx];
                let char_count = word.chars().count();
                let visible =
                    ((seg_p / 0.62).clamp(0.0, 1.0) * char_count as f64).ceil() as usize;
                let shown: String = word.chars().take(visible).collect();

                let (ir, ig, ib, _) = hex_to_rgba(landing_theme.ink, 0.96);
                cr.set_source_rgb(ir, ig, ib);
                cr.select_font_face(
                    "Sans",
                    gtk4::cairo::FontSlant::Normal,
                    gtk4::cairo::FontWeight::Normal,
                );
                cr.set_font_size(if idx == 2 { 52.0 } else { 36.0 });
                if let Ok(ext) = cr.text_extents(&shown) {
                    cr.move_to(w * 0.5 - ext.width() * 0.5, h * 0.50 + ext.height() * 0.35);
                    let _ = cr.show_text(&shown);
                }
            }
            BootStage::LockFade | BootStage::Done => {
                let (b1r, b1g, b1b, _) = hex_to_rgba(landing_theme.b1, 1.0);
                draw_liquid_wave_band(cr, w, h, h * 0.74, 0.4, 13.0, (b1r, b1g, b1b), 0.26, false);
            }
        }
    });

    root_overlay.set_child(Some(&canvas));

    // Smoked Liquid Glass PAM Lock Screen card (fades in during Stage 4)
    let lock_container = GtkBox::new(Orientation::Vertical, 14);
    lock_container.set_halign(Align::Center);
    lock_container.set_valign(Align::Center);
    lock_container.add_css_class("juno-pane-solid");
    lock_container.set_width_request(360);
    lock_container.set_margin_start(28);
    lock_container.set_margin_end(28);
    lock_container.set_margin_top(28);
    lock_container.set_margin_bottom(28);
    lock_container.set_visible(!show_boot_layer);
    lock_container.set_opacity(if show_boot_layer { 0.0 } else { 1.0 });

    let emblem_img = clam_pearl_image(54);
    emblem_img.set_halign(Align::Center);
    emblem_img.set_margin_top(22);
    lock_container.append(&emblem_img);

    let clock_label = Label::new(Some(&Local::now().format("%H:%M").to_string()));
    clock_label.add_css_class("juno-clock-hero");
    lock_container.append(&clock_label);

    let username = pam::current_username();
    let user_label = Label::new(Some(&format!("@{username}")));
    user_label.add_css_class("juno-heading");
    lock_container.append(&user_label);

    let status_label = Label::new(Some("Authenticate via Linux PAM"));
    status_label.add_css_class("juno-muted");
    lock_container.append(&status_label);

    let pearl_row = GtkBox::new(Orientation::Horizontal, 6);
    pearl_row.set_halign(Align::Center);
    build_pearl_dots(&pearl_row, 0);
    lock_container.append(&pearl_row);

    let entry = PasswordEntry::new();
    entry.add_css_class("juno-entry");
    entry.set_show_peek_icon(true);
    entry.set_margin_start(24);
    entry.set_margin_end(24);
    lock_container.append(&entry);

    let dots_ref = pearl_row.clone();
    entry.connect_changed(move |e| {
        build_pearl_dots(&dots_ref, e.text().chars().count());
    });

    let unlock_btn = Button::with_label("Unlock");
    unlock_btn.add_css_class("juno-btn-active");
    unlock_btn.set_halign(Align::Center);
    unlock_btn.set_margin_bottom(22);
    lock_container.append(&unlock_btn);

    root_overlay.add_overlay(&lock_container);
    window.set_child(Some(&root_overlay));

    // Shared PAM unlock handler
    let attempt_unlock = {
        let entry = entry.clone();
        let status_label = status_label.clone();
        let lock_container = lock_container.clone();
        let canvas = canvas.clone();
        let window = window.clone();
        let unlock_sweep = unlock_sweep.clone();
        let username = username.clone();

        Rc::new(move || {
            let pw = entry.text().to_string();
            match pam::verify_passphrase(&username, &pw) {
                Ok(()) => {
                    entry.set_text("");
                    status_label.set_text("Unlocked");
                    let sw = unlock_sweep.clone();
                    let cv = canvas.clone();
                    let win = window.clone();
                    let start = Instant::now();
                    glib::timeout_add_local(Duration::from_millis(16), move || {
                        let p = (start.elapsed().as_millis() as f64 / 360.0).min(1.0);
                        sw.set(p);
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
                    status_label.set_text(&msg);
                    if !is_compact && boot_cfg.lock_screen.invalid_tremor_shimmer {
                        let lc = lock_container.clone();
                        let start = Instant::now();
                        glib::timeout_add_local(Duration::from_millis(16), move || {
                            let p = (start.elapsed().as_millis() as f64 / 240.0).min(1.0);
                            let offset = ((p * 6.0 * PI).sin() * (1.0 - p) * 8.0) as i32;
                            lc.set_margin_start(28 + offset);
                            lc.set_margin_end(28 - offset);
                            if p >= 1.0 {
                                lc.set_margin_start(28);
                                lc.set_margin_end(28);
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

    // Live clock update
    let clk = clock_label.clone();
    glib::timeout_add_seconds_local(15, move || {
        clk.set_text(&Local::now().format("%H:%M").to_string());
        glib::ControlFlow::Continue
    });

    // Boot animation timer (6.90s exact timeline, or 1.2s static splash on Celeron)
    if show_boot_layer {
        let start = Instant::now();
        let total = if animate_boot {
            timeline.total_ms
        } else {
            1200
        };
        let cv = canvas.clone();
        let lc = lock_container.clone();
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
                let fade = ((ms - tl.greeting_end) as f64
                    / (tl.total_ms - tl.greeting_end).max(1) as f64)
                    .clamp(0.0, 1.0);
                lc.set_visible(true);
                lc.set_opacity(fade);
            }

            if ms >= total {
                bd.set(true);
                if mode == LockMode::PreviewBootOnly {
                    win.close();
                } else {
                    lc.set_visible(true);
                    lc.set_opacity(1.0);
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
