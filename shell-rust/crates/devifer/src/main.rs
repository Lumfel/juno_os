//! Juno OS 1.0 — **Devifer** 3-Pane Smoked Liquid Glass Code-Project Workbench (`jn /devifer`)
//!
//! Layout (`rules.md` & `docs/juno_os_golden_ratio_command_panel_devifer_workbench.html`):
//! - Frameless smoked Liquid Glass window with monochrome flat control capsule (`-`, `[]`, `x`) — zero traffic lights.
//! - Authentic Cool Ambient Clam & Pearl vector SVG (`#5a5fd6` pearl, `#b6c0ff` shell) with zero debug pill clutter.
//! - **Left Pane**: Per-project Dev Notes, reminders, ISO-8601 deadlines & OS notification trigger.
//! - **Center Pane**: Project details, git branch/remote, top-level files, Default Editor / Open With dropdown.
//! - **Right Pane**: Recently Saved / Recently Opened + All Project Folders with descriptions.

use chrono::Utc;
use gtk4::prelude::*;
use gtk4::{
    Align, Application, ApplicationWindow, Box as GtkBox, Button, CheckButton, CssProvider,
    DropDown, Entry, EventControllerKey, GestureClick, Label, Orientation, PolicyType,
    PropagationPhase, ScrolledWindow, StringList, WindowHandle,
};
use juno_config::{
    expand_tilde, CommandsConfig, DevNote, DeviferStore, EditorSpec, HardwareProfile,
    ProjectRecord, ShellConfig,
};
use juno_theme::{clam_pearl_image, generate_liquid_glass_css, icon_image, theme_by_key, IconKind};
use std::cell::RefCell;
use std::env;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::rc::Rc;
use std::time::Duration;

struct AppState {
    store: DeviferStore,
    cmds: CommandsConfig,
    selected_project_id: String,
    selected_editor_id: String,
    search_query: String,
}

fn parse_project_arg() -> Option<String> {
    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        if arg == "--project" {
            return args.next();
        }
        if arg == "--help" || arg == "-h" {
            println!("Usage: devifer [--project <project_id>]");
            std::process::exit(0);
        }
    }
    None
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

fn read_git_branch(path: &Path) -> String {
    let head = path.join(".git").join("HEAD");
    let Ok(raw) = fs::read_to_string(head) else {
        return String::new();
    };
    let t = raw.trim();
    if let Some(b) = t.strip_prefix("ref: refs/heads/") {
        b.to_string()
    } else if t.len() >= 7 {
        t[..7].to_string()
    } else {
        String::new()
    }
}

fn discover_projects(store: &mut DeviferStore, cmds: &CommandsConfig) {
    for raw_root in &cmds.dev_projects.scan_roots {
        let root = expand_tilde(raw_root);
        let Ok(entries) = fs::read_dir(&root) else {
            continue;
        };
        for entry in entries.flatten() {
            let p = entry.path();
            if !p.is_dir() {
                continue;
            }
            let name = entry.file_name().to_string_lossy().to_string();
            if name.starts_with('.') || name == "target" || name == "node_modules" {
                continue;
            }
            if !store.projects.iter().any(|proj| proj.id == name) {
                store.projects.push(ProjectRecord {
                    id: name.clone(),
                    name,
                    path: p.to_string_lossy().to_string(),
                    description: "Local project folder".to_string(),
                    git_remote: String::new(),
                    default_editor: String::new(),
                    last_opened_at: String::new(),
                    last_saved_at: String::new(),
                    pinned: false,
                });
            }
        }
    }
    store
        .projects
        .sort_by(|a, b| a.name.to_lowercase().cmp(&b.name.to_lowercase()));
}

fn launch_editor(editor: &EditorSpec, project_path: &str) -> Result<(), String> {
    if editor.command.trim().is_empty() {
        return Err("No editor selected".to_string());
    }
    let resolved_args: Vec<String> = editor
        .args
        .iter()
        .map(|a| a.replace("{project_path}", project_path))
        .collect();
    if editor.run_in_terminal {
        Command::new("juno-terminal")
            .arg("-e")
            .arg(&editor.command)
            .args(&resolved_args)
            .spawn()
            .map_err(|e| format!("Failed launching terminal editor: {e}"))?;
    } else {
        Command::new(&editor.command)
            .args(&resolved_args)
            .spawn()
            .map_err(|e| format!("Failed launching '{}': {e}", editor.command))?;
    }
    Ok(())
}

