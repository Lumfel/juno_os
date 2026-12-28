# Ticket: Phase 4 — Pixel-Accurate Liquid Glass Desktop Skin (`gtk4-layer-shell` + WebKitGTK 6.0)

- **Operating Mode**: Solo Antigravity Mode (Codex CLI retired)
- **Executor**: **Gemini Helium** (parallel execution inside `shell-rust/` and `os-base/` boot/greetd wiring)
- **Planner & Auditor**: **Gemini Neon (High)** (mandatory phase-end self-audit in `tickets/audit_report.md`)
- **Git Branch**: `phase-4-liquid-glass-skin` (branch off `phase-3-juno-bridge`; never commit directly to `main`)
- **Phase Gate**: **UNLOCKED** — Phase 3 (`juno-bridge/`) final sign-off recorded as `PASS` in `tickets/audit_report.md` (`13 PASS, 1 WARN, 0 FAIL` live in Debian 13.8 VM).
- **Visual & Behavioral References**:
  - `docs/juno_os_liquid_glass_desktop_prototype.html` (desktop wallpaper, top bar, floating pill dock, Liquid Glass CSS)
  - `docs/juno_os_golden_ratio_command_panel_devifer_workbench.html` (right-side Golden Ratio Command Panel, Devifer & Boot Dev Notes takeover)
  - `docs/juno_os_boot_start_animation_sequence_draft_under_7s.html` (6.90s 4-stage boot sequence + smoked-glass PAM password screen)
  - Read-only `vendor/juno_v2` (authentic 5-path `JUNO_logo.svg`, 10 themes, `CommandPanel.svelte`, `ambientEngine.ts`, `app.css` film grain)

---

## Objective
Deliver a **pixel-accurate Liquid Glass desktop skin** on Debian 13.8 + `niri` Wayland by hosting our HTML/CSS/SVG desktop chrome inside **transparent `gtk4-layer-shell` + WebKitGTK 6.0** surfaces (with real CSS `backdrop-filter`, razor-thin `0.8px` specular glass rims, `1.25px` SVG line icons, authentic 5-path Cool Ambient Clam & Pearl SVG, 10-theme ambient/grain effects, and zero-overshoot CSS transitions), wired directly to the local Rust/Python OS primitives (`juno-shell` IPC, `shell.toml`/`boot.toml`, `juno-app`, `juno-browser`, `juno-terminal`, `devifer`, and real Linux PAM auth).

---

## Target Deliverables & File Scope

1. **Transparent `gtk4-layer-shell` + WebKitGTK 6.0 Shell Surfaces (`shell-rust/` / `shell-ui/`)**
   - **Wallpaper & Ambient Desktop Surface (`Layer::Background`)**:
     - Renders the 10-theme `.space-cosmos` + Swiss hairline grid + per-theme animated ambient canvas (`stars`, `rain`, `petals`, `lanterns`, `aurora`, `waves`) + dual-layer SVG film/glass grain + Mond desktop clock + custom Photo/Video wallpaper support.
     - Automatically drops to static zero-motion backdrop on `celeron_compact`; respects explicit `full_victus` preview in VirtualBox.
   - **Top Status Bar & Floating Pill Dock (`Layer::Top`)**:
     - Transparent WebView (`rgba(0,0,0,0)` background) over `gtk4-layer-shell` with exact `0.8px` Liquid Glass pill geometry, `1.25px` monochrome SVG icons, live clock, active theme/notification pill, 4-side dock edge (`bottom | left | right | top`), and single-instance enforcement.
     - Strictly **zero** Settings buttons on top bar or dock (Settings gear lives exclusively inside the Control Panel top bar).
   - **Right-Side Golden Ratio Control Panel (`Layer::Overlay`, `Super_L`)**:
     - Pixel-accurate vertical Fibonacci Golden Ratio (`1.618fr` Hero with Liquid Waves : `1fr` bottom row split `1.618fr` Hub : `1fr` 3-tile Date cluster + dual Battery/Pomodoro ring) anchored to the **right edge by default** (`orientation = "original"`), with live-editable `original` / `central` / `top_center` anchors under `Settings -> Command Panel` and `Settings -> Boot Settings`.
     - Launches native `juno-app <view>` studios (`chat`, `word`, `slides`, `gallery`, `piano`), `juno-browser`, `juno-terminal`, `devifer`, and `juno-lock`, and hosts the whole-panel Boot Command Panel Dev Notes takeover.
