use crate::{expand_tilde, save_toml_atomic};
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

pub const DEFAULT_NOTES_PATH: &str = "~/.local/share/juno/devifer/notes.toml";

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct DeviferStore {
    pub schema_version: u32,
    pub metadata: DeviferMetadata,
    pub editor_integration: EditorIntegration,
    pub notifications: NotificationSettings,
    pub boot_takeover: BootTakeoverSettings,
    pub recent_activity: RecentActivitySettings,
    pub projects: Vec<ProjectRecord>,
    pub notes: Vec<DevNote>,
}

impl Default for DeviferStore {
    fn default() -> Self {
        Self {
            schema_version: 1,
            metadata: DeviferMetadata::default(),
            editor_integration: EditorIntegration::default(),
            notifications: NotificationSettings::default(),
            boot_takeover: BootTakeoverSettings::default(),
            recent_activity: RecentActivitySettings::default(),
            projects: Vec::new(),
            notes: Vec::new(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct DeviferMetadata {
    pub updated_at: String,
    pub commands_config: String,
    pub boot_config: String,
}

impl Default for DeviferMetadata {
    fn default() -> Self {
        Self {
            updated_at: Utc::now().to_rfc3339(),
            commands_config: "~/.config/juno/commands.toml".to_string(),
            boot_config: "~/.config/juno/boot.toml".to_string(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct EditorIntegration {
    pub default_editor: String,
    pub prompt_open_with_when_unset: bool,
    pub remember_per_project_override: bool,
    pub sync_with_commands_toml: bool,
}

impl Default for EditorIntegration {
    fn default() -> Self {
        Self {
            default_editor: String::new(),
            prompt_open_with_when_unset: true,
            remember_per_project_override: true,
            sync_with_commands_toml: true,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct NotificationSettings {
    pub enabled: bool,
    pub backend: String,
    pub app_name: String,
    pub check_interval_s: u64,
    pub default_lead_minutes: Vec<i64>,
    pub overdue_repeat_minutes: i64,
    pub click_action: String,
    pub quiet_on_fullscreen: bool,
    pub respect_dnd: bool,
    pub urgency_by_priority: HashMap<String, String>,
}

impl Default for NotificationSettings {
    fn default() -> Self {
        let mut map = HashMap::new();
        map.insert("low".to_string(), "low".to_string());
        map.insert("normal".to_string(), "normal".to_string());
        map.insert("high".to_string(), "critical".to_string());
        map.insert("critical".to_string(), "critical".to_string());
        Self {
            enabled: true,
            backend: "org.freedesktop.Notifications".to_string(),
            app_name: "Devifer".to_string(),
            check_interval_s: 60,
            default_lead_minutes: vec![1440, 60, 15],
            overdue_repeat_minutes: 0,
            click_action: "open_devifer_project".to_string(),
            quiet_on_fullscreen: true,
            respect_dnd: true,
            urgency_by_priority: map,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct BootTakeoverSettings {
    pub enabled: bool,
    pub cover_whole_command_panel: bool,
    pub trigger_when: String,
    pub upcoming_window_hours: i64,
    pub include_overdue: bool,
    pub max_visible_cards: usize,
    pub click_note_action: String,
    pub dismiss_action: String,
    pub dismiss_persists_until: String,
    pub monochrome_glass_surface: bool,
    pub disable_wave_loops_on_celeron: bool,
}

impl Default for BootTakeoverSettings {
    fn default() -> Self {
        Self {
            enabled: true,
            cover_whole_command_panel: true,
            trigger_when: "active_or_upcoming".to_string(),
            upcoming_window_hours: 72,
            include_overdue: true,
            max_visible_cards: 8,
            click_note_action: "open_devifer_on_project".to_string(),
            dismiss_action: "reveal_command_panel".to_string(),
            dismiss_persists_until: "next_boot_or_new_urgent".to_string(),
            monochrome_glass_surface: true,
            disable_wave_loops_on_celeron: true,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct RecentActivitySettings {
    pub max_recently_saved: usize,
    pub max_recently_opened: usize,
    pub show_folder_descriptions: bool,
    pub sort_all_folders: String,
}

impl Default for RecentActivitySettings {
    fn default() -> Self {
        Self {
            max_recently_saved: 12,
            max_recently_opened: 12,
            show_folder_descriptions: true,
            sort_all_folders: "name_asc".to_string(),
        }
    }
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct ProjectRecord {
    pub id: String,
    pub name: String,
    pub path: String,
    pub description: String,
    pub git_remote: String,
    pub default_editor: String,
    pub last_opened_at: String,
    pub last_saved_at: String,
    pub pinned: bool,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct DevNote {
    pub id: String,
    pub project_id: String,
    pub project_path: String,
    pub title: String,
    pub body: String,
    pub tags: Vec<String>,
    pub priority: String,
    pub status: String,
    pub pinned: bool,
    pub show_in_boot_takeover: bool,
    pub editor_override: String,
    pub created_at: String,
    pub updated_at: String,
    pub deadline_at: String,
    pub reminder_at: String,
    pub notify_lead_minutes: Vec<i64>,
    pub notified_offsets: Vec<i64>,
}

#[derive(Debug, Clone)]
pub struct DueNotification {
    pub note_id: String,
    pub project_id: String,
    pub title: String,
    pub body: String,
    pub urgency: String,
    pub offset_minutes: i64,
}

fn parse_rfc3339(raw: &str) -> Option<DateTime<Utc>> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return None;
    }
    DateTime::parse_from_rfc3339(trimmed)
        .ok()
        .map(|dt| dt.with_timezone(&Utc))
}

impl DeviferStore {
    pub fn default_path() -> PathBuf {
        expand_tilde(DEFAULT_NOTES_PATH)
    }

    pub fn load_or_default() -> Self {
        Self::load_from(&Self::default_path())
    }

    pub fn load_from(path: &Path) -> Self {
        let Ok(raw) = fs::read_to_string(path) else {
            return Self::default();
        };
        toml::from_str(&raw).unwrap_or_default()
    }

    pub fn save_to_default(&mut self) -> Result<(), String> {
        self.metadata.updated_at = Utc::now().to_rfc3339();
        save_toml_atomic(&Self::default_path(), self)
    }

    /// Return notes qualifying for the whole-panel Boot Command Panel Dev Notes takeover.
    pub fn boot_takeover_notes(&self, now: DateTime<Utc>) -> Vec<&DevNote> {
        if !self.boot_takeover.enabled {
            return Vec::new();
        }
        let window_mins = self.boot_takeover.upcoming_window_hours * 60;
        let mut out: Vec<&DevNote> = self
            .notes
            .iter()
            .filter(|n| n.status == "active" && n.show_in_boot_takeover)
            .filter(|n| match self.boot_takeover.trigger_when.as_str() {
                "always" => true,
                "pinned_only" => n.pinned,
                "deadlines_only" => parse_rfc3339(&n.deadline_at)
                    .map(|dt| {
                        let mins = (dt - now).num_minutes();
                        mins <= window_mins && (self.boot_takeover.include_overdue || mins >= 0)
                    })
                    .unwrap_or(false),
                _ => {
                    if n.pinned {
                        return true;
                    }
                    if let Some(dt) = parse_rfc3339(&n.deadline_at) {
                        let mins = (dt - now).num_minutes();
                        return mins <= window_mins
                            && (self.boot_takeover.include_overdue || mins >= 0);
                    }
                    true
                }
            })
            .collect();

        out.sort_by_key(|n| (!n.pinned, n.priority != "critical", n.priority != "high"));
        out.truncate(self.boot_takeover.max_visible_cards.max(1));
        out
    }

    /// Evaluate active notes for due ISO-8601 deadline or reminder notifications.
    pub fn due_notifications(&self, now: DateTime<Utc>) -> Vec<DueNotification> {
        if !self.notifications.enabled {
            return Vec::new();
        }
        let mut due = Vec::new();
        for note in &self.notes {
            if note.status != "active" {
                continue;
            }
            let urgency = self
                .notifications
                .urgency_by_priority
                .get(&note.priority)
                .cloned()
                .unwrap_or_else(|| "normal".to_string());

            if let Some(dl) = parse_rfc3339(&note.deadline_at) {
                let mins_left = (dl - now).num_minutes();
                let leads = if note.notify_lead_minutes.is_empty() {
                    &self.notifications.default_lead_minutes
                } else {
                    &note.notify_lead_minutes
                };
                for &lead in leads {
                    if mins_left <= lead && !note.notified_offsets.contains(&lead) {
                        let label = if mins_left < 0 {
                            format!("Overdue ({}) — {}", note.project_id, note.body)
                        } else {
                            format!("Due in {}m ({}) — {}", mins_left, note.project_id, note.body)
                        };
                        due.push(DueNotification {
                            note_id: note.id.clone(),
                            project_id: note.project_id.clone(),
                            title: format!("Devifer: {}", note.title),
                            body: label,
                            urgency: urgency.clone(),
                            offset_minutes: lead,
                        });
                        break;
                    }
                }
            } else if let Some(rem) = parse_rfc3339(&note.reminder_at) {
                if rem <= now && !note.notified_offsets.contains(&0) {
                    due.push(DueNotification {
                        note_id: note.id.clone(),
                        project_id: note.project_id.clone(),
                        title: format!("Devifer Reminder: {}", note.title),
                        body: format!("[{}] {}", note.project_id, note.body),
                        urgency: urgency.clone(),
                        offset_minutes: 0,
                    });
                }
            }
        }
        due
    }

    pub fn mark_notified(&mut self, note_id: &str, offset_minutes: i64) {
        if let Some(note) = self.notes.iter_mut().find(|n| n.id == note_id) {
            if !note.notified_offsets.contains(&offset_minutes) {
                note.notified_offsets.push(offset_minutes);
            }
        }
    }
}
