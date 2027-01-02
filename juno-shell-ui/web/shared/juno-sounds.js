/* Juno OS 1.0 — 100% Offline Liquid Glass UI Sound Engine (Native Web Audio API).
 *
 * Synthesizes two calm, tactile, non-fatiguing sound families entirely in-memory:
 *   1. Soft Calm Bubble Click (`playBubbleClick`): ~58ms organic water-bubble pop
 *      (sine sweep ~420Hz -> 660Hz through a warm ~1.8kHz low-pass filter, 4ms attack,
 *      exponential decay, low gain ~0.08–0.12).
 *   2. Liquid Glass Panel Shift (`playGlassPanelOpen` / `playGlassPanelClose`):
 *      ~190–210ms airy frosted-glass glide pairing soft bandpass-filtered pink noise
 *      with 3 delicate crystalline fifth/octave sine harmonics (740 / 1110 / 1480 Hz)
 *      sweeping gently upward on open and downward on close (~0.06–0.10 gain).
 *
 * Guardrails:
 *   - Zero external audio files, zero CDNs, zero console errors if audio is unavailable.
 *   - Respects user UI Sounds toggle/volume, system mute, and silences during Game Mode.
 *   - Debounces rapid clicks (~35ms) and unlocks AudioContext gracefully on first gesture.
 */
