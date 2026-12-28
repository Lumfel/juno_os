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
- [ ] Launch one shared local FastAPI backend for Juno v2 with Linux-safe relative paths.
- [ ] Wrap Juno Word, Slides, Gallery, Chat, Tasks, Storyboard, Piano, and Translator in frameless multi-window Tauri/WebKitGTK windows with monochrome Liquid Glass controls.
- [ ] Verify 1-to-1 Settings, 10 themes, and 3D engine suspension on inactive windows.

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
