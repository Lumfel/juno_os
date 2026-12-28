# Juno v2 Feature Inventory & Linux Bridge Audit

> **Status**: Phase 0 Read-Only Audit of `vendor/juno_v2`
> **Ownership (Solo Antigravity Mode)**: Codex CLI is retired; Antigravity owns all repo folders (`os-base/`, `shell-rust/`, `juno-bridge/`, `docs/`, `tickets/`). Gemini Neon (High) handles planning, architecture, and mandatory phase-end audits (`tickets/audit_report.md`); Gemini Helium executes parallel implementation tasks.
> **Audited Submodule Commit**: `ec2b3e50ba537b5218106f55d1b8e8a89f114923` (`feat(gallery): museum layouts, theme sync, 3-tier LOD, dynamic rooms, and zero-3D Closet`)
> **Guardrail**: `vendor/juno_v2` is **strictly read-only**. Juno OS consumes it as the primary source of truth without modifying any file inside `vendor/juno_v2`.

---

## 1. Runtime Stack & High-Level Architecture

- **Backend**: Python 3.11+ (`fastapi>=0.115.0`, `uvicorn>=0.34.0`, `httpx>=0.27.0`, `pillow>=11.0.0`, `python-multipart>=0.0.20`, `faster-whisper>=1.1.0`, `python-docx>=1.1.2`, `python-pptx>=1.0.2`, `xlsxwriter>=3.2.0`; Windows-only desktop deps `pywebview>=5.3.0` and `pystray>=0.19.5` are excluded on Juno OS; dev dep `pytest>=8.0.0`).
- **Database**: Local SQLite in WAL mode (`synchronous=NORMAL`, `mmap_size=67108864` / 64 MB, `foreign_keys=ON`, `busy_timeout=10000`) + FTS5 full-text indexes (`data/juno.db` and `data/dictionary.db`).
- **Frontend**: Svelte 5 (`^5.25.0`), TypeScript (`^5.8.2`), Vite 6 (`^6.2.0`), Three.js (`^0.187.0`), `opensheetmusicdisplay` (`^3.0.0`).
- **Launchers in `vendor/juno_v2`**:
  - `app_desktop.py`: Windows-centric `pywebview` + `pystray` + Win32 `ctypes` wrapper (NOT used directly on Juno OS; replaced by `juno-bridge/`).
  - `app_web.py`: Cross-platform local FastAPI/Uvicorn web launcher enforcing loopback-only (`127.0.0.1`) binding by default.
  - `backend/api/server.py`: Shared `create_app(...)` factory that accepts explicit Linux-safe path overrides for every writable directory.

### Critical Phase 2 Finding: Out-of-Tree Frontend Build Required
`vendor/juno_v2/frontend/dist/index.html` is **not committed** inside the read-only submodule. In Phase 2, `juno-bridge/` must build the Svelte bundle **out-of-tree** (e.g., staging or `vite build --outDir` into `juno-bridge/dist/frontend`) and serve it via the bridge launcher without writing `node_modules/` or `dist/` into `vendor/juno_v2`.

---

## 2. Frontend Views (`PageId`) & Juno OS Multi-Window Mapping

Defined in `vendor/juno_v2/frontend/src/App.svelte` and `vendor/juno_v2/frontend/src/lib/particleEngine.ts`.

