# `shell-rust/` — Thin Rust Liquid Glass Desktop Shell (`wlr-layer-shell`)

> **Owner**: Solo Antigravity Mode — Antigravity owns all folders (Gemini Neon High plans, designs, and audits; Gemini Helium executes).
> **Stack**: Rust + `iced` or `Slint` over Wayland `wlr-layer-shell` (paired with `niri`).

## Purpose
`shell-rust/` provides the minimalist, architectural Liquid Glass desktop shell for Juno OS while delegating heavy productivity apps (Word, Slides, Gallery, Chat, Tasks, Ledger, Study, Piano, Translator) to `juno-bridge/`.

## Planned Workspace Layout (Phase 3+)
```text
shell-rust/
├── README.md                  # Architecture, ownership & visual discipline contract (Phase 0)
├── schemas/
│   ├── boot.toml              # Canonical ~/.config/juno/boot.toml schema (6.90s boot + Settings -> Boot Settings)
│   ├── commands.toml          # Canonical ~/.config/juno/commands.toml schema (jn CLI, ? Guide, Auto-Search)
│   ├── devifer-notes.toml     # Canonical ~/.local/share/juno/devifer/notes.toml schema (Dev Notes, deadlines, takeover)
│   └── shell.toml             # Canonical ~/.config/juno/shell.toml schema (edition, panel, taskbar, wallpaper, loading)
├── Cargo.toml                 # Rust workspace manifest (Phase 3)
└── crates/
    ├── juno-theme/            # 10 Juno themes, Cool Ambient Clam & Pearl lock, 0.8px glass tokens
    ├── juno-config/           # Typed loaders for boot.toml, shell.toml, commands.toml, devifer/notes.toml
    ├── juno-layer-shell/      # wlr-layer-shell taskbar (4 edges), clock, native photo/video wallpaper layer
    ├── juno-control-panel/    # Golden Ratio Liquid Waves (Full) vs Compact (Celeron) + Settings host
    ├── juno-productivity/     # Super_L Sliding Glass Productivity Panel + instant search
    ├── juno-terminal/         # Flat Terminal, rounded liquid wave bar, ? Guide, Auto-Search, jn CLI
    └── juno-devifer/          # Devifer 3-pane code-project explorer + OS notifications + Boot Notes takeover
```

## Schema Contracts (Installed Paths on Device)
| Repo Schema | Device Path | Edited By | Consumed By |
|---|---|---|---|
| `schemas/boot.toml` | `~/.config/juno/boot.toml` | `Control Panel -> Settings -> Boot Settings` | Plymouth splash, `greetd` Liquid Glass lock screen, `juno-control-panel` (mirrors `os-base/schemas/boot.toml`) |
| `schemas/commands.toml` | `~/.config/juno/commands.toml` | User / Terminal `? Guide` | `juno-terminal` (`jn` CLI, Auto-Search, `? Guide`) & `juno-devifer` editor registry |
| `schemas/devifer-notes.toml` | `~/.local/share/juno/devifer/notes.toml` | `juno-devifer` | Devifer 3-pane explorer, native desktop notification daemon, Boot Command Panel Dev Notes takeover |
| `schemas/shell.toml` | `~/.config/juno/shell.toml` | `Control Panel -> Settings` & Display sub-dropdown | `shell-rust/` crates & edition sync with `juno-bridge/` |

> **Security Contract**: Zero hardcoded passwords, PINs, PAM hashes, or raw API keys anywhere in `shell-rust/` or its schemas. Passphrases are set and verified strictly on-device via Linux PAM; `jn /apg` MUST redact secret values before display.

## Non-Negotiable Visual & UX Rules (`rules.md`)
1. **Architectural Liquid Glass**:
   - Flat, razor-thin `0.8px` translucent glass borders and `1.25px` thin line glyphs.
   - **Zero bubbly/bouncy overshoot animations** and zero glossy bubble sheen.
   - Unified **Glass Sliding Pop-Out** transition for panels, popovers, menus, drawers, and windows.
   - **Monochrome flat Liquid Glass window controls** (`-`, `[]`, `x`) — never macOS 3-color traffic lights.
   - Authentic **Clam & Pearl logo** (`JUNO_logo.svg`) locked to Cool Ambient colors (`#5a5fd6` pearl, `#b6c0ff` shell) across all 10 Juno themes.
