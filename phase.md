# Juno OS — Phased Execution Checklist

> **Gate Rule**: Solo Antigravity Mode (Codex CLI retired). Do not start Phase `N+1` until every checkbox in Phase `N` is verified and signed off by the mandatory **Gemini Neon (High)** self-audit pass in `tickets/audit_report.md`.

## Phase 0 — Offline Repo Initialization & Architecture Plan (No Heavy Downloads)
- [x] Verify separate repo structure (`os-base/`, `shell-rust/`, `juno-bridge/`, `docs/`, `isos/`, `tickets/`, `vendor/`).
- [x] Audit `vendor/juno_v2` (or read-only `/mnt/g/june/juno_v2`) and generate `docs/juno_v2_feature_inventory.md` mapping real Juno v2 routes, Settings keys, 10 themes, and 3D engines.
- [x] Generate exact module scaffolds (`README.md` + config schemas) inside `os-base/`, `shell-rust/`, and `juno-bridge/`.
- [x] Emit `tickets/current_ticket.md` for **Phase 1** ready for Solo Antigravity (**Gemini Helium**) execution once the Debian 13.8 ISO is downloaded.
- [x] Mandatory **Gemini Neon (High)** self-audit sign-off (`tickets/audit_report.md`) confirming zero hardcoded passwords, zero `.bat` files, zero writes to `vendor/juno_v2`, and Solo Antigravity Mode alignment.

## Phase 1 — Minimal Bootable Debian 13 + niri Base (Neon High Plans/Audits, Helium Executes)
- [x] Build idempotent Debian 13.8 provisioning scripts & configs inside `os-base/` (`niri` + `Super_L` + flat motion, `seatd`, PipeWire, BlueZ, NetworkManager, `xdg-desktop-portal`, `wlsunset`, `ufw`, `xdg-user-dirs` `~/Juno/{Word,Slides,Gallery}`, `udev` Windows SSD isolation skipping USB bus, `ext4` `noatime` fstab helper, `zram` `zstd` + `vm.swappiness=10`, Timeshift `rsync`, Zen Browser Flatpak/tarball/AppImage native Wayland default, and hardware profile detection for HP Victus / Celeron / VirtualBox) and pass `bash -n`, `--dry-run`, LF, TOML/JSON, and security checks.
- [x] Create clean Debian 13.8 (`amd64`) Netinst VirtualBox VM (`Juno-OS-DEv`) and take Snapshot 0.
- [x] Run `os-base/scripts/provision-base.sh --allow-ssh --force-niri-config --apply-fstab` inside the Debian 13.8 VM and pass `os-base/scripts/verify-phase1.sh` (`31 PASS, 0 FAIL`; only expected pre-reboot `zram`/`bluetooth`/session warnings).
- [x] Verify clean boot to `niri v25.02` Wayland session (`Virtual-1`, `1280x800@60Hz`, socket `wayland-1`) + Zen Browser (Flatpak `app.zen_browser.zen`) and `foot` running natively in VirtualBox.

## Phase 2 — Juno v2 App Bridge (Neon High Plans/Audits, Helium Executes)
- [x] Build single shared loopback (`127.0.0.1`) FastAPI daemon (`juno-bridge/daemon/juno_bridge_daemon.py` + `juno-bridge.service`) wrapping read-only `vendor/juno_v2` with Linux XDG paths (`~/.local/share/juno`, `~/Juno/{Word,Slides,Gallery}`, `~/Music/Juno`), out-of-tree frontend builder (`build-frontend-out-of-tree.sh`), bidirectional 10-theme sync with `shell.toml`, and hardware-profile 3D overrides.
- [x] Build frameless monochrome Liquid Glass (`0.8px`, `-`/`[]`/`x`, real Cool Ambient Clam & Pearl SVG) multi-window GTK4 + WebKitGTK 6.0 launcher (`juno-bridge/wrapper/juno_app.py` + `preload.js`) for `chat`, `word`, `slides`, `gallery`, `piano`, `settings`, `workspace`, `ledger`, `storyboard`, `study`, and `translator` with `window.pywebview.api` shim and unfocused 3D suspension, plus `setup-in-vm.sh`, `verify-phase3.sh`, and passing unit tests (`7/7`).
- [x] Run `juno-bridge/setup-in-vm.sh` + `juno-bridge/verify-phase3.sh` inside the Debian 13.8 VirtualBox VM (`13 PASS, 1 WARN, 0 FAIL`: out-of-tree Svelte 5 build in `24.22s` with zero writes to `vendor/juno_v2`, `juno-bridge.service` active on `127.0.0.1:8000`, `/api/health` & `/api/bridge/status` `200 OK`, cross-origin CSRF POST rejected with `403`, SQLite DB at `~/.local/share/juno/data/juno.db`, and `juno-app chat` launched natively inside `niri` Wayland).