| `PageId` | Primary Component | Keyboard Shortcut | Functional Scope | Juno OS Multi-Window Target (`juno-bridge/`) |
| :--- | :--- | :--- | :--- | :--- |
| `landing` | `HomeView.svelte` + `CommandPanel.svelte` + `PoemBox.svelte` | `1` | Landing space, Golden Ratio Liquid Waves Command Panel, 8-line Poem, Music player, quick Settings host | Reference for OS shell Control Panel (`shell-rust/`); optional companion home window |
| `chat` | `ChatView.svelte` | `2` | Streaming local Ollama companion (`http://localhost:11434`), intent routing, tool execution, 1-click Undo, Voice dictation | **Juno Chat** frameless window |
| `workspace` | `WorkspaceView.svelte` | `3` | Multi-workspace hub: Gantt timeline, Tasks, Reminders, Calendar, Node Workflow, embedded Ledger | **Juno Tasks & Gantt / Workspace** frameless window |
| `ledger` | `LedgerStudioView.svelte` | — | Full double-entry reversible accounting ledger, Chart of Accounts, splits, budgets, reconciliations, FX, fiscal period locks, `.xlsx`/`.csv` export, publish to Word/Slides | **Juno Ledger** frameless window (or sub-view of Workspace) |
| `word` | `DocumentStudioView.svelte` + `WordStoryboardPanel.svelte` + `WordSongwritingMode.svelte` + `ProofreadSidebar.svelte` + `WordDictionarySidebar.svelte` | `4` | Offline `.docx`/`.md`/`.html`/PDF editor, rulers, version history, mail merge, **Storyboard** progression panel, Versh-style **Songwriting Mode** (chords, syllable count, rhymes, takes, voice memos), 0-AI US/UK Grammar & 4-lang Dictionary | **Juno Word** & **Storyboard** frameless windows (supports multiple simultaneous windows sharing one FastAPI daemon) |
| `slides` | `SlidesStudioView.svelte` + `SlideCanvas.svelte` + `slides/SlideStageEnhancer.svelte` + `slides/PresenterViewOverlay.svelte` + `slides/AnimationTimelinePane.svelte` + `slides/SlideMasterBar.svelte` | `5` | Offline `.pptx` deck studio, 8 layouts, freeform shapes/charts/tables/media, Gallery integration, Slide Master, Animation Timeline, **WAAPI GPU Morph**, Presenter View | **Juno Slides** frameless window (supports multiple simultaneous windows) |
| `study` | `StudyView.svelte` | — | 100% offline SM-2 spaced-repetition flashcards, Cloze deletions, Cram mode, Pomodoro timer | **Juno Study** frameless window |
| `piano` | `PianoStudioView.svelte` + `SheetMusicEngraver.svelte` | — | Pocket Orchestra (8 Web Audio instruments), live MusicXML 4.0 SVG engraving (`opensheetmusicdisplay`), floating note pop-outs (`TwinkleCanvas`), `.wav`/`.musicxml` export | **Juno Piano Studio** frameless window |
| `translator` | `TranslatorView.svelte` | `6` | 6-language offline algorithmic RBMT (`en`, `tl`, `hil`, `fr`, `es`, `ja`), inline FTS5 lexicon editor, US/UK Grammar lab, optional offline MADLAD deep model | **Juno Translator** frameless window |
| `gallery` | `GalleryView.svelte` + `GalleryEngine.ts` + `gallery/GalleryCloset.svelte` + `gallery/GallerySubSettings.svelte` + `gallery/GalleryEditModal.svelte` + `gallery/GalleryPlacard.svelte` | `7` | Three.js 3D Museum & Fabric Gallery (9 layouts, 3-tier LOD, dynamic rooms, planar reflections, Sketchy GIF placard) + zero-3D masonry **Closet** tab | **Juno Gallery** frameless window (defaults to Closet / zero-3D in Celeron Compact) |
| `about` | `AboutView.svelte` | `9` | Aerogel archive & quick links to Themes / 3D Settings | Internal view |

**Global Keyboard Shortcuts, Custom Events & Window Hooks**:
- Shortcuts (`App.svelte`): `1`–`7`, `9` (view switching; `8` unbound; `1`–`4` reserved for flashcard ratings while `page === 'study'`), `Ctrl+Q` (clean exit modal), `Ctrl+Shift+M` (Juno Orb Voice/TTS modal), `Esc` (close exit modal/Voice Orb/drawers).
- Custom Events listened on `window` in `App.svelte`:
  - `juno:navigate-studio` (`detail: { page: PageId }`) — allows `juno-bridge/` to direct a freshly opened frameless window straight to a target app view without editing `vendor/juno_v2`.
  - `juno:request-exit` — opens the clean exit confirmation modal.
  - `juno:open-voice-orb` (`detail: { mode, crossApp, autoStart, autoStartTts, text }`) — invokes Voice Dictation / Offline TTS orb.
- Audio Lifecycle Events & Hooks:
  - `juno:pause-audio` / `juno:shutdown-audio` — listened on `window` by `lib/audioRecorder.ts` and `lib/audio/OrchestraEngine.ts` to pause or tear down active mic/audio handles cleanly.
  - `window.__junoPauseAudio` / `window.__junoShutdownAudio` — registered by `lib/musicPlayer.ts` and invoked by `lib/api/system.ts` on tray hide, close, or app exit.

---

## 3. Complete Backend FastAPI Route Inventory

All 9 routers (**164 endpoints total**) are registered in `vendor/juno_v2/backend/api/server.py` (`create_app`): `routes.py` (57), `documents.py` (16), `songs.py` (8), `decks.py` (8), `gallery.py` (9), `ledger_api.py` (37), `music_studio.py` (13), `study.py` (11), and `dictionary.py` (5).