fn fire_os_notification(title: &str, body: &str, urgency: &str) {
    let _ = Command::new("juno-shell")
        .arg("--notify")
        .arg(title)
        .arg(body)
        .spawn();
    let _ = Command::new("notify-send")
        .arg("--app-name=Devifer")
        .arg(format!("--urgency={urgency}"))
        .arg(title)
        .arg(body)
        .spawn();
}

fn clear_box(container: &GtkBox) {
    while let Some(child) = container.first_child() {
        container.remove(&child);
    }
}

fn send_shell_ipc(cmd_line: &str) -> bool {
    #[cfg(unix)]
    {
        use std::os::unix::net::UnixStream;
        let Ok(rt) = env::var("XDG_RUNTIME_DIR") else {
            return false;
        };
        let rt_trim = rt.trim();
        if rt_trim.is_empty() || !Path::new(rt_trim).is_absolute() {
            return false;
        }
        let sock_path = Path::new(rt_trim).join("juno-shell.sock");
        let Ok(mut stream) = UnixStream::connect(sock_path) else {
            return false;
        };
        let _ = stream.set_write_timeout(Some(Duration::from_millis(500)));
        let payload = format!("{}\n", cmd_line.trim());
        stream.write_all(payload.as_bytes()).is_ok()
    }
    #[cfg(not(unix))]
    {
        let _ = cmd_line;
        false
    }
}

fn source_hardware_profile_env() -> Option<String> {
    let mut candidates = Vec::new();
    if let Ok(rt) = env::var("XDG_RUNTIME_DIR") {
        if !rt.trim().is_empty() {
            candidates.push(PathBuf::from(rt.trim()).join("juno").join("hardware-profile.env"));
        }
    }
    if let Ok(entries) = fs::read_dir("/run/user") {
        for entry in entries.flatten() {
            let p = entry.path().join("juno").join("hardware-profile.env");
            if p.is_file() && !candidates.contains(&p) {
                candidates.push(p);
            }
        }
    }
    candidates.push(PathBuf::from("/etc/juno/hardware-profile.env"));

    let mut detected = None;
    for cand in candidates {
        let Ok(contents) = fs::read_to_string(&cand) else {
            continue;
        };
        for line in contents.lines() {
            let s = line.trim();
            if s.is_empty() || s.starts_with('#') {
                continue;
            }
            let s = s.strip_prefix("export ").unwrap_or(s).trim();
            if let Some((k, v)) = s.split_once('=') {
                let key = k.trim();
                let val = v.trim().trim_matches('"').trim_matches('\'');
                if !key.is_empty() {
                    if env::var_os(key).is_none() {
                        env::set_var(key, val);
                    }
                    if key == "JUNO_HARDWARE_PROFILE" {
                        detected = Some(val.to_ascii_lowercase());
                    }
                }
            }
        }
        if detected.is_some() {
            break;
        }
    }
    detected
}

