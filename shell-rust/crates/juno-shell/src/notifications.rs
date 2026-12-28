//! Juno OS 1.0 — In-Shell Liquid Glass Notification Toast Stack & Deadline Poller.

use chrono::Utc;
use gtk4::glib;
use gtk4::prelude::*;
use gtk4::{Align, Application, ApplicationWindow, Box as GtkBox, Button, Label, Orientation};
use gtk4_layer_shell::{Edge, KeyboardMode, Layer, LayerShell};
use juno_config::DeviferStore;
use std::cell::RefCell;
use std::process::Command;
use std::rc::Rc;

pub struct NotificationCenter {
    win: ApplicationWindow,
    list: GtkBox,
    badge: Label,
    count: Rc<RefCell<usize>>,
}

impl NotificationCenter {
    pub fn new(app: &Application, badge: Label) -> Self {
        let win = ApplicationWindow::builder()
            .application(app)
            .title("Juno Notifications")
            .decorated(false)
            .default_width(340)
            .build();

        if gtk4_layer_shell::is_supported() {
            win.init_layer_shell();
            win.set_layer(Layer::Overlay);
            win.set_anchor(Edge::Top, true);
            win.set_anchor(Edge::Right, true);
            win.set_margin(Edge::Top, 42);
            win.set_margin(Edge::Right, 12);
            win.set_keyboard_mode(KeyboardMode::None);
        }

        let list = GtkBox::new(Orientation::Vertical, 8);
        win.set_child(Some(&list));
        win.set_visible(false);

        Self {
            win,
            list,
            badge,
            count: Rc::new(RefCell::new(0)),
        }
    }

    pub fn push(&self, title: &str, body: &str, project_id: Option<&str>) {
        let card = GtkBox::new(Orientation::Vertical, 4);
        card.add_css_class("juno-toast");

        let hdr = GtkBox::new(Orientation::Horizontal, 6);
        let t = Label::new(Some(title));
        t.add_css_class("juno-heading");
        t.set_halign(Align::Start);
        t.set_hexpand(true);
        hdr.append(&t);

        let close_btn = Button::with_label("x");
        close_btn.add_css_class("juno-win-btn");
        hdr.append(&close_btn);
        card.append(&hdr);

        if !body.is_empty() {
            let b = Label::new(Some(body));
            b.add_css_class("juno-muted");
            b.set_halign(Align::Start);
            b.set_wrap(true);
            card.append(&b);
        }

        if let Some(pid) = project_id {
            let pid_owned = pid.to_string();
            let open_btn = Button::with_label("Open in Devifer");
            open_btn.add_css_class("juno-btn");
            open_btn.set_halign(Align::Start);
            open_btn.connect_clicked(move |_| {
                let _ = Command::new("devifer")
                    .arg("--project")
                    .arg(&pid_owned)
                    .spawn();
            });
            card.append(&open_btn);
        }

        self.list.append(&card);
        {
            let mut c = self.count.borrow_mut();
            *c += 1;
            self.badge.set_text(&format!("{c}"));
            self.badge.set_visible(true);
        }
        self.win.set_visible(true);

        let dismiss = {
            let list = self.list.clone();
            let card = card.clone();
            let win = self.win.clone();
            let count = self.count.clone();
            let badge = self.badge.clone();
            Rc::new(move || {
                if card.parent().is_some() {
                    list.remove(&card);
                    let mut c = count.borrow_mut();
                    *c = c.saturating_sub(1);
                    if *c == 0 {
                        badge.set_text("");
                        badge.set_visible(false);
                    } else {
                        badge.set_text(&format!("{c}"));
                    }
                    if list.first_child().is_none() {
                        win.set_visible(false);
                    }
                }
            })
        };

        let d1 = dismiss.clone();
        close_btn.connect_clicked(move |_| d1());

        let d2 = dismiss.clone();
        glib::timeout_add_seconds_local_once(6, move || d2());
    }
}

/// Start periodic Devifer deadline & reminder polling loop.
pub fn start_devifer_poller(center: Rc<NotificationCenter>) {
    let initial = DeviferStore::load_or_default();
    let interval_s = initial.notifications.check_interval_s.max(15);
    glib::timeout_add_seconds_local(interval_s as u32, move || {
        let mut store = DeviferStore::load_or_default();
        let due = store.due_notifications(Utc::now());
        if !due.is_empty() {
            for item in &due {
                center.push(&item.title, &item.body, Some(&item.project_id));
                let _ = Command::new("notify-send")
                    .arg("--app-name=Devifer")
                    .arg(format!("--urgency={}", item.urgency))
                    .arg(&item.title)
                    .arg(&item.body)
                    .spawn();
                store.mark_notified(&item.note_id, item.offset_minutes);
            }
            let _ = store.save_to_default();
        }
        glib::ControlFlow::Continue
    });
}