### 3.1 Core Router (`/api`, `backend/api/routes.py`)
| Domain | Endpoints |
| :--- | :--- |
| **Health & System** | `GET /api/health`, `GET /api/system/fonts`, `GET /api/system/session`, `POST /api/system/shutdown` (requires `X-Juno-Shutdown-Token`) |
| **Ollama & Chat** | `GET /api/ollama/models`, `GET /api/chats`, `GET /api/chats/search`, `GET /api/daily-brief`, `POST /api/chat/stream` (SSE) |
| **Settings & Workspaces** | `GET /api/settings`, `PUT /api/settings/{key}`, `PATCH /api/settings`, `GET /api/workspaces`, `POST /api/workspaces` |
| **Tasks & Reminders** | `GET /api/tasks`, `POST /api/tasks`, `PATCH /api/tasks/{id}`, `DELETE /api/tasks/{id}`, `GET /api/reminders`, `POST /api/reminders`, `PATCH /api/reminders/{id}`, `DELETE /api/reminders/{id}`, `GET /api/reminders/notifications` |
| **Voice STT & Offline TTS** | `GET /api/voice/status`, `POST /api/voice/unload`, `POST /api/voice/transcribe`, `GET /api/voice/tts/status`, `POST /api/voice/tts` |
| **Workflow Canvas** | `GET /api/workflow`, `POST /api/workflow/nodes`, `PATCH /api/workflow/nodes/{id}`, `DELETE /api/workflow/nodes/{id}`, `POST /api/workflow/edges`, `DELETE /api/workflow/edges/{id}` |
| **Core Ledger & Undo** | `GET /api/ledger/templates`, `GET /api/ledger/entries`, `GET /api/ledger/summary`, `POST /api/ledger/entries`, `POST /api/ledger/entries/{id}/reverse`, `GET /api/undo`, `POST /api/undo/last`, `POST /api/undo/{id}` |
| **Memory & Music** | `GET /api/memory`, `POST /api/memory`, `PATCH /api/memory/{id}`, `DELETE /api/memory/{id}`, `GET /api/music` |
| **Translator & Lexicon** | `GET /api/translate/deep-status`, `POST /api/translate`, `GET /api/lexicon`, `POST /api/lexicon`, `POST /api/lexicon/import` |
| **Grammar & Personal Dict** | `POST /api/grammar/check`, `POST /api/grammar/convert-dialect`, `GET /api/grammar/dictionary`, `POST /api/grammar/dictionary`, `DELETE /api/grammar/dictionary/{word}` |

### 3.2 Domain Studio Routers
| Router File | Prefix | Endpoints |
| :--- | :--- | :--- |
| `documents.py` | `/api/documents` | `GET /templates`, `POST /media`, `POST /send-to-flashcards`, `GET ""`, `POST ""`, `POST /import`, `GET /{id}`, `PATCH /{id}`, `DELETE /{id}`, `GET /{id}/storyboard`, `PATCH /{id}/storyboard`, `GET /{id}/versions`, `POST /{id}/versions`, `POST /{id}/versions/{vid}/restore`, `GET /{id}/export`, `POST /{id}/mail-merge` |
| `songs.py` | `/api/songs` | `GET /rhymes`, `GET ""`, `POST ""`, `PATCH /{song_id}`, `DELETE /{song_id}`, `POST /{song_id}/memos`, `DELETE /{song_id}/memos/{memo_id}`, `GET /{song_id}/export` |
| `decks.py` | `/api/decks` | `GET /themes`, `GET ""`, `POST ""`, `POST /import`, `GET /{id}`, `PATCH /{id}`, `DELETE /{id}`, `GET /{id}/export` |
| `gallery.py` | `/api/gallery` | `GET ""`, `POST ""`, `GET /rooms`, `POST /rooms`, `PATCH /rooms/{code}`, `DELETE /rooms/{code}`, `PATCH /settings`, `PATCH /{id}`, `DELETE /{id}` |
| `ledger_api.py` | `/api/ledger` | Accounts (`GET/POST /accounts`, `PATCH /accounts/{id}`), Entries (`GET /entries/query`, `POST /entries/split`, `PATCH /entries/{id}/status`, `POST/DELETE /entries/{id}/receipt`), Reconciliation (`POST /reconcile`), Budgets (`GET/POST /budgets`, `DELETE /budgets/{id}`), Reports (`GET /reports/{income-statement,balance-sheet,cash-flow,trial-balance,trends}`), Rules (`GET/POST /rules`, `DELETE /rules/{id}`), Import (`POST /import/{preview,commit}`), Recurring (`GET/POST /recurring`, `DELETE /recurring/{id}`, `POST /recurring/post-due`), Forecast (`GET /forecast`), Exports (`GET /export/{xlsx,csv}`), FX (`GET/POST /fx`, `DELETE /fx/{id}`, `GET /fx/consolidated`), Periods (`GET /periods`, `POST /periods/close`, `DELETE /periods/{period_ym}`), Publish (`POST /publish/{word,slides}`) |
| `music_studio.py` | `/api/piano` | `GET /templates`, `POST /parse`, `POST /rows-to-sheet`, `POST /sheet-to-rows`, `POST /musicxml`, `POST /export-musicxml`, `POST /musescore-render`, `GET /compositions`, `POST /compositions`, `PATCH /compositions/{id}`, `DELETE /compositions/{id}`, `POST /export-wav`, `POST /save-to-music` |
| `study.py` | `/api/study` | `GET /stats`, `GET/POST /decks`, `PATCH/DELETE /decks/{id}`, `GET/POST /cards`, `PATCH/DELETE /cards/{id}`, `POST /cards/{id}/review`, `POST /quick-add` |
| `dictionary.py` | `/api/dictionary` | `GET /stats`, `GET /search`, `GET /lookup/{word}`, `POST /entries`, `POST /import` |