fn build_ui(app: &Application, initial_project: Option<String>) {
    let profile = HardwareProfile::load_or_default();
    let shell_cfg = ShellConfig::load_or_default().effective_for_profile(&profile);
    let cmds = CommandsConfig::load_or_default();
    let mut store = DeviferStore::load_or_default();
    discover_projects(&mut store, &cmds);

    let active_theme = theme_by_key(&shell_cfg.appearance.theme);
    let stroke = active_theme.muted;
    apply_css(active_theme.key, shell_cfg.is_compact());

    let selected_id = initial_project
        .filter(|id| !id.trim().is_empty())
        .or_else(|| store.projects.first().map(|p| p.id.clone()))
        .unwrap_or_default();

    let default_editor = if !store.editor_integration.default_editor.is_empty() {
        store.editor_integration.default_editor.clone()
    } else if !cmds.dev_projects.default_editor.is_empty() {
        cmds.dev_projects.default_editor.clone()
    } else {
        cmds.dev_projects
            .editors
            .first()
            .map(|e| e.id.clone())
            .unwrap_or_default()
    };

    let state = Rc::new(RefCell::new(AppState {
        store,
        cmds,
        selected_project_id: selected_id,
        selected_editor_id: default_editor,
        search_query: String::new(),
    }));

    let window = ApplicationWindow::builder()
        .application(app)
        .title("Devifer")
        .default_width(960)
        .default_height(640)
        .decorated(false)
        .build();

    // F11 toggles true fullscreen covering the taskbar (matching Zen Browser)
    let key_ctrl = EventControllerKey::new();
    key_ctrl.set_propagation_phase(PropagationPhase::Capture);
    let w_fs = window.clone();
    key_ctrl.connect_key_pressed(move |_, keyval, _, _| {
        if keyval == gtk4::gdk::Key::F11 {
            if w_fs.is_fullscreen() {
                w_fs.unfullscreen();
            } else {
                w_fs.fullscreen();
            }
            return gtk4::glib::Propagation::Stop;
        }
        gtk4::glib::Propagation::Proceed
    });
    window.add_controller(key_ctrl);

    let outer = GtkBox::new(Orientation::Vertical, 10);
    outer.add_css_class("juno-pane-solid");
    outer.set_margin_start(8);
    outer.set_margin_end(8);
    outer.set_margin_top(8);
    outer.set_margin_bottom(8);

    // Sleek VS Code-style titlebar: real Clam & Pearl SVG + centered filter + monochrome (-, [], x) capsule
    let topbar = GtkBox::new(Orientation::Horizontal, 10);
    topbar.set_margin_start(14);
    topbar.set_margin_end(12);
    topbar.set_margin_top(10);
    topbar.set_margin_bottom(2);

    let drag_title_area = GtkBox::new(Orientation::Horizontal, 10);
    drag_title_area.set_hexpand(true);

    drag_title_area.append(&clam_pearl_image(20));

    let title = Label::new(Some("Devifer"));
    title.add_css_class("juno-heading");
    drag_title_area.append(&title);

    let sp_l = GtkBox::new(Orientation::Horizontal, 0);
    sp_l.set_hexpand(true);
    drag_title_area.append(&sp_l);

    let search_entry = Entry::new();
    search_entry.add_css_class("juno-entry");
    search_entry.set_placeholder_text(Some("Filter projects or notes..."));
    search_entry.set_width_request(240);
    drag_title_area.append(&search_entry);

    let sp_r = GtkBox::new(Orientation::Horizontal, 0);
    sp_r.set_hexpand(true);
    drag_title_area.append(&sp_r);

    let status_lbl = Label::new(Some(""));
    status_lbl.add_css_class("juno-muted");
    drag_title_area.append(&status_lbl);

    let my_pid_target = format!("pid:{}", std::process::id());

    // Double-clicking the titlebar toggles maximize/restore without breaking WindowHandle drag
    let dbl_click = GestureClick::new();
    dbl_click.set_button(1);
    let w_dbl = window.clone();
    let pid_dbl = my_pid_target.clone();
    dbl_click.connect_pressed(move |_, n_press, _, _| {
        if n_press == 2 {
            if w_dbl.is_fullscreen() {
                w_dbl.unfullscreen();
            } else if !send_shell_ipc(&format!("toggle-maximize {pid_dbl}")) {
                if w_dbl.is_maximized() {
                    w_dbl.unmaximize();
                } else {
                    w_dbl.maximize();
                }
            }
        }
    });
    drag_title_area.add_controller(dbl_click);
    topbar.append(&drag_title_area);

    // Monochrome flat Liquid Glass window control capsule (-, [], x) — zero traffic lights
    let win_capsule = GtkBox::new(Orientation::Horizontal, 2);
    win_capsule.add_css_class("juno-win-controls");

    let btn_min = Button::new();
    btn_min.add_css_class("juno-win-btn");
    btn_min.set_child(Some(&icon_image(IconKind::Minimize, stroke, 12)));
    let w_min = window.clone();
    let pid_min = my_pid_target.clone();
    btn_min.connect_clicked(move |_| {
        if !send_shell_ipc(&format!("minimize-window {pid_min}")) {
            w_min.minimize();
        }
    });
    win_capsule.append(&btn_min);

    let btn_max = Button::new();
    btn_max.add_css_class("juno-win-btn");
    btn_max.set_child(Some(&icon_image(IconKind::Maximize, stroke, 11)));
    let w_max = window.clone();
    let pid_max = my_pid_target;
    btn_max.connect_clicked(move |_| {
        if w_max.is_fullscreen() {
            w_max.unfullscreen();
        } else if !send_shell_ipc(&format!("toggle-maximize {pid_max}")) {
            if w_max.is_maximized() {
                w_max.unmaximize();
            } else {
                w_max.maximize();
            }
        }
    });
    win_capsule.append(&btn_max);

    let btn_close = Button::new();
    btn_close.add_css_class("juno-win-btn");
    btn_close.set_child(Some(&icon_image(IconKind::Close, stroke, 12)));
    let w_close = window.clone();
    btn_close.connect_clicked(move |_| w_close.close());
    win_capsule.append(&btn_close);

    topbar.append(&win_capsule);
    let topbar_handle = WindowHandle::new();
    topbar_handle.set_child(Some(&topbar));
    outer.append(&topbar_handle);

    let sep = GtkBox::new(Orientation::Horizontal, 0);
    sep.add_css_class("juno-separator");
    outer.append(&sep);

    // 3-pane workbench body
    let panes = GtkBox::new(Orientation::Horizontal, 12);
    panes.set_vexpand(true);
    panes.set_margin_start(12);
    panes.set_margin_end(12);
    panes.set_margin_bottom(12);

    // === LEFT PANE: Dev Notes, Reminders & Deadlines ===
    let left_pane = GtkBox::new(Orientation::Vertical, 10);
    left_pane.add_css_class("juno-subpane");
    left_pane.set_width_request(256);

    let left_hdr = Label::new(Some("DEV NOTES & DEADLINES"));
    left_hdr.add_css_class("juno-eyebrow");
    left_hdr.set_halign(Align::Start);
    left_pane.append(&left_hdr);

    let notes_list = GtkBox::new(Orientation::Vertical, 8);
    let notes_scroll = ScrolledWindow::new();
    notes_scroll.set_policy(PolicyType::Never, PolicyType::Automatic);
    notes_scroll.set_vexpand(true);
    notes_scroll.set_child(Some(&notes_list));
    left_pane.append(&notes_scroll);

    let note_title_entry = Entry::new();
    note_title_entry.add_css_class("juno-entry");
    note_title_entry.set_placeholder_text(Some("New note title..."));
    left_pane.append(&note_title_entry);

    let note_body_entry = Entry::new();
    note_body_entry.add_css_class("juno-entry");
    note_body_entry.set_placeholder_text(Some("Details / next step..."));
    left_pane.append(&note_body_entry);

    let note_deadline_entry = Entry::new();
    note_deadline_entry.add_css_class("juno-entry");
    note_deadline_entry.set_placeholder_text(Some("Deadline ISO-8601 (optional)"));
    left_pane.append(&note_deadline_entry);

    let note_actions = GtkBox::new(Orientation::Horizontal, 6);
    let add_note_btn = Button::with_label("Add Note");
    add_note_btn.add_css_class("juno-btn-active");
    let test_notify_btn = Button::with_label("Test Notify");
    test_notify_btn.add_css_class("juno-btn");
    note_actions.append(&add_note_btn);
    note_actions.append(&test_notify_btn);
    left_pane.append(&note_actions);

    panes.append(&left_pane);

    // === CENTER PANE: Selected Project Content + Default Editor / Open With ===
    let center_pane = GtkBox::new(Orientation::Vertical, 10);
    center_pane.add_css_class("juno-subpane");
    center_pane.set_hexpand(true);

    let center_hdr = Label::new(Some("PROJECT WORKSPACE"));
    center_hdr.add_css_class("juno-eyebrow");
    center_hdr.set_halign(Align::Start);
    center_pane.append(&center_hdr);

    let proj_title = Label::new(Some("Select a project folder"));
    proj_title.add_css_class("juno-heading");
    proj_title.set_halign(Align::Start);
    center_pane.append(&proj_title);

    let proj_meta = Label::new(Some(""));
    proj_meta.add_css_class("juno-muted");
    proj_meta.set_halign(Align::Start);
    proj_meta.set_wrap(true);
    center_pane.append(&proj_meta);

    let editor_row = GtkBox::new(Orientation::Horizontal, 6);
    let editor_labels: Vec<String> = state
        .borrow()
        .cmds
        .dev_projects
        .editors
        .iter()
        .map(|e| e.label.clone())
        .collect();
    let editor_strs: Vec<&str> = editor_labels.iter().map(String::as_str).collect();
    let editor_model = StringList::new(&editor_strs);
    let editor_dd = DropDown::new(Some(editor_model), None::<gtk4::Expression>);
    editor_dd.set_hexpand(true);
    editor_row.append(&editor_dd);

    let open_btn = Button::with_label("Open With");
    open_btn.add_css_class("juno-btn-active");
    let set_def_btn = Button::with_label("Set Default");
    set_def_btn.add_css_class("juno-btn");
    editor_row.append(&open_btn);
    editor_row.append(&set_def_btn);
    center_pane.append(&editor_row);

    let files_list = GtkBox::new(Orientation::Vertical, 4);
    let files_scroll = ScrolledWindow::new();
    files_scroll.set_policy(PolicyType::Automatic, PolicyType::Automatic);
    files_scroll.set_vexpand(true);
    files_scroll.set_child(Some(&files_list));
    center_pane.append(&files_scroll);

    panes.append(&center_pane);

    // === RIGHT PANE: Recently Saved/Opened & All Project Folders ===
    let right_pane = GtkBox::new(Orientation::Vertical, 10);
    right_pane.add_css_class("juno-subpane");
    right_pane.set_width_request(236);

    let recent_hdr = Label::new(Some("RECENTLY OPENED"));
    recent_hdr.add_css_class("juno-eyebrow");
    recent_hdr.set_halign(Align::Start);
    right_pane.append(&recent_hdr);

    let recent_list = GtkBox::new(Orientation::Vertical, 4);
    right_pane.append(&recent_list);

    let all_hdr = Label::new(Some("ALL PROJECT FOLDERS"));
    all_hdr.add_css_class("juno-eyebrow");
    all_hdr.set_halign(Align::Start);
    right_pane.append(&all_hdr);

    let folders_list = GtkBox::new(Orientation::Vertical, 6);
    let folders_scroll = ScrolledWindow::new();
    folders_scroll.set_policy(PolicyType::Never, PolicyType::Automatic);
    folders_scroll.set_vexpand(true);
    folders_scroll.set_child(Some(&folders_list));
    right_pane.append(&folders_scroll);

    panes.append(&right_pane);
    outer.append(&panes);
    window.set_child(Some(&outer));

    // Shared UI refresh closure
    let refresh_ui: Rc<RefCell<Option<Box<dyn Fn()>>>> = Rc::new(RefCell::new(None));
    let refresh_weak = Rc::downgrade(&refresh_ui);

    let render = {
        let state = state.clone();
        let notes_list = notes_list.clone();
        let files_list = files_list.clone();
        let recent_list = recent_list.clone();
        let folders_list = folders_list.clone();
        let proj_title = proj_title.clone();
        let proj_meta = proj_meta.clone();
        let status_lbl = status_lbl.clone();

        Box::new(move || {
            clear_box(&notes_list);
            clear_box(&files_list);
            clear_box(&recent_list);
            clear_box(&folders_list);

            let (selected_id, query, projects, notes) = {
                let st = state.borrow();
                (
                    st.selected_project_id.clone(),
                    st.search_query.trim().to_ascii_lowercase(),
                    st.store.projects.clone(),
                    st.store.notes.clone(),
                )
            };

            // Center pane: selected project details + files
            if let Some(proj) = projects.iter().find(|p| p.id == selected_id) {
                proj_title.set_text(&proj.name);
                let branch = read_git_branch(&expand_tilde(&proj.path));
                let meta = if branch.is_empty() {
                    format!("{}  ·  {}", proj.path, proj.description)
                } else {
                    format!(
                        "{}  ·  branch: {}  ·  {}",
                        proj.path, branch, proj.description
                    )
                };
                proj_meta.set_text(&meta);

                let path = expand_tilde(&proj.path);
                if let Ok(entries) = fs::read_dir(&path) {
                    let mut items: Vec<(bool, String)> = entries
                        .flatten()
                        .map(|e| {
                            (
                                e.path().is_dir(),
                                e.file_name().to_string_lossy().to_string(),
                            )
                        })
                        .collect();
                    items.sort_by(|a, b| {
                        b.0.cmp(&a.0)
                            .then(a.1.to_lowercase().cmp(&b.1.to_lowercase()))
                    });
                    for (is_dir, name) in items.into_iter().take(60) {
                        let prefix = if is_dir { "▸" } else { " " };
                        let row = Label::new(Some(&format!("{prefix}  {name}")));
                        row.set_halign(Align::Start);
                        files_list.append(&row);
                    }
                } else {
                    let empty = Label::new(Some("Folder not found locally yet."));
                    empty.add_css_class("juno-muted");
                    empty.set_halign(Align::Start);
                    files_list.append(&empty);
                }
            } else {
                proj_title.set_text("No projects discovered yet");
                proj_meta.set_text("Create project folders under ~/Dev or add a Dev Note to begin.");
            }

            // Left pane: notes for selected project (filtered by search query if active)
            let filtered: Vec<&DevNote> = notes
                .iter()
                .filter(|n| selected_id.is_empty() || n.project_id == selected_id)
                .filter(|n| {
                    query.is_empty()
                        || n.title.to_ascii_lowercase().contains(&query)
                        || n.body.to_ascii_lowercase().contains(&query)
                })
                .collect();
            if filtered.is_empty() {
                let empty = Label::new(Some("No Dev Notes for this project."));
                empty.add_css_class("juno-muted");
                empty.set_halign(Align::Start);
                notes_list.append(&empty);
            } else {
                for note in filtered {
                    let card = GtkBox::new(Orientation::Vertical, 4);
                    card.add_css_class("juno-card");

                    let title_row = GtkBox::new(Orientation::Horizontal, 6);
                    let nt = Label::new(Some(&note.title));
                    nt.add_css_class("juno-heading");
                    nt.set_halign(Align::Start);
                    nt.set_hexpand(true);
                    title_row.append(&nt);

                    let pri = Label::new(Some(&note.priority));
                    pri.add_css_class("juno-pill");
                    title_row.append(&pri);
                    card.append(&title_row);

                    if !note.body.is_empty() {
                        let body = Label::new(Some(&note.body));
                        body.set_halign(Align::Start);
                        body.set_wrap(true);
                        card.append(&body);
                    }

                    if !note.deadline_at.is_empty() {
                        let dl = Label::new(Some(&format!("Due: {}", note.deadline_at)));
                        dl.add_css_class("juno-muted");
                        dl.set_halign(Align::Start);
                        card.append(&dl);
                    }

                    let toggles = GtkBox::new(Orientation::Horizontal, 8);
                    let pin_cb = CheckButton::with_label("Boot takeover");
                    pin_cb.set_active(note.show_in_boot_takeover);
                    let nid = note.id.clone();
                    let st_pin = state.clone();
                    let sl_pin = status_lbl.clone();
                    pin_cb.connect_toggled(move |cb| {
                        let mut st = st_pin.borrow_mut();
                        if let Some(n) = st.store.notes.iter_mut().find(|x| x.id == nid) {
                            n.show_in_boot_takeover = cb.is_active();
                            n.updated_at = Utc::now().to_rfc3339();
                        }
                        if let Err(e) = st.store.save_to_default() {
                            sl_pin.set_text(&e);
                        } else {
                            sl_pin.set_text("Saved");
                        }
                    });
                    toggles.append(&pin_cb);

                    let done_btn = Button::with_label(if note.status == "done" {
                        "Reopen"
                    } else {
                        "Done"
                    });
                    done_btn.add_css_class("juno-btn");
                    let nid2 = note.id.clone();
                    let st_done = state.clone();
                    let rw = refresh_weak.clone();
                    done_btn.connect_clicked(move |_| {
                        {
                            let mut st = st_done.borrow_mut();
                            if let Some(n) = st.store.notes.iter_mut().find(|x| x.id == nid2) {
                                n.status = if n.status == "done" {
                                    "active".to_string()
                                } else {
                                    "done".to_string()
                                };
                                n.updated_at = Utc::now().to_rfc3339();
                            }
                            let _ = st.store.save_to_default();
                        }
                        if let Some(rc) = rw.upgrade() {
                            if let Some(f) = rc.borrow().as_ref() {
                                f();
                            }
                        }
                    });
                    toggles.append(&done_btn);
                    card.append(&toggles);
                    notes_list.append(&card);
                }
            }

            // Right pane: Recently Opened/Saved (explicit &str comparison for Rust borrow safety)
            let mut recent: Vec<&ProjectRecord> = projects
                .iter()
                .filter(|p| !p.last_opened_at.is_empty() || !p.last_saved_at.is_empty())
                .collect();
            recent.sort_by(|a, b| {
                let ta = a.last_opened_at.as_str().max(a.last_saved_at.as_str());
                let tb = b.last_opened_at.as_str().max(b.last_saved_at.as_str());
                tb.cmp(ta)
            });
            for proj in recent.into_iter().take(5) {
                let btn = Button::with_label(&proj.name);
                btn.add_css_class("juno-icon-btn");
                let pid = proj.id.clone();
                let st_r = state.clone();
                let rw = refresh_weak.clone();
                btn.connect_clicked(move |_| {
                    st_r.borrow_mut().selected_project_id = pid.clone();
                    if let Some(rc) = rw.upgrade() {
                        if let Some(f) = rc.borrow().as_ref() {
                            f();
                        }
                    }
                });
                recent_list.append(&btn);
            }

            // Right pane: All Project Folders with descriptions
            for proj in projects.iter().filter(|p| {
                query.is_empty()
                    || p.name.to_ascii_lowercase().contains(&query)
                    || p.description.to_ascii_lowercase().contains(&query)
            }) {
                let b = GtkBox::new(Orientation::Vertical, 2);
                let btn = Button::new();
                btn.add_css_class(if proj.id == selected_id {
                    "juno-btn-active"
                } else {
                    "juno-icon-btn"
                });
                let row = GtkBox::new(Orientation::Horizontal, 6);
                row.append(&icon_image(IconKind::Folder, stroke, 14));
                let lbl = Label::new(Some(&proj.name));
                lbl.set_halign(Align::Start);
                row.append(&lbl);
                btn.set_child(Some(&row));

                let pid = proj.id.clone();
                let st_f = state.clone();
                let rw = refresh_weak.clone();
                btn.connect_clicked(move |_| {
                    st_f.borrow_mut().selected_project_id = pid.clone();
                    if let Some(rc) = rw.upgrade() {
                        if let Some(f) = rc.borrow().as_ref() {
                            f();
                        }
                    }
                });
                b.append(&btn);
                let desc = Label::new(Some(&proj.description));
                desc.add_css_class("juno-muted");
                desc.set_halign(Align::Start);
                desc.set_margin_start(8);
                b.append(&desc);
                folders_list.append(&b);
            }
        })
    };

    *refresh_ui.borrow_mut() = Some(render);
    if let Some(f) = refresh_ui.borrow().as_ref() {
        f();
    }

    // Live titlebar search filter
    {
        let st_s = state.clone();
        let r_ui = refresh_ui.clone();
        search_entry.connect_changed(move |e| {
            st_s.borrow_mut().search_query = e.text().to_string();
            if let Some(f) = r_ui.borrow().as_ref() {
                f();
            }
        });
    }

    // Add note button
    {
        let st_add = state.clone();
        let nt_e = note_title_entry.clone();
        let nb_e = note_body_entry.clone();
        let nd_e = note_deadline_entry.clone();
        let sl = status_lbl.clone();
        let r_ui = refresh_ui.clone();
        add_note_btn.connect_clicked(move |_| {
            let t = nt_e.text().trim().to_string();
            if t.is_empty() {
                sl.set_text("Enter a note title");
                return;
            }
            let b = nb_e.text().trim().to_string();
            let dl = nd_e.text().trim().to_string();
            let now = Utc::now().to_rfc3339();
            {
                let mut st = st_add.borrow_mut();
                let pid = if st.selected_project_id.is_empty() {
                    "general".to_string()
                } else {
                    st.selected_project_id.clone()
                };
                let ppath = st
                    .store
                    .projects
                    .iter()
                    .find(|p| p.id == pid)
                    .map(|p| p.path.clone())
                    .unwrap_or_default();
                let id = format!("note-{}", Utc::now().timestamp_millis());
                st.store.notes.push(DevNote {
                    id,
                    project_id: pid,
                    project_path: ppath,
                    title: t,
                    body: b,
                    tags: vec![],
                    priority: "normal".to_string(),
                    status: "active".to_string(),
                    pinned: true,
                    show_in_boot_takeover: true,
                    editor_override: String::new(),
                    created_at: now.clone(),
                    updated_at: now,
                    deadline_at: dl,
                    reminder_at: String::new(),
                    notify_lead_minutes: vec![1440, 60, 15],
                    notified_offsets: vec![],
                });
                match st.store.save_to_default() {
                    Ok(()) => sl.set_text("Note saved"),
                    Err(e) => sl.set_text(&e),
                }
            }
            nt_e.set_text("");
            nb_e.set_text("");
            nd_e.set_text("");
            if let Some(f) = r_ui.borrow().as_ref() {
                f();
            }
        });
    }

    // Test OS notification button
    {
        let st_n = state.clone();
        let sl = status_lbl.clone();
        test_notify_btn.connect_clicked(move |_| {
            let pid = st_n.borrow().selected_project_id.clone();
            fire_os_notification(
                "Devifer Reminder",
                &format!(
                    "Reminder check for project '{}'.",
                    if pid.is_empty() { "workspace" } else { &pid }
                ),
                "normal",
            );
            sl.set_text("Sent desktop notification");
        });
    }

    // Editor dropdown change
    {
        let st_e = state.clone();
        editor_dd.connect_selected_notify(move |dd| {
            let idx = dd.selected() as usize;
            let mut st = st_e.borrow_mut();
            if let Some(ed) = st.cmds.dev_projects.editors.get(idx) {
                st.selected_editor_id = ed.id.clone();
            }
        });
    }

    // Open With button
    {
        let st_o = state.clone();
        let sl = status_lbl.clone();
        let r_ui = refresh_ui.clone();
        open_btn.connect_clicked(move |_| {
            let (ed_opt, path_opt, pid) = {
                let mut st = st_o.borrow_mut();
                let pid = st.selected_project_id.clone();
                let ed = st
                    .cmds
                    .dev_projects
                    .editors
                    .iter()
                    .find(|e| e.id == st.selected_editor_id)
                    .cloned();
                let path = st
                    .store
                    .projects
                    .iter_mut()
                    .find(|p| p.id == pid)
                    .map(|p| {
                        p.last_opened_at = Utc::now().to_rfc3339();
                        p.path.clone()
                    });
                let _ = st.store.save_to_default();
                (ed, path, pid)
            };
            match (ed_opt, path_opt) {
                (Some(ed), Some(p)) => match launch_editor(&ed, &p) {
                    Ok(()) => sl.set_text(&format!("Opened '{pid}' in {}", ed.label)),
                    Err(e) => sl.set_text(&e),
                },
                _ => sl.set_text("Select a project and editor"),
            }
            if let Some(f) = r_ui.borrow().as_ref() {
                f();
            }
        });
    }

    // Set Default Editor button
    {
        let st_d = state.clone();
        let sl = status_lbl.clone();
        set_def_btn.connect_clicked(move |_| {
            let mut st = st_d.borrow_mut();
            let ed_id = st.selected_editor_id.clone();
            st.store.editor_integration.default_editor = ed_id.clone();
            st.cmds.dev_projects.default_editor = ed_id.clone();
            let r1 = st.store.save_to_default();
            let r2 = st.cmds.save_to_default();
            if r1.is_ok() && r2.is_ok() {
                sl.set_text(&format!("Default editor: {ed_id}"));
            } else {
                sl.set_text("Could not save default editor");
            }
        });
    }

    window.present();
}

