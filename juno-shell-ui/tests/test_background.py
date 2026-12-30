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
            # Mix valid image types (including animated .gif) and non-image files
            (folder / "01_alpha.png").write_bytes(b"png")
            (folder / "02_beta.jpg").write_bytes(b"jpg")
            (folder / "03_gamma.webp").write_bytes(b"webp")
            (folder / "04_delta.gif").write_bytes(b"GIF89a")
            (folder / "notes.txt").write_text("ignore me\n", encoding="utf-8")
            (folder / "sub").mkdir()

            imgs = list_slideshow_images(str(folder))
            self.assertEqual(
                [Path(p).name for p in imgs],
                ["01_alpha.png", "02_beta.jpg", "03_gamma.webp", "04_delta.gif"],
            )

            # Verify interval constants (including 30s quick rotation option)
            self.assertEqual(
                SLIDESHOW_INTERVAL_SECONDS,
                {"30s": 30, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "daily": 86400},
            )

            # Sequential rotation with interval gating (30s interval)
            cfg = apply_background_patch(
                {},
                {
                    "mode": "slideshow",
                    "slideshowFolder": str(folder),
                    "slideshowInterval": "30s",
                    "slideshowShuffle": False,
                },
                now_ts=1000.0,
            )
            self.assertEqual(Path(cfg["slideshow_current"]).name, "01_alpha.png")

            # Before 30s elapsed -> no rotation
            cfg2, ch2 = advance_slideshow(cfg, now_ts=1018.0)
            self.assertFalse(ch2)
            self.assertEqual(Path(cfg2["slideshow_current"]).name, "01_alpha.png")

            # At +30s -> advances sequentially across all 4 images (including .gif) and wraps
            cfg3, ch3 = advance_slideshow(cfg2, now_ts=1031.0)
            self.assertTrue(ch3)
            self.assertEqual(Path(cfg3["slideshow_current"]).name, "02_beta.jpg")

            cfg4, ch4 = advance_slideshow(cfg3, force=True, now_ts=1035.0)
            self.assertTrue(ch4)
            self.assertEqual(Path(cfg4["slideshow_current"]).name, "03_gamma.webp")

            cfg4b, ch4b = advance_slideshow(cfg4, force=True, now_ts=1040.0)
            self.assertTrue(ch4b)
            self.assertEqual(Path(cfg4b["slideshow_current"]).name, "04_delta.gif")

            cfg5, ch5 = advance_slideshow(cfg4b, force=True, now_ts=1045.0)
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
            '<span class="set-row-title">Background</span>',
            "selBgMode",
            "selBgFit",
            "selSlideInterval",
            "Juno Dynamic",
            "Solid color",
            "Slideshow",
            "Browse photos",
            "Browse folder",
            '<span class="set-row-title">Fit</span>',
            "Recent images",
            'id="mediaPickerModal"',
            "listMediaDir",
            "selectMediaPath",
            "openMediaPicker('image'",
            "openMediaPicker('video'",
            "openMediaPicker('folder'",
            "btnSlideNext",
            "'30s'",
        ):
            self.assertIn(tok, cp, f"Missing Background Personalization token: {tok}")

        # Verify clean consolidation: Panel tab houses ONLY Panel Orientation, Dock Edge, and Glass (zero Wallpaper duplicates)
        panel_start = cp.index("} else if (ui.settingsTab === 'panel') {")
        themes_start = cp.index("} else if (ui.settingsTab === 'themes') {")
        panel_tab_src = cp[panel_start:themes_start]
        self.assertIn("Panel Orientation", panel_tab_src)
        self.assertIn("Dock Edge", panel_tab_src)
        self.assertIn('class="set-sec-head">Glass</div>', panel_tab_src)
        self.assertNotIn("Wallpaper Mode", panel_tab_src)
        self.assertNotIn("Background Personalization", panel_tab_src)
        self.assertNotIn("inpPhotoPath", panel_tab_src)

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

    def test_browse_photos_and_folder_e2e_juno_media_scheme_and_recent_thumbnails(self) -> None:
        from host.background import (
            JUNO_MEDIA_SCHEME,
            apply_picked_background_path,
            resolve_juno_media_uri,
        )

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home" / "lumineye"
            pics_dir = fake_home / "Pictures"
            pics_dir.mkdir(parents=True)
            bg_json = fake_home / ".config" / "juno" / "background.json"

            # Create 6 valid ~/Pictures images to exercise Browse photos + 5-item Recent Images cap
            created_photos: list[Path] = []
            for idx in range(6):
                ext = ".jpg" if idx % 2 == 0 else ".png"
                p = pics_dir / f"vacation_{idx}{ext}"
                p.write_bytes(b"\xff\xd8\xff\xd9" if ext == ".jpg" else b"\x89PNG\r\n\x1a\n")
                created_photos.append(p)

            state = load_background_config(bg_json)
            for p in created_photos:
                ok, state, err = apply_picked_background_path(
                    state, "photo", str(p), bg_json_path=bg_json
                )
                self.assertTrue(ok, msg=err)
                self.assertEqual(err, "")

            # Persisted to background.json cleanly
            reloaded = load_background_config(bg_json)
            self.assertEqual(reloaded["mode"], "picture")
            self.assertEqual(reloaded["picture_path"], str(created_photos[-1].resolve()))
            self.assertEqual(len(reloaded["recent_images"]), MAX_RECENT_IMAGES)

            # Frontend payload emits non-empty CORS-safe `juno-media://wallpaper/...` URLs
            fe_media = background_to_frontend(reloaded, uri_scheme=JUNO_MEDIA_SCHEME)
            self.assertTrue(
                fe_media["activeImageUrl"].startswith("juno-media://wallpaper/"),
                fe_media["activeImageUrl"],
            )
            self.assertIn("?m=", fe_media["activeImageUrl"])
            self.assertEqual(len(fe_media["recentImages"]), MAX_RECENT_IMAGES)
            self.assertEqual(
                fe_media["recentImages"][0]["path"],
                str(created_photos[5].resolve()),
            )
            self.assertTrue(
                fe_media["recentImages"][0]["url"].startswith("juno-media://wallpaper/")
            )

            # `resolve_juno_media_uri` resolves activeImageUrl back to exact file + MIME type
            resolved = resolve_juno_media_uri(fe_media["activeImageUrl"])
            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved[0], created_photos[5].resolve())
            self.assertEqual(resolved[1], "image/png")

            # Also resolves JPEG MIME accurately
            fe_jpg = background_to_frontend(
                apply_background_patch(reloaded, {"mode": "picture", "picturePath": str(created_photos[4])}),
                uri_scheme=JUNO_MEDIA_SCHEME,
            )
            res_jpg = resolve_juno_media_uri(fe_jpg["activeImageUrl"])
            self.assertIsNotNone(res_jpg)
            assert res_jpg is not None
            self.assertEqual(res_jpg[0], created_photos[4].resolve())
            self.assertEqual(res_jpg[1], "image/jpeg")

            # Security check: non-image or wrong-host URIs are rejected by `resolve_juno_media_uri`
            secret_file = fake_home / "secret.txt"
            secret_file.write_text("top-secret", encoding="utf-8")
            secret_posix = secret_file.as_posix()
            if not secret_posix.startswith("/"):
                secret_posix = "/" + secret_posix
            first_posix = created_photos[0].as_posix()
            if not first_posix.startswith("/"):
                first_posix = "/" + first_posix
            self.assertIsNone(
                resolve_juno_media_uri(f"juno-media://wallpaper{secret_posix}")
            )
            self.assertIsNone(
                resolve_juno_media_uri(f"juno-media://otherhost{first_posix}")
            )
            self.assertIsNone(
                resolve_juno_media_uri(created_photos[0].resolve().as_uri())
            )

            # Verify all 5 Fit modes (`fill`, `fit`, `stretch`, `tile`, `center`) + `solid` + `slideshow` live payloads
            expected_sizes = {
                "fill": ("cover", "no-repeat"),
                "fit": ("contain", "no-repeat"),
                "stretch": ("100% 100%", "no-repeat"),
                "tile": ("auto", "repeat"),
                "center": ("auto", "no-repeat"),
            }
            for fit_key, (exp_size, exp_rep) in expected_sizes.items():
                fit_cfg = apply_background_patch(reloaded, {"fit": fit_key})
                fit_fe = background_to_frontend(fit_cfg, uri_scheme=JUNO_MEDIA_SCHEME)
                self.assertEqual(fit_fe["fit"], fit_key)
                self.assertEqual(fit_fe["fitCss"]["backgroundSize"], exp_size)
                self.assertEqual(fit_fe["fitCss"]["backgroundRepeat"], exp_rep)
                self.assertTrue(fit_fe["activeImageUrl"].startswith("juno-media://wallpaper/"))

            solid_cfg = apply_background_patch(reloaded, {"mode": "solid", "solidColor": "#1e3a5f"})
            solid_fe = background_to_frontend(solid_cfg, uri_scheme=JUNO_MEDIA_SCHEME)
            self.assertEqual(solid_fe["mode"], "solid")
            self.assertEqual(solid_fe["solidColor"], "#1e3a5f")
            self.assertEqual(solid_fe["activeImageUrl"], "")

            # Browse folder (Slideshow) end-to-end callback + empty-folder error handling
            ok_dir, slide_saved, err_dir = apply_picked_background_path(
                solid_cfg, "folder", str(pics_dir), bg_json_path=bg_json, now_ts=5000.0
            )
            self.assertTrue(ok_dir, msg=err_dir)
            slide_fe = background_to_frontend(slide_saved, uri_scheme=JUNO_MEDIA_SCHEME)
            self.assertEqual(slide_fe["mode"], "slideshow")
            self.assertEqual(slide_fe["slideshowCount"], 6)
            self.assertTrue(slide_fe["activeImageUrl"].startswith("juno-media://wallpaper/"))

            empty_dir = fake_home / "EmptySlides"
            empty_dir.mkdir()
            ok_empty, _, err_empty = apply_picked_background_path(
                slide_saved, "folder", str(empty_dir), bg_json_path=bg_json
            )
            self.assertFalse(ok_empty)
            self.assertIn("No PNG, JPEG, WebP, or GIF", err_empty)

            # Verify UI + host wiring tokens for juno-media://, recent paths sig, and color-picker non-blocking
            cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
            self.assertIn("bgRecentPaths:", cp)
            self.assertIn("bgActiveUrl:", cp)
            self.assertIn("'color'", cp)
            desk = (WEB_DIR / "desktop.html").read_text(encoding="utf-8")
            self.assertIn("juno-media:", desk)
            self.assertIn("fit === 'tile'", desk)
            shell_py = (UI_ROOT / "host" / "juno_shell_ui.py").read_text(encoding="utf-8")
            self.assertIn("register_uri_scheme", shell_py)
            self.assertIn("JUNO_MEDIA_SCHEME", shell_py)
            self.assertIn("listMediaDir", shell_py)
            self.assertIn("selectMediaPath", shell_py)

    def test_list_media_dir_gif_video_and_luminance_auto_contrast(self) -> None:
        from host.background import (
            LUMINANCE_LIGHT_THRESHOLD,
            apply_picked_background_path,
            compute_contrast_tokens,
            default_media_start_dir,
            list_media_dir,
            perceived_luminance_hex,
            perceived_luminance_rgb,
            resolve_juno_media_uri,
        )

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home" / "lumineye"
            home.mkdir(parents=True)

            # 1. Start directory fallback order: `~` -> `~/Pictures` -> `~/Pictures/Wallpapers`
            self.assertEqual(default_media_start_dir(home), home.resolve())
            pics = home / "Pictures"
            pics.mkdir()
            self.assertEqual(default_media_start_dir(home), pics.resolve())
            walls = pics / "Wallpapers"
            walls.mkdir()
            self.assertEqual(default_media_start_dir(home), walls.resolve())

            # Populate media files, hidden dotfiles, and subdirectories
            (walls / "alpine_mist.jpg").write_bytes(b"\xff\xd8\xff\xd9")
            (walls / "aurora_loop.gif").write_bytes(b"GIF89a")
            (walls / "ambient_rain.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
            (walls / "ocean.webm").write_bytes(b"\x1a\x45\xdf\xa3")
            (walls / ".hidden.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            (walls / "readme.txt").write_text("ignore", encoding="utf-8")
            sub = walls / "Cyberpunk"
            sub.mkdir()

            # 2. Image mode lists subdirectories + `.jpg` & `.gif` (with `juno-media://` URLs), ignoring videos & hidden files
            img_list = list_media_dir("", mode="image", home_dir=home)
            self.assertTrue(img_list["ok"])
            self.assertEqual(Path(img_list["currentPath"]), walls.resolve())
            self.assertEqual([f["name"] for f in img_list["folders"]], ["Cyberpunk"])
            self.assertEqual(
                [f["name"] for f in img_list["files"]],
                ["alpine_mist.jpg", "aurora_loop.gif"],
            )
            for item in img_list["files"]:
                self.assertTrue(item["url"].startswith("juno-media://wallpaper/"))
                resolved = resolve_juno_media_uri(item["url"])
                self.assertIsNotNone(resolved)
            gif_res = resolve_juno_media_uri(img_list["files"][1]["url"])
            assert gif_res is not None
            self.assertEqual(gif_res[1], "image/gif")

            # 3. Video mode lists `.mp4` & `.webm` with `juno-media://` URLs, ignoring static photos
            vid_list = list_media_dir(str(walls), mode="video", home_dir=home)
            self.assertTrue(vid_list["ok"])
            self.assertEqual(
                [f["name"] for f in vid_list["files"]],
                ["ambient_rain.mp4", "ocean.webm"],
            )
            mp4_res = resolve_juno_media_uri(vid_list["files"][0]["url"])
            assert mp4_res is not None
            self.assertEqual(mp4_res[1], "video/mp4")

            # Picking a `.gif` photo and `.mp4` video updates `background.json` cleanly
            bg_json = home / ".config" / "juno" / "background.json"
            ok_gif, saved_gif, err_gif = apply_picked_background_path(
                {}, "photo", str(walls / "aurora_loop.gif"), bg_json_path=bg_json
            )
            self.assertTrue(ok_gif, msg=err_gif)
            self.assertEqual(saved_gif["mode"], "picture")
            self.assertTrue(saved_gif["picture_path"].endswith("aurora_loop.gif"))

            ok_vid, saved_vid, err_vid = apply_picked_background_path(
                saved_gif, "video", str(walls / "ambient_rain.mp4"), bg_json_path=bg_json
            )
            self.assertTrue(ok_vid, msg=err_vid)
            self.assertEqual(saved_vid["mode"], "video")
            fe_vid = background_to_frontend(saved_vid, uri_scheme="juno-media")
            self.assertTrue(fe_vid["videoUrl"].startswith("juno-media://wallpaper/"))

            # 4. Folder mode reports direct `imageCount` + breadcrumbs
            dir_list = list_media_dir(str(walls), mode="folder", home_dir=home)
            self.assertTrue(dir_list["ok"])
            self.assertEqual(dir_list["imageCount"], 2)
            self.assertEqual([c["name"] for c in dir_list["breadcrumbs"]], ["~", "Pictures", "Wallpapers"])

        # 5. Perceived luminance (`0.2126*R + 0.7152*G + 0.0722*B`) & `0.58` auto-contrast threshold
        self.assertEqual(LUMINANCE_LIGHT_THRESHOLD, 0.58)
        self.assertAlmostEqual(perceived_luminance_rgb(255, 255, 255), 1.0, places=4)
        self.assertAlmostEqual(perceived_luminance_rgb(0, 0, 0), 0.0, places=4)

        # Bright wallpaper (e.g. Alpine Mist `#dce8f5` -> lum ~ 0.90 > 0.58): dark ink `#102033` + pale halo
        lum_bright = perceived_luminance_hex("#dce8f5")
        self.assertGreater(lum_bright, 0.58)
        tok_bright = compute_contrast_tokens(lum_bright)
        self.assertTrue(tok_bright["isLight"])
        self.assertEqual(tok_bright["clockInk"], "#102033")
        self.assertEqual(tok_bright["clockShadow"], "0 1px 12px rgba(255,255,255,0.55)")
        self.assertEqual(tok_bright["overlayInk"], "#102033")
        self.assertEqual(tok_bright["overlayMuted"], "rgba(16, 32, 51, 0.78)")

        # Dark wallpaper (`#13233b` -> lum ~ 0.13 <= 0.58): light ink `#f5f8ff` + dark shadow
        lum_dark = perceived_luminance_hex("#13233b")
        self.assertLessEqual(lum_dark, 0.58)
        tok_dark = compute_contrast_tokens(lum_dark)
        self.assertFalse(tok_dark["isLight"])
        self.assertEqual(tok_dark["clockInk"], "#f5f8ff")
        self.assertEqual(tok_dark["clockShadow"], "0 2px 16px rgba(0,0,0,0.45)")
        self.assertEqual(tok_dark["overlayInk"], "#f5f8ff")

        # Verify WebViews wire `clock-ink-dark` / `clock-ink-light` & `junoApplyWallpaperContrast`
        desk_html = (WEB_DIR / "desktop.html").read_text(encoding="utf-8")
        self.assertIn("clock-ink-dark", desk_html)
        self.assertIn("0 1px 12px rgba(255, 255, 255, 0.55)", desk_html)
        self.assertIn("0 2px 16px rgba(0, 0, 0, 0.45)", desk_html)
        themes_js = (WEB_DIR / "shared" / "themes.js").read_text(encoding="utf-8")
        self.assertIn("junoApplyWallpaperContrast", themes_js)
        self.assertIn("lum > 0.58", themes_js)


if __name__ == "__main__":
    unittest.main()
