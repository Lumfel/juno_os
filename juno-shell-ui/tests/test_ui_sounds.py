#!/usr/bin/env python3
"""Unit & smoke tests for the 100% offline Web Audio Liquid Glass UI Sound Engine."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
UI_ROOT = REPO_ROOT / "juno-shell-ui"
WEB_DIR = UI_ROOT / "web"
SOUNDS_JS = WEB_DIR / "shared" / "juno-sounds.js"

if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.config import (  # noqa: E402
    UI_SOUND_VOLUME_DEFAULT,
    load_shell_state,
    save_shell_updates,
)

NODE_BIN = shutil.which("node")


class TestUiSoundConfigPersistence(unittest.TestCase):
    def test_defaults_and_toml_persistence_with_clamping(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            shell_toml = tmp / "shell.toml"
            boot_toml = tmp / "boot.toml"
            hw_toml = tmp / "hw.toml"
            hw_toml.write_text(
                '[detected]\nprofile = "full_victus"\n[edition]\nname = "full_victus"\n',
                encoding="utf-8",
            )

            st0 = load_shell_state(shell_toml, boot_toml, hw_toml)
            self.assertTrue(st0.ui_sounds_enabled)
            self.assertEqual(st0.ui_sound_volume, UI_SOUND_VOLUME_DEFAULT)
            fe0 = st0.to_frontend_dict()
            self.assertTrue(fe0["uiSoundsEnabled"])
            self.assertEqual(fe0["uiSoundVolume"], UI_SOUND_VOLUME_DEFAULT)

            wrote_s, _ = save_shell_updates(
                {"uiSoundsEnabled": False, "uiSoundVolume": 42},
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )
            self.assertTrue(wrote_s)

            st1 = load_shell_state(shell_toml, boot_toml, hw_toml)
            self.assertFalse(st1.ui_sounds_enabled)
            self.assertEqual(st1.ui_sound_volume, 42)

            # Out-of-bounds values must clamp to 0..100
            save_shell_updates(
                {"uiSoundsEnabled": True, "uiSoundVolume": 250},
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )
            self.assertEqual(load_shell_state(shell_toml, boot_toml, hw_toml).ui_sound_volume, 100)

            save_shell_updates(
                {"uiSoundVolume": -15},
                shell_path=shell_toml,
                boot_path=boot_toml,
                sync_bridge=False,
                sync_zen=False,
            )
            self.assertEqual(load_shell_state(shell_toml, boot_toml, hw_toml).ui_sound_volume, 0)


class TestUiSoundEngineSmokeAndHygiene(unittest.TestCase):
    def test_sounds_js_lf_only_and_zero_external_assets(self) -> None:
        raw = SOUNDS_JS.read_bytes()
        self.assertNotIn(b"\r\n", raw, "CRLF found in juno-sounds.js")
        text = raw.decode("utf-8")
        self.assertNotRegex(text, re.compile(r"https?://", re.I))
        self.assertNotRegex(text, re.compile(r"\.(mp3|wav|ogg|oga|flac|m4a)\b", re.I))
        self.assertIn("playBubbleClick", text)
        self.assertIn("playGlassPanelOpen", text)
        self.assertIn("playGlassPanelClose", text)

    def test_settings_sound_tab_and_surface_wiring(self) -> None:
        cp = (WEB_DIR / "control-panel.html").read_text(encoding="utf-8")
        self.assertIn('data-stab="sound"', cp)
        self.assertIn("} else if (ui.settingsTab === 'sound') {", cp)
        self.assertIn('id="swUiSounds"', cp)
        self.assertIn('id="slUiSoundVol"', cp)
        self.assertIn("playGlassPanelOpen", cp)
        self.assertIn("playGlassPanelClose", cp)
        self.assertNotRegex(cp, re.compile(r"<select\b", re.I))

        for page in (
            "control-panel.html",
            "dock.html",
            "apps-popover.html",
            "spotlight.html",
            "desktop.html",
            "files.html",
            "monitor.html",
            "terminal.html",
            "devifer.html",
        ):
            src = (WEB_DIR / page).read_text(encoding="utf-8")
            self.assertIn(
                'src="shared/juno-sounds.js"',
                src,
                f"{page} missing shared/juno-sounds.js include",
            )

        for panel_page in ("control-panel.html", "apps-popover.html", "spotlight.html", "files.html", "desktop.html"):
            src = (WEB_DIR / panel_page).read_text(encoding="utf-8")
            self.assertIn("playGlassPanelOpen", src, f"{panel_page} missing playGlassPanelOpen")
            self.assertIn("playGlassPanelClose", src, f"{panel_page} missing playGlassPanelClose")

    @unittest.skipUnless(NODE_BIN is not None, "node binary required")
    def test_js_syntax_check_and_web_audio_synthesis_behavior(self) -> None:
        assert NODE_BIN is not None
        chk = subprocess.run(
            [NODE_BIN, "--check", str(SOUNDS_JS)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(chk.returncode, 0, chk.stderr)

        harness = r"""
