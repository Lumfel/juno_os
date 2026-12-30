"""Offline unit tests for Background Personalization (`host/background.py`, GTK4 FileDialog guard, UI)."""

from __future__ import annotations

import os
from pathlib import Path
import random
import stat
import sys
import tempfile
import unittest

UI_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = UI_ROOT / "web"
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.background import (  # noqa: E402
    FIT_MODE_CSS,
    JUNO_SOLID_SWATCHES,
    MAX_RECENT_IMAGES,
    SLIDESHOW_INTERVAL_SECONDS,
    advance_slideshow,
    apply_background_patch,
    background_to_frontend,
    get_fit_css,
    list_slideshow_images,
    load_background_config,
    normalize_hex_color,
    record_recent_image,
    save_background_config,
)


class TestBackgroundPersistenceAndFitModes(unittest.TestCase):
    def test_background_json_round_trip_and_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bg_json = Path(tmp) / "background.json"
            img = Path(tmp) / "sunset.jpg"
            img.write_bytes(b"\xff\xd8\xff\xd9")

            # Absent file loads clean Juno Dynamic defaults
            d0 = load_background_config(bg_json)
            self.assertEqual(d0["mode"], "dynamic")
            self.assertEqual(d0["fit"], "fill")
            self.assertEqual(d0["recent_images"], [])

            patched = apply_background_patch(
                d0,
                {
                    "mode": "picture",
                    "picturePath": str(img),
                    "fit": "fit",
                    "solidColor": "#0f2342",
                    "slideshowInterval": "30m",
                    "slideshowShuffle": True,
                },
            )
            save_background_config(patched, bg_json)
            self.assertTrue(bg_json.is_file())
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(bg_json.stat().st_mode), 0o600)

            reloaded = load_background_config(bg_json)
            self.assertEqual(reloaded["mode"], "picture")
            self.assertEqual(reloaded["fit"], "fit")
            self.assertEqual(reloaded["solid_color"], "#0f2342")
            self.assertEqual(reloaded["slideshow_interval"], "30m")
            self.assertTrue(reloaded["slideshow_shuffle"])
            self.assertEqual(len(reloaded["recent_images"]), 1)

            fe = background_to_frontend(reloaded)
            self.assertEqual(fe["mode"], "picture")
            self.assertEqual(fe["fitCss"]["backgroundSize"], "contain")
            self.assertTrue(fe["activeImageUrl"].startswith("file://"))
            self.assertEqual(len(fe["recentImages"]), 1)

    def test_recent_images_dedup_five_item_cap_and_missing_file_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            files = []
            for i in range(7):
                p = Path(tmp) / f"wall_{i}.png"
                p.write_bytes(b"\x89PNG\r\n\x1a\n")
                files.append(str(p.resolve()))

            recent: list[str] = []
            for p in files:
                recent = record_recent_image(recent, p)
            # Capped at 5 newest-first
            self.assertEqual(len(recent), MAX_RECENT_IMAGES)
            self.assertEqual(recent[0], files[6])
            self.assertEqual(recent[-1], files[2])

            # Re-selecting an existing item promotes it to index 0 without creating duplicates
            recent = record_recent_image(recent, files[3])
            self.assertEqual(len(recent), MAX_RECENT_IMAGES)
            self.assertEqual(recent[0], files[3])
            self.assertEqual(len(set(recent)), MAX_RECENT_IMAGES)

            # Delete one recent file -> frontend skips it gracefully without error
            Path(files[4]).unlink()
            cfg = {"mode": "picture", "picture_path": files[3], "recent_images": recent}
            fe = background_to_frontend(cfg)
            returned_paths = [x["path"] for x in fe["recentImages"]]
            self.assertNotIn(files[4], returned_paths)
            self.assertEqual(len(returned_paths), 4)
            self.assertEqual(returned_paths[0], files[3])

    def test_fit_mode_css_mapping_and_solid_color_swatches(self) -> None:
        self.assertEqual(set(FIT_MODE_CSS.keys()), {"fill", "fit", "stretch", "tile", "center"})
        self.assertEqual(get_fit_css("fill")["backgroundSize"], "cover")
        self.assertEqual(get_fit_css("fill")["backgroundRepeat"], "no-repeat")
        self.assertEqual(get_fit_css("fit")["backgroundSize"], "contain")
        self.assertEqual(get_fit_css("stretch")["backgroundSize"], "100% 100%")
        self.assertEqual(get_fit_css("tile")["backgroundRepeat"], "repeat")
        self.assertEqual(get_fit_css("tile")["backgroundSize"], "auto")
        self.assertEqual(get_fit_css("center")["backgroundSize"], "auto")
        self.assertEqual(get_fit_css("center")["backgroundRepeat"], "no-repeat")
        self.assertEqual(get_fit_css("unknown")["backgroundSize"], "cover")

        self.assertEqual(len(JUNO_SOLID_SWATCHES), 10)
        self.assertEqual(normalize_hex_color("AABBCC"), "#aabbcc")
        self.assertEqual(normalize_hex_color("#5A5FD6"), "#5a5fd6")
        self.assertEqual(normalize_hex_color("not-a-color", "#181b4a"), "#181b4a")


