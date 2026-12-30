"""Unit tests for Phase 3 `juno-bridge/` (runnable offline without GTK/WebKit)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import sys
import tempfile
import unittest

BRIDGE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BRIDGE_ROOT.parent
if str(BRIDGE_ROOT) not in sys.path:
    sys.path.insert(0, str(BRIDGE_ROOT))

from daemon.config import (  # noqa: E402
    VALID_THEMES,
    compute_effective_edition,
    hardware_profile_settings_patch,
    load_bridge_config,
    read_shell_settings,
    sync_theme_to_shell_toml,
    validate_loopback_host,
)
from daemon.juno_bridge_daemon import (  # noqa: E402
    DEFAULT_LIMIT_CONCURRENCY,
    DEFAULT_MAX_REQUEST_BODY_BYTES,
    DEFAULT_TIMEOUT_GRACEFUL_SHUTDOWN,
    DEFAULT_TIMEOUT_KEEP_ALIVE,
    RequestBodySizeLimitMiddleware,
    attach_runtime_state_lifespan,
    build_uvicorn_config_kwargs,
    register_bridge_status_route,
    write_runtime_state,
)
from wrapper.juno_app import (  # noqa: E402
    APP_VIEWS,
    CLAM_PEARL_SVG_PATH,
    build_preload_script,
    build_window_css,
)


class TestBridgeConfigAndSecurity(unittest.TestCase):
    def test_loads_bridge_schema_with_strict_loopback_and_xdg_paths(self) -> None:
        cfg = load_bridge_config(
            repo_root=REPO_ROOT,
            bridge_config_path=BRIDGE_ROOT / "schemas" / "bridge.toml",
        )
        self.assertEqual(cfg.host, "127.0.0.1")
        self.assertFalse(cfg.allow_lan)
        self.assertTrue(cfg.suspend_3d_on_blur)
        self.assertTrue(cfg.suspend_3d_on_hidden)
        self.assertTrue(str(cfg.xdg_paths.db_path).endswith("juno.db"))
        # Must never point DB inside read-only vendor/juno_v2
        self.assertNotIn("vendor", cfg.xdg_paths.db_path.parts)
        self.assertNotIn("vendor", cfg.xdg_paths.gallery_dir.parts)

    def test_rejects_non_loopback_host_when_allow_lan_false(self) -> None:
        self.assertEqual(validate_loopback_host("127.0.0.1", allow_lan=False), "127.0.0.1")
        self.assertEqual(validate_loopback_host("localhost", allow_lan=False), "localhost")
        with self.assertRaises(ValueError):
            validate_loopback_host("0.0.0.0", allow_lan=False)
        with self.assertRaises(ValueError):
            validate_loopback_host("192.168.1.50", allow_lan=False)

    def test_hardware_profile_edition_and_3d_engine_discipline(self) -> None:
        # HP Victus Full -> 3D enabled
        self.assertEqual(compute_effective_edition("full_victus", "auto"), "full_victus")
        core_full, _ = hardware_profile_settings_patch("full_victus")
        self.assertTrue(core_full["particles_3d_enabled"])
        self.assertEqual(core_full["bg_3d_mode"], "juno_3d")
        self.assertFalse(core_full["jelly"])

        # Bare-metal Celeron -> always compact, 3D disabled, Gallery Closet default
        self.assertEqual(compute_effective_edition("celeron_compact", "full_victus"), "celeron_compact")
        core_c, gal_c = hardware_profile_settings_patch("celeron_compact")
        self.assertFalse(core_c["particles_3d_enabled"])
        self.assertEqual(core_c["bg_3d_mode"], "none")
        self.assertFalse(core_c["ambient"])
        self.assertFalse(gal_c["raytrace_enabled"])
        self.assertEqual(gal_c["default_mode"], "CLOSET")

        # VirtualBox -> safe compact by default, allows explicit full_victus preview
        self.assertEqual(compute_effective_edition("virtualbox", "auto"), "celeron_compact")
        self.assertEqual(compute_effective_edition("virtualbox", "full_victus"), "full_victus")

    def test_bidirectional_theme_sync_preserves_comments_and_sections(self) -> None:
        self.assertEqual(len(VALID_THEMES), 10)
        with tempfile.TemporaryDirectory() as tmp:
            shell_toml = Path(tmp) / "shell.toml"
            shell_toml.write_text(
                '# Keep comment\n[edition]\nactive = "full_victus"\n\n[appearance]\ntheme = "cool"\nfilm_grain = "auto"\n',
                encoding="utf-8",
            )
            ok = sync_theme_to_shell_toml("cherry", shell_toml, notify_shell=False)
            self.assertTrue(ok)
            updated = shell_toml.read_text(encoding="utf-8")
            self.assertIn("# Keep comment", updated)
            self.assertIn('film_grain = "auto"', updated)
            theme, ed = read_shell_settings(shell_toml)
            self.assertEqual(theme, "cherry")
            self.assertEqual(ed, "full_victus")
            # Invalid theme rejected
            self.assertFalse(sync_theme_to_shell_toml("invalid_theme", shell_toml, notify_shell=False))


class TestWrapperSpecsAndAssets(unittest.TestCase):
    def test_required_views_present_and_preload_substitutes_cleanly(self) -> None:
        for view in ("chat", "word", "slides", "gallery", "piano", "settings"):
            self.assertIn(view, APP_VIEWS)
            js = build_preload_script(APP_VIEWS[view], is_compact=True)
            self.assertIn("window.pywebview", js)
            self.assertIn("juno:navigate-studio", js)
            self.assertIn("__junoSetWindowActive", js)
            self.assertIn("header.pc-titlebar { padding-right: 104px !important; }", js)
            self.assertNotIn("__JUNO_INITIAL_PAGE__", js)
        for spec in APP_VIEWS.values():
            self.assertLessEqual(spec.width, 1180, f"{spec.view_id} width exceeds 1180")
            self.assertLessEqual(spec.height, 690, f"{spec.view_id} height exceeds 690")

    def test_real_clam_pearl_svg_and_monochrome_css(self) -> None:
        self.assertTrue(CLAM_PEARL_SVG_PATH.is_file())
        svg = CLAM_PEARL_SVG_PATH.read_text(encoding="utf-8")
        self.assertIn('viewBox="0 0 59.11 61.82"', svg)
        self.assertIn("#5a5fd6", svg)
        self.assertIn("#b6c0ff", svg)
        self.assertEqual(svg.count("<path"), 5)

        css = build_window_css("cool")
        self.assertIn("0.8px solid", css)
        self.assertIn(".juno-win-btn", css)
        self.assertIn(".juno-drag-strip", css)
        self.assertIn("min-width: 320px;", css)
        self.assertIn("min-height: 24px;", css)
        self.assertNotIn(".juno-app-header", css)
        app_py = (BRIDGE_ROOT / "wrapper" / "juno_app.py").read_text(encoding="utf-8")
        self.assertIn("GLib.timeout_add(1500, _watch_shell_theme)", app_py)
        self.assertIn('os.environ.setdefault("GTK_A11Y", "none")', app_py)
        self.assertIn('os.environ.setdefault("GSK_RENDERER", "ngl")', app_py)
        self.assertIn("minimize-window", app_py)
        self.assertIn("toggle-maximize", app_py)
        self.assertIn("KEY_F11", app_py)

    def test_bridge_status_route_precedes_spa_catchall(self) -> None:
        class _FakeRoute:
            def __init__(self, path: str, endpoint: object) -> None:
                self.path = path
                self.endpoint = endpoint

        class _FakeRouter:
            def __init__(self) -> None:
                self.routes = [
                    _FakeRoute("/api/health", lambda: {"ok": True}),
                    _FakeRoute("/{full_path:path}", lambda full_path="": "SPA"),
                ]

        class _FakeApp:
            def __init__(self) -> None:
                self.router = _FakeRouter()

            def add_api_route(self, path: str, endpoint: object, methods: list[str] | None = None) -> None:
                self.router.routes.append(_FakeRoute(path, endpoint))

        fake_app = _FakeApp()
        register_bridge_status_route(fake_app, lambda: {"ok": True, "bridge": True})
        paths = [r.path for r in fake_app.router.routes]
        self.assertEqual(paths[0], "/api/bridge/status")
        self.assertLess(paths.index("/api/bridge/status"), paths.index("/{full_path:path}"))

        # If FastAPI + TestClient are installed in this Python environment, also test live HTTP dispatch
        try:
            from fastapi import FastAPI  # type: ignore[import-not-found]
            from fastapi.testclient import TestClient  # type: ignore[import-not-found]
        except Exception:
            return

        real_app = FastAPI()

        @real_app.get("/{full_path:path}")
        def spa_catchall(full_path: str) -> dict[str, str]:
            return {"spa": full_path}

        register_bridge_status_route(real_app, lambda: {"ok": True, "source": "bridge"})
        client = TestClient(real_app)
        resp = client.get("/api/bridge/status")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"ok": True, "source": "bridge"})


class TestBridgeDaemonLimitsAndLifespan(unittest.TestCase):
    def test_uvicorn_bounded_limits_and_graceful_drain_config(self) -> None:
        self.assertEqual(DEFAULT_LIMIT_CONCURRENCY, 64)
        self.assertEqual(DEFAULT_TIMEOUT_KEEP_ALIVE, 5)
        self.assertEqual(DEFAULT_TIMEOUT_GRACEFUL_SHUTDOWN, 5)
        self.assertEqual(DEFAULT_MAX_REQUEST_BODY_BYTES, 32 * 1024 * 1024)

        kwargs = build_uvicorn_config_kwargs("127.0.0.1", 8000)
        self.assertEqual(kwargs["host"], "127.0.0.1")
        self.assertEqual(kwargs["port"], 8000)
        self.assertEqual(kwargs["limit_concurrency"], 64)
        self.assertEqual(kwargs["timeout_keep_alive"], 5)
        self.assertEqual(kwargs["timeout_graceful_shutdown"], 5)

        daemon_src = (BRIDGE_ROOT / "daemon" / "juno_bridge_daemon.py").read_text(encoding="utf-8")
        self.assertNotIn("signal.signal(signal.SIGTERM", daemon_src)
        self.assertIn("uvicorn.Config(app, **uvicorn_kwargs)", daemon_src)
        self.assertIn("uvicorn.Server(config)", daemon_src)
        self.assertIn("attach_runtime_state_lifespan(", daemon_src)
        self.assertIn("install_body_size_limit_middleware(", daemon_src)

    def test_request_body_size_limit_middleware_enforces_header_and_stream_caps(self) -> None:
        inner_calls: list[bytes] = []

        async def _inner_app(scope: dict, receive: object, send: object) -> None:
            chunks: list[bytes] = []
            while True:
                msg = await receive()  # type: ignore[misc]
                if msg.get("type") == "http.request":
                    chunks.append(msg.get("body") or b"")
                    if not msg.get("more_body", False):
                        break
            payload = b"".join(chunks)
            inner_calls.append(payload)
            body = json.dumps({"ok": True, "size": len(payload)}).encode("utf-8")
            await send({"type": "http.response.start", "status": 200, "headers": []})  # type: ignore[misc]
            await send({"type": "http.response.body", "body": body, "more_body": False})  # type: ignore[misc]

        mw = RequestBodySizeLimitMiddleware(_inner_app, max_body_bytes=1024)

        async def _invoke(headers: list[tuple[bytes, bytes]], chunks: list[bytes]) -> tuple[int, dict]:
            sent: list[dict] = []
            queue = [
                {
                    "type": "http.request",
                    "body": chunk,
                    "more_body": idx < len(chunks) - 1,
                }
                for idx, chunk in enumerate(chunks)
            ]

            async def _receive() -> dict:
                if queue:
                    return queue.pop(0)
                return {"type": "http.request", "body": b"", "more_body": False}

            async def _send(msg: dict) -> None:
                sent.append(msg)

            await mw({"type": "http", "headers": headers}, _receive, _send)
            status = next(m["status"] for m in sent if m["type"] == "http.response.start")
            raw_body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
            return status, json.loads(raw_body.decode("utf-8"))

        # 1) Small request passes cleanly
        st_ok, body_ok = asyncio.run(_invoke([(b"content-length", b"5")], [b"hello"]))
        self.assertEqual(st_ok, 200)
        self.assertEqual(body_ok, {"ok": True, "size": 5})
        self.assertEqual(inner_calls, [b"hello"])

        # 2) Oversized Content-Length rejected upfront without calling inner app
        st_hdr, body_hdr = asyncio.run(_invoke([(b"content-length", b"2048")], [b"x" * 2048]))
        self.assertEqual(st_hdr, 413)
        self.assertFalse(body_hdr["ok"])
        self.assertEqual(len(inner_calls), 1)

        # 3) Chunked stream without Content-Length exceeding 1024 bytes aborted with 413
        st_stream, body_stream = asyncio.run(_invoke([], [b"a" * 600, b"b" * 600]))
        self.assertEqual(st_stream, 413)
        self.assertFalse(body_stream["ok"])
        self.assertEqual(len(inner_calls), 1)

    def test_lifespan_retains_runtime_state_during_drain_and_cleans_up_on_shutdown(self) -> None:
        events: list[str] = []

        class _Router:
            def __init__(self) -> None:
                @asynccontextmanager
                async def _orig_lifespan(_app: object):
                    events.append("inner_enter")
                    try:
                        yield {"db": "ready"}
                    finally:
                        events.append("inner_exit")

                self.lifespan_context = _orig_lifespan

        class _App:
            def __init__(self) -> None:
                self.router = _Router()

        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "bridge-runtime.json"
            write_runtime_state(state_file, {"pid": 4242, "port": 8000})
            self.assertTrue(state_file.is_file())

            fake_app = _App()
            attach_runtime_state_lifespan(fake_app, state_file, {"pid": 4242, "port": 8000})

            async def _run_lifespan() -> None:
                async with fake_app.router.lifespan_context(fake_app) as state:
                    self.assertEqual(state, {"db": "ready"})
                    # State file stays intact while active HTTP requests finish draining
                    self.assertTrue(state_file.is_file())
                    events.append("draining_requests")

            asyncio.run(_run_lifespan())
            self.assertEqual(events, ["inner_enter", "draining_requests", "inner_exit"])
            self.assertFalse(state_file.exists())


if __name__ == "__main__":
    unittest.main()