const path = require('path');
const assert = require('assert');
const { createJunoSoundEngine } = require(process.argv[1]);

function makeMockAudioContextClass(log) {
  function makeParam(initial = 0) {
    const events = [];
    return {
      value: initial,
      events,
      setValueAtTime(v, t) { events.push(['set', v, t]); },
      linearRampToValueAtTime(v, t) { events.push(['lin', v, t]); },
      exponentialRampToValueAtTime(v, t) { events.push(['exp', v, t]); }
    };
  }
  return class MockAudioContext {
    constructor() {
      this.state = 'suspended';
      this.currentTime = 1.0;
      this.sampleRate = 44100;
      this.destination = { kind: 'destination' };
      this.resumeCalls = 0;
      log.contexts.push(this);
    }
    resume() {
      this.resumeCalls += 1;
      this.state = 'running';
      return Promise.resolve();
    }
    createOscillator() {
      const node = {
        kind: 'osc',
        type: 'sine',
        frequency: makeParam(440),
        startedAt: null,
        stoppedAt: null,
        connected: [],
        connect(dst) { this.connected.push(dst); },
        disconnect() {},
        start(t) { this.startedAt = t; },
        stop(t) { this.stoppedAt = t; }
      };
      log.oscillators.push(node);
      return node;
    }
    createBiquadFilter() {
      const node = {
        kind: 'biquad',
        type: 'lowpass',
        frequency: makeParam(1000),
        Q: makeParam(1),
        connected: [],
        connect(dst) { this.connected.push(dst); },
        disconnect() {}
      };
      log.filters.push(node);
      return node;
    }
    createGain() {
      const node = {
        kind: 'gain',
        gain: makeParam(1),
        connected: [],
        connect(dst) { this.connected.push(dst); },
        disconnect() {}
      };
      log.gains.push(node);
      return node;
    }
    createBuffer(channels, length, sampleRate) {
      const buf = new Float32Array(length);
      return {
        numberOfChannels: channels,
        length,
        sampleRate,
        getChannelData() { return buf; }
      };
    }
    createBufferSource() {
      const node = {
        kind: 'bufferSource',
        buffer: null,
        startedAt: null,
        stoppedAt: null,
        connected: [],
        connect(dst) { this.connected.push(dst); },
        disconnect() {},
        start(t) { this.startedAt = t; },
        stop(t) { this.stoppedAt = t; }
      };
      log.bufferSources.push(node);
      return node;
    }
  };
}

let fakeNow = 1000;
const log = { contexts: [], oscillators: [], filters: [], gains: [], bufferSources: [] };
const listeners = {};
const engine = createJunoSoundEngine({
  AudioContext: makeMockAudioContextClass(log),
  now: () => fakeNow,
  addEventListener(name, fn) { listeners[name] = fn; }
});

// 1. Gesture unlock hook registered and resumes suspended AudioContext
assert.ok(typeof listeners.pointerdown === 'function', 'pointerdown unlock hook missing');
listeners.pointerdown();
assert.strictEqual(log.contexts.length, 1);
assert.strictEqual(log.contexts[0].state, 'running');

// 2. Soft Calm Bubble Click synthesis & ~35ms debounce
assert.strictEqual(engine.playBubbleClick(), true);
assert.strictEqual(log.oscillators.length, 1);
const osc = log.oscillators[0];
assert.strictEqual(osc.type, 'sine');
const fSet = osc.frequency.events.find((e) => e[0] === 'set')[1];
const fEnd = osc.frequency.events.find((e) => e[0] === 'exp')[1];
assert.ok(fSet >= 400 && fSet <= 440, `unexpected bubble start freq: ${fSet}`);
assert.ok(fEnd >= 630 && fEnd <= 690, `unexpected bubble end freq: ${fEnd}`);
const lp = log.filters[0];
assert.strictEqual(lp.type, 'lowpass');
assert.strictEqual(lp.frequency.events[0][1], 1800);
const durMs = Math.round((osc.stoppedAt - osc.startedAt) * 1000);
assert.ok(durMs >= 50 && durMs <= 70, `unexpected bubble duration ms: ${durMs}`);
const peakGain = log.gains[0].gain.events.find((e) => e[0] === 'lin')[1];
assert.ok(peakGain >= 0.06 && peakGain <= 0.12, `unexpected bubble gain: ${peakGain}`);