### 3.3 Static Mounts & Security Middleware
- **Static mounts** (all served with `X-Content-Type-Options: nosniff`): `/music`, `/gallery`, `/media`, `/receipts`, plus `/assets` and SPA fallback from `FRONTEND_DIST`.
- **Loopback, LAN Guard & CSRF enforcement**:
  - `TrustedHostMiddleware` restricts default hosts to `127.0.0.1`, `localhost`, `testserver`.
  - `block_cross_site_mutations` rejects `POST`/`PUT`/`PATCH`/`DELETE` if `Sec-Fetch-Site: cross-site` or if `Origin` does not match exact `scheme + host + port` (always active, even if `allow_lan=True`).
  - `allow_lan=True` requires a `>= 24`-char `lan_auth_token` (`JUNO_LAN_AUTH_TOKEN`) and enforces Bearer / `X-Juno-Auth-Token` auth on `/api`, `/receipts`, `/media`, and `/gallery`.
  - `JUNO_DEV_CORS=1` opts in to Vite dev CORS (`http://127.0.0.1:5173`, `http://localhost:5173`).
  - **Bridge implication**: Every frameless Tauri/WebKitGTK window in `juno-bridge/` must load directly from the shared loopback origin (`http://127.0.0.1:<port>/`) so same-origin CSRF checks pass naturally without weakening backend security.

---

## 4. Complete Settings Key Inventory

### 4.1 SQLite `settings` Table (`backend/core/db.py` & `backend/api/routes.py`)
| Key | Default | Valid Values / Constraints | OS Parity Notes |
| :--- | :--- | :--- | :--- |
| `name` | `"Juno"` | non-empty string | Assistant / OS brand name |
| `model` | `"qwen3:4b"` | Ollama model tag | Local Ollama chat model |
| `theme` | `"paul"` | 10 `VALID_THEMES` keys | Synced across shell, wallpaper, and all Juno v2 windows |
| `think_off` | `true` | boolean | Keeps Ollama `think: false` for fast replies |
| `grain` | `true` | boolean (UI also tracks `auto\|off\|soft\|strong`) | Film grain overlay |
| `ambient` | `true` | boolean (UI tracks `follow\|waves\|aurora\|stars\|rain\|lanterns\|petals\|off`) | Forced off in Celeron Compact |
| `particles_3d_enabled` | `true` | boolean | Forced `false` in Celeron Compact |
| `bg_3d_mode` | `"juno_3d"` | `juno_3d \| custom_shape \| none` | Forced `none` in Celeron Compact |
| `bg_3d_shape` | `"emblem"` | `emblem \| aerogel \| torus \| wordmark` | 3D particle morph target |
| `bg_3d_scale` | `1.0` | float `0.5..2.0` | Particle formation scale |
| `bg_3d_spread` | `1.0` | float `0.5..2.5` | Particle dispersion |
| `bg_3d_opacity` | `0.65` | float `0.15..1.0` | Canvas opacity |
| `bg_3d_force_mode` | `"repel"` | `repel \| attract \| vortex` | Cursor interaction physics |
| `bg_3d_force_radius` | `115` | int `45..190` | Cursor field radius (px) |
| `bg_3d_auto_morph` | `false` | boolean | Cycles all 4 particle shapes |
| `jelly` | `true` | boolean | Disabled/architectural in Juno OS shell (zero bouncy overshoot) |
| `currency` | `"PHP"` | ISO currency code | Accounting ledger default |
| `about_user` | `""` | string | Local companion profile |
| `poem_loop` | `true` | boolean | Landing Poem loop |
| `music_on` | `false` | boolean | Background music toggle |
| `music_shuffle` | `false` | boolean | Music shuffle |
| `music_volume` | `0.35` | float `0.0..1.0` | Music player volume |
| `close_to_tray` | `false` | boolean | Tray minimize option |
| `musescore_exe_path` | `""` | Windows `.exe` allowlist in `music_studio.py` | Loopback-only; Windows-specific in upstream `vendor/juno_v2` |
| `tts_rate` | `1.0` | float `0.6..1.6` | Offline TTS speed |
| `tts_voice` | `""` | string | Local Piper/Kokoro voice id |
| `voice_device` | `"auto"` | `auto \| cuda \| cpu` | Whisper/TTS compute device (added dynamically by `server.py` / `routes.py`) |
| `cross_app_dictation_enabled` | `false` | boolean | Handled via Wayland/niri binding on Juno OS |
| `cross_app_dictation_hotkey` | `"ctrl+alt+space"` | `ctrl+alt+space`, `ctrl+shift+space`, `alt+shift+space`, `ctrl+alt+j`, `ctrl+shift+d` | Global dictation shortcut |