## Phase 3 — Thin Rust Liquid Glass Shell (Neon High Plans/Audits, Helium Executes)
- [x] Scaffold and implement `shell-rust/` Cargo workspace (`juno-theme` with real 5-path Clam & Pearl SVG via `resvg` + `1.25px` thin-line monochrome icons + smoked Liquid Glass CSS, `juno-config`, `juno-shell` `wlr-layer-shell` `Layer::Background` native atmospheric/photo/video wallpaper + top bar + 4-side dock + Display sub-dropdown + Command Panel shell chrome + notification daemon, `juno-lock` 6.90s boot + PAM-only lockscreen, `jn` CLI with `/dev git`, redacted `/apg`, `/devifer`, `? Guide` & Auto-Search, `devifer` 3-pane workbench + Boot Command Panel Dev Notes takeover, and `shell-rust/build-in-vm.sh`).
- [x] Compile (`sudo bash shell-rust/build-in-vm.sh --skip-apt`: `18.66s`, `0` errors, `0` warnings, `15/15` unit tests passing) and verify `juno-shell-launch`, `juno-lock --preview-boot`, `jn`, and `devifer` live inside Debian 13.8 VirtualBox VM (`Juno-OS-DEv`) under `niri` Wayland.
- [x] Implement native `Layer::Background` Photo & Video Wallpaper layer (auto-bypassed on Celeron Compact) + centered Mond desktop clock. *(Minor Phase 4 polish tracked in `tickets/audit_report.md`: tone down `juno-lock` card border & remove `"Authenticate via Linux PAM"` subtitle, plus dedicated Terminal window chrome around `jn`.)*

## Phase 4 — Motion, Boot & Lock Polish + Pixel-Accurate Liquid Glass Skin (Neon High Designs/Audits, Helium Executes)
- [x] Build transparent `gtk4-layer-shell` + WebKitGTK 6.0 Liquid Glass desktop skin (`juno-shell-ui/`: airy Window Sill default + all 10 official Juno themes, `Layer::Background` desktop with Mond clock, ambient FX canvas, dual-layer grain, photo/video wallpaper, and 5 thin-line shortcut icons; `Layer::Top` floating frosted pill dock with real 5-path Cool Ambient Clam & Pearl SVG, `Zen Browser` label, zero Settings button, and 4-side edge support; `Layer::Overlay` right-side Golden Ratio Control Panel with layered liquid waves, Window Sill birds, `Controls/Tasks/Calendar` hub, stacked date tiles, fixed battery/power ring, live `original`/`central`/`top_center` anchors, inline `Settings -> Command Panel` & `Settings -> Boot Settings`, Boot Dev Notes takeover, Spotlight search, and `setup-in-vm.sh` / `verify-phase4.sh`).
- [x] Build fullscreen WebKitGTK 6.0 `juno-lock-ui` (`juno-shell-ui/web/lock.html` + `host/juno_lock_ui.py` + `host/pam_auth.py`) rendering `docs/juno_os_boot_start_animation_sequence_draft_under_7s.html` (`6.90s` 4-stage boot sequence with uncluttered 3.00s 10-theme wave cascade & 6 trailing wave lines + exact smoked-glass Password Page, zero dev subtitles) wired via JS->Python->`libpam.so.0` FFI (`ctypes.memset` passphrase zeroization, zero hardcoded passwords) and passing `10/10` unit tests, `node --check` (`7/7` scripts), `py_compile`, `bash -n`, and `--dry-run`.
- [ ] Run `sudo bash juno-shell-ui/setup-in-vm.sh --set-sill-default` + `bash juno-shell-ui/verify-phase4.sh` inside the Debian 13.8 VirtualBox VM and verify the transparent Window Sill desktop, floating pill dock, right-side Golden Ratio Control Panel, real app launches, and 6.90s boot + PAM lockscreen live inside `niri` Wayland.

