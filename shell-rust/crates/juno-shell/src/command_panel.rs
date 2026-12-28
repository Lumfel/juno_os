//! Juno OS 1.0 — Original Juno v2 Right-Side Golden Ratio Command Panel (`Super_L`).
//!
//! Mirrors read-only `vendor/juno_v2/frontend/src/components/CommandPanel.svelte`:
//! - **Anchored to the right edge by default** (`orientation = "original"`: `Edge::Right | Edge::Top | Edge::Bottom`),
//!   with live-editable `original`, `central`, and `top_center` anchors under `Settings -> Command Panel`.
//! - **Vertical Fibonacci Golden Ratio Slab**:
//!   - Top (`1.618fr`): Smoked Liquid Glass Hero tile with theme-synced Cairo Liquid Waves
//!     (auto-disabled on Celeron Compact), brand + compact top-right hairline controls (theme cycle,
//!     Settings gear, close `x`), live clock, Juno Studio launchers (`juno-app`), and inline Settings/Takeover stack.
//!   - Bottom (`1fr`): Split `1.618fr` left Hub (`Themes` 10-theme grid | `Quick` actions) : `1fr` right column
//!     (3-tile Date cluster [Day, Weekday, Month/Year] + interactive Battery % / 25-min Focus Pomodoro ring).
//! - **Settings gear lives strictly inside the Control Panel top bar** (never on taskbar/dock/desktop).

use chrono::{Local, Timelike, Utc};
use gtk4::glib;
use gtk4::prelude::*;
use gtk4::{
    Align, Application, ApplicationWindow, Box as GtkBox, Button, CheckButton, DrawingArea, Entry,
    Label, Orientation, Overflow, Overlay, PolicyType, ProgressBar, ScrolledWindow, Stack,
};
use gtk4_layer_shell::{Edge, KeyboardMode, Layer, LayerShell};
use juno_config::{BootConfig, DeviferStore, HardwareProfile, ShellConfig};
use juno_theme::{
    clam_pearl_image, draw_liquid_wave_band, hex_to_rgba, icon_image, theme_by_key, IconKind,
    THEMES, THEME_ORDER,
};
use std::cell::{Cell, RefCell};
use std::fs;
use std::process::Command;
use std::rc::Rc;
use std::time::Duration;

fn spawn_bg(prog: &str, args: &[&str]) {
    let _ = Command::new(prog).args(args).spawn();
}

/// Read Linux battery percentage and charging status from `/sys/class/power_supply/BAT*`.
/// Falls back cleanly to `(100, true, false)` on AC/desktop/VirtualBox without a battery.
fn read_linux_battery() -> (u8, bool, bool) {
    let Ok(entries) = fs::read_dir("/sys/class/power_supply") else {
        return (100, true, false);
    };
    for entry in entries.flatten() {
        let name = entry.file_name().to_string_lossy().to_string();
        if !name.starts_with("BAT") {
            continue;
        }
        let dir = entry.path();
        let cap = fs::read_to_string(dir.join("capacity"))
            .ok()
            .and_then(|s| s.trim().parse::<u8>().ok())
            .unwrap_or(100)
            .min(100);
        let status = fs::read_to_string(dir.join("status")).unwrap_or_default();
        let charging = matches!(status.trim(), "Charging" | "Full");
        return (cap, charging, true);
    }
    (100, true, false)
}

/// Apply live `gtk4-layer-shell` anchors & margins for `original` (right-side), `central`, or `top_center`.
pub fn apply_panel_orientation(win: &ApplicationWindow, orientation: &str, compact: bool) {
    let mode = orientation.trim().to_ascii_lowercase();
    if gtk4_layer_shell::is_supported() {
        match mode.as_str() {
            "central" => {
                win.set_anchor(Edge::Right, false);
                win.set_anchor(Edge::Left, false);
                win.set_anchor(Edge::Top, false);
                win.set_anchor(Edge::Bottom, false);
                win.set_margin(Edge::Top, 0);
                win.set_margin(Edge::Bottom, 0);
                win.set_margin(Edge::Left, 0);
                win.set_margin(Edge::Right, 0);
            }
            "top_center" => {
                win.set_anchor(Edge::Right, false);
                win.set_anchor(Edge::Left, false);
                win.set_anchor(Edge::Top, true);
                win.set_anchor(Edge::Bottom, false);
                win.set_margin(Edge::Top, 44);
                win.set_margin(Edge::Bottom, 0);
                win.set_margin(Edge::Left, 0);
                win.set_margin(Edge::Right, 0);
            }
            _ => {
                // "original": Right-side anchored Juno v2 vertical slab between top bar and dock
                win.set_anchor(Edge::Right, true);
                win.set_anchor(Edge::Top, true);
                win.set_anchor(Edge::Bottom, true);
                win.set_anchor(Edge::Left, false);
                win.set_margin(Edge::Top, 44);
                win.set_margin(Edge::Bottom, 76);
                win.set_margin(Edge::Right, 12);
                win.set_margin(Edge::Left, 0);
            }
        }
    }

    match mode.as_str() {
        "central" => win.set_default_size(if compact { 416 } else { 464 }, if compact { 560 } else { 620 }),
        "top_center" => win.set_default_size(if compact { 416 } else { 464 }, if compact { 540 } else { 580 }),
        _ => win.set_default_size(if compact { 392 } else { 452 }, -1),
    }
}

