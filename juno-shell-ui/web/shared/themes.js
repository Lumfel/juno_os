/* Juno OS 1.0 Phase 4 — Canonical 10 Official Themes + Authentic 5-Path Clam & Pearl SVG.
 * 1-to-1 hex parity with read-only `vendor/juno_v2/frontend/src/lib/themes.ts` (bg, panel,
 * line, ink, muted, accent, brand, brandInk, star, glow, b1, b2, b3, grain, bgMode) and
 * `docs/juno_os_liquid_glass_desktop_prototype.html`.
 */
(function () {
  const THEME_ORDER = [
    'paul', 'warm', 'golden', 'far', 'cool',
    'sill', 'paris', 'mirage', 'lantern', 'cherry'
  ];

  const THEMES = {
    paul: {
      key: 'paul', name: "Paul's Blue",
      a: '#0a1329', b: '#0f2342', c: '#1a3f6b',
      accent: '#0b72a8', brandInk: '#ffffff',
      text: '#e8f0fb', muted: '#9fb9d8',
      pane: 'rgba(15, 35, 66, 0.64)', strong: 'rgba(10, 19, 41, 0.88)',
      border: 'rgba(185, 211, 238, 0.16)', borderStrong: 'rgba(185, 211, 238, 0.28)',
      prompt: '#b9d3ee', bar: '#2a8bd1', star: '#dbe8f8', glow: '#0b4c85',
      b1: '#0b4c85', b2: '#0b72a8', b3: '#1f5f9e',
      grain: 0.0, bgMode: 'waves', light: false
    },
    warm: {
      key: 'warm', name: 'Warm Hue',
      a: '#151236', b: '#221c5a', c: '#46399c',
      accent: '#c9453b', brandInk: '#ffffff',
      text: '#fff1de', muted: '#d6bccb',
      pane: 'rgba(34, 28, 90, 0.64)', strong: 'rgba(21, 18, 54, 0.88)',
      border: 'rgba(248, 178, 85, 0.18)', borderStrong: 'rgba(248, 178, 85, 0.30)',
      prompt: '#f8b255', bar: '#e8604f', star: '#ffd9a6', glow: '#e8604f',
      b1: '#5b45c8', b2: '#e8604f', b3: '#f5a02a',
      grain: 0.0, bgMode: 'aurora', light: false
    },
    golden: {
      key: 'golden', name: 'Golden Shadows',
      a: '#070a47', b: '#10146e', c: '#2f35b8',
      accent: '#e8a117', brandInk: '#16104d',
      text: '#fff0c2', muted: '#dccb92',
      pane: 'rgba(16, 20, 110, 0.64)', strong: 'rgba(7, 10, 71, 0.88)',
      border: 'rgba(247, 186, 37, 0.18)', borderStrong: 'rgba(247, 186, 37, 0.30)',
      prompt: '#f7ba25', bar: '#e8a117', star: '#ffe08a', glow: '#f6a825',
      b1: '#241b8b', b2: '#f6a825', b3: '#0c1074',
      grain: 0.0, bgMode: 'waves', light: false
    },
    far: {
      key: 'far', name: 'Far Side',
      a: '#12101c', b: '#1d1b33', c: '#3b3c70',
      accent: '#4a5cc0', brandInk: '#ffffff',
      text: '#e9e6f5', muted: '#aaa7c9',
      pane: 'rgba(29, 27, 51, 0.66)', strong: 'rgba(18, 16, 28, 0.89)',
      border: 'rgba(242, 176, 78, 0.16)', borderStrong: 'rgba(242, 176, 78, 0.28)',
      prompt: '#f2b04e', bar: '#7b5fb0', star: '#d8dbff', glow: '#9a4f2a',
      b1: '#363b66', b2: '#4a5cc0', b3: '#c9702e',
      grain: 0.22, bgMode: 'aurora', light: false
    },
    cool: {
      key: 'cool', name: 'Cool Ambient',
      a: '#0e1030', b: '#181b4a', c: '#353a9c',
      accent: '#5a5fd6', brandInk: '#ffffff',
      text: '#e9ecff', muted: '#aeb4e8',
      pane: 'rgba(24, 27, 74, 0.64)', strong: 'rgba(14, 16, 48, 0.88)',
      border: 'rgba(182, 192, 255, 0.17)', borderStrong: 'rgba(182, 192, 255, 0.28)',
      prompt: '#b6c0ff', bar: '#7a62d4', star: '#d6dcff', glow: '#5d52cf',
      b1: '#2c3f9f', b2: '#5d52cf', b3: '#7a62d4',
      grain: 0.0, bgMode: 'stars', light: false
    },
    sill: {
      key: 'sill', name: 'Window Sill',
      a: '#c2d3e6', b: '#d9e5f2', c: '#eef4fa',
      accent: '#1d5a94', brandInk: '#ffffff',
      text: '#102033', muted: '#293d54',
      pane: 'rgba(244, 248, 253, 0.76)', strong: 'rgba(248, 251, 255, 0.90)',
      border: 'rgba(16, 32, 51, 0.14)', borderStrong: 'rgba(16, 32, 51, 0.24)',
      prompt: '#7fc0ff', bar: '#3b8ad9', star: '#b89242', glow: '#bfa778',
      b1: '#7fb0df', b2: '#a9c9ea', b3: '#e8cfa0',
      grain: 0.0, bgMode: 'aurora', light: true
    },
    paris: {
      key: 'paris', name: 'Raining Paris',
      a: '#070c17', b: '#13233b', c: '#365884',
      accent: '#286aa4', brandInk: '#ffffff',
      text: '#e8f2fc', muted: '#94afd0',
      pane: 'rgba(19, 35, 59, 0.64)', strong: 'rgba(7, 12, 23, 0.89)',
      border: 'rgba(130, 204, 252, 0.16)', borderStrong: 'rgba(130, 204, 252, 0.28)',
      prompt: '#82ccfc', bar: '#4488c4', star: '#f2c572', glow: '#286aa4',
      b1: '#1a4270', b2: '#286aa4', b3: '#82ccfc',
      grain: 0.0, bgMode: 'rain', light: false
    },
    mirage: {
      key: 'mirage', name: 'Sleep Mirage',
      a: '#0b0b0d', b: '#17171a', c: '#36363d',
      accent: '#d8d8d2', brandInk: '#0b0b0d',
      text: '#f0f0ed', muted: '#9e9ea6',
      pane: 'rgba(23, 23, 26, 0.68)', strong: 'rgba(11, 11, 13, 0.90)',
      border: 'rgba(228, 228, 223, 0.15)', borderStrong: 'rgba(228, 228, 223, 0.26)',
      prompt: '#e4e4df', bar: '#888890', star: '#ffffff', glow: '#484850',
      b1: '#2b2b30', b2: '#52525a', b3: '#888890',
      grain: 0.28, bgMode: 'stars', light: false
    },
    lantern: {
      key: 'lantern', name: 'Japanese Lantern',
      a: '#110a06', b: '#21150e', c: '#593520',
      accent: '#a84217', brandInk: '#f7ebd9',
      text: '#f2e3ce', muted: '#bfa082',
      pane: 'rgba(33, 21, 14, 0.66)', strong: 'rgba(17, 10, 6, 0.90)',
      border: 'rgba(217, 136, 61, 0.18)', borderStrong: 'rgba(217, 136, 61, 0.30)',
      prompt: '#d9883d', bar: '#cf762b', star: '#e6b86a', glow: '#b8521e',
      b1: '#6e2c10', b2: '#b84c1e', b3: '#d9883d',
      grain: 0.16, bgMode: 'lanterns', light: false
    },
    cherry: {
      key: 'cherry', name: 'Cherry Bough',
      a: '#1a0c13', b: '#2d1521', c: '#7d3c50',
      accent: '#b03d59', brandInk: '#fff6f2',
      text: '#fff0eb', muted: '#e0b0b8',
      pane: 'rgba(45, 21, 33, 0.65)', strong: 'rgba(26, 12, 19, 0.89)',
      border: 'rgba(255, 186, 140, 0.17)', borderStrong: 'rgba(255, 186, 140, 0.28)',
      prompt: '#ffba8c', bar: '#cf5672', star: '#ffe0a8', glow: '#e87464',
      b1: '#7d2842', b2: '#cf5672', b3: '#ffba8c',
      grain: 0.14, bgMode: 'petals', light: false
    }
  };

  /* Authentic 5-path Juno Clam & Pearl vector SVG (from read-only vendor/juno_v2/JUNO_logo.svg)
   * Locked to Cool Ambient colors (#5a5fd6 pearl, #b6c0ff shell) across all 10 Juno themes. */
  function clamPearlSvg(sizePx) {
    const s = sizePx || 20;
    return `<svg viewBox="0 0 59.11 61.82" width="${s}" height="${s}" aria-hidden="true">` +
      `<path fill="#b6c0ff" d="M19.19,40.22c-.02,.08-.03,.15-.04,.23-.19-.22-.37-.44-.53-.68-.08-.09-.15-.19-.22-.28h0c-3.04-4.18-4.26-9.62-2.93-15.03,2.4-9.73,12.24-15.67,21.98-13.26,9.73,2.4,15.68,12.25,13.27,21.98-1.58,6.4-6.37,11.15-12.23,12.98l.63-.52h0c4.18-1.79,7.45-5.29,8.56-9.84,.05-.21,.1-.41,.13-.6,.07-.18,.11-.36,.16-.53,1.65-6.69-1.9-13.4-8.02-15.5-1.29-.71-2.71-1.29-4.22-1.66-8.57-2.12-17.13,2.64-19.1,10.61-.92,3.74-.25,7.52,1.61,10.7,.04,.08,.09,.16,.15,.23t0,.02l.77,1.16Z"/>` +
      `<path fill="#5a5fd6" fill-opacity="0.90" d="M44.84,31.76c0,.36-.02,.7-.04,1.04-.56,6.26-6.01,11.16-12.65,11.16-.17,0-.34,0-.53-.02-4.56-.17-8.53-2.69-10.59-6.34-.21-.39-.4-.77-.57-1.17-.13-.28-.24-.57-.34-.86-.35-.99-.57-2.03-.64-3.11v-.02c-.02-.23-.02-.44-.02-.68,0-.78,.08-1.54,.23-2.28,.23-1.2,.65-2.33,1.22-3.37,1.89-3.45,5.45-5.93,9.65-6.43,.15-.02,.29-.04,.43-.05,.04,0,.07,0,.1,0,.35-.03,.7-.04,1.06-.04,.13,0,.26,0,.38,.01,.03,0,.06,0,.09,.01,.26,0,.53,.02,.79,.05,.28,.03,.56,.07,.84,.12,.03,0,.06,.01,.08,.01,.12,.01,.25,.03,.37,.05h.01c3.59,.7,6.61,2.85,8.39,5.78,.55,.89,1,1.87,1.27,2.88,.19,.64,.32,1.3,.4,1.98,.03,.15,.03,.29,.03,.44,.04,.28,.04,.58,.04,.85Z"/>` +
      `<path fill="#ffffff" fill-opacity="0.28" d="M43.01,28.68c-.28-.58-.61-1.14-.98-1.66-2.28-3.24-6.22-5.38-10.71-5.45h-.34c-3.53,.02-6.74,1.35-9.06,3.49-.36,.33-.7,.68-1.01,1.05,1.89-3.45,5.45-5.93,9.65-6.43,.15-.02,.29-.04,.43-.05,.04,0,.07,0,.1,0,.36-.03,.72-.05,1.08-.05,.13,0,.26,0,.36,.02,.03,0,.06,0,.09,.01,.26,0,.53,.02,.79,.05,.28,.03,.56,.07,.84,.12,.15,.02,.31,.03,.45,.06,0,0,.01-.01,.01,0,.11,.03,.22,.06,.33,.1,.02,.01,.05,.02,.07,.02,2.84,.97,5.2,2.88,6.69,5.33,.37,.66,.66,1.34,.87,2.06,.07,.19,.13,.39,.18,.59,.06,.24,.12,.49,.16,.75Z"/>` +
      `<path fill="#ffffff" fill-opacity="0.22" d="M44.43,30.25c-.46-.83-.99-1.61-1.58-2.32-.26-.32-.54-.62-.82-.91-2.35-2.38-5.45-3.82-8.82-3.82-.13,0-.25,0-.36,.02-6.34,.17-11.61,5.41-12.71,12.27-.01,.02-.01,.05-.02,.08-.35-.99-.57-2.03-.64-3.11v-.02c-.02-.23-.02-.44-.02-.68,0-.78,.08-1.54,.23-2.28,.51-1.62,1.27-3.11,2.23-4.42,2.11-2.91,5.17-4.91,8.64-5.38,.15-.02,.29-.04,.43-.05,.04,0,.07,0,.1,0,.36-.03,.72-.05,1.08-.05,.13,0,.26,0,.36,.02,.03,0,.06,0,.09,.01,.26,0,.53,.02,.79,.05,.28,.03,.56,.07,.84,.12,.03,0,.06,.01,.08,.01,.24,.04,.48,.09,.71,.15,.02,.01,.05,.02,.07,.02,3.62,.93,6.69,3.52,8.5,7.05,.15,.25,.29,.53,.4,.83,.19,.63,.32,1.29,.4,1.97,.02,.15,.02,.3,.02,.45Z"/>` +
      `<path fill="#b6c0ff" d="M37.03,47.7c-.2,.13-.42,.24-.63,.36-.48,.26-.98,.48-1.51,.67-.55,.22-1.14,.41-1.74,.55-.23,.06-.51,.12-.76,.16l-.14,.03c-.27,.04-.54,.08-.81,.11-2.54,.32-4.98-.08-7.08-.99-1.64-.92-3.14-2.11-4.44-3.51-.06-.07-.11-.16-.17-.24-.1-.13-.18-.27-.26-.41-.19-.3-.35-.62-.5-.95-.11-.26-.22-.52-.31-.8-.06-.23-.13-.47-.19-.71l18.54,5.73Z"/>` +
      `</svg>`;
  }

  function hexAlpha(hex, a) {
    const clean = (hex || '#5a5fd6').replace('#', '');
    const n = parseInt(clean.length === 6 ? clean : '5a5fd6', 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
  }

  const GLASS_DYNAMIC_KEY = 'glass_dynamic';

  function applyGlassDynamicTheme(lum, lightRgb) {
    const r = document.documentElement.style;
    const L = typeof lum === 'number' && Number.isFinite(lum) ? lum : 0.22;
    const isLight = L > 0.58;
    const lrgb = (Array.isArray(lightRgb) && lightRgb.length === 3)
      ? lightRgb.map((v) => Math.max(0, Math.min(255, Math.round(Number(v) || 0))))
      : (isLight ? [29, 90, 148] : [142, 166, 255]);

    let accentHex = isLight ? '#1d5a94' : '#7a8cff';
    let brandInk = '#ffffff';
    if (!isLight) {
      const accLum = (0.2126 * lrgb[0] + 0.7152 * lrgb[1] + 0.0722 * lrgb[2]) / 255;
      const mix = accLum > 0.32 ? lrgb : [122, 140, 255];
      accentHex = rgbToHex(mix);
      const effLum = (0.2126 * mix[0] + 0.7152 * mix[1] + 0.0722 * mix[2]) / 255;
      brandInk = effLum > 0.62 ? '#0b0b0d' : '#ffffff';
    }

    r.setProperty('color-scheme', isLight ? 'light' : 'dark');
    r.setProperty('--accent', accentHex);
    r.setProperty('--brand-ink', brandInk);
    r.setProperty('--accent-soft', isLight ? 'rgba(29, 90, 148, 0.20)' : hexAlpha(accentHex, 0.28));
    r.setProperty('--accent-text', isLight ? '#0f3f6c' : '#e6eeff');
    r.setProperty('--text', isLight ? '#102033' : '#f5f8ff');
    r.setProperty('--muted', isLight ? 'rgba(16, 32, 51, 0.70)' : 'rgba(236, 242, 255, 0.74)');
    r.setProperty('--pane', isLight ? 'rgba(255, 255, 255, 0.22)' : 'rgba(12, 16, 28, 0.22)');
    r.setProperty('--pane-strong', isLight ? 'rgba(255, 255, 255, 0.26)' : 'rgba(12, 16, 28, 0.26)');
    r.setProperty('--glass-bg', isLight
      ? 'linear-gradient(155deg, rgba(255, 255, 255, 0.24) 0%, rgba(242, 248, 255, 0.17) 100%)'
      : 'linear-gradient(155deg, rgba(16, 22, 36, 0.24) 0%, rgba(10, 14, 24, 0.17) 100%)');
    r.setProperty('--glass-strong-bg', isLight
      ? 'linear-gradient(160deg, rgba(255, 255, 255, 0.24) 0%, rgba(242, 248, 255, 0.18) 100%)'
      : 'linear-gradient(160deg, rgba(16, 22, 36, 0.24) 0%, rgba(10, 14, 24, 0.18) 100%)');
    r.setProperty('--glass-highlight', 'transparent');
    r.setProperty('--panel-hairline', isLight ? 'rgba(16, 32, 51, 0.22)' : 'rgba(255, 255, 255, 0.28)');
    r.setProperty('--glass-tile-bg', isLight
      ? 'linear-gradient(180deg, rgba(255, 255, 255, 0.30) 0%, rgba(244, 249, 255, 0.18) 100%)'
      : 'linear-gradient(180deg, rgba(255, 255, 255, 0.10) 0%, rgba(255, 255, 255, 0.04) 100%)');
    r.setProperty('--pane-hover', isLight ? 'rgba(16, 32, 51, 0.09)' : 'rgba(255, 255, 255, 0.12)');
    r.setProperty('--border', isLight ? 'rgba(16, 32, 51, 0.18)' : 'rgba(255, 255, 255, 0.20)');
    r.setProperty('--border-strong', isLight ? 'rgba(16, 32, 51, 0.30)' : 'rgba(255, 255, 255, 0.34)');
    r.setProperty('--term-prompt', isLight ? '#0f3f6c' : '#dce6ff');
    r.setProperty('--shadow', isLight
      ? '0 4px 12px rgba(16, 32, 51, 0.11), 0 1px 3px rgba(16, 32, 51, 0.06)'
      : '0 6px 16px rgba(0, 0, 0, 0.34), 0 1px 3px rgba(0, 0, 0, 0.18)');
    document.body.classList.toggle('theme-sill', isLight);
    document.body.classList.add('theme-glass-dynamic');
    return { key: GLASS_DYNAMIC_KEY, name: 'Glass Dynamic', light: isLight };
  }

  function applyThemeVars(key) {
    if (String(key || '').trim().toLowerCase() === GLASS_DYNAMIC_KEY) {
      return applyGlassDynamicTheme(0.22);
    }
    document.body.classList.remove('theme-glass-dynamic');
    const t = THEMES[key] || THEMES.sill;
    const r = document.documentElement.style;
    r.setProperty('color-scheme', t.light ? 'light' : 'dark');
    r.setProperty('--bg-a', t.a);
    r.setProperty('--bg-b', t.b);
    r.setProperty('--bg-c', t.c);
    r.setProperty('--accent', t.accent);
    r.setProperty('--brand-ink', t.brandInk || '#ffffff');
    r.setProperty('--accent-soft', t.light ? 'rgba(29, 90, 148, 0.16)' : hexAlpha(t.accent, 0.24));
    r.setProperty('--accent-text', t.light ? '#0f3f6c' : t.prompt);
    r.setProperty('--text', t.text);
    r.setProperty('--muted', t.muted);
    r.setProperty('--pane', t.pane);
    r.setProperty('--pane-strong', t.strong);
    r.setProperty('--glass-bg', t.light
      ? 'linear-gradient(155deg, rgba(252, 253, 255, 0.91) 0%, rgba(242, 246, 251, 0.87) 60%, rgba(246, 243, 236, 0.86) 100%)'
      : `linear-gradient(155deg, ${hexAlpha(t.b, 0.89)} 0%, ${hexAlpha(t.a, 0.92)} 100%)`);
    r.setProperty('--glass-strong-bg', t.light
      ? 'linear-gradient(160deg, rgba(252, 254, 255, 0.96) 0%, rgba(243, 247, 253, 0.93) 56%, rgba(244, 242, 238, 0.95) 100%)'
      : `linear-gradient(160deg, ${hexAlpha(t.b, 0.94)} 0%, ${hexAlpha(t.a, 0.96)} 100%)`);
    r.setProperty('--glass-highlight', 'transparent');
    r.setProperty('--panel-hairline', t.light
      ? 'rgba(16, 32, 51, 0.14)'
      : 'rgba(255, 255, 255, 0.22)');
    r.setProperty('--glass-tile-bg', t.light
      ? 'linear-gradient(180deg, rgba(255, 255, 255, 0.76) 0%, rgba(244, 247, 252, 0.68) 100%)'
      : 'linear-gradient(180deg, rgba(255, 255, 255, 0.06) 0%, rgba(255, 255, 255, 0.03) 100%)');
    r.setProperty('--pane-hover', t.light ? 'rgba(16, 32, 51, 0.065)' : 'rgba(255, 255, 255, 0.085)');
    r.setProperty('--border', t.border);
    r.setProperty('--border-strong', t.borderStrong);
    r.setProperty('--term-prompt', t.prompt);
    r.setProperty('--term-bar', t.bar);
    r.setProperty('--glow-col', t.glow);
    r.setProperty('--shadow', t.light
      ? '0 4px 10px rgba(16, 32, 51, 0.09), 0 1px 3px rgba(16, 32, 51, 0.05)'
      : '0 4px 10px rgba(0, 0, 0, 0.28), 0 1px 3px rgba(0, 0, 0, 0.16)');
    document.body.classList.toggle('theme-sill', Boolean(t.light));
    return t;
  }

  /* 24-Hour Dynamic Theme Cycle stops (mirrors docs/juno_os_24_hour_dynamic_theme_wallpaper.html
   * using canonical vendor/juno_v2 hexes across all 10 official Juno themes). */
  const CYCLE_24H_STOPS = [
    { id: 'mirage',  name: 'Sleep Mirage',     mood: 'Quiet Midnight',   hour: 0.0,  a: '#0b0b0d', b: '#17171a', c: '#36363d', accent: '#d8d8d2', fx: 'mist'     },
    { id: 'far',     name: 'Far Side',         mood: 'Deep Night',       hour: 2.5,  a: '#12101c', b: '#1d1b33', c: '#3b3c70', accent: '#4a5cc0', fx: 'stars'    },
    { id: 'paul',    name: "Paul's Blue",      mood: 'Blue Hour',        hour: 5.0,  a: '#0a1329', b: '#0f2342', c: '#1a3f6b', accent: '#0b72a8', fx: 'horizon'  },
    { id: 'cherry',  name: 'Cherry Bough',     mood: 'Rosy Dawn',        hour: 7.0,  a: '#1a0c13', b: '#2d1521', c: '#7d3c50', accent: '#b03d59', fx: 'petals'   },
    { id: 'sill',    name: 'Window Sill',      mood: 'Morning Light',    hour: 9.5,  a: '#c2d3e6', b: '#d9e5f2', c: '#eef4fa', accent: '#1d5a94', fx: 'sunbeams' },
    { id: 'sill',    name: 'Window Sill',      mood: 'High Noon',        hour: 12.2, a: '#c7d8ea', b: '#dde8f4', c: '#f2f7fc', accent: '#1d5a94', fx: 'sunbeams' },
    { id: 'paris',   name: 'Raining Paris',    mood: 'Afternoon Shower', hour: 14.5, a: '#070c17', b: '#13233b', c: '#365884', accent: '#286aa4', fx: 'rain'     },
    { id: 'golden',  name: 'Golden Shadows',   mood: 'Golden Hour',      hour: 17.0, a: '#070a47', b: '#10146e', c: '#2f35b8', accent: '#e8a117', fx: 'golden'   },
    { id: 'warm',    name: 'Warm Hue',         mood: 'Crimson Dusk',     hour: 19.0, a: '#151236', b: '#221c5a', c: '#46399c', accent: '#c9453b', fx: 'embers'   },
    { id: 'lantern', name: 'Japanese Lantern', mood: 'Lantern Evening',  hour: 20.5, a: '#110a06', b: '#21150e', c: '#593520', accent: '#a84217', fx: 'lanterns' },
    { id: 'cool',    name: 'Cool Ambient',     mood: 'Late Night Wave',  hour: 22.5, a: '#0e1030', b: '#181b4a', c: '#353a9c', accent: '#5a5fd6', fx: 'aurora'   }
  ];

  function hexToRgbTuple(hex) {
    const clean = (hex || '#0e1030').replace('#', '');
    const n = parseInt(clean.length === 6 ? clean : '0e1030', 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  function rgbToHex(rgb) {
    const toH = (v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0');
    return `#${toH(rgb[0])}${toH(rgb[1])}${toH(rgb[2])}`;
  }

  function smoothstep(t) {
    const c = Math.max(0, Math.min(1, t));
    return c * c * (3 - 2 * c);
  }

  function lerpRgb(c1, c2, t) {
    return [
      Math.round(c1[0] + (c2[0] - c1[0]) * t),
      Math.round(c1[1] + (c2[1] - c1[1]) * t),
      Math.round(c1[2] + (c2[2] - c1[2]) * t)
    ];
  }

  const PARSED_CYCLE_STOPS = CYCLE_24H_STOPS.map((s) => ({
    ...s,
    min: s.hour * 60,
    rgbA: hexToRgbTuple(s.a),
    rgbB: hexToRgbTuple(s.b),
    rgbC: hexToRgbTuple(s.c),
    rgbAcc: hexToRgbTuple(s.accent)
  }));

  function sample24hCycle(minutes) {
    let rawMin = minutes;
    if (typeof rawMin !== 'number' || Number.isNaN(rawMin)) {
      const now = new Date();
      rawMin = now.getHours() * 60 + now.getMinutes() + now.getSeconds() / 60;
    }
    const m = ((rawMin % 1440) + 1440) % 1440;
    let idx = PARSED_CYCLE_STOPS.length - 1;
    for (let i = 0; i < PARSED_CYCLE_STOPS.length; i++) {
      if (m >= PARSED_CYCLE_STOPS[i].min) idx = i;
    }
    const curr = PARSED_CYCLE_STOPS[idx];
    const next = PARSED_CYCLE_STOPS[(idx + 1) % PARSED_CYCLE_STOPS.length];
    const nextMin = next.min > curr.min ? next.min : next.min + 1440;
    const span = Math.max(1, nextMin - curr.min);
    const elapsed = m >= curr.min ? (m - curr.min) : (m + 1440 - curr.min);
    const t = smoothstep(elapsed / span);

    const a = lerpRgb(curr.rgbA, next.rgbA, t);
    const b = lerpRgb(curr.rgbB, next.rgbB, t);
    const c = lerpRgb(curr.rgbC, next.rgbC, t);
    const accent = lerpRgb(curr.rgbAcc, next.rgbAcc, t);
    const lum = (0.2126 * b[0] + 0.7152 * b[1] + 0.0722 * b[2]) / 255;
    const isLight = lum > 0.58;

    const fxWeights = {};
    fxWeights[curr.fx] = (fxWeights[curr.fx] || 0) + (1 - t);
    fxWeights[next.fx] = (fxWeights[next.fx] || 0) + t;

    const dominant = t >= 0.55 ? next : curr;
    return {
      curr, next, dominant, t,
      a, b, c, accent,
      bgA: rgbToHex(a), bgB: rgbToHex(b), bgC: rgbToHex(c), accentHex: rgbToHex(accent),
      avgLum: lum, isLight, fxWeights, minutes: m
    };
  }

  function applyDynamicPalette(sample) {
    if (!sample) return;
    const r = document.documentElement.style;
    const { bgA, bgB, bgC, accentHex, accent, isLight } = sample;
    r.setProperty('color-scheme', isLight ? 'light' : 'dark');
    const accLum = (0.2126 * accent[0] + 0.7152 * accent[1] + 0.0722 * accent[2]) / 255;
    r.setProperty('--bg-a', bgA);
    r.setProperty('--bg-b', bgB);
    r.setProperty('--bg-c', bgC);
    r.setProperty('--accent', accentHex);
    r.setProperty('--brand-ink', accLum > 0.62 ? '#0b0b0d' : '#ffffff');
    r.setProperty('--accent-soft', isLight ? `rgba(${accent[0]}, ${accent[1]}, ${accent[2]}, 0.16)` : `rgba(${accent[0]}, ${accent[1]}, ${accent[2]}, 0.25)`);
    r.setProperty('--accent-text', isLight ? '#0f3f6c' : accentHex);
    r.setProperty('--text', isLight ? '#102033' : '#eef3ff');
    r.setProperty('--muted', isLight ? '#293d54' : 'rgba(232, 238, 252, 0.66)');
    r.setProperty('--border', isLight ? 'rgba(16, 32, 51, 0.14)' : 'rgba(255, 255, 255, 0.16)');
    r.setProperty('--border-strong', isLight ? 'rgba(16, 32, 51, 0.22)' : 'rgba(255, 255, 255, 0.24)');
    r.setProperty('--panel-hairline', isLight ? 'rgba(16, 32, 51, 0.14)' : 'rgba(255, 255, 255, 0.22)');
    r.setProperty('--glass-bg', isLight
      ? 'linear-gradient(155deg, rgba(252, 253, 255, 0.90) 0%, rgba(242, 246, 251, 0.86) 100%)'
      : `linear-gradient(155deg, ${hexAlpha(bgB, 0.88)} 0%, ${hexAlpha(bgA, 0.92)} 100%)`);
    r.setProperty('--glass-strong-bg', isLight
      ? 'linear-gradient(160deg, rgba(252, 254, 255, 0.96) 0%, rgba(243, 247, 253, 0.93) 100%)'
      : `linear-gradient(160deg, ${hexAlpha(bgB, 0.94)} 0%, ${hexAlpha(bgA, 0.96)} 100%)`);
    r.setProperty('--glass-highlight', 'transparent');
    r.setProperty('--shadow', isLight
      ? '0 4px 10px rgba(16, 32, 51, 0.09), 0 1px 3px rgba(16, 32, 51, 0.05)'
      : '0 4px 10px rgba(0, 0, 0, 0.28), 0 1px 3px rgba(0, 0, 0, 0.16)');
    r.setProperty('--pane-hover', isLight ? 'rgba(16, 32, 51, 0.065)' : 'rgba(255, 255, 255, 0.085)');
    document.body.classList.toggle('theme-sill', Boolean(isLight));
  }

  /* Apply true background-luminance auto-contrast (> 0.58 -> dark ink #102033, <= 0.58 -> light ink #f5f8ff)
   * while preserving the user's chosen theme accent color across Picture, Slideshow, Video, Solid, and Theme modes. */
  function applyWallpaperContrast(luminance, themeKey) {
    if (String(themeKey || '').trim().toLowerCase() === GLASS_DYNAMIC_KEY) {
      const res = applyGlassDynamicTheme(luminance);
      return { isLight: res.light, luminance: typeof luminance === 'number' ? luminance : 0.22 };
    }
    document.body.classList.remove('theme-glass-dynamic');
    const baseTheme = THEMES[themeKey] || THEMES.sill;
    const lum = (typeof luminance === 'number' && Number.isFinite(luminance))
      ? luminance
      : (baseTheme.light ? 0.85 : 0.17);
    const bright = lum > 0.58;

    if (bright) {
      applyThemeVars('sill');
      const r = document.documentElement.style;
      r.setProperty('--text', '#102033');
      r.setProperty('--muted', 'rgba(16, 32, 51, 0.78)');
      if (!baseTheme.light) {
        const accRgb = hexToRgbTuple(baseTheme.accent);
        const accLum = (0.2126 * accRgb[0] + 0.7152 * accRgb[1] + 0.0722 * accRgb[2]) / 255;
        r.setProperty('--accent', baseTheme.accent);
        r.setProperty('--brand-ink', accLum > 0.62 ? '#102033' : '#ffffff');
        r.setProperty('--accent-soft', hexAlpha(baseTheme.accent, 0.16));
        r.setProperty('--accent-text', accLum > 0.52 ? '#102033' : baseTheme.accent);
      }
      document.body.classList.add('theme-sill');
      return { isLight: true, luminance: lum };
    }

    // Dark background (luminance <= 0.58): ensure dark frosted glass + crisp #f5f8ff light ink
    const darkKey = baseTheme.light ? 'cool' : baseTheme.key;
    applyThemeVars(darkKey);
    const r = document.documentElement.style;
    r.setProperty('--text', '#f5f8ff');
    r.setProperty('--muted', 'rgba(245, 248, 255, 0.74)');
    document.body.classList.remove('theme-sill');
    return { isLight: false, luminance: lum };
  }

  function postShell(payload) {
    try {
      if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.junoShell) {
        window.webkit.messageHandlers.junoShell.postMessage(JSON.stringify(payload));
        return true;
      }
    } catch (_) {}
    return false;
  }

  window.JUNO_THEME_ORDER = THEME_ORDER;
  window.JUNO_THEMES = THEMES;
  window.JUNO_GLASS_DYNAMIC_KEY = GLASS_DYNAMIC_KEY;
  window.JUNO_CYCLE_STOPS = CYCLE_24H_STOPS;
  window.junoClamPearlSvg = clamPearlSvg;
  window.junoHexAlpha = hexAlpha;
  window.junoApplyTheme = applyThemeVars;
  window.junoApplyGlassDynamic = applyGlassDynamicTheme;
  window.junoApplyWallpaperContrast = applyWallpaperContrast;
  window.junoSample24hCycle = sample24hCycle;
  window.junoApplyDynamicPalette = applyDynamicPalette;
  window.junoPostShell = postShell;
})();
