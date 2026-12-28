//! Unix domain socket IPC for `juno-shell` (`Super_L` toggle, notifications, config reload).

use std::env;
use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::PathBuf;
use std::sync::mpsc::Sender;
use std::thread;

#[derive(Debug, Clone)]
pub enum IpcCommand {
    TogglePanel,
    ShowPanel,
    HidePanel,
    ReloadConfig,
    Notify { title: String, body: String },
}

pub fn socket_path() -> PathBuf {
    if let Ok(dir) = env::var("XDG_RUNTIME_DIR") {
        if !dir.trim().is_empty() {
            return PathBuf::from(dir).join("juno-shell.sock");
        }
    }
    let user = env::var("USER").unwrap_or_else(|_| "user".to_string());
    PathBuf::from(format!("/tmp/juno-shell-{user}.sock"))
}

pub fn is_daemon_running() -> bool {
    UnixStream::connect(socket_path()).is_ok()
}

pub fn send_command(cmd_line: &str) -> Result<(), String> {
    let path = socket_path();
    let mut stream = UnixStream::connect(&path)
        .map_err(|e| format!("juno-shell daemon not running ({}): {e}", path.display()))?;
    writeln!(stream, "{cmd_line}").map_err(|e| format!("IPC write failed: {e}"))?;
    let _ = stream.flush();
    Ok(())
}

pub fn spawn_listener(tx: Sender<IpcCommand>) -> Result<(), String> {
    let path = socket_path();
    if path.exists() {
        let _ = fs::remove_file(&path);
    }
    let listener =
        UnixListener::bind(&path).map_err(|e| format!("IPC bind {} failed: {e}", path.display()))?;
    thread::spawn(move || {
        for stream in listener.incoming().flatten() {
            let reader = BufReader::new(stream);
            if let Some(Ok(line)) = reader.lines().next() {
                let trimmed = line.trim();
                let cmd = if trimmed == "toggle-panel" {
                    Some(IpcCommand::TogglePanel)
                } else if trimmed == "show-panel" {
                    Some(IpcCommand::ShowPanel)
                } else if trimmed == "hide-panel" {
                    Some(IpcCommand::HidePanel)
                } else if trimmed == "reload-config" {
                    Some(IpcCommand::ReloadConfig)
                } else if let Some(rest) = trimmed.strip_prefix("notify ") {
                    let mut parts = rest.splitn(2, '\t');
                    let title = parts.next().unwrap_or("Juno OS").to_string();
                    let body = parts.next().unwrap_or("").to_string();
                    Some(IpcCommand::Notify { title, body })
                } else {
                    None
                };
                if let Some(c) = cmd {
                    let _ = tx.send(c);
                }
            }
        }
    });
    Ok(())
}
