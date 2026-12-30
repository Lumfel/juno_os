# Juno OS — Non-Negotiable Architecture & Agent Rules

1. **Primary Source of Truth**:
   - **Juno v2** (`vendor/juno_v2` from `https://github.com/Lumfel/juno_v2.git`, or read-only `/mnt/g/june/juno_v2`) is the **main source of truth** for features, Settings, themes, 3D effects, and productivity apps.
   - `docs/REFERENCE_ONLY_juno_os_prototype.html`, `docs/REFERENCE_ONLY_juno_boot_sequence_draft.html` (6.9s boot motion reference), and `docs/REFERENCE_ONLY_devifer_and_boot_notes_draft.html` (Devifer layout & OS notification reference only — production Command Panel and Terminal follow Juno v2 / main prototype designs) are **visual/UX references only**. Never treat prototype mockups as production logic.
   - **Never modify** `G:\june\juno_v2` or `vendor/juno_v2`. Juno v2 stays completely separate and standalone on Windows 11.

2. **Target Base & Deployment**:
   - Base OS: **Debian 13 ("Trixie") `amd64` Netinst** + `niri` Wayland compositor + thin Rust Liquid Glass shell (`iced` or `Slint` via `wlr-layer-shell`).
   - Hybrid app strategy: Run existing Juno v2 (Svelte + FastAPI) in frameless multi-window Tauri/WebKitGTK wrappers sharing **one** local FastAPI backend.
   - Rollout: External Drive 1 (dev/WSL2) -> VirtualBox test -> External Drive 2 (bootable USB 3.0+ external HDD formatted `ext4` with `noatime`, `zram` + `vm.swappiness=10` enabled on all machines, `Timeshift` in `rsync` mode — never `btrfs` CoW, plugged directly into laptop USB 3.0+ port) -> Intel Celeron laptop later.
   - Default Browser: **Zen Browser** (Flatpak `app.zen_browser.zen` or AppImage fallback) configured for native Wayland (`MOZ_ENABLE_WAYLAND=1`).

3. **Security & Isolation Guardrails**:
   - **Zero hardcoded or pre-set passwords** anywhere in scripts, configs, or greeter templates. Passwords are set strictly on-device.
   - **Internal Windows SSD Isolation**: Omit internal NTFS/Windows partitions from `/etc/fstab` and hide them with `udev` (`ENV{UDISKS_IGNORE}="1"`).
   - **Zero `.bat` files** anywhere in the repository (avoids Windows Smart App Control issues).

4. **Visual Discipline & Two-Edition Rule**:
   - Flat, razor-thin `0.8px` translucent Liquid Glass panes and `1.25px` thin line glyphs; **zero bubbly/bouncy overshoot animations**.
   - **Monochrome flat Liquid Glass window controls** (`-`, `[]`, `x`) matching the Control Panel — **no macOS 3-color traffic lights**.
   - Authentic **Clam & Pearl logo** locked to Cool Ambient colors (`#5a5fd6` pearl, `#b6c0ff` shell) across all 10 Juno themes.
   - **10-Theme Parity & Window Sill Legibility Exception**: **Window Sill (`sill`)** intentionally uses the lighter prototype glass tuple (`#c2d3e6 / #d9e5f2 / #eef4fa`) for desktop legibility, while the other 9 themes (`paul`, `warm`, `golden`, `far`, `cool`, `paris`, `mirage`, `lantern`, `cherry`) mirror `vendor/juno_v2` 1:1.
   - **Full / HP Victus Edition (16 GB RAM, RTX 4050)**: Golden Ratio (`1 : 1.618`) Liquid Waves Command Panel, all Juno v2 3D effects (5,200-particle field, Three.js Gallery museum, Slides GPU Morph), 10 live theme FX, native Photo & Video wallpapers, Liquid Wave window opening wash, rounded liquid wave progress bars, Skeleton/Anticipation loading drafts, and Clam & Pearl Boot + Lock/Password animations.
   - **Intel Celeron Compact Edition (4 GB RAM)**: Compact single-tier Command Panel, zero canvas waves/3D/ambient/wave-wash loops, static photo/theme wallpapers by default, `zram` enabled.
   - **Settings strictly under Control Panel** (orientation & edition pill switchers live inside `Settings -> Command Panel`; **Final Landing Boot Theme**, Owner Display Name, Slingshot Tension, and Wave Energy live inside `Settings -> Boot Settings`).
   - **Personal `jn` CLI & Devifer Explorer**: Terminal reads `~/.config/juno/commands.toml` (surfaced in `? Guide` & Auto-Search) supporting `jn /dev git` (projects + GitHub links), `jn /apg` (installed AI APIs, keys redacted), and `jn /devifer` (launches **Devifer**, a separate VS Code-style code-project explorer with Left Dev Notes + deadlines/OS notifications, Main Content + Default Editor / Open With dropdown, Right Recently Saved/Opened + All Folders with descriptions, and whole-panel Boot Command Panel Dev Notes takeover).

5. **Solo Antigravity Mode, Ownership & Code Hygiene**:
   - **Codex CLI is retired.** Antigravity owns **all** project folders (`os-base/`, `shell-rust/`, `juno-bridge/`, `docs/`, `tickets/`).
   - **Model Split**:
     - **Gemini Neon (High)**: Architecture, planning, atomic ticket authoring (`tickets/current_ticket.md`), and mandatory phase-end audits.
     - **Gemini Helium**: Parallel execution across scoped, non-overlapping file sets in `os-base/`, `shell-rust/`, `juno-bridge/`, and `docs/`.
   - **Mandatory Phase-End Self-Audit**: Before starting Phase `N+1`, a **Gemini Neon (High)** self-audit pass must verify the completed phase against `rules.md` and record `PASS` / `FAIL` in `tickets/audit_report.md`.
   - `vendor/juno_v2` and `G:\june\juno_v2` (`/mnt/g/june/juno_v2`) remain strictly **read-only**.
   - Preserve all existing comments and add brief, clear comments explaining non-obvious logic.