(function (root) {
  'use strict';

  const DEFAULT_CLICK_DEBOUNCE_MS = 35;
  const DEFAULT_PANEL_DEBOUNCE_MS = 85;
  const BUBBLE_MAX_GAIN = 0.12;
  const GLASS_MAX_GAIN = 0.095;
  const DEFAULT_VOLUME = 75; // 0..100 -> bubble ~0.09, glass shift ~0.071

  const CLICK_SELECTOR = [
    'button',
    '[role="button"]',
    '[role="switch"]',
    '[role="option"]',
    '[role="tab"]',
    '.dock-tab',
    '.app-tile',
    '.spot-item',
    '.theme-card',
    '.g-task-item',
    '.fm-nav-item',
    '.fm-card',
    '.fm-row',
    '.tm-nav-btn',
    '.dev-tab',
    '.dev-proj-item',
    '.ctx-item',
    '.juno-dd-opt',
    '.juno-seg-opt',
    '.set-tab'
  ].join(',');

  function clampNumber(val, lo, hi, fallback) {
    const n = Number(val);
    if (!Number.isFinite(n)) return fallback;
    return Math.max(lo, Math.min(hi, n));
  }

  function createJunoSoundEngine(env) {
    const host = env || root || {};
    const nowFn = typeof host.now === 'function' ? host.now : () => Date.now();

    const state = {
      enabled: true,
      volume: DEFAULT_VOLUME, // 0..100
      systemMuted: false,
      systemVolume: 72,
      gameMode: false,
      clickDebounceMs: DEFAULT_CLICK_DEBOUNCE_MS,
      panelDebounceMs: DEFAULT_PANEL_DEBOUNCE_MS
    };

    let audioCtx = null;
    let audioUnavailable = false;
    let pinkNoiseBuffer = null;
    let lastClickTs = -Infinity;
    let lastPanelTs = -Infinity;
    let gestureHooksBound = false;
    let autoClicksBound = false;
    let jitterPhase = 0;

    function getAudioContextCtor() {
      if (host.AudioContext) return host.AudioContext;
      if (host.webkitAudioContext) return host.webkitAudioContext;
      return null;
    }

    function ensureAudioContext() {
      if (audioUnavailable) return null;
      if (audioCtx) {
        if (audioCtx.state === 'closed') {
          audioCtx = null;
          pinkNoiseBuffer = null;
        } else {
          return audioCtx;
        }
      }
      const Ctor = getAudioContextCtor();
      if (typeof Ctor !== 'function') {
        audioUnavailable = true;
        return null;
      }
      try {
        audioCtx = new Ctor();
        pinkNoiseBuffer = null;
        return audioCtx;
      } catch (_) {
        audioUnavailable = true;
        audioCtx = null;
        return null;
      }
    }

    function resumeQuietly(ctx) {
      if (!ctx || ctx.state !== 'suspended' || typeof ctx.resume !== 'function') {
        return;
      }
      try {
        const res = ctx.resume();
        if (res && typeof res.catch === 'function') {
          res.catch(() => {});
        }
      } catch (_) {
        // Silence any browser autoplay/device errors gracefully
      }
    }

    function unlock() {
      const ctx = ensureAudioContext();
      if (!ctx) return false;
      resumeQuietly(ctx);
      return true;
    }

    function bindGestureUnlock() {
      if (gestureHooksBound) return;
      if (!host || typeof host.addEventListener !== 'function') return;
      gestureHooksBound = true;
      const onFirstGesture = () => {
        unlock();
      };
      ['pointerdown', 'keydown', 'touchstart'].forEach((evName) => {
        try {
          host.addEventListener(evName, onFirstGesture, { capture: true, passive: true });
        } catch (_) {}
      });
    }

    function ensurePinkNoiseBuffer(ctx) {
      if (pinkNoiseBuffer && pinkNoiseBuffer.sampleRate === ctx.sampleRate) {
        return pinkNoiseBuffer;
      }
      const sampleRate = ctx.sampleRate || 44100;
      const length = Math.max(1024, Math.floor(sampleRate * 0.32));
      const buffer = ctx.createBuffer(1, length, sampleRate);
      const data = buffer.getChannelData(0);

      // Deterministic PRNG + Paul Kellet pink noise filter for warm velvet air (no harsh hiss)
      let seed = 0x5A5FD6C3;
      let b0 = 0;
      let b1 = 0;
      let b2 = 0;
      let b3 = 0;
      let b4 = 0;
      let b5 = 0;
      let b6 = 0;
      for (let i = 0; i < length; i++) {
        seed = (seed * 1664525 + 1013904223) >>> 0;
        const white = (seed / 0x80000000) - 1.0;
        b0 = 0.99886 * b0 + white * 0.0555179;
        b1 = 0.99332 * b1 + white * 0.0750759;
        b2 = 0.96900 * b2 + white * 0.1538520;
        b3 = 0.86650 * b3 + white * 0.3104856;
        b4 = 0.55000 * b4 + white * 0.5329522;
        b5 = -0.7616 * b5 - white * 0.0168980;
        const pink = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.11;
        b6 = white * 0.115926;
        data[i] = Math.max(-0.85, Math.min(0.85, pink));
      }
      pinkNoiseBuffer = buffer;
      return buffer;
    }

    function normalizedVolume() {
      return clampNumber(state.volume, 0, 100, DEFAULT_VOLUME) / 100;
    }

    function canPlay(options) {
      const opts = options || {};
      if (!opts.ignoreDisabled && !state.enabled) return false;
      if (state.gameMode) return false;
      if (state.systemMuted) return false;
      if (typeof state.systemVolume === 'number' && state.systemVolume <= 0) return false;
      if (normalizedVolume() <= 0) return false;
      return true;
    }

    function safeDisconnect(node) {
      if (!node || typeof node.disconnect !== 'function') return;
      try {
        node.disconnect();
      } catch (_) {}
    }

    /**
     * Soft Calm Bubble Click (~58ms):
     * Sine sweep ~420 Hz -> 660 Hz through warm 1.8 kHz low-pass filter,
     * 4ms rounded attack, smooth exponential decay, low non-fatiguing gain (~0.08–0.12).
     */
    function playBubbleClick(options) {
      const opts = options || {};
      if (!canPlay(opts)) return false;

      const now = nowFn();
      if (!opts.force && (now - lastClickTs) < state.clickDebounceMs) {
        return false;
      }

      const ctx = ensureAudioContext();
      if (!ctx) return false;
      resumeQuietly(ctx);

      lastClickTs = now;

      try {
        const t0 = (typeof ctx.currentTime === 'number' ? ctx.currentTime : 0) + 0.001;
        const dur = 0.058; // 58 ms (within 50–65 ms target)
        const vol = normalizedVolume();
        const peakGain = Math.max(0.0005, Math.min(BUBBLE_MAX_GAIN, BUBBLE_MAX_GAIN * vol));

        // Gentle deterministic micro-variation (+/- 1.4%) keeps consecutive taps organic
        jitterPhase = (jitterPhase + 1) % 5;
        const microDetune = 1 + ((jitterPhase - 2) * 0.007);
        const fStart = 420 * microDetune;
        const fEnd = 660 * microDetune;

        const osc = ctx.createOscillator();
        const filter = ctx.createBiquadFilter();
        const amp = ctx.createGain();

        osc.type = 'sine';
        osc.frequency.setValueAtTime(fStart, t0);
        osc.frequency.exponentialRampToValueAtTime(fEnd, t0 + 0.050);

        filter.type = 'lowpass';
        filter.frequency.setValueAtTime(1800, t0);
        filter.Q.setValueAtTime(0.7, t0);

        // Smooth 4 ms rounded attack -> organic exponential tail
        amp.gain.setValueAtTime(0.0001, t0);
        amp.gain.linearRampToValueAtTime(peakGain, t0 + 0.004);
        amp.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);

        osc.connect(filter);
        filter.connect(amp);
        amp.connect(ctx.destination);

        osc.onended = () => {
          safeDisconnect(osc);
          safeDisconnect(filter);
          safeDisconnect(amp);
        };

        osc.start(t0);
        osc.stop(t0 + dur + 0.006);
        return true;
      } catch (_) {
        return false;
      }
    }

    /**
     * Liquid Glass Panel Shift (~190–210ms):
     * Soft bandpass-filtered pink-noise glide paired with 3 delicate crystalline
     * sine harmonics (740 / 1110 / 1480 Hz) sweeping gently upward on open and
     * softly downward on close at subtle gain (~0.06–0.10).
     */
    function playGlassPanelShift(direction, options) {
      const opts = options || {};
      if (!canPlay(opts)) return false;

      const now = nowFn();
      if (!opts.force && (now - lastPanelTs) < state.panelDebounceMs) {
        return false;
      }

      const ctx = ensureAudioContext();
      if (!ctx) return false;
      resumeQuietly(ctx);

      lastPanelTs = now;
      const isOpen = direction !== 'close';

      try {
        const t0 = (typeof ctx.currentTime === 'number' ? ctx.currentTime : 0) + 0.002;
        const dur = isOpen ? 0.210 : 0.190; // 180–220 ms target
        const vol = normalizedVolume();
        const masterPeak = Math.max(0.0005, Math.min(GLASS_MAX_GAIN, GLASS_MAX_GAIN * vol));

        const master = ctx.createGain();
        const softLP = ctx.createBiquadFilter();
        softLP.type = 'lowpass';
        softLP.frequency.setValueAtTime(3200, t0);
        softLP.Q.setValueAtTime(0.5, t0);

        master.gain.setValueAtTime(0.0001, t0);
        master.gain.linearRampToValueAtTime(masterPeak, t0 + 0.016);
        master.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);

        softLP.connect(master);
        master.connect(ctx.destination);

        // Layer 1: Soft bandpass-filtered pink-noise frosted air glide
        const noiseSrc = ctx.createBufferSource();
        noiseSrc.buffer = ensurePinkNoiseBuffer(ctx);
        const bp = ctx.createBiquadFilter();
        const noiseGain = ctx.createGain();

        bp.type = 'bandpass';
        bp.Q.setValueAtTime(1.6, t0);
        if (isOpen) {
          bp.frequency.setValueAtTime(760, t0);
          bp.frequency.exponentialRampToValueAtTime(1620, t0 + dur * 0.88);
        } else {
          bp.frequency.setValueAtTime(1480, t0);
          bp.frequency.exponentialRampToValueAtTime(640, t0 + dur * 0.88);
        }

        noiseGain.gain.setValueAtTime(0.0001, t0);
        noiseGain.gain.linearRampToValueAtTime(0.30, t0 + 0.022);
        noiseGain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur * 0.92);

        noiseSrc.connect(bp);
        bp.connect(noiseGain);
        noiseGain.connect(softLP);

        noiseSrc.onended = () => {
          safeDisconnect(noiseSrc);
          safeDisconnect(bp);
          safeDisconnect(noiseGain);
        };
        noiseSrc.start(t0);
        noiseSrc.stop(t0 + dur);

        // Layer 2: 3 delicate crystalline fifth/octave sine harmonics (740 / 1110 / 1480 Hz)
        const harmonics = isOpen
          ? [
              { from: 696, to: 740, weight: 0.42, delay: 0.000 },
              { from: 1044, to: 1110, weight: 0.28, delay: 0.016 },
              { from: 1392, to: 1480, weight: 0.18, delay: 0.030 }
            ]
          : [
              { from: 740, to: 680, weight: 0.38, delay: 0.000 },
              { from: 1110, to: 1020, weight: 0.24, delay: 0.014 },
              { from: 1480, to: 1360, weight: 0.15, delay: 0.026 }
            ];

        harmonics.forEach((h, idx) => {
          const hStart = t0 + h.delay;
          const hEnd = t0 + dur;
          const osc = ctx.createOscillator();
          const hg = ctx.createGain();
          osc.type = 'sine';
          osc.frequency.setValueAtTime(h.from, hStart);
          osc.frequency.exponentialRampToValueAtTime(h.to, hEnd - 0.012);

          hg.gain.setValueAtTime(0.0001, hStart);
          hg.gain.linearRampToValueAtTime(h.weight, hStart + 0.016);
          hg.gain.exponentialRampToValueAtTime(0.0001, hEnd);

          osc.connect(hg);
          hg.connect(softLP);

          osc.onended = () => {
            safeDisconnect(osc);
            safeDisconnect(hg);
            if (idx === harmonics.length - 1) {
              safeDisconnect(softLP);
              safeDisconnect(master);
            }
          };

          osc.start(hStart);
          osc.stop(hEnd + 0.008);
        });

        return true;
      } catch (_) {
        return false;
      }
    }

    function playGlassPanelOpen(options) {
      return playGlassPanelShift('open', options);
    }

    function playGlassPanelClose(options) {
      return playGlassPanelShift('close', options);
    }

    function configure(partial) {
      if (!partial || typeof partial !== 'object') return getState();
      if (typeof partial.enabled === 'boolean') state.enabled = partial.enabled;
      if (typeof partial.uiSoundsEnabled === 'boolean') state.enabled = partial.uiSoundsEnabled;
      if (partial.volume !== undefined) {
        state.volume = Math.round(clampNumber(partial.volume, 0, 100, state.volume));
      }
      if (partial.uiSoundVolume !== undefined) {
        state.volume = Math.round(clampNumber(partial.uiSoundVolume, 0, 100, state.volume));
      }
      if (typeof partial.systemMuted === 'boolean') state.systemMuted = partial.systemMuted;
      if (typeof partial.muted === 'boolean') state.systemMuted = partial.muted;
      if (partial.systemVolume !== undefined) {
        state.systemVolume = Math.round(clampNumber(partial.systemVolume, 0, 100, state.systemVolume));
      }
      if (typeof partial.gameMode === 'boolean') state.gameMode = partial.gameMode;
      if (partial.clickDebounceMs !== undefined) {
        state.clickDebounceMs = Math.max(0, Number(partial.clickDebounceMs) || 0);
      }
      if (partial.panelDebounceMs !== undefined) {
        state.panelDebounceMs = Math.max(0, Number(partial.panelDebounceMs) || 0);
      }
      return getState();
    }

    function syncFromPayload(payload) {
      if (!payload || typeof payload !== 'object') return getState();
      const st = payload.state && typeof payload.state === 'object' ? payload.state : payload;
      const tel = payload.telemetry && typeof payload.telemetry === 'object' ? payload.telemetry : null;
      const patch = {};
      if (typeof st.uiSoundsEnabled === 'boolean') patch.enabled = st.uiSoundsEnabled;
      if (typeof st.uiSoundVolume === 'number') patch.volume = st.uiSoundVolume;
      if (typeof st.systemMuted === 'boolean') patch.systemMuted = st.systemMuted;
      if (typeof st.systemVolume === 'number') patch.systemVolume = st.systemVolume;
      if (typeof st.gameMode === 'boolean') patch.gameMode = st.gameMode;
      if (tel) {
        if (typeof tel.muted === 'boolean') patch.systemMuted = tel.muted;
        if (typeof tel.volume === 'number') patch.systemVolume = tel.volume;
      }
      if (typeof payload.gameMode === 'boolean') patch.gameMode = payload.gameMode;
      return configure(patch);
    }

    function getState() {
      return {
        enabled: state.enabled,
        volume: state.volume,
        systemMuted: state.systemMuted,
        systemVolume: state.systemVolume,
        gameMode: state.gameMode,
        clickDebounceMs: state.clickDebounceMs,
        panelDebounceMs: state.panelDebounceMs,
        silencedReason: state.gameMode
          ? 'game_mode'
          : (state.systemMuted || state.systemVolume <= 0)
            ? 'system_muted'
            : (!state.enabled || state.volume <= 0)
              ? 'disabled'
              : ''
      };
    }

    function attachAutoClicks(docRoot) {
      const target = docRoot || (host && host.document);
      if (!target || typeof target.addEventListener !== 'function') return false;
      if (autoClicksBound && !docRoot) return true;
      if (!docRoot) autoClicksBound = true;

      target.addEventListener('click', (ev) => {
        if (!ev || ev.button > 0) return;
        const el = ev.target && typeof ev.target.closest === 'function'
          ? ev.target.closest(CLICK_SELECTOR)
          : null;
        if (!el) return;
        if (el.disabled || el.getAttribute('aria-disabled') === 'true') return;
        if (el.hasAttribute('data-no-sound') || (el.closest && el.closest('[data-no-sound]'))) return;
        const soundHint = el.getAttribute('data-sound');
        if (soundHint === 'none' || soundHint === 'panel-open' || soundHint === 'panel-close') {
          return;
        }
        playBubbleClick();
      }, true);
      return true;
    }

    bindGestureUnlock();

    return {
      playBubbleClick,
      playGlassPanelOpen,
      playGlassPanelClose,
      configure,
      syncFromPayload,
      getState,
      canPlay,
      unlock,
      attachAutoClicks,
      BUBBLE_MAX_GAIN,
      GLASS_MAX_GAIN,
      DEFAULT_VOLUME,
      DEFAULT_CLICK_DEBOUNCE_MS
    };
  }

  const singleton = createJunoSoundEngine(root);
  if (root && typeof root.document === 'object' && root.document !== null) {
    singleton.attachAutoClicks();
  }

  if (root) {
    root.createJunoSoundEngine = createJunoSoundEngine;
    root.JunoSounds = singleton;
    root.playBubbleClick = singleton.playBubbleClick;
    root.playGlassPanelOpen = singleton.playGlassPanelOpen;
    root.playGlassPanelClose = singleton.playGlassPanelClose;
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
      createJunoSoundEngine,
      JunoSounds: singleton,
      playBubbleClick: singleton.playBubbleClick,
      playGlassPanelOpen: singleton.playGlassPanelOpen,
      playGlassPanelClose: singleton.playGlassPanelClose
    };
  }
})(typeof window !== 'undefined' ? window : (typeof globalThis !== 'undefined' ? globalThis : {}));
