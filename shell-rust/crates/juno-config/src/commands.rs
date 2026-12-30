use crate::{expand_tilde, save_toml_atomic};
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

pub const DEFAULT_COMMANDS_PATH: &str = "~/.config/juno/commands.toml";

/// Mandatory, non-disableable secret redaction (`prefix_mask_suffix4`).
/// Never returns raw API keys, tokens, or credentials.
pub fn redact_secret(raw: &str) -> String {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return "(unset)".to_string();
    }
    let chars: Vec<char> = trimmed.chars().collect();
    if chars.len() <= 8 {
        return "****".to_string();
    }
    let suffix: String = chars[chars.len() - 4..].iter().collect();
    let prefix: String = if chars.len() >= 12 {
        chars[..3].iter().collect()
    } else {
        String::new()
    };
    if prefix.is_empty() {
        format!("****{suffix}")
    } else {
        format!("{prefix}****{suffix}")
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct CommandsConfig {
    pub schema_version: u32,
    pub namespace: NamespaceConfig,
    pub terminal_ux: TerminalUxConfig,
    pub dev_projects: DevProjectsConfig,
    pub api_inspector: ApiInspectorConfig,
    pub commands: Vec<CommandEntry>,
}

impl Default for CommandsConfig {
    fn default() -> Self {
        Self {
            schema_version: 1,
            namespace: NamespaceConfig::default(),
            terminal_ux: TerminalUxConfig::default(),
            dev_projects: DevProjectsConfig::default(),
            api_inspector: ApiInspectorConfig::default(),
            commands: vec![
                CommandEntry {
                    id: "dev-git".to_string(),
                    trigger: "jn /dev git".to_string(),
                    category: "dev".to_string(),
                    description:
                        "List local code projects, active git branches, and GitHub remote URLs"
                            .to_string(),
                    handler: "builtin:dev_git".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: false,
                    show_in_guide: true,
                },
                CommandEntry {
                    id: "apg".to_string(),
                    trigger: "jn /apg".to_string(),
                    category: "ai".to_string(),
                    description:
                        "List installed and configured AI APIs and local providers (secret keys redacted)"
                            .to_string(),
                    handler: "builtin:apg_list".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: true,
                    show_in_guide: true,
                },
                CommandEntry {
                    id: "devifer".to_string(),
                    trigger: "jn /devifer".to_string(),
                    category: "dev".to_string(),
                    description:
                        "Launch Devifer — 3-pane Liquid Glass code-project explorer with Dev Notes & deadlines"
                            .to_string(),
                    handler: "builtin:launch_devifer".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: false,
                    show_in_guide: true,
                },
                CommandEntry {
                    id: "game-on".to_string(),
                    trigger: "jn /game on".to_string(),
                    category: "Game Mode".to_string(),
                    description:
                        "Enter Juno Game Mode (pause desktop FX, auto-hide dock, DND, profile tuning)"
                            .to_string(),
                    handler: "builtin:game_mode".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: false,
                    show_in_guide: true,
                },
                CommandEntry {
                    id: "game-off".to_string(),
                    trigger: "jn /game off".to_string(),
                    category: "Game Mode".to_string(),
                    description:
                        "Exit Juno Game Mode and restore desktop, dock, and power profile"
                            .to_string(),
                    handler: "builtin:game_mode".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: false,
                    show_in_guide: true,
                },
                CommandEntry {
                    id: "game-status".to_string(),
                    trigger: "jn /game status".to_string(),
                    category: "Game Mode".to_string(),
                    description:
                        "Show active Juno Game Mode status, profile guards, and runtime state"
                            .to_string(),
                    handler: "builtin:game_mode".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: false,
                    show_in_guide: true,
                },
                CommandEntry {
                    id: "game-run".to_string(),
                    trigger: "jn /game run".to_string(),
                    category: "Game Mode".to_string(),
                    description:
                        "Launch a game wrapped in crash-safe Juno Game Mode (--hud, --keep-bridge)"
                            .to_string(),
                    handler: "builtin:game_mode".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: false,
                    show_in_guide: true,
                },
                CommandEntry {
                    id: "update-check".to_string(),
                    trigger: "jn /update check".to_string(),
                    category: "System Updates".to_string(),
                    description:
                        "Check origin for newer Juno OS cloud releases (read-only git ls-remote)"
                            .to_string(),
                    handler: "builtin:juno_update".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: false,
                    show_in_guide: true,
                },
                CommandEntry {
                    id: "update-apply".to_string(),
                    trigger: "jn /update apply".to_string(),
                    category: "System Updates".to_string(),
                    description:
                        "Create Timeshift snapshot, fast-forward repo, and redeploy changed layers"
                            .to_string(),
                    handler: "builtin:juno_update".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: false,
                    show_in_guide: true,
                },
                CommandEntry {
                    id: "update-status".to_string(),
                    trigger: "jn /update status".to_string(),
                    category: "System Updates".to_string(),
                    description:
                        "Show current Juno OS version, commit, channel, and rollback snapshot"
                            .to_string(),
                    handler: "builtin:juno_update".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: false,
                    show_in_guide: true,
                },
                CommandEntry {
                    id: "update-rollback".to_string(),
                    trigger: "jn /update rollback".to_string(),
                    category: "System Updates".to_string(),
                    description:
                        "Preview or restore the pre-update Timeshift rsync snapshot (--confirm)"
                            .to_string(),
                    handler: "builtin:juno_update".to_string(),
                    exec: String::new(),
                    args: vec![],
                    redact_output: false,
                    show_in_guide: true,
                },
            ],
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct NamespaceConfig {
    pub prefix: String,
    pub surface_in_guide: bool,
    pub auto_search: bool,
    pub tab_autocomplete: bool,
}

impl Default for NamespaceConfig {
    fn default() -> Self {
        Self {
            prefix: "jn".to_string(),
            surface_in_guide: true,
            auto_search: true,
            tab_autocomplete: true,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct TerminalUxConfig {
    pub line_popout_interval_ms: u64,
    pub progress_bar_style: String,
    pub open_wave_wash: bool,
}

impl Default for TerminalUxConfig {
    fn default() -> Self {
        Self {
            line_popout_interval_ms: 75,
            progress_bar_style: "rounded_liquid_wave".to_string(),
            open_wave_wash: true,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct DevProjectsConfig {
    pub scan_roots: Vec<String>,
    pub max_scan_depth: usize,
    pub default_editor: String,
    pub prompt_open_with_when_unset: bool,
    pub notes_store: String,
    pub editors: Vec<EditorSpec>,
}

impl Default for DevProjectsConfig {
    fn default() -> Self {
        Self {
            scan_roots: vec!["~/Dev".to_string()],
            max_scan_depth: 2,
            default_editor: String::new(),
            prompt_open_with_when_unset: true,
            notes_store: "~/.local/share/juno/devifer/notes.toml".to_string(),
            editors: vec![
                EditorSpec {
                    id: "code".to_string(),
                    label: "VS Code".to_string(),
                    command: "code".to_string(),
                    args: vec!["{project_path}".to_string()],
                    run_in_terminal: false,
                },
                EditorSpec {
                    id: "zed".to_string(),
                    label: "Zed".to_string(),
                    command: "zed".to_string(),
                    args: vec!["{project_path}".to_string()],
                    run_in_terminal: false,
                },
                EditorSpec {
                    id: "nvim".to_string(),
                    label: "Neovim (Juno Terminal)".to_string(),
                    command: "nvim".to_string(),
                    args: vec!["{project_path}".to_string()],
                    run_in_terminal: true,
                },
            ],
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct EditorSpec {
    pub id: String,
    pub label: String,
    pub command: String,
    pub args: Vec<String>,
    pub run_in_terminal: bool,
}

impl Default for EditorSpec {
    fn default() -> Self {
        Self {
            id: String::new(),
            label: String::new(),
            command: String::new(),
            args: vec!["{project_path}".to_string()],
            run_in_terminal: false,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct ApiInspectorConfig {
    pub redact_secrets: bool,
    pub never_print_raw_secrets: bool,
    pub env_vars_only_presence: bool,
    pub redaction_style: String,
    pub ollama_endpoint: String,
    pub probe_env_vars: Vec<String>,
}

impl Default for ApiInspectorConfig {
    fn default() -> Self {
        Self {
            redact_secrets: true,
            never_print_raw_secrets: true,
            env_vars_only_presence: true,
            redaction_style: "prefix_mask_suffix4".to_string(),
            ollama_endpoint: "http://127.0.0.1:11434".to_string(),
            probe_env_vars: vec![
                "GEMINI_API_KEY".to_string(),
                "OPENAI_API_KEY".to_string(),
                "ANTHROPIC_API_KEY".to_string(),
            ],
        }
    }
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct CommandEntry {
    pub id: String,
    pub trigger: String,
    pub category: String,
    pub description: String,
    pub handler: String,
    pub exec: String,
    pub args: Vec<String>,
    pub redact_output: bool,
    pub show_in_guide: bool,
}

impl CommandsConfig {
    pub fn default_path() -> PathBuf {
        expand_tilde(DEFAULT_COMMANDS_PATH)
    }

    pub fn load_or_default() -> Self {
        Self::load_from(&Self::default_path())
    }

    pub fn load_from(path: &Path) -> Self {
        let Ok(raw) = fs::read_to_string(path) else {
            return Self::default();
        };
        let mut cfg: Self = toml::from_str(&raw).unwrap_or_default();
        // Redaction is mandatory and non-disableable in production builds
        cfg.api_inspector.redact_secrets = true;
        cfg.api_inspector.never_print_raw_secrets = true;
        cfg
    }

    pub fn save_to_default(&self) -> Result<(), String> {
        save_toml_atomic(&Self::default_path(), self)
    }

    /// Filter commands for `? Guide` and Auto-Search (case-insensitive substring).
    pub fn search_commands<'a>(&'a self, query: &str) -> Vec<&'a CommandEntry> {
        let q = query.trim().to_ascii_lowercase();
        self.commands
            .iter()
            .filter(|c| c.show_in_guide || !q.is_empty())
            .filter(|c| {
                q.is_empty()
                    || c.trigger.to_ascii_lowercase().contains(&q)
                    || c.category.to_ascii_lowercase().contains(&q)
                    || c.description.to_ascii_lowercase().contains(&q)
            })
            .collect()
    }
}
