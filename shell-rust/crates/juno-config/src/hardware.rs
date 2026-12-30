use crate::expand_tilde;
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::Path;

pub const SYSTEM_PROFILE_PATH: &str = "/etc/juno/hardware-profile.toml";
pub const USER_PROFILE_PATH: &str = "~/.config/juno/hardware-profile.toml";

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct HardwareProfile {
    pub schema_version: u32,
    pub detected: DetectedHardware,
    pub edition: HardwareEdition,
    pub memory: MemoryPolicy,
    pub wayland: WaylandFlags,
}

impl Default for HardwareProfile {
    fn default() -> Self {
        Self {
            schema_version: 1,
            detected: DetectedHardware::default(),
            edition: HardwareEdition::default(),
            memory: MemoryPolicy::default(),
            wayland: WaylandFlags::default(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct DetectedHardware {
    pub profile: String,
    pub reason: String,
    pub virtualization: String,
    pub sys_vendor: String,
    pub product_name: String,
    pub cpu_model: String,
    pub gpu_summary: String,
    pub memory_mb: u64,
}

impl Default for DetectedHardware {
    fn default() -> Self {
        Self {
            profile: "full_victus".to_string(),
            reason: "default fallback".to_string(),
            virtualization: "none".to_string(),
            sys_vendor: "unknown".to_string(),
            product_name: "unknown".to_string(),
            cpu_model: "unknown".to_string(),
            gpu_summary: "unknown".to_string(),
            memory_mb: 0,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct HardwareEdition {
    pub name: String,
    pub description: String,
    pub enable_3d_effects: bool,
    pub enable_video_wallpapers: bool,
    pub hp_wmi_fan_control: bool,
    pub ram_budget_idle_mb: u32,
    pub ram_budget_office_mb: u32,
}

impl Default for HardwareEdition {
    fn default() -> Self {
        Self {
            name: "full_victus".to_string(),
            description: "Default Full Edition".to_string(),
            enable_3d_effects: true,
            enable_video_wallpapers: true,
            hp_wmi_fan_control: false,
            ram_budget_idle_mb: 500,
            ram_budget_office_mb: 1100,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct MemoryPolicy {
    pub zram_enabled: bool,
    pub zram_compression: String,
    pub vm_swappiness: u32,
}

impl Default for MemoryPolicy {
    fn default() -> Self {
        Self {
            zram_enabled: true,
            zram_compression: "zstd".to_string(),
            vm_swappiness: 10,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct WaylandFlags {
    pub wlr_no_hardware_cursors: u8,
    pub wlr_renderer_allow_software: u8,
}

impl Default for WaylandFlags {
    fn default() -> Self {
        Self {
            wlr_no_hardware_cursors: 0,
            wlr_renderer_allow_software: 0,
        }
    }
}

impl HardwareProfile {
    pub fn load_or_default() -> Self {
        if let Ok(rt) = std::env::var("XDG_RUNTIME_DIR") {
            let rt = rt.trim();
            if !rt.is_empty() {
                for rel in ["juno/hardware-profile.toml", "hardware-profile.toml"] {
                    let rt_path = Path::new(rt).join(rel);
                    if rt_path.exists() {
                        if let Ok(raw) = fs::read_to_string(&rt_path) {
                            if let Ok(profile) = toml::from_str::<Self>(&raw) {
                                return profile;
                            }
                        }
                    }
                }
            }
        }
        let sys_path = Path::new(SYSTEM_PROFILE_PATH);
        if sys_path.exists() {
            if let Ok(raw) = fs::read_to_string(sys_path) {
                if let Ok(profile) = toml::from_str::<Self>(&raw) {
                    return profile;
                }
            }
        }
        let user_path = expand_tilde(USER_PROFILE_PATH);
        if user_path.exists() {
            if let Ok(raw) = fs::read_to_string(&user_path) {
                if let Ok(profile) = toml::from_str::<Self>(&raw) {
                    return profile;
                }
            }
        }
        Self::default()
    }

    pub fn is_compact(&self) -> bool {
        self.edition.name == "celeron_compact"
            || self.detected.profile == "celeron_compact"
            || self.detected.profile == "virtualbox"
    }

    pub fn is_virtualbox(&self) -> bool {
        self.detected.profile == "virtualbox" || self.detected.virtualization == "oracle"
    }

    pub fn badge_label(&self) -> &'static str {
        match self.detected.profile.as_str() {
            "full_victus" => "Full · Victus",
            "celeron_compact" => "Compact · Celeron",
            "virtualbox" => "Compact · VM",
            _ => "Full",
        }
    }
}