## Phase 5 — Bare-Metal External Drive 2 & Celeron Verification (Neon High Audits, Helium Executes)
- [ ] Deploy bootable EFI image to External Drive 2 (USB 3.0+ HDD, `ext4` + `noatime`, `zram` + `vm.swappiness=10`, `Timeshift` rsync mode) and verify Windows SSD isolation on HP Victus (16 GB RAM, RTX 4050) including `hp-wmi` fan toggle and direct USB 3.0+ port stability.
- [ ] Boot on Intel Celeron (4 GB RAM) with `zram` and confirm Celeron Compact mode stays under target RAM budgets.


## Phase 6 — GUI Polish, Bare-Metal Fixes, Devifer & Dynamic Panels

> **Scope & Guardrails:** Follow `rules.md` strictly. NEVER modify `vendor/juno_v2` (read-only reference only). Zero `.bat` files, LF-only line endings, zero hardcoded passwords/tokens, zero external CDNs in `juno-shell-ui/web/`, zero native `<select>` tags (use custom Liquid Glass dropdowns/segmented pills). **Out of scope for Phase 6:** do NOT modify `scripts/install-juno-os.sh` or `os-base/scripts/provision-base.sh` (installer firmware bundling, Intel iGPU pinning, and RAM UI preloading are parked for a later phase).

### Global Visual & Layout Standards (All Phase 6 UI)
- [x] **No unnecessary labels:** Remove redundant micro-labels, verbose helper text, and badge clutter; let crisp icons, typography hierarchy, and clean spacing communicate state.
- [x] **Optical symmetry (human-eye balance):** Align icon-to-text baselines, match left/right visual weight and padding, use balanced grid gutters, and keep controls optically centered across every panel and app.

---
### BUILD LANE — Implement in Sequence 6.1 → 6.7 (Antigravity / Gemini)

### 6.1 Bare-Metal Shell, Dock Focus & Devifer Fixes
- [x] **Dock tab raise-to-front:** Clicking any open app tab on the dock immediately focuses and raises that window to the front via `niri msg action focus-window --id <id>`.
- [x] **Hybrid GPU WebKitGTK stability:** In `juno-shell-launch` (and floating WebKitGTK apps like Devifer), automatically export `WEBKIT_DISABLE_DMABUF_RENDERER=1` when hybrid Intel + NVIDIA GPUs are present so the wallpaper, dock, and panels never drop out on boot.
- [x] **Fix Devifer (`jn /devifer` & `juno_devifer.py`):** Diagnose and fix why Devifer fails to open/render on bare metal (check `jn /devifer` CLI/IPC dispatch in `shell-rust/` + `juno-bridge`, `juno-shell-ui/host/juno_devifer.py` single-instance/launch path, hybrid-GPU env inheritance, and `niri` floating/focus behavior). Add a passing regression test.

