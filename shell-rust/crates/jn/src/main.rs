//! Juno OS 1.0 — Personal `jn` CLI
//!
//! Reads `~/.config/juno/commands.toml` and supports:
//! - `jn /dev git`        Local code projects, active git branches, and GitHub remote URLs
//! - `jn /apg`            Installed/configured AI APIs & local Ollama (SECRET KEYS REDACTED)
//! - `jn /devifer [id]`   Launch the Devifer 3-pane code-project workbench
//! - `jn /game <subcmd>`  Juno Game Mode (`on`, `off`, `status`, `run <cmd...>`)
//! - `jn /update <subcmd>` Juno Cloud Updates (`check`, `apply`, `status`, `rollback`)
//! - `jn ? [filter]`      `? Guide` & filter-as-you-type Auto-Search
//! - `jn` (interactive)   Lightweight Terminal REPL with rounded pill progress bar & search
//!
//! Security guardrail: `jn /apg` probes env var names for presence only and ALWAYS
//! redacts secret values via `juno_config::redact_secret`. Raw secrets are never printed.

use juno_config::{expand_tilde, redact_secret, CommandsConfig, HardwareProfile};
use std::env;
use std::fs;
use std::io::{self, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::Duration;

#[derive(Debug, Clone, PartialEq, Eq)]
struct RepoInfo {
    name: String,
    path: PathBuf,
    branch: String,
    remote_url: String,
}

fn normalize_git_remote(raw: &str) -> String {
    let trimmed = raw.trim();
    if let Some(rest) = trimmed.strip_prefix("git@github.com:") {
        let repo = rest.trim_end_matches(".git");
        return format!("https://github.com/{repo}");
    }
    if trimmed.starts_with("ssh://git@github.com/") {
        let rest = trimmed
            .trim_start_matches("ssh://git@github.com/")
            .trim_end_matches(".git");
        return format!("https://github.com/{rest}");
    }
    trimmed.trim_end_matches(".git").to_string()
}

fn read_git_branch(repo_dir: &Path) -> String {
    let head_path = repo_dir.join(".git").join("HEAD");
    let Ok(head) = fs::read_to_string(head_path) else {
        return "unknown".to_string();
    };
    let trimmed = head.trim();
    if let Some(ref_name) = trimmed.strip_prefix("ref: refs/heads/") {
        ref_name.to_string()
    } else if let Some(ref_name) = trimmed.strip_prefix("ref: ") {
        ref_name.to_string()
    } else if trimmed.len() >= 7 {
        trimmed[..7].to_string()
    } else {
        "detached".to_string()
    }
}

fn read_git_origin(repo_dir: &Path) -> String {
    let cfg_path = repo_dir.join(".git").join("config");
    let Ok(cfg) = fs::read_to_string(cfg_path) else {
        return String::new();
    };
    let mut in_origin = false;
    for line in cfg.lines() {
        let t = line.trim();
        if t.starts_with('[') {
            in_origin = t == "[remote \"origin\"]";
            continue;
        }
        if in_origin {
            if let Some(val) = t.strip_prefix("url") {
                if let Some(url) = val.trim_start().strip_prefix('=') {
                    return normalize_git_remote(url);
                }
            }
        }
    }
    String::new()
}

fn discover_repos_in(root: &Path, depth: usize, max_depth: usize, out: &mut Vec<RepoInfo>) {
    if depth > max_depth || !root.is_dir() {
        return;
    }
    if root.join(".git").exists() {
        let name = root
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("repo")
            .to_string();
        out.push(RepoInfo {
            name,
            path: root.to_path_buf(),
            branch: read_git_branch(root),
            remote_url: read_git_origin(root),
        });
        return;
    }
    if depth == max_depth {
        return;
    }
    let Ok(entries) = fs::read_dir(root) else {
        return;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if !path.is_dir() {
            continue;
        }
        let name = entry.file_name();
        let name_str = name.to_string_lossy();
        if name_str.starts_with('.') || name_str == "target" || name_str == "node_modules" {
            continue;
        }
        discover_repos_in(&path, depth + 1, max_depth, out);
    }
}

fn render_pill_bar(percent: u8, width: usize) -> String {
    let pct = percent.min(100) as usize;
    let filled = (pct * width) / 100;
    let mut bar = String::with_capacity(width);
    for i in 0..width {
        if i < filled {
            bar.push('=');
        } else {
            bar.push('-');
        }
    }
    format!("({bar}) {pct}%")
}

fn run_dev_git(cfg: &CommandsConfig) {
    let mut repos = Vec::new();
    for raw_root in &cfg.dev_projects.scan_roots {
        let root = expand_tilde(raw_root);
        discover_repos_in(&root, 0, cfg.dev_projects.max_scan_depth, &mut repos);
    }
    repos.sort_by(|a, b| a.name.to_lowercase().cmp(&b.name.to_lowercase()));

    println!("Juno /dev git — Local Projects & GitHub Remotes");
    println!("{}", render_pill_bar(100, 20));
    if repos.is_empty() {
        println!(
            "  No git repositories found under: {}",
            cfg.dev_projects.scan_roots.join(", ")
        );
        return;
    }
    for r in repos {
        let remote = if r.remote_url.is_empty() {
            "(no origin remote)"
        } else {
            &r.remote_url
        };
        println!("  - {:<24} [{}]  {}", r.name, r.branch, remote);
        println!("      path: {}", r.path.display());
    }
}

fn format_apg_env_line(var_name: &str, raw_value: Option<&str>) -> String {
    match raw_value {
        Some(val) if !val.trim().is_empty() => {
            format!("  - {:<22} configured  {}", var_name, redact_secret(val))
        }
        _ => format!("  - {:<22} (unset)", var_name),
    }
}

fn probe_ollama_models(endpoint: &str) -> Result<Vec<String>, String> {
    let host_port = endpoint
        .trim_start_matches("http://")
        .trim_start_matches("https://")
        .trim_end_matches('/');
    let addr: SocketAddr = host_port
        .parse()
        .map_err(|_| "non-numeric endpoint".to_string())?;
    let mut stream = TcpStream::connect_timeout(&addr, Duration::from_millis(400))
        .map_err(|_| "offline".to_string())?;
    let _ = stream.set_read_timeout(Some(Duration::from_millis(600)));
    let req = format!("GET /api/tags HTTP/1.1\r\nHost: {host_port}\r\nConnection: close\r\n\r\n");
    stream
        .write_all(req.as_bytes())
        .map_err(|_| "write failed".to_string())?;
    let mut resp = String::new();
    let _ = stream.read_to_string(&mut resp);

    // Lightweight JSON key extraction without pulling a full HTTP/JSON stack
    let mut models = Vec::new();
    let mut search = resp.as_str();
    while let Some(idx) = search.find("\"name\":\"") {
        let rest = &search[idx + 8..];
        if let Some(end) = rest.find('"') {
            let model = &rest[..end];
            if !model.is_empty() && !models.contains(&model.to_string()) {
                models.push(model.to_string());
            }
            search = &rest[end + 1..];
        } else {
            break;
        }
    }
    Ok(models)
}

fn run_apg(cfg: &CommandsConfig) {
    println!("Juno /apg — Configured AI Providers (keys ALWAYS redacted)");
    println!("Cloud API Env Vars (presence + prefix/suffix4 mask only):");
    for var_name in &cfg.api_inspector.probe_env_vars {
        let val = env::var(var_name).ok();
        println!("{}", format_apg_env_line(var_name, val.as_deref()));
    }
    println!(
        "\nLocal Ollama ({}):",
        cfg.api_inspector.ollama_endpoint
    );
    match probe_ollama_models(&cfg.api_inspector.ollama_endpoint) {
        Ok(models) if models.is_empty() => {
            println!("  - online (0 local models pulled)");
        }
        Ok(models) => {
            for m in models {
                println!("  - {m}");
            }
        }
        Err(reason) => {
            println!("  - unavailable ({reason})");
        }
    }
}

fn parse_hardware_profile_env(raw: &str) -> Vec<(String, String)> {
    let mut out = Vec::new();
    for line in raw.lines() {
        let s = line.trim();
        if s.is_empty() || s.starts_with('#') {
            continue;
        }
        let s = s.strip_prefix("export ").unwrap_or(s).trim();
        if let Some((k, v)) = s.split_once('=') {
            let key = k.trim();
            let val = v.trim().trim_matches('"').trim_matches('\'');
            if !key.is_empty() {
                out.push((key.to_string(), val.to_string()));
            }
        }
    }
    out
}

fn load_runtime_hardware_env() -> Vec<(String, String)> {
    let mut candidates = Vec::new();
    if let Ok(rt) = env::var("XDG_RUNTIME_DIR") {
        let rt_trim = rt.trim();
        if !rt_trim.is_empty() {
            candidates.push(PathBuf::from(rt_trim).join("juno").join("hardware-profile.env"));
        }
    }
    if let Ok(uid_raw) = env::var("UID") {
        if !uid_raw.trim().is_empty() {
            candidates.push(
                PathBuf::from(format!("/run/user/{}", uid_raw.trim()))
                    .join("juno")
                    .join("hardware-profile.env"),
            );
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

    for cand in candidates {
        if let Ok(contents) = fs::read_to_string(&cand) {
            let parsed = parse_hardware_profile_env(&contents);
            if !parsed.is_empty() {
                return parsed;
            }
        }
    }
    Vec::new()
}

fn resolve_devifer_child_env(hw_profile: &str, bin_name: &str) -> Vec<(String, String)> {
    let prof = hw_profile.trim().to_ascii_lowercase();
    let is_rust_gtk = bin_name == "devifer" || bin_name == "devifer-rust-gtk";
    let mut vars = vec![("GTK_A11Y".to_string(), "none".to_string())];
    if prof == "virtualbox" {
        vars.push(("LIBGL_ALWAYS_SOFTWARE".to_string(), "1".to_string()));
        vars.push((
            "GSK_RENDERER".to_string(),
            if is_rust_gtk { "cairo" } else { "ngl" }.to_string(),
        ));
    } else {
        vars.push(("GSK_RENDERER".to_string(), "ngl".to_string()));
    }
    vars
}

fn run_devifer(project_id: Option<&str>) {
    let hw_env = load_runtime_hardware_env();
    let detected_prof = hw_env
        .iter()
        .find(|(k, _)| k == "JUNO_HARDWARE_PROFILE")
        .map(|(_, v)| v.clone())
        .or_else(|| env::var("JUNO_HARDWARE_PROFILE").ok())
        .unwrap_or_else(|| {
            let hp = HardwareProfile::load_or_default();
            if hp.is_virtualbox() {
                "virtualbox".to_string()
            } else if hp.is_celeron() {
                "celeron_compact".to_string()
            } else {
                "full_victus".to_string()
            }
        });

    for bin in ["juno-devifer", "devifer"] {
        let mut cmd = Command::new(bin);
        if let Some(pid) = project_id {
            cmd.arg("--project").arg(pid);
        }
        cmd.env_remove("LD_PRELOAD");
        if env::var("GSK_RENDERER").ok().as_deref() == Some("gl") {
            cmd.env_remove("GSK_RENDERER");
        }
        for (k, v) in &hw_env {
            cmd.env(k, v);
        }
        for (k, v) in resolve_devifer_child_env(&detected_prof, bin) {
            cmd.env(k, v);
        }
        // Detach stdio so GTK/WebKit warnings never corrupt the interactive terminal prompt
        cmd.stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        if cmd.spawn().is_ok() {
            println!("Launched Devifer workbench.");
            return;
        }
    }
    eprintln!("Could not launch 'juno-devifer' or 'devifer'.");
    eprintln!("Ensure Phase 4 setup (juno-shell-ui/setup-in-vm.sh) or shell-rust/build-in-vm.sh was run.");
    std::process::exit(1);
}

fn run_game_mode(sub_args: &[String]) -> bool {
    let forwarded: Vec<String> = if sub_args.is_empty() {
        vec!["status".to_string()]
    } else {
        sub_args.to_vec()
    };

    for bin in ["/usr/local/bin/juno-game-mode", "juno-game-mode"] {
        let mut cmd = Command::new(bin);
        cmd.args(&forwarded);
        cmd.env_remove("LD_PRELOAD");
        match cmd.status() {
            Ok(status) => return status.success(),
            Err(_) => continue,
        }
    }
    eprintln!("Could not execute 'juno-game-mode'.");
    eprintln!("Ensure juno-shell-ui/setup-in-vm.sh has installed /usr/local/bin/juno-game-mode.");
    false
}

fn run_cloud_update(sub_args: &[String]) -> bool {
    let forwarded: Vec<String> = if sub_args.is_empty() {
        vec!["status".to_string()]
    } else {
        sub_args.to_vec()
    };

    for bin in ["/usr/local/bin/juno-update", "juno-update"] {
        let mut cmd = Command::new(bin);
        cmd.args(&forwarded);
        cmd.env_remove("LD_PRELOAD");
        match cmd.status() {
            Ok(status) => return status.success(),
            Err(_) => continue,
        }
    }
    eprintln!("Could not execute 'juno-update'.");
    eprintln!("Ensure juno-shell-ui/setup-in-vm.sh has installed /usr/local/bin/juno-update.");
    false
}

fn print_guide(cfg: &CommandsConfig, filter: &str) {
    let matches = cfg.search_commands(filter);
    if filter.trim().is_empty() {
        println!("Juno ? Guide — Personal Commands (~/.config/juno/commands.toml)");
    } else {
        println!("Juno Auto-Search — Filter: \"{filter}\"");
    }
    if matches.is_empty() {
        println!("  No matching commands.");
        return;
    }
    for entry in matches {
        let tag = if entry.redact_output {
            " [redacted]"
        } else {
            ""
        };
        println!(
            "  {:<16} [{}] {}{}",
            entry.trigger, entry.category, entry.description, tag
        );
    }
    println!("\n  ? [query]        Open Guide / filter commands");
    println!("  quit             Exit interactive jn prompt");
}

fn dispatch_command(cfg: &CommandsConfig, args: &[String]) -> bool {
    if args.is_empty() {
        return true;
    }
    let first = args[0].as_str();
    match first {
        "?" | "guide" | "help" | "--help" | "-h" => {
            let filter = args[1..].join(" ");
            print_guide(cfg, &filter);
            true
        }
        "search" => {
            let filter = args[1..].join(" ");
            print_guide(cfg, &filter);
            true
        }
        "/dev" => {
            if args.get(1).map(String::as_str) == Some("git") {
                run_dev_git(cfg);
                true
            } else {
                eprintln!("Unknown /dev subcommand. Try: jn /dev git");
                false
            }
        }
        "/apg" => {
            run_apg(cfg);
            true
        }
        "/devifer" => {
            run_devifer(args.get(1).map(String::as_str));
            true
        }
        "/game" => run_game_mode(&args[1..]),
        "/update" => run_cloud_update(&args[1..]),
        _ => {
            let full = format!("{} {}", cfg.namespace.prefix, args.join(" "));
            if let Some(custom) = cfg.commands.iter().find(|c| {
                c.trigger == full || c.trigger == args.join(" ") || c.trigger == first
            }) {
                if !custom.exec.is_empty() {
                    let status = Command::new(&custom.exec).args(&custom.args).status();
                    return matches!(status, Ok(s) if s.success());
                }
            }
            print_guide(cfg, &args.join(" "));
            false
        }
    }
}

fn run_interactive(cfg: &CommandsConfig) {
    println!("Juno OS `jn` Interactive Shell — type '?' for Guide or '/dev git', '/apg', '/devifer'.");
    let stdin = io::stdin();
    let mut line = String::new();
    loop {
        print!("jn> ");
        let _ = io::stdout().flush();
        line.clear();
        match stdin.read_line(&mut line) {
            Ok(0) => break,
            Ok(_) => {
                let trimmed = line.trim();
                if trimmed.is_empty() {
                    continue;
                }
                if trimmed == "quit" || trimmed == "exit" {
                    break;
                }
                let cleaned = trimmed.strip_prefix("jn ").unwrap_or(trimmed);
                let tokens: Vec<String> = cleaned.split_whitespace().map(String::from).collect();
                let _ = dispatch_command(cfg, &tokens);
            }
            Err(_) => break,
        }
    }
}

fn main() {
    let cfg = CommandsConfig::load_or_default();
    let raw_args: Vec<String> = env::args().skip(1).collect();
    if raw_args.is_empty() || (raw_args.len() == 1 && raw_args[0] == "--interactive") {
        run_interactive(&cfg);
        return;
    }
    if !dispatch_command(&cfg, &raw_args) {
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalizes_github_ssh_remote() {
        assert_eq!(
            normalize_git_remote("git@github.com:Lumfel/juno_v2.git"),
            "https://github.com/Lumfel/juno_v2"
        );
        assert_eq!(
            normalize_git_remote("https://github.com/Lumfel/juno_v2.git"),
            "https://github.com/Lumfel/juno_v2"
        );
    }

    #[test]
    fn apg_output_never_leaks_secret_value() {
        let raw = "AIzaSy-TOP-SECRET-TOKEN-VALUE-4321";
        let line = format_apg_env_line("GEMINI_API_KEY", Some(raw));
        assert!(!line.contains("TOP-SECRET-TOKEN-VALUE"));
        assert!(line.contains("4321"));
        assert!(line.contains("****"));
    }

    #[test]
    fn guide_auto_search_filters_commands() {
        let cfg = CommandsConfig::default();
        let hits = cfg.search_commands("devifer");
        assert_eq!(hits.len(), 1);
        assert_eq!(hits[0].trigger, "jn /devifer");
        let ai_hits = cfg.search_commands("redacted");
        assert_eq!(ai_hits.len(), 1);
        assert_eq!(ai_hits[0].trigger, "jn /apg");
        let gm_hits = cfg.search_commands("Game Mode");
        assert_eq!(gm_hits.len(), 4);
        assert!(gm_hits.iter().any(|c| c.trigger == "jn /game on"));
        assert!(gm_hits.iter().any(|c| c.trigger == "jn /game off"));
        assert!(gm_hits.iter().any(|c| c.trigger == "jn /game status"));
        assert!(gm_hits.iter().any(|c| c.trigger == "jn /game run"));
        let upd_hits = cfg.search_commands("System Updates");
        assert_eq!(upd_hits.len(), 4);
        assert!(upd_hits.iter().any(|c| c.trigger == "jn /update check"));
        assert!(upd_hits.iter().any(|c| c.trigger == "jn /update apply"));
        assert!(upd_hits.iter().any(|c| c.trigger == "jn /update status"));
        assert!(upd_hits.iter().any(|c| c.trigger == "jn /update rollback"));
    }

    #[test]
    fn parses_hardware_env_and_resolves_ngl_or_cairo_renderer() {
        let parsed = parse_hardware_profile_env(
            "# comment\nJUNO_HARDWARE_PROFILE=\"virtualbox\"\nexport JUNO_EDITION='auto'\n",
        );
        assert_eq!(
            parsed,
            vec![
                ("JUNO_HARDWARE_PROFILE".to_string(), "virtualbox".to_string()),
                ("JUNO_EDITION".to_string(), "auto".to_string()),
            ]
        );

        let vb_rust = resolve_devifer_child_env("virtualbox", "devifer");
        assert!(vb_rust.contains(&("GTK_A11Y".to_string(), "none".to_string())));
        assert!(vb_rust.contains(&("LIBGL_ALWAYS_SOFTWARE".to_string(), "1".to_string())));
        assert!(vb_rust.contains(&("GSK_RENDERER".to_string(), "cairo".to_string())));

        let vb_webkit = resolve_devifer_child_env("virtualbox", "juno-devifer");
        assert!(vb_webkit.contains(&("GSK_RENDERER".to_string(), "ngl".to_string())));

        let native = resolve_devifer_child_env("full_victus", "devifer");
        assert!(native.contains(&("GTK_A11Y".to_string(), "none".to_string())));
        assert!(native.contains(&("GSK_RENDERER".to_string(), "ngl".to_string())));
    }
}