pub struct CommandPanelHandle {
    pub win: ApplicationWindow,
    wave_area: DrawingArea,
    theme_subtitle: Label,
    ed_status: Label,
    orient_btns: Vec<(String, Button)>,
    edition_btns: Vec<(String, Button)>,
    theme_btns: Vec<(String, Button)>,
    hero_clock: Label,
    power_ring: DrawingArea,
}

impl CommandPanelHandle {
    /// Live-apply orientation (`original` / `central` / `top_center`), theme indicators, and edition layout.
    pub fn apply_layout(&self, cfg: &ShellConfig) {
        let compact = cfg.is_compact();
        apply_panel_orientation(&self.win, &cfg.command_panel.orientation, compact);

        let show_waves = !compact && cfg.command_panel.live_waves;
        self.wave_area.set_visible(show_waves);

        let active_theme = theme_by_key(&cfg.appearance.theme);
        self.theme_subtitle.set_text(active_theme.name);

        let active_orient = cfg.command_panel.orientation.trim().to_ascii_lowercase();
        for (key, btn) in &self.orient_btns {
            let is_active = if active_orient == "central" || active_orient == "top_center" {
                key == &active_orient
            } else {
                key == "original"
            };
            btn.remove_css_class("juno-cmd-chip");
            btn.remove_css_class("juno-cmd-chip-active");
            btn.add_css_class(if is_active {
                "juno-cmd-chip-active"
            } else {
                "juno-cmd-chip"
            });
        }

        let active_ed = if compact {
            "celeron_compact"
        } else {
            "full_victus"
        };
        for (key, btn) in &self.edition_btns {
            btn.remove_css_class("juno-cmd-chip");
            btn.remove_css_class("juno-cmd-chip-active");
            btn.add_css_class(if key == active_ed {
                "juno-cmd-chip-active"
            } else {
                "juno-cmd-chip"
            });
        }

        for (key, btn) in &self.theme_btns {
            btn.remove_css_class("juno-cmd-chip");
            btn.remove_css_class("juno-cmd-chip-active");
            btn.add_css_class(if key == active_theme.key {
                "juno-cmd-chip-active"
            } else {
                "juno-cmd-chip"
            });
        }

        let fmt = if cfg.command_panel.time_format == "24h" {
            "%H:%M"
        } else {
            "%I:%M %p"
        };
        self.hero_clock.set_text(&Local::now().format(fmt).to_string());
        self.ed_status.set_text(if compact {
            "Celeron Compact · zero wave loops"
        } else {
            "Full Golden Ratio (1 : 1.618) · Liquid Waves"
        });
        self.wave_area.queue_draw();
        self.power_ring.queue_draw();
    }
}

