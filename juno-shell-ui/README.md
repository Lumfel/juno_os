# Juno OS 1.0 — Pixel-Accurate Liquid Glass Shell UI (`juno-shell-ui/`)

Transparent **`gtk4-layer-shell` + WebKitGTK 6.0** desktop skin for Debian 13.8 (`Trixie`) + `niri` Wayland, keeping every fast Phase 1–3 backend intact (Rust `juno-shell` IPC client, `juno-bridge` FastAPI daemon, `juno-app`, `jn` CLI, `devifer`, and real Linux PAM auth).

## Wayland Layer Surfaces
1. **Desktop Layer (`Layer::Background`)** — `web/desktop.html`:
   - Airy light **Window Sill (`sill`)** frosted default, live-switchable across all 10 official Juno themes from read-only `vendor/juno_v2`.
   - Centered wide-tracked Mond weekday/date/time clock, per-theme ambient canvas (`stars`, `rain`, `petals`, `lanterns`, `aurora`, `waves`, Sill sunbeams), subtle dual-layer film/glass grain, custom Photo/Video wallpaper support, crisp `1.25px` desktop shortcut icons (`Files`, `Juno Word`, `Juno Slides`, `Gallery`, `Terminal`), and right-click context menu (`Display` sub-dropdown, Dock edge, Icon sizes, Themes, Lock).
2. **Bottom Floating Pill Dock (`Layer::Top`)** — `web/dock.html`:
   - Transparent floating frosted pill capsule with Weather (`29°`), `JUNO` center pill featuring the authentic 5-path Cool Ambient Clam & Pearl vector SVG (`#5a5fd6` pearl, `#b6c0ff` shell), `Terminal`, `Files`, `Monitor`, `Zen Browser`, `Search`, and live `Wi-Fi / Volume / Battery / Clock`.
   - Supports 4-side docking (`bottom | top | left | right`). Strictly **zero** Settings button on dock.
3. **Right-Side Golden Ratio Control Panel (`Layer::Overlay`, `Super_L`)** — `web/control-panel.html`:
   - Anchored right by default (`orientation = "original"`), live-switchable to `central` and `top_center` inside `Settings -> Command Panel`.
   - Exact `1.618 : 1` Fibonacci slab: Settings/Screenshot/Lock/Power `1.25px` header icons, layered liquid-wave Hero with Window Sill bird silhouettes, connectivity pill & Weather card, `Controls / Tasks / Calendar` segmented pill hub, Brightness & Volume sliders, 2x2 Focus/Fan/Display/Audio toggles, stacked Date cluster (`28 / MON` + `DEC 2026`), clean Battery/Power ring (`Balanced / Power Saver / Performance`), inline Focus view, inline `Settings -> Command Panel` & `Settings -> Boot Settings`, and Boot Command Panel Dev Notes takeover.
4. **Boot & PAM Lockscreen (`Layer::Overlay`, `KeyboardMode::Exclusive`)** — `web/lock.html`:
   - Renders `docs/juno_os_boot_start_animation_sequence_draft_under_7s.html` (`6.90s` 4-stage sequence + exact smoked-glass Password Page, zero dev subtitles) wired via WebKit `ScriptMessage` to direct Linux `libpam` FFI (`host/pam_auth.py`, `ctypes.memset` passphrase zeroization, zero hardcoded passwords).
5. **Zen Browser Live Juno Theme Sync** — `zen-theme-sync.py` (`/usr/local/bin/juno-zen-theme-sync`):
   - Enables `toolkit.legacyUserProfileCustomizations.stylesheets = true` in Zen's Flatpak (`~/.var/app/app.zen_browser.zen/.zen/*/user.js`) and native (`~/.zen/*/user.js`) profiles while preserving existing prefs.
   - Generates `chrome/juno-zen-theme.css` (imported via `chrome/userChrome.css`) matching all 10 official Juno themes (`0.8px` hairline borders, monochrome flat `-`/`[]`/`x` window controls, zero bouncy transitions) and re-runs automatically whenever the active theme changes or Zen launches.

## Hardware Profile & Safety
- Reads `/etc/juno/hardware-profile.toml` + `~/.config/juno/shell.toml` + `~/.config/juno/boot.toml`.
- Automatically sets `WEBKIT_DISABLE_DMABUF_RENDERER=1` on `virtualbox` while leaving full hardware acceleration enabled on bare-metal HP Victus.
- Automatically tones down/disables continuous canvas wave & ambient loops on `celeron_compact`.
- Zero external CDN requests (100% offline SVG icons & CSS), zero hardcoded passwords, zero `.bat` files, zero writes to `vendor/juno_v2`.
