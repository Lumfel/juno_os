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

## Phase 4 — Motion, Boot & Lock Polish (Neon High Designs/Audits, Helium Executes)
- [ ] Implement finalized **6.90s (<7s) Boot Sequence** (`Plymouth` -> `greetd`) configured via `Settings -> Boot Settings`: Clam & Pearl slingshot appear/pull/launch (`0.00-1.30s`) -> uncluttered 3.0s 10-theme bottom-to-top liquid wave cascade with small trailing wave lines (zero logo/wordmark/pill/bar on screen) ending on user's Final Landing Boot Theme (`1.30-4.30s`) -> centered typing `"Welcome" -> "To" -> "JUNO" -> [Owner Name]` (`4.30-6.20s`) -> smooth fade into Liquid Glass Password Page (`6.20-6.90s`).
- [ ] Implement `greetd` Liquid Glass Lock Screen & animated pearl-dot passphrase entry (zero hardcoded passwords).
- [ ] Wire Liquid Wave window-opening wash, unified Glass Sliding Pop-Out, and Skeleton/Anticipation loading drafts (all auto-disabled in Celeron Compact).

## Phase 5 — Bare-Metal External Drive 2 & Celeron Verification (Neon High Audits, Helium Executes)
- [ ] Deploy bootable EFI image to External Drive 2 (USB 3.0+ HDD, `ext4` + `noatime`, `zram` + `vm.swappiness=10`, `Timeshift` rsync mode) and verify Windows SSD isolation on HP Victus (16 GB RAM, RTX 4050) including `hp-wmi` fan toggle and direct USB 3.0+ port stability.
- [ ] Boot on Intel Celeron (4 GB RAM) with `zram` and confirm Celeron Compact mode stays under target RAM budgets.