### 6.2 `juno-bridge` Telemetry, Hardware & Config Endpoints
- [x] **GPU telemetry:** Expose **GPU 0 (Intel UHD)** via Intel DRM sysfs and **GPU 1 (NVIDIA RTX 4050)** via `nvidia-smi` when present, with graceful fallback on iGPU-only hardware (Celeron laptop).
- [x] **Wi-Fi API (`nmcli`):** Endpoints for radio toggle, live scan list (SSID, signal, security, active/saved, autoconnect), connect with password, disconnect, forget, connection properties (IP, band/speed, MAC), and active network credentials for the local Share Wi-Fi QR/password panel.
- [x] **Bluetooth & Devices API:** Endpoints for Bluetooth toggle, scan/pair/connect/disconnect/remove, battery %, audio profile switch (`bluetoothctl`/BlueZ), plus connected Audio, Input, and Removable USB/external drives with Safe Eject (strictly keeping the internal Windows SSD hidden via `UDISKS_IGNORE=1`).
- [x] **Power & Battery telemetry:** Expose live `/sys/class/power_supply/*` percentage, charging/discharging/full state, time remaining, and power profile switching (`Power Saver`, `Balanced`, `Performance`).
- [x] **Local File Sharing & Config Persistence:** Ephemeral local LAN file-drop endpoint (and/or Bluetooth send hook) plus `~/.config/juno/` schema persistence for per-app theme overrides and Desktop Clock widget settings/locked coordinates.

### 6.3 Fix Theme Waves Bug (Bug Fix Only — Do NOT Redesign)
- [x] Audit the live wallpaper wave renderer in `juno-shell-ui/` against `docs/juno_os_24_hour_dynamic_theme_wallpaper.html`.
- [x] Fix the right-side rendering/clipping/stretching bug at native `1920x1080` (16:9) so the waves span edge-to-edge smoothly and match the prototype faithfully without redesigning the intended aesthetic.

### 6.4 Restore Juno App Glass Sliding Panel Animation
- [x] Reference the original **Liquid Glass sliding panel animation** from read-only `vendor/juno_v2` (do NOT modify `vendor/juno_v2`) and restore its exact spring/cubic-bezier easing, slide translate, opacity, and frosted-glass backdrop transition inside `juno-shell-ui/` for the Juno panel and sliding glass drawers—smoothly GPU-composited (`transform` + `opacity`) with zero jank.

### 6.5 File Manager Styling (Style Only — Keep Existing Layout), Glass Icons, File Sharing & Per-App Themes
- [x] **Frosted Liquid Glass File Manager (preserve existing layout):** Keep the current File Manager structural layout intact; restyle only its visual material and tokens so it follows the active Juno OS theme by default while matching the Terminal's Liquid Glass window framing and a refined frosted-glass surface language:
  - Soft translucent glass outer shell with subtle backdrop blur and delicate luminous `1px` inner edge highlight so ambient wallpaper color gently bleeds through the sidebar and frame.
  - Elevated inner surfaces/cards with smooth top-to-bottom frosted luminance fades (crisper glass at top, softer translucent fade toward the bottom), generous rounded corners (`12–16px`), clean integrated header bar, airy spacing, zero unnecessary labels, and strict optical symmetry.
  - High-contrast typography and a single crisp theme-accent primary action button without heavy opaque blocks or visual clutter.
- [x] **Theme-adaptive minimal glass icons:** Render all File Manager icons (folders, files, media, code, archives, drives, and sidebar navigation) as a unified, minimal inline SVG **Liquid Glass icon set** seated in soft, translucent tinted rounded-square tiles driven by CSS theme tokens—automatically adapting glass tint, specular highlight, and `1.5px` stroke color per active theme (system or per-app override), with consistent rounded geometry and zero external icon CDNs.
- [x] **Per-app theme overrides in Settings:** Add per-app theme controls in **Settings → Appearance / Themes** (Desktop Shell, Terminal, Files, Task Manager, Devifer), each defaulting to `Follow System` with the ability to pin any individual Juno theme independently (custom glass picker, zero `<select>` tags), live-applied immediately.
- [x] **File Sharing GUI:** Wire up the local File Sharing panel in Files / Quick Settings (LAN QR/browser drop and/or Bluetooth send) and polish missing everyday Files GUI actions.

