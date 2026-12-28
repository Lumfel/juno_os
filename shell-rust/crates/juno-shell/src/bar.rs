//! Juno OS 1.0 — Minimalist Smoked Liquid Glass Top Status Bar (`wlr-layer-shell`, `Layer::Top`).
//!
//! Guardrails (`rules.md`):
//! - Authentic Cool Ambient Clam & Pearl vector SVG (`#5a5fd6` / `#b6c0ff`) toggles Command Panel.
//! - Right-click opens Display sub-dropdown (Desktop Icons, Clock, Monitor Mode, Dock Edge).
//! - Clean visual restraint: zero noisy debug pills (`Compact · VM`, theme key, etc.).
//! - STRICTLY NO Settings button on the top bar (Settings lives strictly inside Control Panel).

use chrono::Local;
use gtk4::glib;
use gtk4::prelude::*;
use gtk4::{
    Align, Application, ApplicationWindow, Box as GtkBox, Button, CheckButton, GestureClick, Label,
    Orientation, Popover,
};
use gtk4_layer_shell::{Edge, KeyboardMode, Layer, LayerShell};
use juno_config::ShellConfig;
use juno_theme::{clam_pearl_image, icon_image, theme_by_key, IconKind};
use std::cell::RefCell;
use std::fs;
use std::rc::Rc;

fn read_battery_text() -> String {
    let base = "/sys/class/power_supply";
    let Ok(entries) = fs::read_dir(base) else {
        return String::new();
    };
    for entry in entries.flatten() {
        let name = entry.file_name().to_string_lossy().to_string();
        if !name.starts_with("BAT") {
            continue;
        }
        let cap_path = entry.path().join("capacity");
        if let Ok(cap) = fs::read_to_string(cap_path) {
            let status = fs::read_to_string(entry.path().join("status"))
                .unwrap_or_default()
                .trim()
                .to_string();
            let pct = cap.trim();
            return if status == "Charging" {
                format!("{pct}%+")
            } else {
                format!("{pct}%")
            };
        }
    }
    String::new()
}