fn main() {
    let initial_project = parse_project_arg();
    let env_prof = source_hardware_profile_env();
    let profile = HardwareProfile::load_or_default();
    env::set_var("GTK_A11Y", "none");
    if env::var("GSK_RENDERER").ok().as_deref() == Some("gl") {
        env::remove_var("GSK_RENDERER");
    }
    let is_vbox = profile.is_virtualbox() || env_prof.as_deref() == Some("virtualbox");
    // On VirtualBox VMSVGA, raw GTK4 GL/Vulkan produces an invisible transparent surface;
    // use Cairo software rendering on VirtualBox and GTK4's modern `ngl` renderer on native GPUs.
    if is_vbox {
        env::set_var("LIBGL_ALWAYS_SOFTWARE", "1");
        if env::var_os("GSK_RENDERER").is_none() {
            env::set_var("GSK_RENDERER", "cairo");
        }
    } else if env::var_os("GSK_RENDERER").is_none() {
        env::set_var("GSK_RENDERER", "ngl");
    }
    let app = Application::builder()
        .application_id("org.junoos.devifer")
        .build();
    let proj_cell = RefCell::new(initial_project);
    app.connect_activate(move |a| {
        build_ui(a, proj_cell.borrow().clone());
    });
    let _ = app.run_with_args::<&str>(&[]);
}