### 4.2 Gallery Sub-Settings (`gallery_settings` JSON in SQLite, `backend/core/gallery.py`)
Stored under `settings.key = "gallery_settings"`, updated (or reset via `reset: true`) via `PATCH /api/gallery/settings`:
- **Atmosphere & Display**: `atmosphere` (`juno_theme | swiss_white | museum_warm | louvre_stone | dark_gallery | match_theme`), `zen_mode` (`false`), `show_samples` (`true`), `sketch_placard_enabled` (`false`, Gallery sub-settings only).
- **Reflections, LOD & Floor**: `raytrace_enabled` (`false`, lazy planar `reflectRT`), `lod_enabled` (`true`, 3-tier `THREE.LOD`), `reflect_strength` (`68`, `0..100`), `marble_roughness` (`18`, `0..100`), `floor_visible` (`true`), `marble_style` (`CARRARA | TRAVERTINE | NERO`).
- **Curatorial Placement & Optics**: `midline_inches` (`57 | 60`), `fabric_strength` (`100`, `0..150`), `base_fov` (`44`, `36..60`), `default_mode` (`ORBIT | PINCH | SOLID | FAN | WARP | MASP | LOUVRE | ORANGERIE | BARNES`), `room_names` (synced with `gallery_rooms`; defaults: `01` `RAUM 01 · KONSTRUKTIVE KUNST`, `02` `RAUM 02 · SKULPTUREN`, `03` `RAUM 03 · MINIMALISMUS`, `04` `RAUM 04 · GRAFIK & TYPOGRAFIE`; `CLOSET` is reserved for zero-3D masonry storage).

### 4.3 Command Panel Settings (`localStorage` key `juno_command_panel_settings_v1`, `frontend/src/lib/commandPanelSettings.ts`)
Dispatches `juno-cmd-settings-changed` on `window` when saved:
- `enabled` (`true`), `panelStyle` (`liquid_waves | empty_glass`), `tileGap` (`4..18`, default `10`), `transitionStyle` (`panes | ease`), `timeFormat` (`12h | 24h`), `batteryWaveMode` (`reactive | static`), `liveWaves` (`true`), `paneTransitions` (`true`), `tileReactions` (`true`), `liquidThemeFlow` (`true`).
- **Juno OS Additions** (persisted in `~/.config/juno/shell.toml` and `~/.config/juno/boot.toml`, configured strictly under `Control Panel -> Settings`):
  - `Settings -> Command Panel`: OS Layout Edition (`full_victus | celeron_compact`), Command Panel Orientation (`original | central | top_center`), Night Light (`wlsunset`).
  - `Settings -> Boot Settings`: Final Landing Boot Theme (10 themes), Owner Display Name, Slingshot Tension (`subtle | snappy | deep`), Wave Energy (`calm | liquid | surge`), Boot Animation Toggle.
  - `Settings -> Appearance`: Native Photo/Video wallpaper configuration.
  - `Settings -> Motion & FX`: Skeleton Loading Draft (`1..3`) and Anticipation Loading Draft (`1..3`).

---

## 5. All 10 Official Juno Themes (`frontend/src/lib/themes.ts`)

Ordered verbatim per `THEME_ORDER`. Note where `docs/Juno_OS_Options_Reference.docx` uses alternate display aliases alongside canonical `vendor/juno_v2` names.

