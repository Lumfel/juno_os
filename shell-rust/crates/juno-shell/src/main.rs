//! Juno OS 1.0 — `juno-shell` Wayland Desktop Shell (`wlr-layer-shell`).
//!
//! Client commands (forwarded over Unix socket to running daemon):
//! - `juno-shell --toggle-panel`   (`niri` `Super_L` binding)
//! - `juno-shell --show-panel`
//! - `juno-shell --hide-panel`
//! - `juno-shell --reload-config`
//! - `juno-shell --notify <title> <body>`
//!
//! Run with no args to start the desktop shell daemon (wallpaper + bar + dock + panel + notifications).

mod bar;
mod command_panel;
mod dock;
mod ipc;
mod notifications;
mod wallpaper;

use command_panel::CommandPanelHandle;
use gtk4::glib;
use gtk4::prelude::*;
use gtk4::{Application, CssProvider, Label};
use ipc::IpcCommand;
use juno_config::{BootConfig, HardwareProfile, ShellConfig};
use juno_theme::{generate_liquid_glass_css, theme_by_key};
use std::cell::RefCell;
use std::env;
use std::fs;
use std::rc::Rc;
use std::sync::mpsc;
use std::time::{Duration, SystemTime};

fn apply_css_provider(provider: &CssProvider, theme_key: &str, compact: bool) {
    let css = generate_liquid_glass_css(theme_by_key(theme_key), compact);
    provider.load_from_string(&css);
}

fn handle_client_cli() -> bool {
    let args: Vec<String> = env::args().skip(1).collect();
    if args.is_empty() || args[0] == "--daemon" {
        return false;
    }
    let result = match args[0].as_str() {
        "--toggle-panel" => ipc::send_command("toggle-panel"),
        "--show-panel" => ipc::send_command("show-panel"),
        "--hide-panel" => ipc::send_command("hide-panel"),
        "--reload-config" => ipc::send_command("reload-config"),
        "--notify" => {
            let title = args.get(1).map(String::as_str).unwrap_or("Juno OS");
            let body = args.get(2).map(String::as_str).unwrap_or("");
            ipc::send_command(&format!("notify {title}\t{body}"))
        }
        "--help" | "-h" => {
            println!("Usage: juno-shell [--daemon | --toggle-panel | --show-panel | --hide-panel | --reload-config | --notify <title> <body>]");
            return true;
        }
        _ => {
            eprintln!("Unknown flag: {}", args[0]);
            std::process::exit(2);
        }
    };
    if let Err(err) = result {
        eprintln!("[juno-shell] {err}");
        std::process::exit(1);
    }
    true
}

