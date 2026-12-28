# Handoff — Phase 1 Scripts & Configs (`os-base/`)

- **Branch**: `phase-1-debian-niri-base`
- **Status**: Script-build complete & locally validated — **pending VirtualBox Snapshot 0 + live VM boot verification**
- **Operating Mode**: Solo Antigravity Mode (Codex CLI retired)

## Files Created in `os-base/`
### Static Configs & Runbook
1. `os-base/env/90-juno-wayland.conf` — Systemd `environment.d` native Wayland env vars (`MOZ_ENABLE_WAYLAND=1`, `MOZ_DBUS_REMOTE=1`, Qt/GTK/Electron/SDL/Clutter Wayland flags, `XDG_SESSION_TYPE=wayland`, `niri`).
2. `os-base/niri/config.kdl` — `niri` compositor config with `Super_L` hook (`juno-shell --toggle-panel`), `Mod+B` (`juno-browser`), `Mod+Return` (`juno-terminal`), `prefer-no-csd`, Golden Ratio column widths (`0.382`/`0.5`/`0.618`/`1.0`), flat `accel-profile "flat"`, and 6 zero-overshoot `cubic-bezier` animations (`Y` in `[0.0, 1.0]`).
3. `os-base/udev/99-juno-hide-windows-drives.rules` — Internal NTFS / BitLocker / MSR / WinRE / non-USB ESP isolation (`ENV{UDISKS_IGNORE}="1", ENV{UDISKS_AUTO}="0"`) skipping `ENV{ID_BUS}=="usb"`.
4. `os-base/sysctl/99-juno-memory.conf` — `vm.swappiness = 10`, `vm.page-cluster = 0`, watermark & VFS cache tuning for USB 3.0+ HDD + `zram`.
5. `os-base/systemd/zram-generator.conf` — `zstd` compressed `zram0` (`min(ram / 2, 4096)`, `swap-priority = 100`).
6. `os-base/timeshift/timeshift.json` — `rsync` mode (`"btrfs_mode": "false"`, `include_btrfs_home_for_backup/restore: "false"`).
7. `os-base/xdg/user-dirs.defaults` — Standard XDG defaults paired with `setup-user-dirs.sh`.
8. `os-base/docs/virtualbox-setup.md` — Clean Debian 13.8 (`amd64`) Netinst VirtualBox VM setup, Snapshot 0, and exact post-Snapshot 0 commands.

### Idempotent Shell Scripts (`#!/usr/bin/env bash`, `set -euo pipefail`, `--dry-run`)
1. `os-base/scripts/provision-base.sh` — End-to-end Debian 13.8 orchestrator (`niri` apt package or pinned `v25.02` build fallback, `seatd`, PipeWire, WirePlumber, BlueZ, NetworkManager, `xdg-desktop-portal`, `wlsunset`, `grim`/`slurp`, `swayidle`, `wl-clipboard`, `polkitd`, `udisks2`, `ufw`, `systemd-zram-generator`, `timeshift`, `rsync`, `flatpak`, `foot`, env drop-in, helper shims, `niri/config.kdl`, hardware profile detection, storage/memory setup, XDG dirs, UFW, Zen Browser).
2. `os-base/scripts/detect-hardware-profile.sh` — Auto-detects `full_victus` (HP Victus / RTX 4050, >= 12 GB RAM), `celeron_compact` (Celeron/Pentium/Atom or <= 6 GB RAM), and `virtualbox` (Oracle VM + `WLR_NO_HARDWARE_CURSORS=1` / `WLR_RENDERER_ALLOW_SOFTWARE=1`), emitting schema-compliant TOML + `.env`.
3. `os-base/scripts/setup-fstab-usb-hdd.sh` — Audits/applies `ext4` + `noatime`, flags/disables non-zram disk swap, flags/optionally strips NTFS entries, and supports `--generate` from template.
4. `os-base/scripts/setup-storage-memory.sh` — Installs `udev`, `sysctl`, `zram-generator.conf`, `timeshift.json` (injecting detected ext4 root UUID, enforcing `btrfs_mode: "false"`), and runs `setup-fstab-usb-hdd.sh`.
5. `os-base/scripts/setup-user-dirs.sh` — Installs `/etc/xdg/user-dirs.defaults` and creates `~/Downloads`, `~/Documents`, `~/Pictures/Screenshots`, and `~/Juno/{Word,Slides,Gallery}`.
6. `os-base/ufw/setup-ufw.sh` — Default deny incoming, allow outgoing, allows `tailscale0` and `41641/udp` (optional `--allow-ssh`).
7. `os-base/scripts/setup-zen-browser.sh` — Installs Zen Browser via Flatpak (`app.zen_browser.zen`) with official Linux tarball and AppImage fallbacks, installs `/usr/local/bin/juno-browser` (`MOZ_ENABLE_WAYLAND=1`), and wires `xdg-settings`, `xdg-mime`, and `~/.config/mimeapps.list`.
8. `os-base/scripts/verify-phase1.sh` — Non-destructive live system verifier for all Phase 1 requirements.

## Local Validation Results
- **LF Line Endings**: `31` files scanned across `os-base/`, `tickets/`, and `phase.md` — `0` CR bytes.
- **`bash -n`**: `8/8` scripts exited `0` (via Git Bash `5.3.9`).
- **`shellcheck`**: Not installed on Windows host (included in Debian VM commands inside `os-base/docs/virtualbox-setup.md`).
- **`--dry-run`**: `8/8` scripts exited `0` with zero side effects; `detect-hardware-profile.sh --dry-run` verified across all 3 forced profiles (`virtualbox`, `full_victus`, `celeron_compact`); `setup-fstab-usb-hdd.sh --generate` exited `0`.
- **TOML / JSON / KDL Checks**: All static `.toml` files, all 3 generated profile TOMLs, and `timeshift.json` (`btrfs_mode == "false"`) parsed cleanly; `niri/config.kdl` verified for `Super_L`, `MOZ_ENABLE_WAYLAND`, `prefer-no-csd`, and 6 zero-overshoot `cubic-bezier` curves.
- **Security & Guardrails**: `0` hardcoded password hits in `os-base/`, `0` `.bat` files repo-wide, `vendor/juno_v2` completely clean.

## Pending Owner Verification (VirtualBox)
- Create Debian 13.8 Netinst VM, take Snapshot 0, run `sudo bash os-base/scripts/provision-base.sh`, launch `niri-session`, run `bash os-base/scripts/verify-phase1.sh`, and verify Zen Browser `about:support` -> `Window Protocol = wayland`.
