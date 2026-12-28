use crate::{expand_tilde, save_toml_atomic};
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

pub const DEFAULT_BOOT_PATH: &str = "~/.config/juno/boot.toml";

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct BootConfig {
    pub schema_version: u32,
    pub boot: BootSettings,
    pub settings_ui: BootSettingsUi,
    pub emblem: EmblemSettings,
    pub stages: BootStages,
    pub lock_screen: LockScreenSettings,
    pub boot_notes_takeover: BootNotesTakeoverRef,
}

impl Default for BootConfig {
    fn default() -> Self {
        Self {
            schema_version: 1,
            boot: BootSettings::default(),
            settings_ui: BootSettingsUi::default(),
            emblem: EmblemSettings::default(),
            stages: BootStages::default(),
            lock_screen: LockScreenSettings::default(),
            boot_notes_takeover: BootNotesTakeoverRef::default(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct BootSettings {
    pub enabled: bool,
    pub total_duration_ms: u64,
    pub final_landing_theme: String,
    pub owner_display_name: String,
    pub slingshot_tension: String,
    pub wave_energy: String,
    pub celeron_auto_simplify: bool,
}

impl Default for BootSettings {
    fn default() -> Self {
        Self {
            enabled: true,
            total_duration_ms: 6900,
            final_landing_theme: "cool".to_string(),
            owner_display_name: String::new(),
            slingshot_tension: "snappy".to_string(),
            wave_energy: "liquid".to_string(),
            celeron_auto_simplify: true,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct BootSettingsUi {
    pub settings_path: String,
    pub editable_keys: Vec<String>,
}

impl Default for BootSettingsUi {
    fn default() -> Self {
        Self {
            settings_path: "control_panel.settings.boot_settings".to_string(),
            editable_keys: vec![
                "boot.enabled".to_string(),
                "boot.final_landing_theme".to_string(),
                "boot.owner_display_name".to_string(),
                "boot.slingshot_tension".to_string(),
                "boot.wave_energy".to_string(),
                "boot.celeron_auto_simplify".to_string(),
                "boot_notes_takeover.enabled".to_string(),
            ],
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct EmblemSettings {
    pub locked_to_cool_ambient: bool,
    pub pearl_hex: String,
    pub shell_hex: String,
}

impl Default for EmblemSettings {
    fn default() -> Self {
        Self {
            locked_to_cool_ambient: true,
            pearl_hex: "#5a5fd6".to_string(),
            shell_hex: "#b6c0ff".to_string(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct BootStages {
    pub slingshot_start_ms: u64,
    pub slingshot_end_ms: u64,
    pub wave_cascade_start_ms: u64,
    pub wave_cascade_end_ms: u64,
    pub wave_cascade_uncluttered: bool,
    pub wave_cascade_trailing_lines: bool,
    pub wave_cascade_show_logo: bool,
    pub wave_cascade_show_wordmark: bool,
    pub wave_cascade_show_theme_pill: bool,
    pub wave_cascade_show_progress_bar: bool,
    pub wave_cascade_theme_order: Vec<String>,
    pub greeting_start_ms: u64,
    pub greeting_end_ms: u64,
    pub greeting_tokens: Vec<String>,
    pub greeting_append_owner_name: bool,
    pub lock_fade_start_ms: u64,
    pub lock_fade_end_ms: u64,
}

impl Default for BootStages {
    fn default() -> Self {
        Self {
            slingshot_start_ms: 0,
            slingshot_end_ms: 1300,
            wave_cascade_start_ms: 1300,
            wave_cascade_end_ms: 4300,
            wave_cascade_uncluttered: true,
            wave_cascade_trailing_lines: true,
            wave_cascade_show_logo: false,
            wave_cascade_show_wordmark: false,
            wave_cascade_show_theme_pill: false,
            wave_cascade_show_progress_bar: false,
            wave_cascade_theme_order: vec![
                "paul", "warm", "golden", "far", "cool", "sill", "paris", "mirage", "lantern",
                "cherry",
            ]
            .into_iter()
            .map(String::from)
            .collect(),
            greeting_start_ms: 4300,
            greeting_end_ms: 6200,
            greeting_tokens: vec!["Welcome", "To", "JUNO"]
                .into_iter()
                .map(String::from)
                .collect(),
            greeting_append_owner_name: true,
            lock_fade_start_ms: 6200,
            lock_fade_end_ms: 6900,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct LockScreenSettings {
    pub greeter: String,
    pub pam_managed_only: bool,
    pub passphrase_style: String,
    pub invalid_tremor_shimmer: bool,
    pub unlock_wave_sweep: bool,
    pub show_live_clock: bool,
    pub show_clam_pearl_badge: bool,
    pub progress_bar_style: String,
}

impl Default for LockScreenSettings {
    fn default() -> Self {
        Self {
            greeter: "greetd".to_string(),
            pam_managed_only: true,
            passphrase_style: "pearl_dots".to_string(),
            invalid_tremor_shimmer: true,
            unlock_wave_sweep: true,
            show_live_clock: true,
            show_clam_pearl_badge: true,
            progress_bar_style: "rounded_liquid_wave".to_string(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct BootNotesTakeoverRef {
    pub enabled: bool,
    pub notes_store: String,
    pub click_note_opens_devifer: bool,
    pub dismiss_returns_to_command_panel: bool,
}

impl Default for BootNotesTakeoverRef {
    fn default() -> Self {
        Self {
            enabled: true,
            notes_store: "~/.local/share/juno/devifer/notes.toml".to_string(),
            click_note_opens_devifer: true,
            dismiss_returns_to_command_panel: true,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BootStage {
    Slingshot,
    WaveCascade,
    Greeting,
    LockFade,
    Done,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct BootStageSnapshot {
    pub stage: BootStage,
    pub stage_progress: f64,
    pub total_progress: f64,
}

/// Deterministic timeline evaluator for the finalized 6.90s (`<7s`) boot sequence.
#[derive(Debug, Clone)]
pub struct BootTimeline {
    pub slingshot_end: u64,
    pub wave_end: u64,
    pub greeting_end: u64,
    pub total_ms: u64,
}

impl BootTimeline {
    pub fn from_config(cfg: &BootConfig) -> Self {
        let total = cfg.boot.total_duration_ms.min(6999).max(1000);
        Self {
            slingshot_end: cfg.stages.slingshot_end_ms.min(total),
            wave_end: cfg.stages.wave_cascade_end_ms.min(total),
            greeting_end: cfg.stages.greeting_end_ms.min(total),
            total_ms: cfg.stages.lock_fade_end_ms.min(total),
        }
    }

    pub fn sample(&self, elapsed_ms: u64) -> BootStageSnapshot {
        let total_p = (elapsed_ms as f64 / self.total_ms.max(1) as f64).clamp(0.0, 1.0);
        if elapsed_ms < self.slingshot_end {
            BootStageSnapshot {
                stage: BootStage::Slingshot,
                stage_progress: elapsed_ms as f64 / self.slingshot_end.max(1) as f64,
                total_progress: total_p,
            }
        } else if elapsed_ms < self.wave_end {
            let span = (self.wave_end - self.slingshot_end).max(1);
            BootStageSnapshot {
                stage: BootStage::WaveCascade,
                stage_progress: (elapsed_ms - self.slingshot_end) as f64 / span as f64,
                total_progress: total_p,
            }
        } else if elapsed_ms < self.greeting_end {
            let span = (self.greeting_end - self.wave_end).max(1);
            BootStageSnapshot {
                stage: BootStage::Greeting,
                stage_progress: (elapsed_ms - self.wave_end) as f64 / span as f64,
                total_progress: total_p,
            }
        } else if elapsed_ms < self.total_ms {
            let span = (self.total_ms - self.greeting_end).max(1);
            BootStageSnapshot {
                stage: BootStage::LockFade,
                stage_progress: (elapsed_ms - self.greeting_end) as f64 / span as f64,
                total_progress: total_p,
            }
        } else {
            BootStageSnapshot {
                stage: BootStage::Done,
                stage_progress: 1.0,
                total_progress: 1.0,
            }
        }
    }
}

impl BootConfig {
    pub fn default_path() -> PathBuf {
        expand_tilde(DEFAULT_BOOT_PATH)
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

    pub fn save_to_default(&self) -> Result<(), String> {
        save_toml_atomic(&Self::default_path(), self)
    }

    pub fn should_animate(&self, is_celeron_compact: bool) -> bool {
        if !self.boot.enabled {
            return false;
        }
        if is_celeron_compact && self.boot.celeron_auto_simplify {
            return false;
        }
        true
    }
}
