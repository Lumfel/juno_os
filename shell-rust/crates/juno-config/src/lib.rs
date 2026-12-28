//! Juno OS 1.0 — Typed TOML Configuration Loaders, Hardware Profile Rules & Secret Redaction.
//!
//! Matches `shell-rust/schemas/{boot,shell,commands,devifer-notes}.toml` and
//! `os-base/schemas/hardware-profile.toml`.
//!
//! Security guardrail: zero hardcoded passwords, PINs, PAM hashes, or raw API keys.

pub mod boot;
pub mod commands;
pub mod devifer;
pub mod hardware;
pub mod shell;

pub use boot::{BootConfig, BootStage, BootStageSnapshot, BootTimeline};
pub use commands::{redact_secret, ApiInspectorConfig, CommandEntry, CommandsConfig, EditorSpec};
pub use devifer::{DevNote, DeviferStore, DueNotification, ProjectRecord};
pub use hardware::HardwareProfile;
pub use shell::ShellConfig;

use serde::Serialize;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

/// Expand leading `~` or `~/` using `$HOME`.
pub fn expand_tilde(raw: &str) -> PathBuf {
    if raw == "~" {
        return std::env::var_os("HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from("."));
    }
    if let Some(rest) = raw.strip_prefix("~/") {
        if let Some(home) = std::env::var_os("HOME") {
            return PathBuf::from(home).join(rest);
        }
    }
    PathBuf::from(raw)
}

/// Atomically serialize a config struct to TOML (write temp file in same dir, then rename).
pub fn save_toml_atomic<T: Serialize>(path: &Path, value: &T) -> Result<(), String> {
    let content = toml::to_string_pretty(value).map_err(|e| format!("TOML serialize error: {e}"))?;
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("mkdir {} failed: {e}", parent.display()))?;
    }
    let tmp = path.with_extension("toml.tmp");
    {
        let mut f = fs::File::create(&tmp)
            .map_err(|e| format!("create temp {} failed: {e}", tmp.display()))?;
        f.write_all(content.as_bytes())
            .map_err(|e| format!("write temp {} failed: {e}", tmp.display()))?;
        let _ = f.sync_all();
    }
    fs::rename(&tmp, path).map_err(|e| format!("rename to {} failed: {e}", path.display()))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::Utc;
    use std::path::PathBuf;

    fn schema_path(name: &str) -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("..")
            .join("schemas")
            .join(name)
    }

    #[test]
    fn parses_all_four_repo_schemas_losslessly() {
        let boot_raw = fs::read_to_string(schema_path("boot.toml")).unwrap();
        let boot: BootConfig = toml::from_str(&boot_raw).unwrap();
        assert_eq!(boot.boot.total_duration_ms, 6900);
        assert!(boot.boot.total_duration_ms < 7000);
        assert!(!boot.stages.wave_cascade_show_logo);
        assert!(!boot.stages.wave_cascade_show_wordmark);
        assert!(!boot.stages.wave_cascade_show_theme_pill);
        assert!(!boot.stages.wave_cascade_show_progress_bar);
        assert_eq!(boot.emblem.pearl_hex, "#5a5fd6");
        assert_eq!(boot.emblem.shell_hex, "#b6c0ff");
        assert!(boot.lock_screen.pam_managed_only);

        let shell_raw = fs::read_to_string(schema_path("shell.toml")).unwrap();
        let shell: ShellConfig = toml::from_str(&shell_raw).unwrap();
        assert!(!shell.control_panel.allow_taskbar_settings_button);
        assert!(!shell.control_panel.allow_desktop_settings_shortcut);
        assert!(!shell.control_panel.allow_context_menu_settings);
        assert!(!shell.appearance.allow_bouncy_overshoot);

        let cmd_raw = fs::read_to_string(schema_path("commands.toml")).unwrap();
        let cmds: CommandsConfig = toml::from_str(&cmd_raw).unwrap();
        assert!(cmds.api_inspector.redact_secrets);
        assert!(cmds.api_inspector.never_print_raw_secrets);
        assert!(cmds.commands.iter().any(|c| c.trigger == "jn /dev git"));
        assert!(cmds.commands.iter().any(|c| c.trigger == "jn /apg"));
        assert!(cmds.commands.iter().any(|c| c.trigger == "jn /devifer"));

        let dev_raw = fs::read_to_string(schema_path("devifer-notes.toml")).unwrap();
        let store: DeviferStore = toml::from_str(&dev_raw).unwrap();
        assert!(store.boot_takeover.enabled);
        assert!(store.notifications.enabled);
    }

    #[test]
    fn boot_timeline_covers_exact_four_stages() {
        let cfg = BootConfig::default();
        let tl = BootTimeline::from_config(&cfg);
        assert_eq!(tl.sample(0).stage, BootStage::Slingshot);
        assert_eq!(tl.sample(1299).stage, BootStage::Slingshot);
        assert_eq!(tl.sample(1300).stage, BootStage::WaveCascade);
        assert_eq!(tl.sample(4299).stage, BootStage::WaveCascade);
        assert_eq!(tl.sample(4300).stage, BootStage::Greeting);
        assert_eq!(tl.sample(6199).stage, BootStage::Greeting);
        assert_eq!(tl.sample(6200).stage, BootStage::LockFade);
        assert_eq!(tl.sample(6900).stage, BootStage::Done);
    }

    #[test]
    fn celeron_compact_disables_waves_and_video_loops() {
        let mut shell = ShellConfig::default();
        shell.wallpaper.mode = "video".to_string();
        shell.command_panel.live_waves = true;
        shell.loading.window_open_wave_wash = true;

        let mut profile = HardwareProfile::default();
        profile.detected.profile = "celeron_compact".to_string();
        profile.edition.name = "celeron_compact".to_string();
        profile.edition.enable_video_wallpapers = false;

        let effective = shell.effective_for_profile(&profile);
        assert_eq!(effective.edition.active, "celeron_compact");
        assert!(!effective.command_panel.live_waves);
        assert!(!effective.loading.window_open_wave_wash);
        assert_eq!(effective.appearance.background_motion, "off");
        assert_eq!(effective.wallpaper.mode, "theme");
    }

    #[test]
    fn virtualbox_allows_explicit_full_victus_preview_and_defaults_safe() {
        let mut vm_profile = HardwareProfile::default();
        vm_profile.detected.profile = "virtualbox".to_string();
        vm_profile.edition.name = "celeron_compact".to_string();

        // Explicit full_victus selection in shell.toml is respected inside VirtualBox
        let mut shell_full = ShellConfig::default();
        shell_full.edition.active = "full_victus".to_string();
        let eff_full = shell_full.effective_for_profile(&vm_profile);
        assert_eq!(eff_full.edition.active, "full_victus");
        assert!(eff_full.command_panel.live_waves);

        // Unset / auto defaults safely to celeron_compact on VirtualBox
        let mut shell_auto = ShellConfig::default();
        shell_auto.edition.active = "auto".to_string();
        let eff_auto = shell_auto.effective_for_profile(&vm_profile);
        assert_eq!(eff_auto.edition.active, "celeron_compact");
        assert!(!eff_auto.command_panel.live_waves);
    }

    #[test]
    fn mandatory_secret_redaction_never_leaks_keys() {
        let key = "sk-test-SUPERSECRETVALUE-9876";
        let out = redact_secret(key);
        assert!(!out.contains("SUPERSECRETVALUE"));
        assert!(out.ends_with("9876"));
        assert!(out.contains("****"));

        let short = "abcd12";
        let short_out = redact_secret(short);
        assert!(!short_out.contains("abcd"));
        assert!(short_out.contains("****"));
    }

    #[test]
    fn devifer_boot_takeover_filters_active_notes() {
        let mut store = DeviferStore::default();
        store.notes.push(DevNote {
            id: "n1".into(),
            project_id: "demo".into(),
            project_path: "~/Dev/demo".into(),
            title: "Ship Rust shell".into(),
            body: "Verify on niri".into(),
            tags: vec![],
            priority: "high".into(),
            status: "active".into(),
            pinned: true,
            show_in_boot_takeover: true,
            editor_override: String::new(),
            created_at: String::new(),
            updated_at: String::new(),
            deadline_at: String::new(),
            reminder_at: String::new(),
            notify_lead_minutes: vec![60],
            notified_offsets: vec![],
        });
        assert_eq!(store.boot_takeover_notes(Utc::now()).len(), 1);
    }
}