| # | `ThemeKey` | Juno v2 Name | Options Ref Alias | Scheme | `bg` | `panel` | `line` | `ink` | `accent` | `brand` | `grain` | `bgMode` |
| :-: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :-: | :--- |
| 1 | `paul` | Paul's Blue | Paul Deep | `dark` | `#0a1329` | `#0f2342` | `#1a3f6b` | `#e8f0fb` | `#b9d3ee` | `#0b72a8` | `0` | `waves` |
| 2 | `warm` | Warm Hue | Warm Dusk | `dark` | `#151236` | `#221c5a` | `#46399c` | `#fff1de` | `#f8b255` | `#c9453b` | `0` | `aurora` |
| 3 | `golden` | Golden Shadows | Golden Hour | `dark` | `#070a47` | `#10146e` | `#2f35b8` | `#fff0c2` | `#f7ba25` | `#e8a117` | `0` | `waves` |
| 4 | `far` | Far Side | Far Horizon | `dark` | `#12101c` | `#1d1b33` | `#3b3c70` | `#e9e6f5` | `#f2b04e` | `#4a5cc0` | `0.22` | `aurora` |
| 5 | `cool` | Cool Ambient | Cool Ambient | `dark` | `#0e1030` | `#181b4a` | `#353a9c` | `#e9ecff` | `#b6c0ff` | `#5a5fd6` | `0` | `stars` |
| 6 | `sill` | Window Sill | Window Sill | `light` | `#9eb4cc` | `#b6cbe0` | `#486380` | `#102033` | `#0f3f6c` | `#1d5a94` | `0` | `aurora` |
| 7 | `paris` | Raining Paris | Paris Rain | `dark` | `#070c17` | `#13233b` | `#365884` | `#e8f2fc` | `#82ccfc` | `#286aa4` | `0` | `rain` |
| 8 | `mirage` | Sleep Mirage | Mirage Mono | `dark` | `#0b0b0d` | `#17171a` | `#36363d` | `#f0f0ed` | `#e4e4df` | `#d8d8d2` | `0.28` | `stars` |
| 9 | `lantern` | Japanese Lantern | Lantern | `dark` | `#110a06` | `#21150e` | `#593520` | `#f2e3ce` | `#d9883d` | `#a84217` | `0.16` | `lanterns` |
| 10 | `cherry` | Cherry Bough | Cherry Bough | `dark` | `#1a0c13` | `#2d1521` | `#7d3c50` | `#fff0eb` | `#ffba8c` | `#b03d59` | `0.14` | `petals` |

**Extended Theme Tokens (`muted`, `brandInk`, `star`, `glow`, `b1`–`b3`)** — verbatim from `frontend/src/lib/themes.ts`:

| `ThemeKey` | `muted` | `brandInk` | `star` | `glow` | `b1` | `b2` | `b3` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `paul` | `#9fb9d8` | `#ffffff` | `#dbe8f8` | `#0b4c85` | `#0b4c85` | `#0b72a8` | `#1f5f9e` |
| `warm` | `#d6bccb` | `#ffffff` | `#ffd9a6` | `#e8604f` | `#5b45c8` | `#e8604f` | `#f5a02a` |
| `golden` | `#dccb92` | `#16104d` | `#ffe08a` | `#f6a825` | `#241b8b` | `#f6a825` | `#0c1074` |
| `far` | `#aaa7c9` | `#ffffff` | `#d8dbff` | `#9a4f2a` | `#363b66` | `#4a5cc0` | `#c9702e` |
| `cool` | `#aeb4e8` | `#ffffff` | `#d6dcff` | `#5d52cf` | `#2c3f9f` | `#5d52cf` | `#7a62d4` |
| `sill` | `#293d54` | `#ffffff` | `#b89242` | `#bfa778` | `#7fb0df` | `#a9c9ea` | `#e8cfa0` |
| `paris` | `#94afd0` | `#ffffff` | `#f2c572` | `#286aa4` | `#1a4270` | `#286aa4` | `#82ccfc` |
| `mirage` | `#9e9ea6` | `#0b0b0d` | `#ffffff` | `#484850` | `#2b2b30` | `#52525a` | `#888890` |
| `lantern` | `#bfa082` | `#f7ebd9` | `#e6b86a` | `#b8521e` | `#6e2c10` | `#b84c1e` | `#d9883d` |
| `cherry` | `#e0b0b8` | `#fff6f2` | `#ffe0a8` | `#e87464` | `#7d2842` | `#cf5672` | `#ffba8c` |

**Clam & Pearl Emblem Rule**: `JunoLogo.svelte` / `JUNO_logo.svg` (`viewBox="0 0 59.11 61.82"`) defines the authentic upper clam shell, central pearl, and lower clam lip geometry. Per `rules.md`, across Juno OS (taskbar, boot splash, lock screen, Productivity Panel), the emblem stays **locked to Cool Ambient colors (`#5a5fd6` pearl, `#b6c0ff` shell)** regardless of which of the 10 themes is active.