2. **Settings Strictly Under Control Panel**:
   - The Settings gear lives **exclusively inside the Control Panel top bar** — never on the taskbar, desktop icons, or right-click menu.
   - Command Panel Orientation (`original | central | top_center`) and OS Layout Edition (`full_victus | celeron_compact`) live under `Settings -> Command Panel`.
   - Final Landing Boot Theme, Owner Display Name, Slingshot Tension, and Wave Energy live under `Settings -> Boot Settings` (persisting to `~/.config/juno/boot.toml`).
3. **Finalized 6.90s (<7s) Boot Sequence (`schemas/boot.toml`)**:
   - `0.00–1.30s`: Clam & Pearl slingshot appear, pull back, and launch off-screen.
   - `1.30–4.30s` (exact `3.0s`): Uncluttered 10-theme bottom-to-top liquid wave cascade with small trailing wave lines (zero logo/wordmark/theme pill/progress bar on screen), landing on the user's `final_landing_theme`.
   - `4.30–6.20s`: Centered sequential typing `"Welcome" -> "To" -> "JUNO" -> [Owner Name]`.
   - `6.20–6.90s`: Smooth fade into the Liquid Glass `greetd` lock screen (pearl-dot entry, invalid-entry tremor shimmer, liquid wave unlock sweep).
4. **Two-Edition Rule**:
   - **Full / HP Victus Edition (16 GB RAM, RTX 4050)**: Golden Ratio (`1 : 1.618`) Liquid Waves Fibonacci Command Panel, Liquid Wave window-opening wash, native Photo & Video wallpapers (auto-pause on fullscreen/maximized/battery saver), rounded liquid wave progress bars (`border-radius: 999px`), and Skeleton/Anticipation loading drafts (`1..3`).
   - **Intel Celeron Compact Edition (4 GB RAM)**: Compact single-tier Control Panel, **zero** canvas waves, 3D loops, ambient particles, video-wallpaper loops, or wave-wash loops; static photo/theme wallpapers by default; instant zero-delay flat fades; simplified static boot splash.
5. **Right-Click Desktop Context Menu -> Display Sub-Dropdown**:
   - Controls Desktop App Icons (`on/off`), icon size (`small | medium | large`), Desktop Clock visibility, External Monitor Mode (`extend | mirror`), and Taskbar Dock Edge (`bottom | top | left | right`, collapsing text labels into a thin icon rail when docked vertically).
6. **Personal `jn` CLI & Devifer Explorer**:
   - Terminal reads `~/.config/juno/commands.toml` (surfaced in `? Guide` and inline Auto-Search) supporting `jn /dev git`, `jn /apg` (always redacting secret keys), and `jn /devifer`.
   - **Devifer** is a separate VS Code-style 3-pane code-project explorer (Left: per-project Dev Notes + reminders/ISO-8601 deadlines triggering native OS notifications; Center: project overview/files + Default Editor / Open With dropdown; Right: Recently Saved / Recently Opened + All Project Folders with descriptions).
   - **Boot Command Panel Dev Notes Takeover**: When active Devifer notes/reminders/deadlines exist on boot, the Command Panel opens covered as a single unified Dev Notes overlay (click any note box -> opens Devifer on that project; dismiss -> returns to the Command Panel).

## Validation
- Validate all TOML schemas with Python `tomllib` before phase sign-off.
- Mandatory Gemini Neon (High) phase audit recorded in `tickets/audit_report.md` before advancing to Phase `N+1`.

## Reference Docs & Visual Mockups
- `docs/juno_v2_feature_inventory.md` (canonical Juno v2 audit)
- `docs/juno_os_liquid_glass_desktop_prototype.html` (visual/UX reference only)
- `docs/juno_os_golden_ratio_command_panel_devifer_workbench.html` (Devifer layout & OS notification reference only; production Command Panel and Terminal follow Juno v2 & main prototype designs)
