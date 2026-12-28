# Ticket: Phase 1 — Minimal Bootable Debian 13.8 + `niri` Base

- **Operating Mode**: Solo Antigravity Mode (Codex CLI retired)
- **Executor**: **Gemini Helium** (parallel execution inside `os-base/`)
- **Planner & Auditor**: **Gemini Neon (High)** (mandatory phase-end self-audit in `tickets/audit_report.md`)
- **Git Branch**: `phase-1-debian-niri-base` (never commit directly to `main`)
- **Phase Gate**: **HOLD until Phase 0 Gemini Neon (High) self-audit (`tickets/audit_report.md`) is signed off as `PASS` and all 5 Phase 0 checkboxes in `phase.md` are checked `[x]`.**
- **Verified Input ISO**: `isos/debian-13.8.0-amd64-netinst.iso`
- **Owned Folder Scope**: `os-base/` (plus updating checkboxes in `tickets/current_ticket.md` and writing `tickets/handoff.md`)

---

## Objective
Turn the Phase 0 templates in `os-base/templates/` into idempotent Debian 13.8 ("Trixie") `amd64` provisioning scripts, `niri` Wayland compositor config, Windows SSD isolation `udev` rules, memory/storage/firewall/XDG configs, Timeshift `rsync` setup, default Zen Browser setup, and a VirtualBox Snapshot 0 runbook needed to boot a clean Wayland session in VirtualBox.

---

## Target Files (Create / Edit Only Inside `os-base/`)
1. `os-base/docs/virtualbox-setup.md`
   - Step-by-step Debian 13.8 (`amd64`) Netinst VirtualBox VM setup using `isos/debian-13.8.0-amd64-netinst.iso`, EFI enabled, user account/passphrase set **strictly interactively on-device** during install, and taking **Snapshot 0** immediately after clean base install.
2. `os-base/scripts/provision-base.sh`
   - Idempotent Debian 13 provisioning script (`set -euo pipefail`) installing and enabling:
     - `niri` Wayland compositor (package or pinned build fallback for Debian 13 Trixie)
     - PipeWire audio (`pipewire`, `pipewire-pulse`, `wireplumber`)
     - BlueZ (`bluez`)
     - `wlsunset` (Night Light), `cliphist`, `grim`, `slurp`, `swayidle`, Polkit, `udisks2`
     - `ufw` (calls `os-base/ufw/setup-ufw.sh`)
     - `zram` (`systemd-zram-generator` using `os-base/templates/zram-generator.conf.template` or `zram-tools`) + installs `os-base/sysctl/99-juno-memory.conf` (`vm.swappiness=10`)
     - `xdg-user-dirs` + installs `os-base/xdg/user-dirs.defaults` and runs `os-base/scripts/setup-user-dirs.sh` (`~/Juno/{Word,Slides,Gallery}`)
     - Installs `os-base/udev/99-juno-hide-windows-drives.rules` (`ENV{UDISKS_IGNORE}="1"`) and reloads `udevadm`
     - Installs `os-base/niri/config.kdl` to `~/.config/niri/config.kdl` (non-destructive if customized, or flag-controlled)
     - Installs `timeshift` configured in **`rsync` mode** (based on `os-base/templates/timeshift-rsync.json.template`; never `btrfs` CoW)
     - Installs Flatpak + **Zen Browser** (Flatpak `app.zen_browser.zen` or AppImage fallback per `os-base/templates/zen-browser-default.toml`) set as the **default native Wayland browser** (`MOZ_ENABLE_WAYLAND=1` and `xdg-settings` MIME defaults).
   - **Zero hardcoded or pre-set passwords** anywhere in the script.
3. `os-base/niri/config.kdl` (derived from `os-base/templates/niri.config.kdl.template`)
   - Clean `niri` Wayland compositor configuration:
     - Binds `Super_L` to the Productivity Panel trigger hook (stub command hook ready for Phase 3 `shell-rust/`).
     - Exports Wayland environment variables (`XDG_SESSION_TYPE=wayland`, `MOZ_ENABLE_WAYLAND=1`, `QT_QPA_PLATFORM=wayland`).
     - Flat, architectural border/animation defaults (zero bouncy overshoot).
4. `os-base/udev/99-juno-hide-windows-drives.rules` (derived from `os-base/templates/99-juno-hide-windows-drives.rules.template`)
   - Masks internal NTFS / Windows partitions with `ENV{UDISKS_IGNORE}="1"` (keeping USB external drives unaffected).
   - Never adds internal Windows/NTFS partitions to `/etc/fstab` (USB 3.0+ external HDD uses `ext4` + `noatime` per `os-base/templates/fstab-usb-hdd.template`).
5. `os-base/sysctl/99-juno-memory.conf` (derived from `os-base/templates/99-juno-memory.conf.template`)
   - Sets `vm.swappiness = 10` for all machines (16 GB HP Victus and 4 GB Intel Celeron).
6. `os-base/xdg/user-dirs.defaults` & `os-base/scripts/setup-user-dirs.sh`
   - Provisions `~/Downloads`, `~/Documents`, and `~/Juno/{Word,Slides,Gallery}`.