---

## 6. 3D, Canvas, Motion & Audio Engines

All visual/audio engines in `vendor/juno_v2` run in plain TypeScript **outside Svelte `$state` reactivity** and register with `frontend/src/lib/engineScheduler.ts`.

| Engine / File | Technology & Core Specs | Suspension & Celeron Compact Rules |
| :--- | :--- | :--- |
| **3D Clam & Pearl Particle Stage** (`frontend/src/lib/particleEngine.ts`, `#particleStage`) | 2D Canvas 3D-projected particle field using `JUNO_logo.svg` path sampling + radial glow sprites + Gaussian bokeh blur behind `#junoTitleAnchor` on `landing`. Uses `PARTICLE_COUNT = 3600` in upstream `vendor/juno_v2` (OS Full Edition spec targets up to 5,200), ~30 FPS cap (`33ms`), `dpr <= 1.5`, respects `prefers-reduced-motion`. 4 morph shapes (`emblem`, `aerogel`, `torus`, `wordmark`), 3 force modes (`repel`, `attract`, `vortex`, radius `45..190`), cursor parallax, and 6.5s Auto-Morph in `custom_shape` mode. | Automatically paused by `engineScheduler` on `HEAVY_STUDIO_PAGES` (`word`, `slides`, `ledger`, `workspace`, `study`, `gallery`), window blur, and `document.hidden`. Unmounted (`bg_3d_mode = "none"`, `particles_3d_enabled = false`) in Celeron Compact. |
| **Ambient Theme Engine** (`frontend/src/lib/ambientEngine.ts`, `#ambientCanvas`) | Theme-synced ambient loops (`stars`, `rain`, `petals`, `lanterns` on canvas + `data-bg-mode` attribute for CSS `waves` & `aurora` layers), ~30 FPS cap (`33ms`), `dpr <= 1.5`, respects `prefers-reduced-motion`. Also exports `createJellyPhysics`. | Paused on `HEAVY_STUDIO_PAGES`, blur, and hidden state. Disabled completely in Celeron Compact; OS shell disables bouncy `jelly` physics on all editions. |
| **Juno Gallery 3D Museum Engine** (`frontend/src/lib/gallery/GalleryEngine.ts`) | Offline Three.js (`^0.187.0`) WebGL renderer. 4 Museum layouts (`MASP` with 75/100/150/210 cm crystal glass easels + `MASP_PLINTH_H = 0.38` concrete plinths, `LOUVRE`, `ORANGERIE`, `BARNES`) + 5 classic modes (`ORBIT`, `PINCH`, `SOLID`, `FAN`, `WARP`). 3-tier `THREE.LOD` (LOD0 near, LOD1 `8.5m`, LOD2 `18m`), `MAX_UPLOAD_TEX = 2048`, `dpr <= 1.5`, 57"/60" eye-level midline, anchor-outward weight ordering, dynamic 10-theme palette bridge (`deriveGalleryThemePalette`), lazy planar reflection `reflectRT` (allocated only when `raytrace_enabled`, `.dispose()`d when OFF), zero-3D `gallery/GalleryCloset.svelte` (`room === 'CLOSET'`). | Full GPU resource disposal on tab switch/unmount + `pause()`/`resume()` (0% idle GPU). Celeron Compact opens in zero-3D **Closet** mode with planar reflections off. |
| **Juno Slides GPU Morph** (`frontend/src/components/SlidesStudioView.svelte`, `SlideCanvas.svelte`, `slides/SlideStageEnhancer.svelte`) | WAAPI GPU-composited + SVG shape interpolation transition engine (`transition: "morph"`). Matches consecutive-slide elements by `!!` label prefix or `morph_id`/`id` (`matched`, `enter`, `exit` tracks); `SlideCanvas.svelte` provides off-slide pasteboard staging. | Runs only on active Slides window during preview/presentation; background decks suspend animation loops. |
| **Pocket Orchestra & Piano** (`OrchestraEngine.ts`, `ChordSynth.ts`, `TwinkleCanvas.ts`, `SheetMusicEngraver.svelte`) | 8 offline Web Audio instruments (`piano`, `violin`, `viola`, `cello`, `flute`, `clarinet`, `trumpet`, `drums`/Timpani) with 100 ms lookahead (`SCHEDULER_INTERVAL_MS = 25`, `MAX_VOICES_PER_TICK = 64`), `DynamicsCompressorNode`, live MusicXML 4.0 SVG engraving via `opensheetmusicdisplay`, theme-synced floating note pop-out canvas (`TwinkleCanvas`, `dpr <= 1.5`). | Registered with `engineScheduler` audio stoppers and listens to `juno:pause-audio` / `juno:shutdown-audio`; torn down cleanly on blur/exit. |
| **Central Scheduler** (`frontend/src/lib/engineScheduler.ts`) | Single-active-tab focus/visibility/blur coordinator managing RAF engines (`activePages` / `excludePages`), `MediaStream` mic handles (released on tab switch), audio stoppers, dirty-edit flags (`hasUnsavedChanges`), playback flags (`hasActivePlayback`), and `shutdownAll()`. | Direct foundation for Phase 2 multi-window suspension: when a `juno-bridge` window loses focus or hides, `blur`/`visibilitychange` suspends its 3D/canvas loops automatically. |

