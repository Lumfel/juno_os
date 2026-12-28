//! Juno OS 1.0 — Floating 4-Side Liquid Glass Dock (`wlr-layer-shell`, `Layer::Top`).
//!
//! Guardrails (`rules.md`):
//! - Floating translucent pill with borderless `1.25px` thin-line monochrome SVG icons.
//! - Collapses text labels into a pure icon rail when docked vertically (`left`/`right`).
//! - STRICTLY NO Settings button on the dock (Settings lives exclusively inside Control Panel).

use gtk4::prelude::*;
use gtk4::{Application, ApplicationWindow, Box as GtkBox, Button, Label, Orientation};
use gtk4_layer_shell::{Edge, KeyboardMode, Layer, LayerShell};
use juno_theme::{clam_pearl_image, icon_image, theme_by_key, IconKind};
use std::process::Command;
use std::rc::Rc;

fn spawn_app(program: &str, args: &[&str]) {
    let _ = Command::new(program).args(args).spawn();
}

pub fn apply_dock_edge(win: &ApplicationWindow, edge: &str) {
    if !gtk4_layer_shell::is_supported() {
        return;
    }
    win.set_anchor(Edge::Top, false);
    win.set_anchor(Edge::Bottom, false);
    win.set_anchor(Edge::Left, false);
    win.set_anchor(Edge::Right, false);
    match edge {
        "top" => {
            win.set_anchor(Edge::Top, true);
            win.set_margin(Edge::Top, 42);
            win.set_margin(Edge::Bottom, 0);
            win.set_margin(Edge::Left, 0);
            win.set_margin(Edge::Right, 0);
        }
        "left" => {
            win.set_anchor(Edge::Left, true);
            win.set_margin(Edge::Left, 10);
            win.set_margin(Edge::Right, 0);
            win.set_margin(Edge::Top, 0);
            win.set_margin(Edge::Bottom, 0);
        }
        "right" => {
            win.set_anchor(Edge::Right, true);
            win.set_margin(Edge::Right, 10);
            win.set_margin(Edge::Left, 0);
            win.set_margin(Edge::Top, 0);
            win.set_margin(Edge::Bottom, 0);
        }
        _ => {
            win.set_anchor(Edge::Bottom, true);
            win.set_margin(Edge::Bottom, 12);
            win.set_margin(Edge::Top, 0);
            win.set_margin(Edge::Left, 0);
            win.set_margin(Edge::Right, 0);
        }
    }
}

fn make_dock_button(
    icon: IconKind,
    stroke_hex: &str,
    label_text: &'static str,
    is_vertical: bool,
) -> Button {
    let btn = Button::new();
    btn.add_css_class("juno-icon-btn");
    btn.set_tooltip_text(Some(label_text));
    let inner = GtkBox::new(Orientation::Horizontal, 6);
    inner.append(&icon_image(icon, stroke_hex, 16));
    if !is_vertical {
        let lbl = Label::new(Some(label_text));
        lbl.add_css_class("juno-muted");
        inner.append(&lbl);
    }
    btn.set_child(Some(&inner));
    btn
}

pub fn build_dock(
    app: &Application,
    dock_edge: &str,
    theme_key: &str,
    on_toggle_panel: Rc<dyn Fn()>,
) -> ApplicationWindow {
    let is_vertical = dock_edge == "left" || dock_edge == "right";
    let stroke = theme_by_key(theme_key).ink;

    let win = ApplicationWindow::builder()
        .application(app)
        .title("Juno Dock")
        .decorated(false)
        .build();

    if gtk4_layer_shell::is_supported() {
        win.init_layer_shell();
        win.set_layer(Layer::Top);
        win.set_keyboard_mode(KeyboardMode::None);
        apply_dock_edge(&win, dock_edge);
        win.auto_exclusive_zone_enable();
    }

    let container = GtkBox::new(
        if is_vertical {
            Orientation::Vertical
        } else {
            Orientation::Horizontal
        },
        4,
    );
    container.add_css_class(if is_vertical {
        "juno-dock-vertical"
    } else {
        "juno-dock"
    });

    // Authentic Cool Ambient Clam & Pearl launcher pill for Command Panel
    let panel_btn = Button::new();
    panel_btn.add_css_class("juno-icon-btn");
    panel_btn.set_tooltip_text(Some("Command Panel (Super)"));
    let p_inner = GtkBox::new(Orientation::Horizontal, 6);
    p_inner.append(&clam_pearl_image(18));
    if !is_vertical {
        let lbl = Label::new(Some("Command"));
        lbl.add_css_class("juno-heading");
        p_inner.append(&lbl);
    }
    panel_btn.set_child(Some(&p_inner));
    let t = on_toggle_panel.clone();
    panel_btn.connect_clicked(move |_| t());
    container.append(&panel_btn);

    if !is_vertical {
        let sep = GtkBox::new(Orientation::Vertical, 0);
        sep.add_css_class("juno-dock-sep");
        container.append(&sep);
    }

    let zen_btn = make_dock_button(IconKind::Browser, stroke, "Zen", is_vertical);
    zen_btn.connect_clicked(|_| spawn_app("juno-browser", &[]));
    container.append(&zen_btn);

    let term_btn = make_dock_button(IconKind::Terminal, stroke, "Terminal", is_vertical);
    term_btn.connect_clicked(|_| spawn_app("juno-terminal", &[]));
    container.append(&term_btn);

    let dev_btn = make_dock_button(IconKind::Devifer, stroke, "Devifer", is_vertical);
    dev_btn.connect_clicked(|_| spawn_app("devifer", &[]));
    container.append(&dev_btn);

    if !is_vertical {
        let sep = GtkBox::new(Orientation::Vertical, 0);
        sep.add_css_class("juno-dock-sep");
        container.append(&sep);
    }

    let lock_btn = make_dock_button(IconKind::Lock, stroke, "Lock", is_vertical);
    lock_btn.connect_clicked(|_| spawn_app("juno-lock", &["--lock"]));
    container.append(&lock_btn);

    win.set_child(Some(&container));
    win.present();
    win
}
