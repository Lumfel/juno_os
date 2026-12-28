//! Juno OS 1.0 — Smoked Liquid Glass Command Panel Shell Chrome & Settings Host (`Super_L`).
//!
//! Guardrails (`rules.md`):
//! - **Full / HP Victus Edition**: Golden Ratio (`1 : 1.618`) Fibonacci slab with theme-synced
//!   Cairo Liquid Waves (also previewable live in VirtualBox when `full_victus` is selected).
//! - **Intel Celeron Compact Edition**: Compact single-tier layout with zero Cairo wave loops.
//! - **Settings gear strictly inside Control Panel top bar** (`Settings -> Command Panel`
//!   and `Settings -> Boot Settings` persisted to `shell.toml` and `boot.toml`).
//! - **Whole-panel Boot Command Panel Dev Notes takeover**: click a note card to open Devifer
//!   on that project; dismiss to reveal the Command Panel.

use chrono::{Local, Utc};
use gtk4::glib;
use gtk4::prelude::*;
use gtk4::{
    Align, Application, ApplicationWindow, Box as GtkBox, Button, CheckButton, DrawingArea, Entry,
    Label, Orientation, ProgressBar, Stack,
};
use gtk4_layer_shell::{Edge, KeyboardMode, Layer, LayerShell};
use juno_config::{BootConfig, DeviferStore, HardwareProfile, ShellConfig};
use juno_theme::{
    clam_pearl_image, draw_liquid_wave_band, hex_to_rgba, icon_image, theme_by_key, IconKind,
    THEME_ORDER,
};
use std::cell::{Cell, RefCell};
use std::process::Command;
use std::rc::Rc;
use std::time::Duration;

fn spawn_bg(prog: &str, args: &[&str]) {
    let _ = Command::new(prog).args(args).spawn();
}

pub struct CommandPanelHandle {
    pub win: ApplicationWindow,
    home_box: GtkBox,
    wave_area: DrawingArea,
    side_card: GtkBox,
    ed_status: Label,
}

