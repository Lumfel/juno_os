# Handoff — Phase 3 Juno v2 App Bridge (`juno-bridge/`)

- **Branch**: `phase-3-juno-bridge`
- **Status**: Bridge build & local validation complete — **pending Debian 13.8 VirtualBox VM install & live `niri` verification**
- **Operating Mode**: Solo Antigravity Mode (Codex CLI retired)

## Files Created in `juno-bridge/`
1. `juno-bridge/daemon/config.py` — TOML loader for `bridge.toml`, `shell.toml`, and `/etc/juno/hardware-profile.toml`; enforces strict loopback-only host (`127.0.0.1`), Linux XDG writable paths (`~/.local/share/juno`, `~/Music/Juno`, `~/Juno/{Word,Slides,Gallery}`), hardware-profile 3D engine discipline (`full_victus` vs `celeron_compact`/`virtualbox`), and bidirectional 10-theme sync with `~/.config/juno/shell.toml`.
2. `juno-bridge/daemon/juno_bridge_daemon.py` — Single shared loopback FastAPI/Uvicorn daemon importing read-only `vendor/juno_v2` `backend.api.server.create_app`, setting `juno_server.FRONTEND_DIST` in memory to the out-of-tree bundle, syncing theme/3D overrides on startup and `PUT /api/settings/theme`, publishing `$XDG_RUNTIME_DIR/juno-bridge.json`, exposing `GET /api/bridge/status`, and checkpointing WAL on clean exit.
3. `juno-bridge/systemd/juno-bridge.service` — User systemd service running `/usr/local/bin/juno-bridge-daemon`.
4. `juno-bridge/wrapper/juno_app.py` & `preload.js` & `assets/juno-clam-pearl.svg` — Native Debian 13.8 Wayland GTK 4 + WebKitGTK 6.0 frameless multi-window launcher (`juno-app <view>` for `chat`, `word`, `slides`, `gallery`, `piano`, `settings`, `workspace`, `ledger`, `storyboard`, `study`, `translator`) using `Gio.ApplicationFlags.NON_UNIQUE`, `0.8px` smoked Liquid Glass header, monochrome `-`/`[]`/`x` controls, real 5-path Cool Ambient Clam & Pearl SVG (`#5a5fd6`/`#b6c0ff`), `window.pywebview.api` shim, `juno:navigate-studio` routing, VirtualBox safe rendering (`WEBKIT_DISABLE_DMABUF_RENDERER=1`), and unfocused/hidden 3D loop + audio suspension.
5. `juno-bridge/scripts/build-frontend-out-of-tree.sh` — Builds `vendor/juno_v2/frontend` inside an isolated temp staging directory and writes assets to `juno-bridge/dist/frontend` (plus optional `~/.local/share/juno/frontend-dist`) with ZERO writes inside `vendor/juno_v2`.
6. `juno-bridge/setup-in-vm.sh` — Idempotent Debian 13.8 installer (`--dry-run`, `--skip-apt`, `--skip-frontend`, `--skip-voice`) installing APT GTK4/WebKit 6.0/Node deps, creating `~/.local/share/juno/bridge-venv` (excluding Windows-only `pywebview`/`pystray`), compiling frontend out-of-tree, installing `/usr/local/bin/{juno-bridge-daemon,juno-app}`, seeding `~/.config/juno/bridge.toml`, and enabling `juno-bridge.service`.
7. `juno-bridge/verify-phase3.sh` — Non-destructive live VM verifier checking `vendor/juno_v2` integrity, launchers, out-of-tree frontend, GTK4/WebKit 6.0 GI, `127.0.0.1` loopback daemon, HTTP `/api/health` & `/api/bridge/status`, cross-origin CSRF `403` rejection, and XDG SQLite DB location.
8. `juno-bridge/tests/test_bridge.py` — Offline Python `unittest` suite (`6/6` passing).

## Local Validation Results
- **`py_compile`**: `6/6` Python files compiled cleanly.
- **`unittest`**: `6/6` tests passed in `0.009s`.
- **CLI `--dry-run`**: `juno_bridge_daemon.py --dry-run`, `juno_app.py --list-views`, and `juno_app.py --dry-run word` all exited `0`.
- **Shell Checks**: `build-frontend-out-of-tree.sh`, `setup-in-vm.sh`, and `verify-phase3.sh` all passed `bash -n` and `--dry-run`.
- **Guardrails**: `15/15` files in `juno-bridge/` have `0` CR bytes (LF-only), `bridge.toml` valid TOML, `0` password hits, `0` `.bat` files repo-wide, `git -C vendor/juno_v2 status --short` completely empty.