class TestSlideshowRotationAndUIWiring(unittest.TestCase):
    def test_slideshow_filters_images_and_rotates_sequentially_and_shuffled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            # Mix valid image types and non-image files
            (folder / "01_alpha.png").write_bytes(b"png")
            (folder / "02_beta.jpg").write_bytes(b"jpg")
            (folder / "03_gamma.webp").write_bytes(b"webp")
            (folder / "notes.txt").write_text("ignore me\n", encoding="utf-8")
            (folder / "sub").mkdir()

            imgs = list_slideshow_images(str(folder))
            self.assertEqual([Path(p).name for p in imgs], ["01_alpha.png", "02_beta.jpg", "03_gamma.webp"])

            # Verify interval constants
            self.assertEqual(
                SLIDESHOW_INTERVAL_SECONDS,
                {"5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "daily": 86400},
            )

            # Sequential rotation with interval gating
            cfg = apply_background_patch(
                {},
                {
                    "mode": "slideshow",
                    "slideshowFolder": str(folder),
                    "slideshowInterval": "5m",
                    "slideshowShuffle": False,
                },
                now_ts=1000.0,
            )
            self.assertEqual(Path(cfg["slideshow_current"]).name, "01_alpha.png")

            # Before 300s elapsed -> no rotation
            cfg2, ch2 = advance_slideshow(cfg, now_ts=1200.0)
            self.assertFalse(ch2)
            self.assertEqual(Path(cfg2["slideshow_current"]).name, "01_alpha.png")

            # At +300s -> advances sequentially to 02_beta.jpg -> 03_gamma.webp -> wraps to 01_alpha.png
            cfg3, ch3 = advance_slideshow(cfg2, now_ts=1305.0)
            self.assertTrue(ch3)
            self.assertEqual(Path(cfg3["slideshow_current"]).name, "02_beta.jpg")

            cfg4, ch4 = advance_slideshow(cfg3, force=True, now_ts=1310.0)
            self.assertTrue(ch4)
            self.assertEqual(Path(cfg4["slideshow_current"]).name, "03_gamma.webp")

            cfg5, ch5 = advance_slideshow(cfg4, force=True, now_ts=1315.0)
            self.assertTrue(ch5)
            self.assertEqual(Path(cfg5["slideshow_current"]).name, "01_alpha.png")

            # Shuffle mode never picks the exact same frame back-to-back when > 1 image exists
            cfg5["slideshow_shuffle"] = True
            rng = random.Random(7)
            prev = cfg5["slideshow_current"]
            for step in range(10):
                cfg5, ch = advance_slideshow(cfg5, rng=rng, force=True, now_ts=2000.0 + step)
                self.assertTrue(ch)
                self.assertNotEqual(cfg5["slideshow_current"], prev)
                prev = cfg5["slideshow_current"]

    def test_ui_uses_in_dom_dropdowns_mini_preview_and_file_dialog_blur_guard(self) -> None:
        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        for tok in (
            'id="bgLivePreview"',
            "bg-preview-win",
            "Personalize your background",
            "selBgMode",
            "selBgFit",
            "selSlideInterval",
            "Juno Dynamic",
            "Solid color",
            "Slideshow",
            "Browse photos",
            "Browse folder",
            "Choose a fit for your desktop image",
            "Recent images",
            "browseBackgroundPhoto",
            "browseBackgroundFolder",
        ):
            self.assertIn(tok, cp, f"Missing Background Personalization token: {tok}")

        # Must never use native <select> in Settings (Wayland focus-loss protection)
        start = cp.index("function renderSettingsTab()")
        end = cp.index("function renderTakeover()")
        settings_fn = cp[start:end]
        self.assertNotIn("<select", settings_fn)
        self.assertNotIn("pill-btn", settings_fn)

        shell_py = (UI_ROOT / "host" / "juno_shell_ui.py").read_text(encoding="utf-8")
        self.assertIn("modal_dialog_open", shell_py)
        self.assertIn("Gtk.FileDialog", shell_py)
        self.assertIn("select_folder_finish", shell_py)
        self.assertIn("open_finish", shell_py)
        self.assertIn("poll_slideshow", shell_py)

    def test_resolve_valid_image_path_enforces_regular_file_and_extension_without_blocking_mounts(self) -> None:
        from unittest import mock
        from host import background
        from host.background import (
            is_valid_image_file,
            path_to_file_url,
            resolve_valid_image_path,
        )

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # External-drive style mount directory + user folder both work for regular image files
            ext_mount = base / "media" / "usb_hdd" / "Wallpapers"
            ext_mount.mkdir(parents=True)
            valid_webp = ext_mount / "ocean.webp"
            valid_webp.write_bytes(b"RIFFxxxxWEBP")

            resolved = resolve_valid_image_path(str(valid_webp))
            self.assertEqual(resolved, valid_webp.resolve())
            self.assertTrue(is_valid_image_file(str(valid_webp)))
            self.assertTrue(path_to_file_url(str(valid_webp)).startswith("file://"))

            # 1. Directory named with `.png` suffix MUST be rejected
            dir_png = base / "folder.png"
            dir_png.mkdir()
            self.assertIsNone(resolve_valid_image_path(str(dir_png)))
            self.assertFalse(is_valid_image_file(str(dir_png)))
            self.assertEqual(path_to_file_url(str(dir_png)), "")

            # 2. Regular file with disallowed extension (`.txt`, `.svg`, `.html`) MUST be rejected
            secret_txt = base / "secret.txt"
            secret_txt.write_text("not an image\n", encoding="utf-8")
            bad_svg = base / "vector.svg"
            bad_svg.write_text("<svg></svg>\n", encoding="utf-8")
            self.assertIsNone(resolve_valid_image_path(str(secret_txt)))
            self.assertIsNone(resolve_valid_image_path(str(bad_svg)))

            # 3. `apply_background_patch` ignores invalid paths while accepting valid regular image files
            cfg0 = apply_background_patch({}, {"mode": "picture", "picturePath": str(valid_webp)})
            self.assertEqual(cfg0["picture_path"], str(valid_webp.resolve()))
            cfg1 = apply_background_patch(cfg0, {"mode": "picture", "picturePath": str(secret_txt)})
            self.assertEqual(cfg1["picture_path"], str(valid_webp.resolve()))
            self.assertNotIn(str(secret_txt.resolve()), cfg1["recent_images"])

            # 4. Symlink named `trick.png -> secret.txt` MUST be rejected because resolved target is `.txt`
            trick_link = base / "trick.png"
            symlink_created = False
            try:
                trick_link.symlink_to(secret_txt)
                symlink_created = True
            except OSError:
                pass
            if symlink_created:
                self.assertIsNone(resolve_valid_image_path(str(trick_link)))
                self.assertEqual(path_to_file_url(str(trick_link)), "")

            # 5. Non-regular FIFO / character device with `.png` suffix MUST be rejected (`stat.S_ISREG`)
            fifo_stat = os.stat_result((stat.S_IFIFO | 0o600, 1, 1, 1, 1000, 1000, 0, 0, 0, 0))
            with mock.patch.object(background.os, "stat", return_value=fifo_stat):
                self.assertIsNone(resolve_valid_image_path(str(valid_webp)))
                self.assertEqual(path_to_file_url(str(valid_webp)), "")


if __name__ == "__main__":
    unittest.main()