impl CommandPanelHandle {
    /// Live-relayout between Full Golden Ratio (`1 : 1.618` + waves) and Celeron Compact.
    pub fn apply_edition_layout(&self, cfg: &ShellConfig) {
        let compact = cfg.is_compact();
        self.win.set_default_size(
            if compact { 580 } else { 980 },
            if compact { 440 } else { 570 },
        );
        self.home_box.set_orientation(if compact {
            Orientation::Vertical
        } else {
            Orientation::Horizontal
        });
        let show_waves = !compact && cfg.command_panel.live_waves;
        self.wave_area.set_visible(show_waves);
        self.wave_area.set_content_height(if show_waves { 84 } else { 0 });
        self.side_card.set_width_request(if compact { 220 } else { 340 });
        self.ed_status.set_text(if compact {
            "Active layout: Celeron Compact (single-tier, zero wave loops)"
        } else {
            "Active layout: Full / Victus Golden Ratio (1 : 1.618, Liquid Waves)"
        });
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
    let compact = shell_cfg.borrow().is_compact();
    let stroke = theme_by_key(&shell_cfg.borrow().appearance.theme).ink;

    let win = ApplicationWindow::builder()
        .application(app)
        .title("Juno Command Panel")
        .decorated(false)
        .default_width(if compact { 580 } else { 980 })
        .default_height(if compact { 440 } else { 570 })
        .build();

    if gtk4_layer_shell::is_supported() {
        win.init_layer_shell();
        win.set_layer(Layer::Overlay);
        win.set_anchor(Edge::Top, true);
        win.set_margin(Edge::Top, 46);
        win.set_keyboard_mode(KeyboardMode::OnDemand);
    }

    let outer = GtkBox::new(Orientation::Vertical, 10);
    outer.add_css_class("juno-pane-solid");
    outer.set_margin_start(10);
    outer.set_margin_end(10);
    outer.set_margin_top(10);
    outer.set_margin_bottom(10);

    // Control Panel Top Bar (Settings gear lives STRICTLY here; zero noisy debug pills)
    let topbar = GtkBox::new(Orientation::Horizontal, 10);
    topbar.set_margin_start(16);
    topbar.set_margin_end(14);
    topbar.set_margin_top(12);
    topbar.set_margin_bottom(2);

    topbar.append(&clam_pearl_image(20));

    let title = Label::new(Some("JUNO COMMAND PANEL"));
    title.add_css_class("juno-eyebrow");
    topbar.append(&title);

    let spacer = GtkBox::new(Orientation::Horizontal, 0);
    spacer.set_hexpand(true);
    topbar.append(&spacer);

    let settings_btn = Button::new();
    settings_btn.add_css_class("juno-ghost-btn");
    let s_inner = GtkBox::new(Orientation::Horizontal, 6);
    s_inner.append(&icon_image(IconKind::Settings, stroke, 15));
    let s_lbl = Label::new(Some("Settings"));
    s_lbl.add_css_class("juno-muted");
    s_inner.append(&s_lbl);
    settings_btn.set_child(Some(&s_inner));
    topbar.append(&settings_btn);

    let close_capsule = GtkBox::new(Orientation::Horizontal, 0);
    close_capsule.add_css_class("juno-win-controls");
    let close_btn = Button::new();
    close_btn.add_css_class("juno-win-btn");
    close_btn.set_child(Some(&icon_image(IconKind::Close, stroke, 12)));
    let w_close = win.clone();
    close_btn.connect_clicked(move |_| w_close.set_visible(false));
    close_capsule.append(&close_btn);
    topbar.append(&close_capsule);

    outer.append(&topbar);

    let sep = GtkBox::new(Orientation::Horizontal, 0);
    sep.add_css_class("juno-separator");
    outer.append(&sep);

    // Main stack: takeover | home | settings
    let stack = Stack::new();
    stack.set_vexpand(true);
    stack.set_margin_start(16);
    stack.set_margin_end(16);
    stack.set_margin_bottom(16);

    // === VIEW 1: HOME (Golden Ratio 1 : 1.618 on Full vs Single-Tier on Celeron Compact) ===
    let home_box = GtkBox::new(
        if compact {
            Orientation::Vertical
        } else {
            Orientation::Horizontal
        },
        12,
    );

    // Phi-1 Hero slab (1.618 proportion on Full)
    let hero_card = GtkBox::new(Orientation::Vertical, 12);
    hero_card.add_css_class("juno-hero-card");
    hero_card.set_hexpand(true);

    let wave_phase = Rc::new(Cell::new(0.0f64));
    let wave_area = DrawingArea::new();
    let show_waves = !compact && shell_cfg.borrow().command_panel.live_waves;
    wave_area.set_content_height(if show_waves { 84 } else { 0 });
    wave_area.set_hexpand(true);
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
                h as f64 * 0.44,
                ph,
                9.5,
                (r1, g1, b1),
                0.42,
                false,
            );
            draw_liquid_wave_band(
                cr,
                w as f64,
                h as f64,
                h as f64 * 0.62,
                -ph * 0.82,
                6.5,
                (r2, g2, b2),
                0.34,
                true,
            );
        });
    }
    hero_card.append(&wave_area);

    {
        let wp_t = wave_phase.clone();
        let wa_t = wave_area.clone();
        let win_t = win.clone();
        let sc_t = shell_cfg.clone();
        glib::timeout_add_local(Duration::from_millis(66), move || {
            let cfg = sc_t.borrow();
            if win_t.is_visible() && !cfg.is_compact() && cfg.command_panel.live_waves {
                wp_t.set(wp_t.get() + 0.075);
                wa_t.queue_draw();
            }
            glib::ControlFlow::Continue
        });
    }

    let hero_clock = Label::new(Some(&Local::now().format("%H:%M").to_string()));
    hero_clock.add_css_class("juno-clock-hero");
    hero_clock.set_halign(Align::Start);
    hero_card.append(&hero_clock);

    let hero_date = Label::new(Some(&Local::now().format("%A · %d %B %Y").to_string()));
    hero_date.add_css_class("juno-muted");
    hero_date.set_halign(Align::Start);
    hero_card.append(&hero_date);

    let launch_lbl = Label::new(Some("WORKSPACES & TOOLS"));
    launch_lbl.add_css_class("juno-eyebrow");
    launch_lbl.set_halign(Align::Start);
    hero_card.append(&launch_lbl);

    let launchers = GtkBox::new(Orientation::Horizontal, 6);
    for (icon, label, prog, args) in [
        (IconKind::Browser, "Zen Browser", "juno-browser", vec![]),
        (IconKind::Terminal, "Terminal", "juno-terminal", vec![]),
        (IconKind::Devifer, "Devifer", "devifer", vec![]),
        (
            IconKind::Play,
            "6.90s Boot",
            "juno-lock",
            vec!["--preview-boot"],
        ),
    ] {
        let b = Button::new();
        b.add_css_class("juno-btn");
        let bi = GtkBox::new(Orientation::Horizontal, 6);
        bi.append(&icon_image(icon, stroke, 15));
        bi.append(&Label::new(Some(label)));
        b.set_child(Some(&bi));
        let w_hide = win.clone();
        b.connect_clicked(move |_| {
            spawn_bg(prog, &args);
            w_hide.set_visible(false);
        });
        launchers.append(&b);
    }
    hero_card.append(&launchers);

    let pbar = ProgressBar::new();
    pbar.add_css_class("juno-progress");
    pbar.set_fraction(0.618);
    hero_card.append(&pbar);

    home_box.append(&hero_card);

    // Phi-2/3 Right Fibonacci column (1.0 proportion on Full; stacked below on Celeron)
    let side_card = GtkBox::new(Orientation::Vertical, 10);
    side_card.set_width_request(if compact { 220 } else { 340 });

    // Top right hub: 10 Official Juno Themes
    let theme_hub = GtkBox::new(Orientation::Vertical, 8);
    theme_hub.add_css_class("juno-card");
    theme_hub.set_vexpand(true);

    let quick_hdr = Label::new(Some("JUNO THEMES"));
    quick_hdr.add_css_class("juno-eyebrow");
    quick_hdr.set_halign(Align::Start);
    theme_hub.append(&quick_hdr);

    let theme_grid_top = GtkBox::new(Orientation::Horizontal, 4);
    let theme_grid_bot = GtkBox::new(Orientation::Horizontal, 4);
    for (idx, key) in THEME_ORDER.iter().enumerate() {
        let b = Button::with_label(key);
        b.add_css_class("juno-btn");
        b.set_hexpand(true);
        let sc = shell_cfg.clone();
        let save_cb = on_apply_theme_and_save.clone();
        let key_s = (*key).to_string();
        b.connect_clicked(move |_| {
            let mut next = sc.borrow().clone();
            next.appearance.theme = key_s.clone();
            *sc.borrow_mut() = next.clone();
            save_cb(next);
        });
        if idx < 5 {
            theme_grid_top.append(&b);
        } else {
            theme_grid_bot.append(&b);
        }
    }
    theme_hub.append(&theme_grid_top);
    theme_hub.append(&theme_grid_bot);

    let ed_status = Label::new(Some(if compact {
        "Active layout: Celeron Compact (single-tier, zero wave loops)"
    } else {
        "Active layout: Full / Victus Golden Ratio (1 : 1.618, Liquid Waves)"
    }));
    ed_status.add_css_class("juno-muted");
    ed_status.set_wrap(true);
    ed_status.set_halign(Align::Start);
    theme_hub.append(&ed_status);

    side_card.append(&theme_hub);

    // Bottom right golden split: Date tile + Lock/Power action
    let bottom_row = GtkBox::new(Orientation::Horizontal, 10);
    let date_tile = GtkBox::new(Orientation::Vertical, 3);
    date_tile.add_css_class("juno-card");
    date_tile.set_hexpand(true);
    let dt_k = Label::new(Some("TODAY"));
    dt_k.add_css_class("juno-eyebrow");
    dt_k.set_halign(Align::Start);
    let dt_v = Label::new(Some(&Local::now().format("%a %d %b").to_string()));
    dt_v.add_css_class("juno-heading");
    dt_v.set_halign(Align::Start);
    date_tile.append(&dt_k);
    date_tile.append(&dt_v);
    bottom_row.append(&date_tile);

    let lock_now = Button::new();
    lock_now.add_css_class("juno-btn-active");
    let lk_box = GtkBox::new(Orientation::Horizontal, 6);
    lk_box.append(&icon_image(IconKind::Power, stroke, 15));
    lk_box.append(&Label::new(Some("Lock")));
    lock_now.set_child(Some(&lk_box));
    let w_lock = win.clone();
    lock_now.connect_clicked(move |_| {
        spawn_bg("juno-lock", &["--lock"]);
        w_lock.set_visible(false);
    });
    bottom_row.append(&lock_now);
    side_card.append(&bottom_row);

    home_box.append(&side_card);
    stack.add_named(&home_box, Some("home"));

    // === VIEW 2: SETTINGS (Strictly inside Control Panel!) ===
    let settings_box = GtkBox::new(Orientation::Vertical, 10);
    settings_box.add_css_class("juno-card");

    let s_hdr = Label::new(Some("SETTINGS · COMMAND PANEL"));
    s_hdr.add_css_class("juno-eyebrow");
    s_hdr.set_halign(Align::Start);
    settings_box.append(&s_hdr);

    // Orientation pills
    let orient_row = GtkBox::new(Orientation::Horizontal, 6);
    orient_row.append(&Label::new(Some("Orientation:")));
    for o in ["original", "central", "top_center"] {
        let b = Button::with_label(o);
        b.add_css_class("juno-btn");
        let sc = shell_cfg.clone();
        let save_cb = on_apply_theme_and_save.clone();
        let os = o.to_string();
        b.connect_clicked(move |_| {
            let mut next = sc.borrow().clone();
            next.command_panel.orientation = os.clone();
            *sc.borrow_mut() = next.clone();
            save_cb(next);
        });
        orient_row.append(&b);
    }
    settings_box.append(&orient_row);

    // Edition switchers (respects live Full Golden Ratio preview even in VirtualBox!)
    let ed_row = GtkBox::new(Orientation::Horizontal, 6);
    ed_row.append(&Label::new(Some("Edition:")));
    for (e, label) in [
        ("full_victus", "Full · Golden Ratio"),
        ("celeron_compact", "Compact · Celeron"),
    ] {
        let b = Button::with_label(label);
        b.add_css_class("juno-btn");
        let sc = shell_cfg.clone();
        let save_cb = on_apply_theme_and_save.clone();
        let es = e.to_string();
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
    }
    settings_box.append(&ed_row);

    // Time format + Wallpaper mode
    let tf_row = GtkBox::new(Orientation::Horizontal, 6);
    tf_row.append(&Label::new(Some("Clock:")));
    for fmt in ["12h", "24h"] {
        let b = Button::with_label(fmt);
        b.add_css_class("juno-btn");
        let sc = shell_cfg.clone();
        let save_cb = on_apply_theme_and_save.clone();
        let fs = fmt.to_string();
        b.connect_clicked(move |_| {
            let mut next = sc.borrow().clone();
            next.command_panel.time_format = fs.clone();
            *sc.borrow_mut() = next.clone();
            save_cb(next);
        });
        tf_row.append(&b);
    }
    tf_row.append(&Label::new(Some("   Wallpaper:")));
    for wp_mode in ["theme", "photo", "video"] {
        let b = Button::with_label(wp_mode);
        b.add_css_class("juno-btn");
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

    let b_hdr = Label::new(Some("SETTINGS · BOOT SETTINGS (~/.config/juno/boot.toml)"));
    b_hdr.add_css_class("juno-eyebrow");
    b_hdr.set_halign(Align::Start);
    settings_box.append(&b_hdr);

    let owner_row = GtkBox::new(Orientation::Horizontal, 6);
    owner_row.append(&Label::new(Some("Owner Name:")));
    let owner_entry = Entry::new();
    owner_entry.add_css_class("juno-entry");
    owner_entry.set_hexpand(true);
    owner_entry.set_text(&boot_cfg.borrow().boot.owner_display_name);
    owner_row.append(&owner_entry);
    let save_owner = Button::with_label("Save");
    save_owner.add_css_class("juno-btn-active");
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

    let boot_phys_row = GtkBox::new(Orientation::Horizontal, 6);
    boot_phys_row.append(&Label::new(Some("Slingshot:")));
    for t in ["subtle", "snappy", "deep"] {
        let b = Button::with_label(t);
        b.add_css_class("juno-btn");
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
    boot_phys_row.append(&Label::new(Some("  Wave:")));
    for wv in ["calm", "liquid", "surge"] {
        let b = Button::with_label(wv);
        b.add_css_class("juno-btn");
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

    let takeover_cb = CheckButton::with_label("Enable Boot Command Panel Dev Notes Takeover");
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
        "Hardware profile: {}  |  RAM idle target: {} MB  |  zram: zstd",
        profile.detected.profile, profile.edition.ram_budget_idle_mb
    )));
    hw_foot.add_css_class("juno-muted");
    hw_foot.set_halign(Align::Start);
    settings_box.append(&hw_foot);

    stack.add_named(&settings_box, Some("settings"));

    // === VIEW 3: WHOLE-PANEL BOOT COMMAND PANEL DEV NOTES TAKEOVER ===
    let dev_store = DeviferStore::load_or_default();
    let takeover_notes = if boot_cfg.borrow().boot_notes_takeover.enabled {
        dev_store.boot_takeover_notes(Utc::now())
    } else {
        Vec::new()
    };

    if !takeover_notes.is_empty() {
        let tv_box = GtkBox::new(Orientation::Vertical, 10);
        tv_box.add_css_class("juno-takeover");

        let th = GtkBox::new(Orientation::Horizontal, 8);
        let t_lbl = Label::new(Some("DEVIFER · BOOT DEV NOTES"));
        t_lbl.add_css_class("juno-eyebrow");
        th.append(&t_lbl);
        let sp = GtkBox::new(Orientation::Horizontal, 0);
        sp.set_hexpand(true);
        th.append(&sp);
        let dismiss = Button::with_label("Dismiss to Command Panel");
        dismiss.add_css_class("juno-btn");
        let st_d = stack.clone();
        dismiss.connect_clicked(move |_| st_d.set_visible_child_name("home"));
        th.append(&dismiss);
        tv_box.append(&th);

        for note in takeover_notes {
            let card_btn = Button::new();
            card_btn.add_css_class("juno-card");
            let inner = GtkBox::new(Orientation::Vertical, 4);
            let nt = Label::new(Some(&format!("{}  ·  {}", note.title, note.project_id)));
            nt.add_css_class("juno-heading");
            nt.set_halign(Align::Start);
            inner.append(&nt);
            let nb = Label::new(Some(&note.body));
            nb.add_css_class("juno-muted");
            nb.set_halign(Align::Start);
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

        stack.add_named(&tv_box, Some("takeover"));
        stack.set_visible_child_name("takeover");
    } else {
        stack.set_visible_child_name("home");
    }

    // Wire Settings gear toggle
    {
        let st_btn = stack.clone();
        let lbl_ref = s_lbl.clone();
        settings_btn.connect_clicked(move |_| {
            if st_btn.visible_child_name().as_deref() == Some("settings") {
                st_btn.set_visible_child_name("home");
                lbl_ref.set_text("Settings");
            } else {
                st_btn.set_visible_child_name("settings");
                lbl_ref.set_text("Back");
            }
        });
    }

    // Hero clock update
    {
        let hc = hero_clock.clone();
        let sc = shell_cfg.clone();
        glib::timeout_add_seconds_local(15, move || {
            let fmt = if sc.borrow().command_panel.time_format == "24h" {
                "%H:%M"
            } else {
                "%I:%M %p"
            };
            hc.set_text(&Local::now().format(fmt).to_string());
            glib::ControlFlow::Continue
        });
    }

    outer.append(&stack);
    win.set_child(Some(&outer));
    win.set_visible(false);

    Rc::new(CommandPanelHandle {
        win,
        home_box,
        wave_area,
        side_card,
        ed_status,
    })
}
