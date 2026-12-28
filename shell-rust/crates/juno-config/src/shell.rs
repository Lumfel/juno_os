use crate::{expand_tilde, save_toml_atomic, HardwareProfile};
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

pub const DEFAULT_SHELL_PATH: &str = "~/.config/juno/shell.toml";

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct ShellConfig {
    pub schema_version: u32,
    pub edition: EditionConfig,
    pub appearance: AppearanceConfig,
    pub wallpaper: WallpaperConfig,
    pub control_panel: ControlPanelConfig,
    pub command_panel: CommandPanelConfig,
    pub taskbar: TaskbarConfig,
    pub desktop_display: DesktopDisplayConfig,
    pub loading: LoadingConfig,
    pub devifer: DeviferShellConfig,
}

impl Default for ShellConfig {
    fn default() -> Self {
        Self {
            schema_version: 1,
            edition: EditionConfig::default(),
            appearance: AppearanceConfig::default(),
            wallpaper: WallpaperConfig::default(),
            control_panel: ControlPanelConfig::default(),
            command_panel: CommandPanelConfig::default(),
            taskbar: TaskbarConfig::default(),
            desktop_display: DesktopDisplayConfig::default(),
            loading: LoadingConfig::default(),
            devifer: DeviferShellConfig::default(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct EditionConfig {
    pub active: String,
}

impl Default for EditionConfig {
    fn default() -> Self {
        Self {
            active: "full_victus".to_string(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct AppearanceConfig {
    pub theme: String,
    pub film_grain: String,
    pub background_motion: String,
    pub glass_border_px: f64,
    pub icon_stroke_px: f64,
    pub monochrome_window_controls: bool,
    pub allow_bouncy_overshoot: bool,
}

impl Default for AppearanceConfig {
    fn default() -> Self {
        Self {
            theme: "cool".to_string(),
            film_grain: "auto".to_string(),
            background_motion: "follow".to_string(),
            glass_border_px: 0.8,
            icon_stroke_px: 1.25,
            monochrome_window_controls: true,
            allow_bouncy_overshoot: false,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct WallpaperConfig {
    pub mode: String,
    pub photo_path: String,
    pub video_path: String,
    pub pause_video_on_fullscreen: bool,
    pub pause_video_on_maximized: bool,
    pub pause_video_on_battery_saver: bool,
    pub mute_video: bool,
    pub celeron_force_static_default: bool,
}

impl Default for WallpaperConfig {
    fn default() -> Self {
        Self {
            mode: "theme".to_string(),
            photo_path: String::new(),
            video_path: String::new(),
            pause_video_on_fullscreen: true,
            pause_video_on_maximized: true,
            pause_video_on_battery_saver: true,
            mute_video: true,
            celeron_force_static_default: true,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct ControlPanelConfig {
    pub settings_entry: String,
    pub allow_taskbar_settings_button: bool,
    pub allow_desktop_settings_shortcut: bool,
    pub allow_context_menu_settings: bool,
    pub boot_config_path: String,
}

impl Default for ControlPanelConfig {
    fn default() -> Self {
        Self {
            settings_entry: "control_panel_only".to_string(),
            allow_taskbar_settings_button: false,
            allow_desktop_settings_shortcut: false,
            allow_context_menu_settings: false,
            boot_config_path: "~/.config/juno/boot.toml".to_string(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct CommandPanelConfig {
    pub orientation: String,
    pub panel_style: String,
    pub golden_ratio_slab: bool,
    pub golden_ratio: f64,
    pub compact_single_tier_on_celeron: bool,
    pub tile_gap_px: u32,
    pub transition_style: String,
    pub time_format: String,
    pub battery_wave_mode: String,
    pub live_waves: bool,
    pub night_light_enabled: bool,
    pub night_light_temp_k: u32,
}

impl Default for CommandPanelConfig {
    fn default() -> Self {
        Self {
            orientation: "original".to_string(),
            panel_style: "liquid_waves".to_string(),
            golden_ratio_slab: true,
            golden_ratio: 1.618,
            compact_single_tier_on_celeron: true,
            tile_gap_px: 10,
            transition_style: "panes".to_string(),
            time_format: "12h".to_string(),
            battery_wave_mode: "reactive".to_string(),
            live_waves: true,
            night_light_enabled: false,
            night_light_temp_k: 4500,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct TaskbarConfig {
    pub dock_edge: String,
    pub vertical_rail_collapse_labels: bool,
    pub style: String,
    pub show_weather_chip: bool,
    pub show_juno_pill: bool,
}

impl Default for TaskbarConfig {
    fn default() -> Self {
        Self {
            dock_edge: "bottom".to_string(),
            vertical_rail_collapse_labels: true,
            style: "juno_app_bar".to_string(),
            show_weather_chip: true,
            show_juno_pill: true,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct DesktopDisplayConfig {
    pub show_desktop_icons: bool,
    pub icon_size: String,
    pub show_desktop_clock: bool,
    pub external_monitor_mode: String,
    pub expose_taskbar_dock_edge: bool,
}

impl Default for DesktopDisplayConfig {
    fn default() -> Self {
        Self {
            show_desktop_icons: false,
            icon_size: "medium".to_string(),
            show_desktop_clock: true,
            external_monitor_mode: "extend".to_string(),
            expose_taskbar_dock_edge: true,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct LoadingConfig {
    pub skeleton_draft: String,
    pub anticipation_draft: String,
    pub window_open_wave_wash: bool,
    pub celeron_instant_flat_fade: bool,
}

impl Default for LoadingConfig {
    fn default() -> Self {
        Self {
            skeleton_draft: "liquid_shimmer".to_string(),
            anticipation_draft: "glass_shutter".to_string(),
            window_open_wave_wash: true,
            celeron_instant_flat_fade: true,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct DeviferShellConfig {
    pub notes_store: String,
    pub enable_deadline_notifications: bool,
    pub boot_command_panel_takeover: bool,
    pub default_sort: String,
    pub show_left_notes_pane: bool,
    pub show_right_folders_pane: bool,
}

impl Default for DeviferShellConfig {
    fn default() -> Self {
        Self {
            notes_store: "~/.local/share/juno/devifer/notes.toml".to_string(),
            enable_deadline_notifications: true,
            boot_command_panel_takeover: true,
            default_sort: "recently_saved".to_string(),
            show_left_notes_pane: true,
            show_right_folders_pane: true,
        }
    }
}

impl ShellConfig {
    pub fn default_path() -> PathBuf {
        expand_tilde(DEFAULT_SHELL_PATH)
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

    pub fn is_compact(&self) -> bool {
        self.edition.active == "celeron_compact"
    }

    /// Enforce non-negotiable Two-Edition & Visual Discipline rules for the active hardware profile.
    ///
    /// - Bare-metal `celeron_compact` enforces Compact safety unless explicitly overridden.
    /// - `virtualbox` defaults safely to `celeron_compact` when `edition.active` is `"auto"` or
    ///   empty, while respecting an explicit `"full_victus"` selection in `shell.toml` or
    ///   `Settings -> Command Panel` so Full Golden Ratio (`1 : 1.618`) can be previewed live in VM.
    pub fn effective_for_profile(&self, profile: &HardwareProfile) -> Self {
        let mut eff = self.clone();
        // Immutable architectural guardrails
        eff.appearance.glass_border_px = 0.8;
        eff.appearance.icon_stroke_px = 1.25;
        eff.appearance.monochrome_window_controls = true;
        eff.appearance.allow_bouncy_overshoot = false;
        eff.control_panel.allow_taskbar_settings_button = false;
        eff.control_panel.allow_desktop_settings_shortcut = false;
        eff.control_panel.allow_context_menu_settings = false;

        let active = eff.edition.active.trim().to_ascii_lowercase();
        let explicit_full = active == "full_victus";
        let explicit_compact = active == "celeron_compact";

        if explicit_compact {
            eff.edition.active = "celeron_compact".to_string();
        } else if explicit_full {
            if profile.detected.profile == "celeron_compact" {
                // Protect 4 GB bare-metal Celeron from accidental heavy wave loops
                eff.edition.active = "celeron_compact".to_string();
            } else {
                // Allow explicit Full / Victus Golden Ratio preview on Victus AND VirtualBox
                eff.edition.active = "full_victus".to_string();
            }
        } else if profile.is_compact() {
            eff.edition.active = "celeron_compact".to_string();
        } else {
            eff.edition.active = "full_victus".to_string();
        }

        if eff.is_compact() {
            eff.appearance.background_motion = "off".to_string();
            eff.command_panel.live_waves = false;
            eff.loading.window_open_wave_wash = false;
            if eff.wallpaper.celeron_force_static_default && eff.wallpaper.mode == "video" {
                eff.wallpaper.mode = "theme".to_string();
            }
        }
        eff
    }
}