2. **6.90s Boot Sequence & Smoked-Glass PAM Lockscreen (`juno-lock` / `greetd` + `Plymouth`)**
   - Transparent `gtk4-layer-shell` (`Layer::Overlay`, `KeyboardMode::Exclusive`) + WebKitGTK 6.0 surface rendering the exact `docs/juno_os_boot_start_animation_sequence_draft_under_7s.html` visuals:
     - `0.00–1.30s`: Real 5-path Cool Ambient Clam & Pearl SVG (`#5a5fd6`/`#b6c0ff`) slingshot appear, tension pull-back, concentric rings, launch & dissolve.
     - `1.30–4.30s` (exact `3.00s`): Uncluttered 10-theme bottom-to-top liquid wave cascade with 6 soft tapered segmented trailing wave lines (zero logo, wordmark, pill, or progress bar).
     - `4.30–6.20s`: Centered typing `"Welcome" -> "To" -> "JUNO" -> [Owner Name]` with blinking cursor.
     - `6.20–6.90s`: Smooth fade into the dark smoked-glass Password Screen wired via WebKit `ScriptMessage` bridge to real Linux PAM verification (`pam.rs` / `libpam` with `write_volatile` zeroization — **zero hardcoded passwords**).
   - `greetd` + `Plymouth` handoff config templates in `os-base/` (idempotent, `--dry-run` safe).
3. **Host Native IPC & Config Bridge**
   - Bidirectional WebKit `UserContentManager` (`window.webkit.messageHandlers.junoShell.postMessage(...)`) bridging the HTML/CSS/SVG skin to:
     - `~/.config/juno/shell.toml`, `~/.config/juno/boot.toml`, `/etc/juno/hardware-profile.toml`, and `~/.local/share/juno/devifer/notes.toml`.
     - `juno-shell` Unix socket IPC (`--toggle-panel`, `--reload-config`, `--notify`) and live `shell.toml` sync with `juno-bridge` (10 themes hot-switch without restarting).
     - Hardware-safe VirtualBox rendering defaults (`WEBKIT_DISABLE_DMABUF_RENDERER=1` when `virtualbox`) while preserving full hardware acceleration on bare-metal HP Victus.
4. **Build, Install & Verification Scripts**
   - Update VM install/verification scripts (`--dry-run`, `bash -n`, LF-only) to deploy the transparent `gtk4-layer-shell` + WebKitGTK 6.0 skin cleanly on Debian 13.8 alongside existing `juno-bridge` and `jn`/`devifer`.

---

## Acceptance Checks
1. **Pixel & Visual Parity**: Transparent `gtk4-layer-shell` + WebKitGTK 6.0 surfaces render exact `0.8px` smoked Liquid Glass panes, `1.25px` monochrome SVG icons, real 5-path Cool Ambient Clam & Pearl SVG (`#5a5fd6`/`#b6c0ff`), floating pill dock, right-side Golden Ratio Control Panel (`original`/`central`/`top_center`), and 6.90s boot/lockscreen matching the HTML drafts.
2. **Real PAM-Only Auth**: Lockscreen authenticates exclusively against Linux PAM (`libpam`), zeroizes passphrase buffers, and contains **zero** hardcoded passwords or backdoors.
3. **Celeron Compact & VirtualBox Safety**: `celeron_compact` disables continuous wave/ambient/video loops and simplifies boot; `virtualbox` renders cleanly without DMABUF crashes while allowing live `full_victus` preview.
4. **Live Theme & App Integration**: Switching any of the 10 themes in Control Panel or Juno v2 updates wallpaper, ambient canvas, grain, bar, dock, and panel live; launching `juno-app chat/word/slides/gallery/piano`, `devifer`, `juno-browser`, and `juno-terminal` opens normal floating draggable windows.
5. **Repo Guardrails**: Zero writes to `vendor/juno_v2` (`git -C vendor/juno_v2 status --short` empty), zero `.bat` files, zero hardcoded passwords, LF-only line endings, all unit tests and `bash -n`/`--dry-run` checks pass.

---

## Out of Scope (Do Not Touch in Phase 4)
- **Never edit** `vendor/juno_v2`, `G:\june\juno_v2`, or `/mnt/g/june/juno_v2`.
- Do **not** flash External Drive 2 or alter Windows SSD `udev` isolation rules (Phase 5 bare-metal verification).