pub fn build_top_bar(
    app: &Application,
    shell_cfg: Rc<RefCell<ShellConfig>>,
    on_toggle_panel: Rc<dyn Fn()>,
    on_display_change: Rc<dyn Fn(ShellConfig)>,
    notif_badge: Label,
) -> ApplicationWindow {
    let win = ApplicationWindow::builder()
        .application(app)
        .title("Juno Bar")
        .decorated(false)
        .default_height(34)
        .build();

    if gtk4_layer_shell::is_supported() {
        win.init_layer_shell();
        win.set_layer(Layer::Top);
        win.set_anchor(Edge::Top, true);
        win.set_anchor(Edge::Left, true);
        win.set_anchor(Edge::Right, true);
        win.set_keyboard_mode(KeyboardMode::None);
        win.auto_exclusive_zone_enable();
    }

    let root = GtkBox::new(Orientation::Horizontal, 10);
    root.add_css_class("juno-bar");
    root.set_hexpand(true);

    // Left: Real Cool Ambient Clam & Pearl vector SVG + sleek JUNO brand button
    let juno_btn = Button::new();
    juno_btn.add_css_class("juno-ghost-btn");
    let pill_inner = GtkBox::new(Orientation::Horizontal, 7);
    pill_inner.append(&clam_pearl_image(18));
    let juno_lbl = Label::new(Some("JUNO"));
    juno_lbl.add_css_class("juno-heading");
    pill_inner.append(&juno_lbl);
    juno_btn.set_child(Some(&pill_inner));
    let toggle_cb = on_toggle_panel.clone();
    juno_btn.connect_clicked(move |_| toggle_cb());
    root.append(&juno_btn);

    // Center spacer + clean clock
    let sp1 = GtkBox::new(Orientation::Horizontal, 0);
    sp1.set_hexpand(true);
    root.append(&sp1);

    let clock_lbl = Label::new(Some(""));
    clock_lbl.add_css_class("juno-heading");
    let fmt_now = |cfg: &ShellConfig| {
        let fmt = if cfg.command_panel.time_format == "24h" {
            "%a %d %b  %H:%M"
        } else {
            "%a %d %b  %I:%M %p"
        };
        Local::now().format(fmt).to_string()
    };
    clock_lbl.set_text(&fmt_now(&shell_cfg.borrow()));
    root.append(&clock_lbl);

    let sp2 = GtkBox::new(Orientation::Horizontal, 0);
    sp2.set_hexpand(true);
    root.append(&sp2);

    // Right: Quiet battery + thin-line 1.25px bell icon (NO debug badges, NO Settings button)
    let bat_text = read_battery_text();
    let bat_lbl = Label::new(Some(&bat_text));
    bat_lbl.add_css_class("juno-muted");
    bat_lbl.set_visible(!bat_text.is_empty());
    root.append(&bat_lbl);

    let theme_ink = theme_by_key(&shell_cfg.borrow().appearance.theme).muted;
    let bell_box = GtkBox::new(Orientation::Horizontal, 4);
    bell_box.append(&icon_image(IconKind::Bell, theme_ink, 14));
    notif_badge.add_css_class("juno-muted");
    notif_badge.set_visible(false);
    bell_box.append(&notif_badge);
    root.append(&bell_box);

    // Periodic clock + battery update
    {
        let clk_t = clock_lbl.clone();
        let cfg_t = shell_cfg.clone();
        let bat_t = bat_lbl.clone();
        glib::timeout_add_seconds_local(15, move || {
            let cfg = cfg_t.borrow();
            let fmt = if cfg.command_panel.time_format == "24h" {
                "%a %d %b  %H:%M"
            } else {
                "%a %d %b  %I:%M %p"
            };
            clk_t.set_text(&Local::now().format(fmt).to_string());
            let bt = read_battery_text();
            bat_t.set_text(&bt);
            bat_t.set_visible(!bt.is_empty());
            glib::ControlFlow::Continue
        });
    }

    // Right-click Display sub-dropdown (Desktop Icons, Clock, Monitor Mode, Dock Edge)
    let display_pop = Popover::new();
    display_pop.set_parent(&root);
    let pop_box = GtkBox::new(Orientation::Vertical, 8);
    pop_box.set_margin_start(6);
    pop_box.set_margin_end(6);
    pop_box.set_margin_top(6);
    pop_box.set_margin_bottom(6);

    let pop_hdr = Label::new(Some("DISPLAY"));
    pop_hdr.add_css_class("juno-eyebrow");
    pop_hdr.set_halign(Align::Start);
    pop_box.append(&pop_hdr);

    let icons_cb = CheckButton::with_label("Desktop App Icons");
    icons_cb.set_active(shell_cfg.borrow().desktop_display.show_desktop_icons);
    {
        let cfg = shell_cfg.clone();
        let cb_save = on_display_change.clone();
        icons_cb.connect_toggled(move |c| {
            let mut next = cfg.borrow().clone();
            next.desktop_display.show_desktop_icons = c.is_active();
            *cfg.borrow_mut() = next.clone();
            cb_save(next);
        });
    }
    pop_box.append(&icons_cb);

    let clk_cb = CheckButton::with_label("Desktop Clock");
    clk_cb.set_active(shell_cfg.borrow().desktop_display.show_desktop_clock);
    {
        let cfg = shell_cfg.clone();
        let cb_save = on_display_change.clone();
        clk_cb.connect_toggled(move |c| {
            let mut next = cfg.borrow().clone();
            next.desktop_display.show_desktop_clock = c.is_active();
            *cfg.borrow_mut() = next.clone();
            cb_save(next);
        });
    }
    pop_box.append(&clk_cb);

    let edge_lbl = Label::new(Some("TASKBAR DOCK EDGE"));
    edge_lbl.add_css_class("juno-eyebrow");
    edge_lbl.set_halign(Align::Start);
    pop_box.append(&edge_lbl);

    let edge_row = GtkBox::new(Orientation::Horizontal, 4);
    for edge in ["bottom", "top", "left", "right"] {
        let btn = Button::with_label(edge);
        btn.add_css_class("juno-btn");
        let cfg = shell_cfg.clone();
        let cb_save = on_display_change.clone();
        let pop_ref = display_pop.clone();
        btn.connect_clicked(move |_| {
            let mut next = cfg.borrow().clone();
            next.taskbar.dock_edge = edge.to_string();
            *cfg.borrow_mut() = next.clone();
            cb_save(next);
            pop_ref.popdown();
        });
        edge_row.append(&btn);
    }
    pop_box.append(&edge_row);

    let mon_lbl = Label::new(Some("EXTERNAL MONITOR"));
    mon_lbl.add_css_class("juno-eyebrow");
    mon_lbl.set_halign(Align::Start);
    pop_box.append(&mon_lbl);

    let mon_row = GtkBox::new(Orientation::Horizontal, 4);
    for mode in ["extend", "mirror"] {
        let btn = Button::with_label(mode);
        btn.add_css_class("juno-btn");
        let cfg = shell_cfg.clone();
        let cb_save = on_display_change.clone();
        let pop_ref = display_pop.clone();
        btn.connect_clicked(move |_| {
            let mut next = cfg.borrow().clone();
            next.desktop_display.external_monitor_mode = mode.to_string();
            *cfg.borrow_mut() = next.clone();
            cb_save(next);
            pop_ref.popdown();
        });
        mon_row.append(&btn);
    }
    pop_box.append(&mon_row);
    display_pop.set_child(Some(&pop_box));

    let right_click = GestureClick::new();
    right_click.set_button(3);
    let pop_open = display_pop.clone();
    right_click.connect_pressed(move |_, _, _, _| {
        pop_open.popup();
    });
    root.add_controller(right_click);

    win.set_child(Some(&root));
    win.present();
    win
}