7. `os-base/ufw/setup-ufw.sh`
   - Configures `ufw` with default deny incoming, allow outgoing, and explicit Tailscale allowance (`tailscale0` / `41641/udp`).
8. `os-base/scripts/verify-phase1.sh`
   - Non-destructive verification script checking:
     - Active Wayland session & `niri` config syntax / `Super_L` binding
     - PipeWire, BlueZ, `wlsunset`, `ufw` active status
     - `zram` active + `sysctl -n vm.swappiness` equals `10`
     - Timeshift installed with `rsync` mode config present (no `btrfs` CoW)
     - `~/Downloads`, `~/Documents`, `~/Juno/{Word,Slides,Gallery}` exist
     - `99-juno-hide-windows-drives.rules` contains `UDISKS_IGNORE="1"` and `/etc/fstab` has zero internal NTFS auto-mounts
     - Zen Browser installed (Flatpak `app.zen_browser.zen` or AppImage) and configured as default browser in native Wayland mode.

---

## Implementation Checklist
- [x] Write `os-base/docs/virtualbox-setup.md` covering clean Debian 13.8 Netinst VM creation (`isos/debian-13.8.0-amd64-netinst.iso`) and Snapshot 0.
- [x] Write `os-base/niri/config.kdl` with `Super_L` binding, flat zero-overshoot motion, and native Wayland env vars (plus `os-base/env/90-juno-wayland.conf`).
- [x] Write `os-base/udev/99-juno-hide-windows-drives.rules` (`ENV{UDISKS_IGNORE}="1"`, skipping `ENV{ID_BUS}=="usb"`).
- [x] Write `os-base/sysctl/99-juno-memory.conf` (`vm.swappiness = 10`), `os-base/systemd/zram-generator.conf` (`zstd`), and `os-base/timeshift/timeshift.json` (`btrfs_mode: "false"`).
- [x] Write `os-base/xdg/user-dirs.defaults` and `os-base/scripts/setup-user-dirs.sh` (`~/Juno/{Word,Slides,Gallery}`).
- [x] Write `os-base/ufw/setup-ufw.sh` (default deny incoming, Tailscale allowed).
- [x] Write `os-base/scripts/provision-base.sh`, `os-base/scripts/setup-fstab-usb-hdd.sh`, `os-base/scripts/setup-storage-memory.sh`, `os-base/scripts/setup-zen-browser.sh`, `os-base/scripts/detect-hardware-profile.sh`, and `os-base/scripts/verify-phase1.sh`.
- [x] Run local syntax/dry-run/LF/security checks and write concise summary to `tickets/handoff.md`.
- [ ] Run live provisioning and `verify-phase1.sh` inside Debian 13.8 VirtualBox VM after Snapshot 0 (owner-verified).

---

## Acceptance Checks (Run Before Stopping)
1. **Shell Syntax**: `bash -n os-base/scripts/*.sh os-base/ufw/*.sh` exits `0`.
2. **Zero Hardcoded Passwords**: Confirm no hardcoded password, `chpasswd`, `passwd -p`, or pre-set user credentials appear anywhere in `os-base/`.
3. **Windows SSD Isolation**: Confirm `ENV{UDISKS_IGNORE}="1"` is present in `os-base/udev/99-juno-hide-windows-drives.rules` and zero internal NTFS `/etc/fstab` entries are generated.
4. **Storage & Memory Policy**: Confirm `zram` + `vm.swappiness=10`, `ext4` + `noatime` (USB 3.0+ HDD), and `Timeshift` `rsync` mode are enforced (no `btrfs` CoW).
5. **Default Browser**: Confirm Zen Browser (Flatpak `app.zen_browser.zen` / AppImage fallback) is configured with native Wayland (`MOZ_ENABLE_WAYLAND=1`) and `xdg-settings` defaults.
6. **Zero `.bat` Files**: Confirm zero `.bat` files exist anywhere in the repo.
7. **Strict Scope**: Confirm `git diff --name-only` touches **only** `os-base/`, `tickets/current_ticket.md`, and `tickets/handoff.md`, and `vendor/juno_v2` has zero modifications.
8. **VM Verification (when executed inside VirtualBox)**: Clean boot to `niri` Wayland session, `verify-phase1.sh` passes, and Zen Browser runs under native Wayland.

---

## Out of Scope (Do Not Touch in Phase 1)
- **Never edit** `vendor/juno_v2`, `G:\june\juno_v2`, or `/mnt/g/june/juno_v2`.
- Do **not** edit `juno-bridge/` (Phase 2) or `shell-rust/` (Phase 3).
- Do **not** implement Phase 2 FastAPI/Tauri wrappers or build `vendor/juno_v2/frontend`.
- Do **not** implement Phase 3 Rust `wlr-layer-shell` taskbar, Control Panel, Terminal, or Devifer.
- Do **not** implement Phase 4 `Plymouth` 6.90s boot animation or `greetd` lock screen.
- Do **not** flash External Drive 2 (Phase 5).
