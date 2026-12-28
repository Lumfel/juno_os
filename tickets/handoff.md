# Handoff — Phase 2 Rust Liquid Glass Shell (`shell-rust/`)

- **Branch**: `phase-2-rust-shell`
- **Status**: Workspace build & static audit complete — **pending Debian 13.8 VirtualBox VM compilation & live runtime verification**
- **Operating Mode**: Solo Antigravity Mode (Codex CLI retired)

## Workspace Crates Created in `shell-rust/`
1. `shell-rust/Cargo.toml` — Rust 2021 workspace (`gtk4 = 0.9`, `gtk4-layer-shell = 0.5`, `serde = 1.0`, `toml = 0.8`, `chrono = 0.4`, `libc = 0.2`).
2. `crates/juno-theme/` — All 10 official Juno themes verbatim from `docs/juno_v2_feature_inventory.md`, locked Cool Ambient Clam & Pearl (`#5a5fd6` pearl, `#b6c0ff` shell), `0.8px` glass borders, `1.25px` strokes, monochrome flat controls (`-`, `[]`, `x`), rounded liquid wave pill progress bar (`border-radius: 999px`), zero bouncy overshoot, Cairo emblem & wave helpers (behind optional `gtk` feature).
3. `crates/juno-config/` — Typed TOML loaders & atomic savers for `boot.toml`, `shell.toml`, `commands.toml`, `devifer-notes.toml`, and `/etc/juno/hardware-profile.toml`, enforcing Celeron Compact auto-disable rules, 6.90s `BootTimeline` state machine, Devifer deadline/boot-takeover evaluator, and mandatory non-disableable `redact_secret`.
4. `crates/juno-shell/` — `wlr-layer-shell` top status bar (right-click Display sub-dropdown, zero Settings button), 4-side dock (`bottom | top | left | right`, vertical label collapse, zero Settings button), Command Panel chrome (Golden Ratio `1 : 1.618` Liquid Waves on Full vs. Compact single-tier zero-wave-loop on Celeron), Settings strictly inside Control Panel (`Settings -> Command Panel`, `Settings -> Boot Settings`), Unix socket IPC (`Super_L` toggle), notification toast stack + Devifer deadline poller, and whole-panel Boot Dev Notes takeover.
5. `crates/juno-lock/` — 6.90s 4-stage boot animation (`0.00–1.30s` Clam & Pearl slingshot, `1.30–4.30s` uncluttered 3.0s 10-theme bottom-to-top wave cascade with trailing lines and zero logo/wordmark/pill/bar, `4.30–6.20s` typing `"Welcome" -> "To" -> "JUNO" -> [Owner Name]`, `6.20–6.90s` fade) + Linux PAM-only lockscreen (`libpam` FFI with passphrase buffer zeroization, pearl-dot indicator, invalid-entry tremor shimmer, unlock wave sweep). Auto-simplifies on Celeron Compact.
6. `crates/jn/` — Pure-Rust standalone `jn` CLI reading `~/.config/juno/commands.toml`: `jn /dev git`, `jn /apg` (mandatory secret redaction + local Ollama probe), `jn /devifer [id]`, `? Guide` & Auto-Search, interactive REPL.
7. `crates/devifer/` — Frameless 3-pane Liquid Glass workbench with monochrome `-`, `[]`, `x` controls: Left (Dev Notes, deadlines, Boot Takeover toggle, test notification), Center (project details, git branch, files, Default Editor / Open With dropdown), Right (Recently Saved/Opened + All Project Folders).
8. `shell-rust/build-in-vm.sh` — Idempotent Debian 13.8 build/test/install/config-seeding script (`--dry-run`, `--skip-apt`, `--no-install`, `--test-only`) installing `/usr/local/bin/{juno-shell,juno-lock,jn,devifer,juno-shell-launch}`.

## Local Static Validation Results
- **`bash -n` & `--dry-run`**: `shell-rust/build-in-vm.sh` exited `0` (via Git Bash `5.3.9`).
- **Rust Toolchain Note**: `rustc`/`cargo` is not installed on this Windows host; live `cargo test --workspace` & `cargo build --release --workspace` run via `shell-rust/build-in-vm.sh` inside Debian 13.8 VM.
- **LF Line Endings**: `31/31` files in `shell-rust/` had `0` CR bytes.
- **TOML Parsing**: `11/11` `.toml` files (`Cargo.toml` + `schemas/*.toml`) parsed cleanly via `tomllib`.
- **Token-Aware Bracket Check**: `18/18` `.rs` files passed with `0` errors.
- **Visual & Security Audit**: 10 canonical themes verified, Cool Ambient lock verified, `0.8px`/`1.25px`/monochrome controls verified, zero Settings buttons in `bar.rs`/`dock.rs`, PAM-only auth + buffer zeroing verified, `0` hardcoded password/secret hits, `0` `.bat` files repo-wide, `vendor/juno_v2` untouched.
