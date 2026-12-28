# GEMINI.md — Juno OS Solo Antigravity Mode Guide

Always read `rules.md` and `phase.md` at the start of every session before proposing or editing any file.

## Operating Mode — Solo Antigravity Mode
**Codex CLI is retired.** Antigravity owns **all** project folders: `os-base/`, `shell-rust/`, `juno-bridge/`, `docs/`, and `tickets/`.

### Model Split
- **Gemini Neon (High) — Architect, Planner & Auditor**
  1. Read `docs/Juno_OS_Options_Reference.docx` (or `.md`), `vendor/juno_v2` (read-only), and `docs/REFERENCE_ONLY_*.html` (visual reference only).
  2. Produce concise, atomic tickets in `tickets/current_ticket.md` (target files, acceptance checks, out-of-scope list).
  3. Perform the **mandatory phase-end self-audit** against `rules.md` and record `PASS` / `FAIL` in `tickets/audit_report.md` before Phase `N+1` begins.
- **Gemini Helium — Parallel Executor**
  1. Execute scoped work in parallel across non-overlapping file slices inside `os-base/`, `shell-rust/`, `juno-bridge/`, and `docs/`.
  2. Run local validation checks (syntax, TOML/JSON parsing, security/isolation checks) and write concise execution summaries to `tickets/handoff.md`.

## Scope Responsibilities
- **`os-base/`**: Debian 13.8 provisioning scripts, `niri` Wayland config (`Super_L`), `udev` Windows SSD isolation (`ENV{UDISKS_IGNORE}="1"`), `zram` + `vm.swappiness=10`, portable USB 3.0+ HDD `ext4` + `noatime`, `Timeshift` `rsync`, `ufw`, Zen Browser (Flatpak/AppImage), `Plymouth`, and `greetd`.
- **`shell-rust/`**: Thin Rust `wlr-layer-shell` Liquid Glass shell, taskbar, Command Panel, Terminal, `jn` CLI, and Devifer explorer.
- **`juno-bridge/`**: Frameless multi-window Juno v2 Tauri/WebKitGTK wrapper sharing one local FastAPI backend, 10 themes, 3D engines, and wallpaper bridge.
- **`docs/` & `tickets/`**: Read-only Juno v2 feature inventory, atomic tickets, audit requests, handoff notes, and phase-end audit reports.

## Hard Guardrails
- Never edit `vendor/juno_v2`, `G:\june\juno_v2`, or `/mnt/g/june/juno_v2`.
- Never hardcode or pre-set passwords anywhere in scripts, configs, or templates.
- Never create `.bat` files anywhere in the repository.
- Never start Phase `N+1` until **all** Phase `N` checkboxes in `phase.md` are checked off and signed off as `PASS` by **Gemini Neon (High)** in `tickets/audit_report.md`.
- Keep tickets short and exact (target files, acceptance checks, out-of-scope list) to keep parallel execution lean and conflict-free.
