# `os-base/` — Debian 13 ("Trixie") Base OS, Wayland Plumbing & Boot Layer

> **Owner**: Antigravity — Solo Antigravity Mode (**Neon High** plans/audits, **Gemini Helium** executes against `rules.md`)
> **Base Image**: Debian 13.8 ("Trixie") `amd64` Netinst (`isos/debian-13.8.0-amd64-netinst.iso`)
> **Compositor**: `niri` (Wayland)

## Purpose
`os-base/` owns every operating-system-level provisioning script, compositor configuration, hardware isolation rule, boot/login integration, and bare-metal external-drive tuning unit for Juno OS 1.0.

## Planned Directory Layout (Phases 1, 4, and 5)
```text
os-base/
├── README.md                  # Module contract & guardrails (Phase 0)
├── schemas/
│   ├── boot.toml              # Canonical ~/.config/juno/boot.toml schema (Phase 0)
│   └── hardware-profile.toml  # Full Victus vs Celeron Compact OS tuning schema (Phase 0)
├── templates/                 # Phase 0 concrete config templates (copied/instantiated in Phase 1/5)
│   ├── niri.config.kdl.template               # niri compositor config (Super_L, Wayland env, flat defaults)
│   ├── 99-juno-hide-windows-drives.rules.template # udev internal Windows SSD isolation (UDISKS_IGNORE=1)
│   ├── 99-juno-memory.conf.template           # sysctl vm.swappiness=10 + zram tuning (all machines)
│   ├── zram-generator.conf.template           # systemd-zram-generator zstd swap (all machines)
│   ├── fstab-usb-hdd.template                 # External Drive 2 ext4 + noatime fstab (zero NTFS)
│   ├── timeshift-rsync.json.template          # Timeshift rsync mode config for ext4 external HDD
│   └── zen-browser-default.toml               # Zen Browser Flatpak/AppImage + xdg-settings MIME defaults
├── scripts/                   # Idempotent Debian 13 provision & verification scripts (Phase 1+)
├── niri/                      # niri Wayland compositor config (Super_L binding, env) (Phase 1)
├── udev/                      # 99-juno-hide-windows-drives.rules (UDISKS_IGNORE=1) (Phase 1)
├── sysctl/                    # 99-juno-memory.conf (vm.swappiness=10 + zram tuning) (Phase 1)
├── xdg/                       # user-dirs.defaults (~/Juno/{Word,Slides,Gallery}) (Phase 1)
├── ufw/                       # Firewall setup allowing Tailscale (Phase 1)
├── plymouth/                  # 6.90s Clam & Pearl boot theme reading boot.toml (Phase 4)
├── greetd/                    # Liquid Glass PAM lock/login greeter (Phase 4)
└── systemd/                   # User/system units (zram, Timeshift rsync, hp-wmi fan) (Phase 1/5)
```

## Non-Negotiable Guardrails (`rules.md`)
1. **Zero Hardcoded or Pre-Set Passwords**: Passwords (or passwordless local sign-in) are configured strictly on-device via the Debian installer / Linux PAM. Never commit credentials, hashed passphrases, or default account tokens anywhere in `os-base/`.
2. **Internal Windows SSD Isolation**:
   - Omit all internal Windows / NTFS partitions from `/etc/fstab` (zero auto-mount).
   - Install `udev` rules setting `ENV{UDISKS_IGNORE}="1"` on internal NTFS / Windows drives so `udisks2` and Juno File Explorer never expose or mount Windows partitions.
3. **Portable USB 3.0+ External HDD & Low-RAM Tuning**:
   - Format External Drive 2 with `ext4` + `noatime` (avoid `btrfs` CoW seek overhead on spinning HDDs; configure Timeshift in `rsync` mode).
   - Enable `zram` compressed RAM swap and `vm.swappiness=10` on **all** machines (both 16 GB HP Victus and 4 GB Intel Celeron) to prevent USB HDD swap thrashing.
   - Plug External Drive 2 directly into a laptop USB 3.0+ port (avoid unpowered hubs).
4. **Zero `.bat` Files**: Never create Windows batch scripts anywhere in this repository.
5. **Daily-Driver Stack**: `niri`, PipeWire audio, BlueZ + `bluez-obexd` + `blueman` (`bluetooth.service` + user `obex.service` for Bluetooth file transfer), `wlsunset` (Night Light), `ufw` (Tailscale allowed), `xdg-user-dirs` (`~/Downloads`, `~/Documents`, `~/Juno/{Word,Slides,Gallery}`), `cliphist`, `grim`/`slurp`, `swayidle`, Polkit, lightweight USB storage & Android MTP (`udisks2`, `gvfs-backends`, `gvfs-fuse`, `exfatprogs`, `dosfstools`, `ntfs-3g`, `mtp-tools` — while `99-juno-hide-windows-drives.rules` strictly isolates internal non-USB Windows SSDs), `hp-wmi` fan Auto/Full toggle, and Zen Browser (Flatpak/AppImage, native Wayland).
   - Quick transfer dependency check (gracefully skips live Bluetooth controller check in VirtualBox): `bash os-base/scripts/verify-phase1.sh --check-deps` (or `bash os-base/scripts/provision-base.sh --check-deps`).

## Phase Implementation Map
- **Phase 1**: Clean Debian 13.8 Netinst VirtualBox VM + Snapshot 0, `niri` + `Super_L` binding, PipeWire, BlueZ, `wlsunset`, `ufw`, `xdg-user-dirs`, `udev` Windows SSD isolation, `zram` + `vm.swappiness=10`, and native Wayland Zen Browser verification.
- **Phase 4**: Finalized 6.90s (`<7s`) `Plymouth` -> `greetd` boot sequence driven by `~/.config/juno/boot.toml` (configured from `Settings -> Boot Settings`) and Liquid Glass PAM lock screen with pearl-dot passphrase entry.
- **Phase 5**: Bare-metal EFI deployment to External Drive 2 (`ext4` + `noatime`), HP Victus verification (`hp-wmi` fan toggle + Windows SSD isolation), and Intel Celeron (4 GB RAM) Compact verification.
