//! Juno OS 1.0 — Native `wlr-layer-shell` Background Wallpaper Layer (`Layer::Background`).
//!
//! Renders an atmospheric theme backdrop matching `vendor/juno_v2/frontend/src/app.css`
//! (`.space-cosmos` radial glows + subtle Swiss 96px hairline grid + delicate star specks)
//! so Liquid Glass panes float over a real desktop atmosphere instead of a black void.
//! Supports custom Photo (`.png/.jpg/.jpeg/.webp`) and looping muted Video (`.mp4/.webm`,
//! auto-bypassed on Celeron Compact) paths from `~/.config/juno/shell.toml`, plus the
//! minimalist centered Mond desktop clock.

use chrono::Local;
use gtk4::glib;
use gtk4::prelude::*;
use gtk4::{
    Align, Application, ApplicationWindow, Box as GtkBox, ContentFit, DrawingArea, Label,
    MediaFile, Orientation, Overlay, Picture,
};
use gtk4_layer_shell::{Edge, KeyboardMode, Layer, LayerShell};
use juno_config::{expand_tilde, ShellConfig};
use juno_theme::{hex_to_rgba, theme_by_key};
use std::cell::RefCell;
use std::rc::Rc;

pub struct WallpaperSurface {
    _win: ApplicationWindow,
    canvas: DrawingArea,
    media_slot: GtkBox,
    mond_box: GtkBox,
    cfg: Rc<RefCell<ShellConfig>>,
}

impl WallpaperSurface {
    pub fn new(app: &Application, initial_cfg: ShellConfig) -> Self {
        let cfg = Rc::new(RefCell::new(initial_cfg));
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

        // 1. Atmospheric theme backdrop (radial cosmos + subtle 96px Swiss hairline grid)
        let canvas = DrawingArea::new();
        canvas.set_hexpand(true);
        canvas.set_vexpand(true);
        {
            let cfg_draw = cfg.clone();
            canvas.set_draw_func(move |_, cr, width, height| {
                let w = width as f64;
                let h = height as f64;
                let theme = theme_by_key(&cfg_draw.borrow().appearance.theme);

                // Base gradient matching Juno v2 .space-cosmos
                let (bg_r, bg_g, bg_b, _) = hex_to_rgba(theme.bg, 1.0);
                let (pn_r, pn_g, pn_b, _) = hex_to_rgba(theme.panel, 1.0);
                let base_grad = gtk4::cairo::LinearGradient::new(0.0, 0.0, w, h);
                base_grad.add_color_stop_rgb(0.0, bg_r, bg_g, bg_b);
                base_grad.add_color_stop_rgb(0.55, pn_r, pn_g, pn_b);
                base_grad.add_color_stop_rgb(1.0, bg_r, bg_g, bg_b);
                let _ = cr.set_source(&base_grad);
                let _ = cr.paint();

                // Soft atmospheric radial glow 1 (upper-left / upper-right Juno v2 aurora)
                let (gl_r, gl_g, gl_b, _) = hex_to_rgba(theme.glow, 1.0);
                let rad1 = gtk4::cairo::RadialGradient::new(
                    w * 0.72,
                    h * 0.24,
                    10.0,
                    w * 0.72,
                    h * 0.24,
                    w.max(h) * 0.62,
                );
                rad1.add_color_stop_rgba(0.0, gl_r, gl_g, gl_b, if theme.is_light { 0.30 } else { 0.44 });
                rad1.add_color_stop_rgba(1.0, gl_r, gl_g, gl_b, 0.0);
                let _ = cr.set_source(&rad1);
                let _ = cr.paint();

                // Soft atmospheric radial glow 2 (lower-left brand tint)
                let (br_r, br_g, br_b, _) = hex_to_rgba(theme.brand, 1.0);
                let rad2 = gtk4::cairo::RadialGradient::new(
                    w * 0.20,
                    h * 0.80,
                    10.0,
                    w * 0.20,
                    h * 0.80,
                    w.max(h) * 0.52,
                );
                rad2.add_color_stop_rgba(0.0, br_r, br_g, br_b, if theme.is_light { 0.18 } else { 0.24 });
                rad2.add_color_stop_rgba(1.0, br_r, br_g, br_b, 0.0);
                let _ = cr.set_source(&rad2);
                let _ = cr.paint();

                // Subtle 96px architectural hairline grid
                let (ac_r, ac_g, ac_b, _) = hex_to_rgba(theme.accent, 1.0);
                cr.set_source_rgba(ac_r, ac_g, ac_b, if theme.is_light { 0.05 } else { 0.04 });
                cr.set_line_width(0.8);
                let step = 96.0;
                let mut x = step;
                while x < w {
                    cr.move_to(x, 0.0);
                    cr.line_to(x, h);
                    x += step;
                }
                let mut y = step;
                while y < h {
                    cr.move_to(0.0, y);
                    cr.line_to(w, y);
                    y += step;
                }
                let _ = cr.stroke();

                // Delicate static star specks (zero continuous repaints)
                let (st_r, st_g, st_b, _) = hex_to_rgba(theme.star, 1.0);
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
                cr.set_source_rgba(st_r, st_g, st_b, if theme.is_light { 0.25 } else { 0.48 });
                for (fx, fy, r) in specks {
                    cr.arc(w * fx, h * fy, r, 0.0, std::f64::consts::TAU);
                    let _ = cr.fill();
                }
            });
        }
        overlay.set_child(Some(&canvas));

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
        };
        let init_snapshot = surf.cfg.borrow().clone();
        surf.refresh(&init_snapshot);
        surf
    }

    pub fn refresh(&self, next: &ShellConfig) {
        *self.cfg.borrow_mut() = next.clone();
        self.mond_box
            .set_visible(next.desktop_display.show_desktop_clock);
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