fn main() {
    if handle_client_cli() {
        return;
    }

    if ipc::is_daemon_running() {
        eprintln!(
            "[juno-shell] Daemon already running on {}; refusing duplicate bar/dock instance.",
            ipc::socket_path().display()
        );
        return;
    }

    let app = Application::builder()
        .application_id("org.junoos.shell")
        .build();

    app.connect_activate(|app| {
        let profile = HardwareProfile::load_or_default();
        let initial_shell = ShellConfig::load_or_default().effective_for_profile(&profile);
        let initial_boot = BootConfig::load_or_default();

        let shell_cfg = Rc::new(RefCell::new(initial_shell.clone()));
        let boot_cfg = Rc::new(RefCell::new(initial_boot));

        let css_provider = CssProvider::new();
        apply_css_provider(
            &css_provider,
            &initial_shell.appearance.theme,
            initial_shell.is_compact(),
        );
        if let Some(display) = gtk4::gdk::Display::default() {
            gtk4::style_context_add_provider_for_display(
                &display,
                &css_provider,
                gtk4::STYLE_PROVIDER_PRIORITY_APPLICATION,
            );
        }

        // Native Layer::Background atmospheric wallpaper + Mond clock
        let wallpaper_surface = Rc::new(wallpaper::WallpaperSurface::new(app, initial_shell.clone()));

        let notif_badge = Label::new(Some(""));
        let notif_center = Rc::new(notifications::NotificationCenter::new(app, notif_badge.clone()));
        notifications::start_devifer_poller(notif_center.clone());

        let css_ref = css_provider.clone();
        let panel_ref: Rc<RefCell<Option<Rc<CommandPanelHandle>>>> = Rc::new(RefCell::new(None));
        let dock_ref: Rc<RefCell<Option<gtk4::ApplicationWindow>>> = Rc::new(RefCell::new(None));

        let toggle_panel: Rc<dyn Fn()> = {
            let p_ref = panel_ref.clone();
            Rc::new(move || {
                if let Some(handle) = p_ref.borrow().as_ref() {
                    let next = !handle.win.is_visible();
                    handle.win.set_visible(next);
                }
            })
        };

        let on_shell_save: Rc<dyn Fn(ShellConfig)> = {
            let css = css_ref.clone();
            let d_ref = dock_ref.clone();
            let p_ref = panel_ref.clone();
            let wp_ref = wallpaper_surface.clone();
            let sc_ref = shell_cfg.clone();
            let prof = profile.clone();
            Rc::new(move |cfg| {
                let effective = cfg.effective_for_profile(&prof);
                let _ = effective.save_to_default();
                *sc_ref.borrow_mut() = effective.clone();
                apply_css_provider(&css, &effective.appearance.theme, effective.is_compact());
                wp_ref.refresh(&effective);
                if let Some(handle) = p_ref.borrow().as_ref() {
                    handle.apply_layout(&effective);
                }
                if let Some(dock_win) = d_ref.borrow().as_ref() {
                    dock::apply_dock_edge(dock_win, &effective.taskbar.dock_edge);
                }
            })
        };

        let on_boot_save: Rc<dyn Fn(BootConfig)> = Rc::new(|cfg| {
            let _ = cfg.save_to_default();
        });

        let _bar_win = bar::build_top_bar(
            app,
            shell_cfg.clone(),
            toggle_panel.clone(),
            on_shell_save.clone(),
            notif_badge,
        );

        let dock_win = dock::build_dock(
            app,
            &initial_shell.taskbar.dock_edge,
            &initial_shell.appearance.theme,
            toggle_panel.clone(),
        );
        *dock_ref.borrow_mut() = Some(dock_win);

        let panel_handle = command_panel::build_command_panel(
            app,
            shell_cfg.clone(),
            boot_cfg.clone(),
            profile.clone(),
            on_shell_save.clone(),
            on_boot_save,
        );
        *panel_ref.borrow_mut() = Some(panel_handle);

        // Start Unix socket IPC listener
        let (tx, rx) = mpsc::channel::<IpcCommand>();
        if let Err(err) = ipc::spawn_listener(tx) {
            eprintln!("[juno-shell] IPC listener warning: {err}");
        }

        let p_ipc = panel_ref.clone();
        let d_ipc = dock_ref.clone();
        let n_ipc = notif_center.clone();
        let sc_ipc = shell_cfg.clone();
        let css_ipc = css_ref.clone();
        let wp_ipc = wallpaper_surface.clone();
        let prof_ipc = profile.clone();
        glib::timeout_add_local(Duration::from_millis(80), move || {
            while let Ok(cmd) = rx.try_recv() {
                match cmd {
                    IpcCommand::TogglePanel => {
                        if let Some(handle) = p_ipc.borrow().as_ref() {
                            handle.win.set_visible(!handle.win.is_visible());
                        }
                    }
                    IpcCommand::ShowPanel => {
                        if let Some(handle) = p_ipc.borrow().as_ref() {
                            handle.win.set_visible(true);
                        }
                    }
                    IpcCommand::HidePanel => {
                        if let Some(handle) = p_ipc.borrow().as_ref() {
                            handle.win.set_visible(false);
                        }
                    }
                    IpcCommand::ReloadConfig => {
                        let reloaded = ShellConfig::load_or_default().effective_for_profile(&prof_ipc);
                        apply_css_provider(&css_ipc, &reloaded.appearance.theme, reloaded.is_compact());
                        wp_ipc.refresh(&reloaded);
                        if let Some(handle) = p_ipc.borrow().as_ref() {
                            handle.apply_layout(&reloaded);
                        }
                        if let Some(dock_win) = d_ipc.borrow().as_ref() {
                            dock::apply_dock_edge(dock_win, &reloaded.taskbar.dock_edge);
                        }
                        *sc_ipc.borrow_mut() = reloaded;
                    }
                    IpcCommand::Notify { title, body } => {
                        n_ipc.push(&title, &body, None);
                    }
                }
            }
            glib::ControlFlow::Continue
        });

        // Lightweight shell.toml mtime watcher: hot-switches theme, ambient animation & grain
        // whenever shell.toml is updated externally or by Juno v2 without restarting juno-shell.
        let watch_path = ShellConfig::default_path();
        let last_mtime = RefCell::new(
            fs::metadata(&watch_path)
                .and_then(|m| m.modified())
                .unwrap_or(SystemTime::UNIX_EPOCH),
        );
        let p_w = panel_ref.clone();
        let d_w = dock_ref.clone();
        let sc_w = shell_cfg.clone();
        let css_w = css_ref.clone();
        let wp_w = wallpaper_surface.clone();
        let prof_w = profile.clone();
        glib::timeout_add_seconds_local(2, move || {
            let Ok(mtime) = fs::metadata(&watch_path).and_then(|m| m.modified()) else {
                return glib::ControlFlow::Continue;
            };
            if mtime != *last_mtime.borrow() {
                *last_mtime.borrow_mut() = mtime;
                let reloaded = ShellConfig::load_or_default().effective_for_profile(&prof_w);
                let prev = sc_w.borrow().clone();
                let changed = prev.appearance.theme != reloaded.appearance.theme
                    || prev.appearance.background_motion != reloaded.appearance.background_motion
                    || prev.appearance.film_grain != reloaded.appearance.film_grain
                    || prev.edition.active != reloaded.edition.active
                    || prev.command_panel.orientation != reloaded.command_panel.orientation
                    || prev.wallpaper.mode != reloaded.wallpaper.mode
                    || prev.wallpaper.photo_path != reloaded.wallpaper.photo_path
                    || prev.wallpaper.video_path != reloaded.wallpaper.video_path
                    || prev.taskbar.dock_edge != reloaded.taskbar.dock_edge;
                if changed {
                    apply_css_provider(&css_w, &reloaded.appearance.theme, reloaded.is_compact());
                    wp_w.refresh(&reloaded);
                    if let Some(handle) = p_w.borrow().as_ref() {
                        handle.apply_layout(&reloaded);
                    }
                    if let Some(dock_win) = d_w.borrow().as_ref() {
                        dock::apply_dock_edge(dock_win, &reloaded.taskbar.dock_edge);
                    }
                    *sc_w.borrow_mut() = reloaded;
                }
            }
            glib::ControlFlow::Continue
        });
    });

    let _ = app.run_with_args::<&str>(&[]);
}