---

## 7. Linux / Juno OS Portability & `juno-bridge/` Integration Notes

### 7.1 Linux-Safe Writable Path Injection (Zero Writes to `vendor/juno_v2`)
`backend/api/server.py` (`create_app`) already accepts explicit path parameters for every runtime artifact. In Phase 2, `juno-bridge/` imports `create_app` with `PYTHONPATH` pointing to read-only `vendor/juno_v2` and injects Linux XDG / Juno user directories:

| `create_app(...)` Parameter | Upstream Default (`vendor/juno_v2`) | Juno OS Linux Target |
| :--- | :--- | :--- |
| `db_path` | `ROOT_DIR / "data" / "juno.db"` | `~/.local/share/juno/data/juno.db` |
| `dictionary_db_path` | `ROOT_DIR / "data" / "dictionary.db"` | `~/.local/share/juno/data/dictionary.db` |
| `music_dir` | `ROOT_DIR / "music"` | `~/Music/Juno` (seeded read-only from `vendor/juno_v2/music` if empty) |
| `gallery_dir` | `ROOT_DIR / "gallery"` | `~/Juno/Gallery` |
| `media_dir` | `ROOT_DIR / "media"` | `~/.local/share/juno/media` |
| `receipts_dir` | `ROOT_DIR / "receipts"` | `~/.local/share/juno/receipts` |
| `whisper_dir` | `ROOT_DIR / "models" / "whisper"` | `~/.local/share/juno/models/whisper` |
| `tts_dir` | `ROOT_DIR / "models" / "tts"` | `~/.local/share/juno/models/tts` |

### 7.2 Window Bridge Contract (`window.pywebview.api` Shim)
`vendor/juno_v2/frontend/src/lib/api/system.ts` (re-exported via `frontend/src/lib/bridge.ts`) checks `window.pywebview?.api` to detect desktop mode and control frameless windows. `juno-bridge/` must expose a compatible Tauri/WebKitGTK preload shim implementing:
- `get_window_state()`, `minimize()`, `toggle_maximize()`, `set_title(title)`, `close()`, `quit_app()`, `set_close_to_tray(enabled)`, `hide_to_tray()`.
- `configure_cross_app_dictation(enabled, hotkey)` & `paste_to_previous_window(text)` (routed via Wayland clipboard `wl-copy` / `niri` bindings rather than Win32 `ctypes`).
- Dispatching `window.dispatchEvent(new CustomEvent('juno:navigate-studio', { detail: { page } }))` on window load so each frameless OS window opens straight to its assigned Juno v2 studio while sharing the single local FastAPI daemon.

### 7.3 Platform Compatibility Audit Summary
- **Already Linux-ready in `vendor/juno_v2`**: `db.py`, `documents.py`, `decks.py`, `gallery.py`, `ledger*.py`, `study.py`, `songs.py`, `grammar*.py`, `dictionary.py`, `translator/*`, `ollama.py`, `voice.py`, `tts.py`, `system_fonts.py` (uses `fc-list : family` + `/usr/share/fonts` on Linux).
- **Windows-only code in `vendor/juno_v2` (bypassed on Juno OS)**:
  - `app_desktop.py`: Win32 `ctypes.windll` clipboard/hotkey/AppUserModelID + `pywebview` WebView2 + `pystray` -> replaced entirely by `juno-bridge/` + `shell-rust/` + Wayland D-Bus notifications.
  - `backend/core/music_studio.py` (`validate_musescore_exe_path`): restricts external MuseScore CLI rendering to `.exe` filenames. Core Juno Piano features (8-instrument Web Audio Pocket Orchestra, MusicXML 4.0 export, live SVG sheet engraving via OSMD, `.wav` export) are 100% cross-platform and unaffected on Linux.