pub fn build_command_panel(
    app: &Application,
    shell_cfg: Rc<RefCell<ShellConfig>>,
    boot_cfg: Rc<RefCell<BootConfig>>,
    profile: HardwareProfile,
    on_apply_theme_and_save: Rc<dyn Fn(ShellConfig)>,
    on_boot_save: Rc<dyn Fn(BootConfig)>,
) -> Rc<CommandPanelHandle> {
    let init_cfg = shell_cfg.borrow().clone();
    let compact = init_cfg.is_compact();
    let active_theme = theme_by_key(&init_cfg.appearance.theme);
    let stroke = active_theme.ink;

    let win = ApplicationWindow::builder()
        .application(app)
        .title("Juno Command Panel")
        .decorated(false)
        .build();

    if gtk4_layer_shell::is_supported() {
        win.init_layer_shell();
        win.set_layer(Layer::Overlay);
        win.set_keyboard_mode(KeyboardMode::OnDemand);
    }
    apply_panel_orientation(&win, &init_cfg.command_panel.orientation, compact);

    // Outer vertical Fibonacci Golden Ratio slab (.cmd-slab)
    let slab = GtkBox::new(Orientation::Vertical, 10);
    slab.add_css_class("juno-cmd-slab");

    // =========================================================================
    // TOP SECTION (1.618fr): Hero Tile with Cairo Liquid Waves backdrop
    // =========================================================================
    let hero_overlay = Overlay::new();
    hero_overlay.add_css_class("juno-cmd-hero-tile");
    hero_overlay.set_overflow(Overflow::Hidden);
    hero_overlay.set_hexpand(true);
    hero_overlay.set_vexpand(true);

    let wave_phase = Rc::new(Cell::new(0.0f64));
    let wave_area = DrawingArea::new();
    let show_waves = !compact && init_cfg.command_panel.live_waves;
    wave_area.set_hexpand(true);
    wave_area.set_vexpand(true);
    wave_area.set_can_target(false);
    wave_area.set_visible(show_waves);
    {
        let wp = wave_phase.clone();
        let sc = shell_cfg.clone();
        wave_area.set_draw_func(move |_, cr, w, h| {
            let cfg = sc.borrow();
            if cfg.is_compact() || !cfg.command_panel.live_waves {
                return;
            }
            let t = theme_by_key(&cfg.appearance.theme);
            let (r1, g1, b1, _) = hex_to_rgba(t.b1, 1.0);
            let (r2, g2, b2, _) = hex_to_rgba(t.b2, 1.0);
            let ph = wp.get();
            draw_liquid_wave_band(
                cr,
                w as f64,
                h as f64,
                h as f64 * 0.72,
                ph,
                7.5,
                (r1, g1, b1),
                0.28,
                false,
            );
            draw_liquid_wave_band(
                cr,
                w as f64,
                h as f64,
                h as f64 * 0.84,
                -ph * 0.78,
                5.5,
                (r2, g2, b2),
                0.24,
                true,
            );
        });
    }
    hero_overlay.set_child(Some(&wave_area));

    // Animate waves only while panel is visible and Full edition waves are active
    {
        let wp_t = wave_phase.clone();
        let wa_t = wave_area.clone();
        let win_t = win.clone();
        let sc_t = shell_cfg.clone();
        glib::timeout_add_local(Duration::from_millis(66), move || {
            let cfg = sc_t.borrow();
            if win_t.is_visible() && !cfg.is_compact() && cfg.command_panel.live_waves {
                wp_t.set(wp_t.get() + 0.068);
                wa_t.queue_draw();
            }
            glib::ControlFlow::Continue
        });
    }

    let hero_fg = GtkBox::new(Orientation::Vertical, 10);
    hero_fg.set_margin_start(14);
    hero_fg.set_margin_end(14);
    hero_fg.set_margin_top(12);
    hero_fg.set_margin_bottom(12);
    hero_fg.set_hexpand(true);
    hero_fg.set_vexpand(true);

    // --- Hero Top Row: Brand + Theme Name (Left) | Theme Cycle + Settings Gear + Close (Right) ---
    let hero_top = GtkBox::new(Orientation::Horizontal, 8);
    hero_top.append(&clam_pearl_image(20));

    let brand_col = GtkBox::new(Orientation::Vertical, 1);
    let brand_lbl = Label::new(Some("JUNO"));
    brand_lbl.add_css_class("juno-cmd-brand");
    brand_lbl.set_halign(Align::Start);
    let theme_subtitle = Label::new(Some(active_theme.name));
    theme_subtitle.add_css_class("juno-muted");
    theme_subtitle.set_halign(Align::Start);
    brand_col.append(&brand_lbl);
    brand_col.append(&theme_subtitle);
    hero_top.append(&brand_col);

    let top_spacer = GtkBox::new(Orientation::Horizontal, 0);
    top_spacer.set_hexpand(true);
    hero_top.append(&top_spacer);

    let top_capsule = GtkBox::new(Orientation::Horizontal, 2);
    top_capsule.add_css_class("juno-win-controls");

    let cycle_theme_btn = Button::with_label("◐");
    cycle_theme_btn.add_css_class("juno-win-btn");
    cycle_theme_btn.set_tooltip_text(Some("Cycle Juno theme"));
    {
        let sc = shell_cfg.clone();
        let save_cb = on_apply_theme_and_save.clone();
        cycle_theme_btn.connect_clicked(move |_| {
            let mut next = sc.borrow().clone();
            let idx = THEME_ORDER
                .iter()
                .position(|k| *k == next.appearance.theme)
                .unwrap_or(4);
            next.appearance.theme = THEME_ORDER[(idx + 1) % THEME_ORDER.len()].to_string();
            *sc.borrow_mut() = next.clone();
            save_cb(next);
        });
    }
    top_capsule.append(&cycle_theme_btn);

    let settings_btn = Button::new();
    settings_btn.add_css_class("juno-win-btn");
    settings_btn.set_tooltip_text(Some("Command Panel & Boot Settings"));
    settings_btn.set_child(Some(&icon_image(IconKind::Settings, stroke, 14)));
    top_capsule.append(&settings_btn);

    let close_btn = Button::new();
    close_btn.add_css_class("juno-win-btn");
    close_btn.set_tooltip_text(Some("Close Command Panel"));
    close_btn.set_child(Some(&icon_image(IconKind::Close, stroke, 12)));
    let w_close = win.clone();
    close_btn.connect_clicked(move |_| w_close.set_visible(false));
    top_capsule.append(&close_btn);

    hero_top.append(&top_capsule);
    hero_fg.append(&hero_top);

    let hero_sep = GtkBox::new(Orientation::Horizontal, 0);
    hero_sep.add_css_class("juno-separator");
    hero_fg.append(&hero_sep);

    // --- Hero Inner Stack: main | settings | takeover ---
    let hero_stack = Stack::new();
    hero_stack.set_vexpand(true);
    hero_stack.set_hexpand(true);

    // VIEW A: Main Hero (Clock, Date, Juno v2 Studios, OS Tools, Day Progress)
    let hero_main = GtkBox::new(Orientation::Vertical, 10);
    hero_main.set_vexpand(true);

    let init_time_fmt = if init_cfg.command_panel.time_format == "24h" {
        "%H:%M"
    } else {
        "%I:%M %p"
    };
    let hero_clock = Label::new(Some(&Local::now().format(init_time_fmt).to_string()));
    hero_clock.add_css_class("juno-cmd-clock");
    hero_clock.set_halign(Align::Start);
    hero_main.append(&hero_clock);

    let hero_date = Label::new(Some(&Local::now().format("%A · %d %B %Y").to_string()));
    hero_date.add_css_class("juno-muted");
    hero_date.set_halign(Align::Start);
    hero_main.append(&hero_date);

    // Juno v2 Studio Launchers (opens native frameless juno-app windows)
    let studio_lbl = Label::new(Some("JUNO STUDIOS"));
    studio_lbl.add_css_class("juno-eyebrow");
    studio_lbl.set_halign(Align::Start);
    hero_main.append(&studio_lbl);

    let studio_row = GtkBox::new(Orientation::Horizontal, 5);
    for (label, view) in [
        ("Chat", "chat"),
        ("Word", "word"),
        ("Slides", "slides"),
        ("Gallery", "gallery"),
        ("Piano", "piano"),
    ] {
        let b = Button::with_label(label);
        b.add_css_class("juno-cmd-chip");
        b.set_hexpand(true);
        let w_hide = win.clone();
        b.connect_clicked(move |_| {
            spawn_bg("juno-app", &[view]);
            w_hide.set_visible(false);
        });
        studio_row.append(&b);
    }
    hero_main.append(&studio_row);

    // OS Workspace Tools
    let ws_lbl = Label::new(Some("WORKSPACES"));
    ws_lbl.add_css_class("juno-eyebrow");
    ws_lbl.set_halign(Align::Start);
    hero_main.append(&ws_lbl);

    let ws_row = GtkBox::new(Orientation::Horizontal, 5);
    for (icon, label, prog, args) in [
        (IconKind::Browser, "Zen", "juno-browser", vec![]),
        (IconKind::Terminal, "Term", "juno-terminal", vec![]),
        (IconKind::Devifer, "Devifer", "devifer", vec![]),
        (IconKind::Play, "Boot", "juno-lock", vec!["--preview-boot"]),
    ] {
        let b = Button::new();
        b.add_css_class("juno-cmd-chip");
        b.set_hexpand(true);
        let bi = GtkBox::new(Orientation::Horizontal, 5);
        bi.set_halign(Align::Center);
        bi.append(&icon_image(icon, stroke, 13));
        bi.append(&Label::new(Some(label)));
        b.set_child(Some(&bi));
        let w_hide = win.clone();
        b.connect_clicked(move |_| {
            spawn_bg(prog, &args);
            w_hide.set_visible(false);
        });
        ws_row.append(&b);
    }
    hero_main.append(&ws_row);

    let main_sp = GtkBox::new(Orientation::Vertical, 0);
    main_sp.set_vexpand(true);
    hero_main.append(&main_sp);

    // Razor-thin day progress bar along Hero bottom rim
    let day_bar = ProgressBar::new();
    day_bar.add_css_class("juno-progress");
    let now0 = Local::now();
    let day_frac = ((now0.hour() * 60 + now0.minute()) as f64 / 1440.0).clamp(0.02, 1.0);
    day_bar.set_fraction(day_frac);
    hero_main.append(&day_bar);

    hero_stack.add_named(&hero_main, Some("main"));

    // VIEW B: Settings Pane (strictly inside Control Panel, cleanly scrollable)
    let settings_scroll = ScrolledWindow::new();
    settings_scroll.set_policy(PolicyType::Never, PolicyType::Automatic);
    settings_scroll.set_vexpand(true);
    settings_scroll.set_hexpand(true);

    let settings_box = GtkBox::new(Orientation::Vertical, 8);
    settings_box.set_margin_end(4);

    let s_hdr = Label::new(Some("SETTINGS · COMMAND PANEL"));
    s_hdr.add_css_class("juno-eyebrow");
    s_hdr.set_halign(Align::Start);
    settings_box.append(&s_hdr);

    // Orientation selector (live gtk4-layer-shell anchor update)
    let orient_lbl = Label::new(Some("Panel Position"));
    orient_lbl.add_css_class("juno-muted");
    orient_lbl.set_halign(Align::Start);
    settings_box.append(&orient_lbl);

    let orient_row = GtkBox::new(Orientation::Horizontal, 5);
    let mut orient_btns: Vec<(String, Button)> = Vec::new();
    for (o_key, o_lbl) in [
        ("original", "Original (Right)"),
        ("central", "Central"),
        ("top_center", "Top Center"),
    ] {
        let b = Button::with_label(o_lbl);
        b.add_css_class("juno-cmd-chip");
        b.set_hexpand(true);
        let sc = shell_cfg.clone();
        let save_cb = on_apply_theme_and_save.clone();
        let os = o_key.to_string();
        b.connect_clicked(move |_| {
            let mut next = sc.borrow().clone();
            next.command_panel.orientation = os.clone();
            *sc.borrow_mut() = next.clone();
            save_cb(next);
        });
        orient_row.append(&b);
        orient_btns.push((o_key.to_string(), b));
    }
    settings_box.append(&orient_row);

    // Edition switcher
    let ed_row = GtkBox::new(Orientation::Horizontal, 5);
    let mut edition_btns: Vec<(String, Button)> = Vec::new();
    for (e_key, e_lbl) in [
        ("full_victus", "Full · Golden Ratio"),
        ("celeron_compact", "Compact · Celeron"),
    ] {
        let b = Button::with_label(e_lbl);
        b.add_css_class("juno-cmd-chip");
        b.set_hexpand(true);
        let sc = shell_cfg.clone();
        let save_cb = on_apply_theme_and_save.clone();
        let es = e_key.to_string();
        b.connect_clicked(move |_| {
            let mut next = sc.borrow().clone();
            next.edition.active = es.clone();
            if es == "full_victus" {
                next.command_panel.live_waves = true;
            }
            *sc.borrow_mut() = next.clone();
            save_cb(next);
        });
        ed_row.append(&b);
        edition_btns.push((e_key.to_string(), b));
    }
    settings_box.append(&ed_row);

    // Time format + Wallpaper mode
    let tf_row = GtkBox::new(Orientation::Horizontal, 5);
    for fmt in ["12h", "24h"] {
        let b = Button::with_label(fmt);
        b.add_css_class("juno-cmd-chip");
        let sc = shell_cfg.clone();
        let save_cb = on_apply_theme_and_save.clone();
        let fs_str = fmt.to_string();
        b.connect_clicked(move |_| {
            let mut next = sc.borrow().clone();
            next.command_panel.time_format = fs_str.clone();
            *sc.borrow_mut() = next.clone();
            save_cb(next);
        });
        tf_row.append(&b);
    }
    let wp_sp = GtkBox::new(Orientation::Horizontal, 0);
    wp_sp.set_hexpand(true);
    tf_row.append(&wp_sp);
    for wp_mode in ["theme", "photo", "video"] {
        let b = Button::with_label(wp_mode);
        b.add_css_class("juno-cmd-chip");
        let sc = shell_cfg.clone();
        let save_cb = on_apply_theme_and_save.clone();
        let wm = wp_mode.to_string();
        b.connect_clicked(move |_| {
            let mut next = sc.borrow().clone();
            next.wallpaper.mode = wm.clone();
            *sc.borrow_mut() = next.clone();
            save_cb(next);
        });
        tf_row.append(&b);
    }
    settings_box.append(&tf_row);

    let b_hdr = Label::new(Some("SETTINGS · BOOT SETTINGS"));
    b_hdr.add_css_class("juno-eyebrow");
    b_hdr.set_halign(Align::Start);
    settings_box.append(&b_hdr);

    let owner_row = GtkBox::new(Orientation::Horizontal, 5);
    let owner_entry = Entry::new();
    owner_entry.add_css_class("juno-entry");
    owner_entry.set_hexpand(true);
    owner_entry.set_placeholder_text(Some("Owner display name"));
    owner_entry.set_text(&boot_cfg.borrow().boot.owner_display_name);
    owner_row.append(&owner_entry);
    let save_owner = Button::with_label("Save");
    save_owner.add_css_class("juno-cmd-chip-active");
    {
        let bc = boot_cfg.clone();
        let oe = owner_entry.clone();
        let bsave = on_boot_save.clone();
        save_owner.connect_clicked(move |_| {
            let mut next = bc.borrow().clone();
            next.boot.owner_display_name = oe.text().trim().to_string();
            *bc.borrow_mut() = next.clone();
            bsave(next);
        });
    }
    owner_row.append(&save_owner);
    settings_box.append(&owner_row);

    let boot_phys_row = GtkBox::new(Orientation::Horizontal, 4);
    for t in ["subtle", "snappy", "deep"] {
        let b = Button::with_label(t);
        b.add_css_class("juno-cmd-chip");
        b.set_hexpand(true);
        let bc = boot_cfg.clone();
        let bsave = on_boot_save.clone();
        let ts = t.to_string();
        b.connect_clicked(move |_| {
            let mut next = bc.borrow().clone();
            next.boot.slingshot_tension = ts.clone();
            *bc.borrow_mut() = next.clone();
            bsave(next);
        });
        boot_phys_row.append(&b);
    }
    for wv in ["calm", "liquid", "surge"] {
        let b = Button::with_label(wv);
        b.add_css_class("juno-cmd-chip");
        b.set_hexpand(true);
        let bc = boot_cfg.clone();
        let bsave = on_boot_save.clone();
        let ws = wv.to_string();
        b.connect_clicked(move |_| {
            let mut next = bc.borrow().clone();
            next.boot.wave_energy = ws.clone();
            *bc.borrow_mut() = next.clone();
            bsave(next);
        });
        boot_phys_row.append(&b);
    }
    settings_box.append(&boot_phys_row);

    let takeover_cb = CheckButton::with_label("Boot Dev Notes Takeover");
    takeover_cb.set_active(boot_cfg.borrow().boot_notes_takeover.enabled);
    {
        let bc = boot_cfg.clone();
        let bsave = on_boot_save.clone();
        takeover_cb.connect_toggled(move |cb| {
            let mut next = bc.borrow().clone();
            next.boot_notes_takeover.enabled = cb.is_active();
            *bc.borrow_mut() = next.clone();
            bsave(next);
        });
    }
    settings_box.append(&takeover_cb);

    let hw_foot = Label::new(Some(&format!(
        "Profile: {} · Idle RAM budget: {} MB",
        profile.detected.profile, profile.edition.ram_budget_idle_mb
    )));
    hw_foot.add_css_class("juno-muted");
    hw_foot.set_halign(Align::Start);
    settings_box.append(&hw_foot);

    settings_scroll.set_child(Some(&settings_box));
    hero_stack.add_named(&settings_scroll, Some("settings"));

    // VIEW C: Boot Command Panel Dev Notes Takeover
    let dev_store = DeviferStore::load_or_default();
    let takeover_notes = if boot_cfg.borrow().boot_notes_takeover.enabled {
        dev_store.boot_takeover_notes(Utc::now())
    } else {
        Vec::new()
    };

    if !takeover_notes.is_empty() {
        let tv_box = GtkBox::new(Orientation::Vertical, 8);
        let th = GtkBox::new(Orientation::Horizontal, 6);
        let t_lbl = Label::new(Some("DEVIFER · BOOT NOTES"));
        t_lbl.add_css_class("juno-eyebrow");
        th.append(&t_lbl);
        let sp = GtkBox::new(Orientation::Horizontal, 0);
        sp.set_hexpand(true);
        th.append(&sp);
        let dismiss = Button::with_label("Dismiss");
        dismiss.add_css_class("juno-cmd-chip");
        let st_d = hero_stack.clone();
        dismiss.connect_clicked(move |_| st_d.set_visible_child_name("main"));
        th.append(&dismiss);
        tv_box.append(&th);

        for note in takeover_notes.into_iter().take(4) {
            let card_btn = Button::new();
            card_btn.add_css_class("juno-cmd-tile");
            let inner = GtkBox::new(Orientation::Vertical, 2);
            let nt = Label::new(Some(&format!("{} · {}", note.title, note.project_id)));
            nt.add_css_class("juno-heading");
            nt.set_halign(Align::Start);
            inner.append(&nt);
            let nb = Label::new(Some(&note.body));
            nb.add_css_class("juno-muted");
            nb.set_halign(Align::Start);
            nb.set_wrap(true);
            inner.append(&nb);
            card_btn.set_child(Some(&inner));

            let pid = note.project_id.clone();
            let w_tv = win.clone();
            card_btn.connect_clicked(move |_| {
                spawn_bg("devifer", &["--project", &pid]);
                w_tv.set_visible(false);
            });
            tv_box.append(&card_btn);
        }

        hero_stack.add_named(&tv_box, Some("takeover"));
        hero_stack.set_visible_child_name("takeover");
    } else {
        hero_stack.set_visible_child_name("main");
    }

    // Wire Settings gear toggle inside Hero top bar
    {
        let st_btn = hero_stack.clone();
        settings_btn.connect_clicked(move |_| {
            if st_btn.visible_child_name().as_deref() == Some("settings") {
                st_btn.set_visible_child_name("main");
            } else {
                st_btn.set_visible_child_name("settings");
            }
        });
    }

    hero_fg.append(&hero_stack);
    hero_overlay.add_overlay(&hero_fg);
    hero_overlay.set_measure_overlay(&hero_fg, true);
    slab.append(&hero_overlay);

    // =========================================================================
    // BOTTOM ROW (1fr): Split 1.618fr Left Hub : 1fr Right Date + Power/Focus
    // =========================================================================
    let bottom_row = GtkBox::new(Orientation::Horizontal, 10);
    bottom_row.set_hexpand(true);

    // --- Bottom-Left (1.618fr): Tabbed Hub (Themes | Quick) ---
    let hub_tile = GtkBox::new(Orientation::Vertical, 8);
    hub_tile.add_css_class("juno-cmd-tile");
    hub_tile.set_hexpand(true);

    let hub_tabs = GtkBox::new(Orientation::Horizontal, 4);
    let tab_themes = Button::with_label("Themes");
    tab_themes.add_css_class("juno-hub-tab-active");
    let tab_quick = Button::with_label("Quick");
    tab_quick.add_css_class("juno-hub-tab");
    hub_tabs.append(&tab_themes);
    hub_tabs.append(&tab_quick);
    hub_tile.append(&hub_tabs);

    let hub_stack = Stack::new();
    hub_stack.set_vexpand(true);

    // Hub Tab 1: 10 Official Juno Themes in 2-column grid (mirrors .cmd-theme-grid)
    let themes_page = GtkBox::new(Orientation::Vertical, 4);
    let mut theme_btns: Vec<(String, Button)> = Vec::new();
    for pair in THEMES.chunks(2) {
        let row = GtkBox::new(Orientation::Horizontal, 4);
        for spec in pair {
            let b = Button::with_label(spec.name);
            b.add_css_class("juno-cmd-chip");
            b.set_hexpand(true);
            let sc = shell_cfg.clone();
            let save_cb = on_apply_theme_and_save.clone();
            let key_s = spec.key.to_string();
            b.connect_clicked(move |_| {
                let mut next = sc.borrow().clone();
                next.appearance.theme = key_s.clone();
                *sc.borrow_mut() = next.clone();
                save_cb(next);
            });
            row.append(&b);
            theme_btns.push((spec.key.to_string(), b));
        }
        themes_page.append(&row);
    }
    hub_stack.add_named(&themes_page, Some("themes"));

    // Hub Tab 2: Quick Actions & Edition Summary
    let quick_page = GtkBox::new(Orientation::Vertical, 6);
    for (lbl, prog, args) in [
        ("Open Juno Settings", "juno-app", vec!["settings"]),
        ("Open Devifer", "devifer", vec![]),
        ("Lock Session (PAM)", "juno-lock", vec!["--lock"]),
        ("Preview 6.90s Boot", "juno-lock", vec!["--preview-boot"]),
    ] {
        let b = Button::with_label(lbl);
        b.add_css_class("juno-cmd-chip");
        b.set_halign(Align::Fill);
        let w_hide = win.clone();
        b.connect_clicked(move |_| {
            spawn_bg(prog, &args);
            w_hide.set_visible(false);
        });
        quick_page.append(&b);
    }

    let ed_status = Label::new(Some(if compact {
        "Celeron Compact · zero wave loops"
    } else {
        "Full Golden Ratio (1 : 1.618) · Liquid Waves"
    }));
    ed_status.add_css_class("juno-muted");
    ed_status.set_wrap(true);
    ed_status.set_halign(Align::Start);
    quick_page.append(&ed_status);
    hub_stack.add_named(&quick_page, Some("quick"));

    hub_stack.set_visible_child_name("themes");
    {
        let hs = hub_stack.clone();
        let t1 = tab_themes.clone();
        let t2 = tab_quick.clone();
        tab_themes.connect_clicked(move |_| {
            hs.set_visible_child_name("themes");
            t1.remove_css_class("juno-hub-tab");
            t1.add_css_class("juno-hub-tab-active");
            t2.remove_css_class("juno-hub-tab-active");
            t2.add_css_class("juno-hub-tab");
        });
    }
    {
        let hs = hub_stack.clone();
        let t1 = tab_themes.clone();
        let t2 = tab_quick.clone();
        tab_quick.connect_clicked(move |_| {
            hs.set_visible_child_name("quick");
            t2.remove_css_class("juno-hub-tab");
            t2.add_css_class("juno-hub-tab-active");
            t1.remove_css_class("juno-hub-tab-active");
            t1.add_css_class("juno-hub-tab");
        });
    }

    hub_tile.append(&hub_stack);
    bottom_row.append(&hub_tile);

    // --- Bottom-Right (1fr): 3-Tile Date Cluster + Interactive Battery / Pomodoro Ring ---
    let right_col = GtkBox::new(Orientation::Vertical, 8);
    right_col.set_width_request(144);

    // Top of right column: 3-tile Date cluster (Day Num + Weekday | Month + Year)
    let date_cluster = GtkBox::new(Orientation::Horizontal, 6);

    let day_stack = GtkBox::new(Orientation::Vertical, 6);
    day_stack.set_hexpand(true);

    let day_num_tile = GtkBox::new(Orientation::Vertical, 0);
    day_num_tile.add_css_class("juno-cmd-tile");
    day_num_tile.set_valign(Align::Center);
    let day_num_lbl = Label::new(Some(&Local::now().format("%d").to_string()));
    day_num_lbl.add_css_class("juno-cmd-day-big");
    day_num_tile.append(&day_num_lbl);
    day_stack.append(&day_num_tile);

    let weekday_tile = GtkBox::new(Orientation::Vertical, 0);
    weekday_tile.add_css_class("juno-cmd-tile");
    let weekday_lbl = Label::new(Some(&Local::now().format("%a").to_string().to_uppercase()));
    weekday_lbl.add_css_class("juno-cmd-weekday");
    weekday_tile.append(&weekday_lbl);
    day_stack.append(&weekday_tile);

    date_cluster.append(&day_stack);

    let month_tile = GtkBox::new(Orientation::Vertical, 2);
    month_tile.add_css_class("juno-cmd-tile");
    month_tile.set_valign(Align::Fill);
    month_tile.set_hexpand(true);
    let m_sp1 = GtkBox::new(Orientation::Vertical, 0);
    m_sp1.set_vexpand(true);
    let month_lbl = Label::new(Some(&Local::now().format("%b").to_string().to_uppercase()));
    month_lbl.add_css_class("juno-cmd-month");
    let year_lbl = Label::new(Some(&Local::now().format("%Y").to_string()));
    year_lbl.add_css_class("juno-cmd-year");
    let m_sp2 = GtkBox::new(Orientation::Vertical, 0);
    m_sp2.set_vexpand(true);
    month_tile.append(&m_sp1);
    month_tile.append(&month_lbl);
    month_tile.append(&year_lbl);
    month_tile.append(&m_sp2);
    date_cluster.append(&month_tile);

    right_col.append(&date_cluster);

    // Bottom of right column (1.618fr): Dual Battery % / 25-min Pomodoro Focus Ring
    let power_tile = GtkBox::new(Orientation::Vertical, 6);
    power_tile.add_css_class("juno-cmd-tile");
    power_tile.set_vexpand(true);

    let pomo_mode = Rc::new(Cell::new(false));
    let pomo_running = Rc::new(Cell::new(false));
    let pomo_secs = Rc::new(Cell::new(25u32 * 60));

    let power_ring = DrawingArea::new();
    power_ring.set_content_width(64);
    power_ring.set_content_height(64);
    power_ring.set_halign(Align::Center);
    {
        let sc = shell_cfg.clone();
        let pm = pomo_mode.clone();
        let ps = pomo_secs.clone();
        power_ring.set_draw_func(move |_, cr, w, h| {
            let cx = w as f64 * 0.5;
            let cy = h as f64 * 0.5;
            let r = (w.min(h) as f64 * 0.5) - 5.0;
            let theme = theme_by_key(&sc.borrow().appearance.theme);
            let (tr, tg, tb, _) = hex_to_rgba(theme.accent, 1.0);
            let (br, bg, bb, _) = hex_to_rgba(theme.brand, 1.0);
            let (ir, ig, ib, _) = hex_to_rgba(theme.ink, 1.0);

            // Track ring
            cr.set_line_width(3.0);
            cr.set_source_rgba(tr, tg, tb, 0.22);
            cr.arc(cx, cy, r, 0.0, std::f64::consts::TAU);
            let _ = cr.stroke();

            // Active fill arc
            let (frac, center_txt) = if pm.get() {
                let rem = ps.get();
                let f = (rem as f64 / (25.0 * 60.0)).clamp(0.0, 1.0);
                (f, format!("{:02}:{:02}", rem / 60, rem % 60))
            } else {
                let (pct, _chg, has_bat) = read_linux_battery();
                let f = (pct as f64 / 100.0).clamp(0.0, 1.0);
                let txt = if has_bat {
                    format!("{pct}%")
                } else {
                    "AC".to_string()
                };
                (f, txt)
            };

            let start = -std::f64::consts::FRAC_PI_2;
            let end = start + std::f64::consts::TAU * frac;
            cr.set_source_rgba(br, bg, bb, 0.92);
            cr.arc(cx, cy, r, start, end);
            let _ = cr.stroke();

            // Center readout
            cr.select_font_face(
                "Sans",
                gtk4::cairo::FontSlant::Normal,
                gtk4::cairo::FontWeight::Normal,
            );
            cr.set_font_size(if pm.get() { 11.5 } else { 13.0 });
            cr.set_source_rgba(ir, ig, ib, 0.96);
            if let Ok(ext) = cr.text_extents(&center_txt) {
                cr.move_to(cx - ext.width() * 0.5 - ext.x_bearing(), cy + ext.height() * 0.5);
                let _ = cr.show_text(&center_txt);
            }
        });
    }

    let ring_btn = Button::new();
    ring_btn.add_css_class("juno-ghost-btn");
    ring_btn.set_halign(Align::Center);
    ring_btn.set_tooltip_text(Some("Click to toggle Battery / 25-min Focus Timer"));
    ring_btn.set_child(Some(&power_ring));
    power_tile.append(&ring_btn);

    let power_sub = Label::new(Some("Power"));
    power_sub.add_css_class("juno-muted");
    power_sub.set_halign(Align::Center);
    power_tile.append(&power_sub);

    let pomo_ctrl_row = GtkBox::new(Orientation::Horizontal, 4);
    pomo_ctrl_row.set_halign(Align::Center);
    pomo_ctrl_row.set_visible(false);

    let pomo_toggle = Button::with_label("Start");
    pomo_toggle.add_css_class("juno-cmd-chip-active");
    let pomo_reset = Button::with_label("↺");
    pomo_reset.add_css_class("juno-cmd-chip");
    pomo_ctrl_row.append(&pomo_toggle);
    pomo_ctrl_row.append(&pomo_reset);
    power_tile.append(&pomo_ctrl_row);

    let lock_btn = Button::new();
    lock_btn.add_css_class("juno-cmd-chip");
    let lk_in = GtkBox::new(Orientation::Horizontal, 5);
    lk_in.set_halign(Align::Center);
    lk_in.append(&icon_image(IconKind::Power, stroke, 12));
    lk_in.append(&Label::new(Some("Lock")));
    lock_btn.set_child(Some(&lk_in));
    {
        let w_lk = win.clone();
        lock_btn.connect_clicked(move |_| {
            spawn_bg("juno-lock", &["--lock"]);
            w_lk.set_visible(false);
        });
    }
    power_tile.append(&lock_btn);

    // Wire Battery <-> Focus mode toggle
    {
        let pm = pomo_mode.clone();
        let pr = power_ring.clone();
        let ps_lbl = power_sub.clone();
        let pc_row = pomo_ctrl_row.clone();
        let lk_b = lock_btn.clone();
        ring_btn.connect_clicked(move |_| {
            let next = !pm.get();
            pm.set(next);
            pc_row.set_visible(next);
            lk_b.set_visible(!next);
            ps_lbl.set_text(if next { "Focus 25m" } else { "Power" });
            pr.queue_draw();
        });
    }
    {
        let prun = pomo_running.clone();
        let pt = pomo_toggle.clone();
        pomo_toggle.connect_clicked(move |_| {
            let next = !prun.get();
            prun.set(next);
            pt.set_label(if next { "Pause" } else { "Start" });
        });
    }
    {
        let prun = pomo_running.clone();
        let psec = pomo_secs.clone();
        let pt = pomo_toggle.clone();
        let pr = power_ring.clone();
        pomo_reset.connect_clicked(move |_| {
            prun.set(false);
            psec.set(25 * 60);
            pt.set_label("Start");
            pr.queue_draw();
        });
    }

    // 1s Pomodoro ticker + clock/date refresh
    {
        let prun = pomo_running.clone();
        let psec = pomo_secs.clone();
        let pr = power_ring.clone();
        let pt = pomo_toggle.clone();
        let hc = hero_clock.clone();
        let hd = hero_date.clone();
        let dn = day_num_lbl.clone();
        let wd = weekday_lbl.clone();
        let mn = month_lbl.clone();
        let yr = year_lbl.clone();
        let db = day_bar.clone();
        let sc = shell_cfg.clone();
        let tick_counter = Cell::new(0u32);
        glib::timeout_add_seconds_local(1, move || {
            if prun.get() {
                let cur = psec.get();
                if cur > 0 {
                    psec.set(cur - 1);
                    pr.queue_draw();
                } else {
                    prun.set(false);
                    pt.set_label("Start");
                    spawn_bg("juno-shell", &["--notify", "Juno Focus", "25-minute focus session complete."]);
                }
            }
            let c = tick_counter.get().wrapping_add(1);
            tick_counter.set(c);
            if c % 15 == 0 {
                let now = Local::now();
                let fmt = if sc.borrow().command_panel.time_format == "24h" {
                    "%H:%M"
                } else {
                    "%I:%M %p"
                };
                hc.set_text(&now.format(fmt).to_string());
                hd.set_text(&now.format("%A · %d %B %Y").to_string());
                dn.set_text(&now.format("%d").to_string());
                wd.set_text(&now.format("%a").to_string().to_uppercase());
                mn.set_text(&now.format("%b").to_string().to_uppercase());
                yr.set_text(&now.format("%Y").to_string());
                let frac = ((now.hour() * 60 + now.minute()) as f64 / 1440.0).clamp(0.02, 1.0);
                db.set_fraction(frac);
                pr.queue_draw();
            }
            glib::ControlFlow::Continue
        });
    }

    right_col.append(&power_tile);
    bottom_row.append(&right_col);
    slab.append(&bottom_row);

    win.set_child(Some(&slab));
    win.set_visible(false);

    let handle = Rc::new(CommandPanelHandle {
        win,
        wave_area,
        theme_subtitle,
        ed_status,
        orient_btns,
        edition_btns,
        theme_btns,
        hero_clock,
        power_ring,
    });
    handle.apply_layout(&init_cfg);
    handle
}