### 6.6 Desktop Clock Widget Studio & Lockable Placement
- [x] **Surface & borders:** Support Glass Panel, Blur-Only (frameless), and Transparent modes, plus toggleable border, thickness/opacity, and corner radius.
- [x] **Typography, orientation & size:** Local/system font selector (custom glass picker, no `<select>`), horizontal vs. vertical/stacked orientation, and live size/scale slider.
- [x] **Edit placement + lock to screen:** Interactive edit mode to drag the clock anywhere on screen (with subtle snap guides) plus a **Lock** toggle that pins its coordinates and prevents accidental dragging.

### 6.7 Dynamic System Panels & Task Manager GPU Cards
- [x] **Windows-11-style Wi-Fi panel:** Master toggle, scan list (signal bars, lock icon, connected/saved, "Connect automatically"), inline password entry with show/hide toggle, Disconnect/Forget/Properties, plus **Share Wi-Fi** displaying a **100% locally generated JS/SVG QR code** (`WIFI:T:WPA;S:<ssid>;P:<pass>;;`) and a click-to-reveal **Password panel**.
- [x] **Windows-11-style "Bluetooth & Devices" panel:** Bluetooth toggle, Scan/Add device, grouped Connected/Paired/Available lists with device-type icons, battery %, audio profile switch, Pair/Connect/Disconnect/Remove, plus Connected Devices overview (Audio, Input, Removable USB drives with Safe Eject).
- [x] **Power Panel — Dynamic Battery Wave UI:** Live dual-layer translucent animated liquid wave fill whose height matches exact battery % (`0–100%`), with motion and luminous tint adapting to **Charging** (upward shimmer/glow), **Normal** (calm theme-matched wave), and **Low/Critical <= 20%** (warm amber/coral tint), paired with optically symmetrical power-profile controls (`Power Saver`, `Balanced`, `Performance`) and zero unnecessary labels.
- [x] **Task Manager GPU cards:** Wire **GPU 0 (Intel UHD)** and **GPU 1 (NVIDIA RTX 4050)** cards into the Performance tab matching the existing card design (gracefully showing only detected GPUs).

---
### AUDIT LANE — Cross-Model Audit & Verification Gate (GitHub Copilot)

### 6.8 Verification & Hygiene Gate
- [ ] Cross-model `git diff master...HEAD` review against `rules.md` and `phase.md` (verify `juno-bridge` endpoints, Devifer launch, hybrid-GPU WebKitGTK handling, Files layout preservation, sliding panel animation, optical symmetry, and zero unnecessary labels).
- [ ] All existing and new `pytest` tests pass, and Rust checks (`cargo check` / `cargo test`) pass cleanly.
- [ ] Static hygiene verified: zero `<select>` tags, zero external CDN URLs, LF-only line endings, zero hardcoded secrets, `scripts/install-juno-os.sh` & `os-base/scripts/provision-base.sh` untouched, and `vendor/juno_v2` completely clean.


## Phase 7 — Universal Firmware Installer, Hybrid GPU Pinning & RAM UI Preloading

> **Scope & Guardrails:** Follow `rules.md` strictly. NEVER modify `vendor/juno_v2`. Zero `.bat` files, LF-only line endings, zero hardcoded passwords/tokens, zero external CDNs, zero `<select>` tags. Keep `celeron_compact` (4 GB RAM, Intel iGPU-only) and VirtualBox VMs 100% safe with automatic hardware detection and graceful fallbacks.

---
### BUILD LANE — Implement in Sequence 7.1 → 7.3 (Antigravity / Gemini High)

### 7.1 Universal Laptop Firmware Pack & Phase 5 Installer Fixes
- [x] **Fix Phase 5 installer bugs:**
  - In `os-base/scripts/provision-base.sh`, run `mkdir -p /usr/local/lib/systemd/user /usr/local/share/wayland-sessions` before copying `niri.service`.
  - Preserve `RUSTUP_HOME=/opt/rustup`, `CARGO_HOME=/opt/cargo`, and `PATH="/opt/cargo/bin:$PATH"` across `sudo` re-runs in `scripts/install-juno-os.sh` and `provision-base.sh`.
  - In `shell-rust/crates/jn/src/main.rs`, replace any remaining `hp.is_celeron()` call with `hp.is_compact()` so `cargo check`/`cargo test` compiles cleanly out of the box.