// Rapid click within 35ms must be debounced
fakeNow += 12;
assert.strictEqual(engine.playBubbleClick(), false);
fakeNow += 30; // total +42ms > 35ms
assert.strictEqual(engine.playBubbleClick(), true);

// 3. Liquid Glass Panel Open & Close synthesis
const oscBeforeOpen = log.oscillators.length;
const bufBeforeOpen = log.bufferSources.length;
const filtBeforeOpen = log.filters.length;
fakeNow += 120;
assert.strictEqual(engine.playGlassPanelOpen(), true);
assert.strictEqual(log.bufferSources.length, bufBeforeOpen + 1, 'pink noise source missing on open');
assert.strictEqual(log.oscillators.length, oscBeforeOpen + 3, '3 crystalline harmonics missing on open');
const openBp = log.filters.slice(filtBeforeOpen).find((f) => f.type === 'bandpass');
assert.ok(openBp, 'bandpass filter missing on open');
assert.ok(openBp.frequency.events[1][1] > openBp.frequency.events[0][1], 'open bandpass should sweep upward');

const filtBeforeClose = log.filters.length;
fakeNow += 120;
assert.strictEqual(engine.playGlassPanelClose(), true);
const closeBp = log.filters.slice(filtBeforeClose).find((f) => f.type === 'bandpass');
assert.ok(closeBp, 'bandpass filter missing on close');
assert.ok(closeBp.frequency.events[1][1] < closeBp.frequency.events[0][1], 'close bandpass should sweep downward');

// 4. Restraint: system mute, Game Mode, and disabled toggle silence all UI sounds
fakeNow += 200;
engine.syncFromPayload({ state: { uiSoundsEnabled: true, uiSoundVolume: 75 }, telemetry: { muted: true, volume: 72 }, gameMode: false });
assert.strictEqual(engine.playBubbleClick(), false);
assert.strictEqual(engine.playGlassPanelOpen(), false);
assert.strictEqual(engine.getState().silencedReason, 'system_muted');

fakeNow += 200;
engine.syncFromPayload({ state: { uiSoundsEnabled: true, uiSoundVolume: 75 }, telemetry: { muted: false, volume: 72 }, gameMode: true });
assert.strictEqual(engine.playBubbleClick(), false);
assert.strictEqual(engine.playGlassPanelClose(), false);
assert.strictEqual(engine.getState().silencedReason, 'game_mode');

fakeNow += 200;
engine.syncFromPayload({ state: { uiSoundsEnabled: false, uiSoundVolume: 75 }, telemetry: { muted: false, volume: 72 }, gameMode: false });
assert.strictEqual(engine.playBubbleClick(), false);
assert.strictEqual(engine.getState().silencedReason, 'disabled');

fakeNow += 200;
engine.syncFromPayload({ state: { uiSoundsEnabled: true, uiSoundVolume: 75 }, telemetry: { muted: false, volume: 72 }, gameMode: false });
assert.strictEqual(engine.playBubbleClick(), true);

// 5. Missing or throwing AudioContext produces zero errors
const broken1 = createJunoSoundEngine({ now: () => 5000 });
assert.strictEqual(broken1.playBubbleClick(), false);
assert.strictEqual(broken1.playGlassPanelOpen(), false);

const broken2 = createJunoSoundEngine({
  AudioContext: class BrokenCtx { constructor() { throw new Error('No audio device'); } },
  now: () => 5000
});
assert.strictEqual(broken2.playBubbleClick(), false);
assert.strictEqual(broken2.playGlassPanelClose(), false);

console.log(JSON.stringify({ ok: true, oscCount: log.oscillators.length }));
"""
        proc = subprocess.run(
            [NODE_BIN, "-e", harness, str(SOUNDS_JS)],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        parsed = json.loads(proc.stdout.strip())
        self.assertTrue(parsed.get("ok"))


if __name__ == "__main__":
    unittest.main()