- [x] **Auto-enable Debian non-free firmware & universal laptop drivers:**
  - Enable `contrib non-free non-free-firmware` in `/etc/apt/sources.list` idempotently.
  - Install `firmware-linux`, `firmware-intel-graphics`, `firmware-iwlwifi`, `firmware-realtek`, `firmware-mediatek`, `firmware-misc-nonfree`, `firmware-sof-signed` (Intel SOF speakers), `intel-microcode`, `amd64-microcode`, and `brightnessctl`.
- [x] **Hybrid NVIDIA RTX support (auto-detect + `--with-nvidia` flag):**
  - Auto-detect NVIDIA GPUs via `lspci` OR accept `--with-nvidia` (for VirtualBox raw-disk installs).
  - Install `linux-headers-amd64`, proprietary `nvidia-kernel-dkms`, `nvidia-driver`, and `nvidia-smi` (explicitly avoid `nvidia-open-kernel-dkms` due to Debian 13 kernel `6.12.100+` compile bug `#1143204`).
  - Write `options nvidia-drm modeset=1 fbdev=1` to `/etc/modprobe.d/nvidia-drm.conf` and run `update-initramfs -u`.
- [x] **Optional `--with-gaming` flag:** Support an opt-in `--with-gaming` flag on `install-juno-os.sh` to enable `i386` multiarch and install `gamemode`, `mangohud`, `xwayland-satellite`, `nvidia-driver-libs:i386` (when NVIDIA is enabled), `steam-installer`, Heroic Games Launcher (`com.heroicgameslauncher.hgl`), and VS Code (`code`).

### 7.2 Hybrid Intel iGPU Pinning & Early-Boot RAM UI Preloading
- [x] **Pin `niri` + Juno Shell UI to Intel iGPU on hybrid laptops:**
  - Detect hybrid Intel + NVIDIA hardware at session start / config generation and configure `niri`'s `render-drm-device` to use the Intel UHD DRM node so the Liquid Glass desktop runs silently on Intel iGPU + shared RAM while keeping the RTX 4050 asleep with 100% VRAM free for PRIME game offload (`__NV_PRIME_RENDER_OFFLOAD=1`).
  - Automatically fall back cleanly on single-GPU hardware (Intel Celeron laptop or VirtualBox).
- [x] **Early-boot RAM / `tmpfs` UI preloading (USB HDD boot accelerator):**
  - Add a lightweight `systemd` read-ahead/preload unit (warming `juno-shell-ui` web assets and WebKitGTK shared libraries into Linux RAM cache, or mirroring `juno-shell-ui/web/` to `tmpfs`) to minimize USB HDD boot latency.
  - Gate cleanly by RAM profile: enable automatically on `full_victus` (>= 8 GB RAM) and skip/cap safely on `celeron_compact` (<= 4 GB RAM).

### 7.3 Test Runner Hygiene
- [x] Add/update `pytest.ini` (or `pyproject.toml`) at repo root with `norecursedirs = vendor .git target` so `pytest` never fails trying to collect tests inside the read-only `vendor/juno_v2` submodule.
- [x] Add unit tests covering the installer flag parsing (`--with-nvidia`, `--with-gaming`), hybrid-GPU `render-drm-device` detection/fallback, and RAM preload gating (`full_victus` vs `celeron_compact`).

---
### AUDIT LANE — Cross-Model Audit & Verification Gate (GitHub Copilot)

### 7.4 Verification & Hygiene Gate
- [x] Cross-model `git diff master...HEAD` review against `rules.md` and `phase.md` (verify shell script quoting/idempotency, no `nvidia-open-kernel-dkms`, safe single-GPU & 4 GB RAM fallbacks, clean `vendor/juno_v2`).
- [x] Run `pytest` at repo root (must pass 100% with zero vendor collection errors) and verify static hygiene (LF-only, zero `.bat`, zero `<select>`, zero external CDNs, zero hardcoded secrets).