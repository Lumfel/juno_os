/* Juno OS 1.0 Phase 4 — Shared Optical Liquid Glass SDF Refraction Engine.
 * Reference-grounded in docs/juno_os_liquid_glass_optical_light_refraction_prototype.html.
 * Zero bundled paintings, zero backdrop-filter, zero continuous requestAnimationFrame loops:
 * renders one-shot on panel open, resize, wallpaper/light change, or optics slider tweak (0% idle CPU).
 */
(function () {
  const BUF_W = 240;
  const BUF_H = 150;

  const sharpCanvas = document.createElement('canvas');
  sharpCanvas.width = BUF_W;
  sharpCanvas.height = BUF_H;
  const sharpCtx = sharpCanvas.getContext('2d', { willReadFrequently: true });

  const fieldCache = new WeakMap();
  const bufferState = {
    sig: '',
    sharpPixels: null,
    blurPixels: null,
    lightX: 0.28,
    lightY: 0.20,
    lightRgb: [255, 248, 232],
    avgLum: 0.84,
    isLight: true,
    source: 'theme',
    pendingImg: null
  };

  function clamp(v, lo, hi) {
    return v < lo ? lo : (v > hi ? hi : v);
  }

  function hexToRgb(raw) {
    const clean = String(raw || '#d9e5f2').replace('#', '').trim();
    const n = parseInt(clean.length === 6 ? clean : 'd9e5f2', 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  /* Fast 2-pass separable box blur on 240x150 RGBA Uint8ClampedArray (~0.5ms, zero Cairo ctx.filter quirks) */
  function boxBlurRgba(src, w, h, radius) {
    const r = Math.max(1, Math.min(10, radius | 0));
    const tmp = new Uint8ClampedArray(src.length);
    const dst = new Uint8ClampedArray(src.length);
    const win = r * 2 + 1;

    // Horizontal pass
    for (let y = 0; y < h; y++) {
      const rowOff = y * w;
      let sr = 0, sg = 0, sb = 0;
      for (let k = -r; k <= r; k++) {
        const cx = clamp(k, 0, w - 1);
        const o = (rowOff + cx) * 4;
        sr += src[o]; sg += src[o + 1]; sb += src[o + 2];
      }
      for (let x = 0; x < w; x++) {
        const o = (rowOff + x) * 4;
        tmp[o] = (sr / win) | 0;
        tmp[o + 1] = (sg / win) | 0;
        tmp[o + 2] = (sb / win) | 0;
        tmp[o + 3] = 255;

        const xRem = clamp(x - r, 0, w - 1);
        const xAdd = clamp(x + r + 1, 0, w - 1);
        const oRem = (rowOff + xRem) * 4;
        const oAdd = (rowOff + xAdd) * 4;
        sr += src[oAdd] - src[oRem];
        sg += src[oAdd + 1] - src[oRem + 1];
        sb += src[oAdd + 2] - src[oRem + 2];
      }
    }

    // Vertical pass
    for (let x = 0; x < w; x++) {
      let sr = 0, sg = 0, sb = 0;
      for (let k = -r; k <= r; k++) {
        const cy = clamp(k, 0, h - 1);
        const o = (cy * w + x) * 4;
        sr += tmp[o]; sg += tmp[o + 1]; sb += tmp[o + 2];
      }
      for (let y = 0; y < h; y++) {
        const o = (y * w + x) * 4;
        dst[o] = (sr / win) | 0;
        dst[o + 1] = (sg / win) | 0;
        dst[o + 2] = (sb / win) | 0;
        dst[o + 3] = 255;

        const yRem = clamp(y - r, 0, h - 1);
        const yAdd = clamp(y + r + 1, 0, h - 1);
        const oRem = (yRem * w + x) * 4;
        const oAdd = (yAdd * w + x) * 4;
        sr += tmp[oAdd] - tmp[oRem];
        sg += tmp[oAdd + 1] - tmp[oRem + 1];
        sb += tmp[oAdd + 2] - tmp[oRem + 2];
      }
    }
    return dst;
  }

  /* Analyze a downscaled wallpaper ImageData to find dominant bright light source & average luminance */
  function analyzeLightSource(imgData, w, h) {
    const d = imgData.data;
    let sumX = 0, sumY = 0, sumW = 0;
    let rSum = 0, gSum = 0, bSum = 0;
    let lumTotal = 0, count = 0;
    for (let y = 0; y < h; y += 2) {
      for (let x = 0; x < w; x += 2) {
        const i = (y * w + x) * 4;
        const r = d[i], g = d[i + 1], b = d[i + 2];
        const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
        lumTotal += lum;
        count++;
        const wt = Math.pow(lum, 5.0);
        if (wt > 0.015) {
          sumX += (x / w) * wt;
          sumY += (y / h) * wt;
          sumW += wt;
          rSum += r * wt;
          gSum += g * wt;
          bSum += b * wt;
        }
      }
    }
    const avgLum = count > 0 ? (lumTotal / count) : 0.25;
    if (sumW > 0.001) {
      return {
        lightX: Number((sumX / sumW).toFixed(4)),
        lightY: Number((sumY / sumW).toFixed(4)),
        lightRgb: [
          clamp(Math.round(rSum / sumW), 0, 255),
          clamp(Math.round(gSum / sumW), 0, 255),
          clamp(Math.round(bSum / sumW), 0, 255)
        ],
        avgLum: Number(avgLum.toFixed(4)),
        isLight: avgLum > 0.56
      };
    }
    return {
      lightX: 0.30,
      lightY: 0.22,
      lightRgb: [220, 232, 255],
      avgLum: Number(avgLum.toFixed(4)),
      isLight: avgLum > 0.56
    };
  }

  /* Rounded-rectangle Signed Distance Field (SDF) + bevel normal/curvature cache */
  function getPanelField(canvasEl, w, h, radiusPx, bevelPx) {
    const cached = fieldCache.get(canvasEl);
    if (
      cached &&
      cached.w === w &&
      cached.h === h &&
      Math.abs(cached.r - radiusPx) < 0.5 &&
      Math.abs(cached.b - bevelPx) < 0.5
    ) {
      return cached;
    }

    const total = w * h;
    const gxArr = new Float32Array(total);
    const gyArr = new Float32Array(total);
    const curveArr = new Float32Array(total);
    const maskArr = new Uint8Array(total);

    const hw = w * 0.5;
    const hh = h * 0.5;
    const r = Math.min(radiusPx, hw - 1, hh - 1);
    const bev = Math.max(2, bevelPx);

    for (let y = 0; y < h; y++) {
      const py = y - hh + 0.5;
      const ay = Math.abs(py) - (hh - r);
      const qy = ay > 0 ? ay : 0;
      const rowOff = y * w;

      for (let x = 0; x < w; x++) {
        const px = x - hw + 0.5;
        const ax = Math.abs(px) - (hw - r);
        const qx = ax > 0 ? ax : 0;

        const sdf = Math.hypot(qx, qy) + Math.min(Math.max(ax, ay), 0) - r;
        const idx = rowOff + x;
        // Fill full canvas alpha (255) so CSS `border-radius: inherit; overflow: hidden` clips corners
        // at native full DPI without any half-resolution upscaled SDF corner stair-step or halo fringe.
        maskArr[idx] = 255;

        const distFromEdge = sdf < 0 ? -sdf : 0;
        if (distFromEdge < bev) {
          const u = 1 - distFromEdge / bev;
          curveArr[idx] = u * u * (1.85 - 0.85 * u);
          if (qx > 0 || qy > 0) {
            const len = Math.hypot(qx, qy) || 1;
            gxArr[idx] = (px < 0 ? -1 : 1) * (qx / len);
            gyArr[idx] = (py < 0 ? -1 : 1) * (qy / len);
          } else if (ax > ay) {
            gxArr[idx] = px < 0 ? -1 : 1;
            gyArr[idx] = 0;
          } else {
            gxArr[idx] = 0;
            gyArr[idx] = py < 0 ? -1 : 1;
          }
        }
      }
    }

    const field = { w, h, r: radiusPx, b: bevelPx, gxArr, gyArr, curveArr, maskArr };
    fieldCache.set(canvasEl, field);
    return field;
  }

  function paintProceduralWallpaper(payload) {
    const bgA = (payload && payload.bgA) || '#c2d3e6';
    const bgB = (payload && payload.bgB) || '#d9e5f2';
    const bgC = (payload && payload.bgC) || '#eef4fa';
    const lx = clamp(Number(payload && payload.lightX != null ? payload.lightX : 0.28), 0, 1);
    const ly = clamp(Number(payload && payload.lightY != null ? payload.lightY : 0.20), 0, 1);
    const lrgb = (payload && Array.isArray(payload.lightRgb) && payload.lightRgb.length === 3)
      ? payload.lightRgb
      : [255, 248, 232];

    const grad = sharpCtx.createLinearGradient(0, 0, BUF_W, BUF_H);
    grad.addColorStop(0, bgA);
    grad.addColorStop(0.55, bgB);
    grad.addColorStop(1, bgC);
    sharpCtx.fillStyle = grad;
    sharpCtx.fillRect(0, 0, BUF_W, BUF_H);

    // Dominant light source radial bloom so bevel caustics catch authentic chromatic variation
    const glow = sharpCtx.createRadialGradient(
      lx * BUF_W, ly * BUF_H, 4,
      lx * BUF_W, ly * BUF_H, BUF_W * 0.62
    );
    glow.addColorStop(0, `rgba(${lrgb[0]}, ${lrgb[1]}, ${lrgb[2]}, 0.72)`);
    glow.addColorStop(0.5, `rgba(${lrgb[0]}, ${lrgb[1]}, ${lrgb[2]}, 0.22)`);
    glow.addColorStop(1, `rgba(${lrgb[0]}, ${lrgb[1]}, ${lrgb[2]}, 0)`);
    sharpCtx.fillStyle = glow;
    sharpCtx.fillRect(0, 0, BUF_W, BUF_H);

    const sharpImg = sharpCtx.getImageData(0, 0, BUF_W, BUF_H);
    bufferState.sharpPixels = sharpImg.data;
    bufferState.blurPixels = boxBlurRgba(sharpImg.data, BUF_W, BUF_H, 4);
  }

  function payloadSig(payload) {
    if (!payload) return 'none';
    const du = String(payload.dataUrl || '');
    const lrgb = Array.isArray(payload.lightRgb) ? payload.lightRgb.join(',') : '';
    return [
      payload.source || '',
      payload.bgA || '',
      payload.bgB || '',
      payload.bgC || '',
      payload.lightX || '',
      payload.lightY || '',
      lrgb,
      du.length,
      du ? du.slice(-24) : ''
    ].join('|');
  }

  function syncBufferMeta(payload) {
    bufferState.source = String((payload && payload.source) || 'theme');
    bufferState.lightX = clamp(Number(payload && payload.lightX != null ? payload.lightX : 0.28), 0, 1);
    bufferState.lightY = clamp(Number(payload && payload.lightY != null ? payload.lightY : 0.20), 0, 1);
    bufferState.lightRgb = (payload && Array.isArray(payload.lightRgb) && payload.lightRgb.length === 3)
      ? payload.lightRgb.map((c) => clamp(Math.round(Number(c) || 0), 0, 255))
      : [255, 248, 232];
    bufferState.avgLum = clamp(Number(payload && payload.avgLum != null ? payload.avgLum : 0.82), 0, 1);
    bufferState.isLight = Boolean(payload && typeof payload.isLight === 'boolean' ? payload.isLight : bufferState.avgLum > 0.56);
  }

  function ensureBuffers(payload, onDecoded) {
    const sig = payloadSig(payload);
    if (sig === bufferState.sig && bufferState.sharpPixels && bufferState.blurPixels) {
      return true;
    }
    bufferState.sig = sig;
    syncBufferMeta(payload);
    paintProceduralWallpaper(payload);

    const dataUrl = String((payload && payload.dataUrl) || '').trim();
    if (dataUrl && dataUrl.startsWith('data:image/')) {
      const img = new Image();
      bufferState.pendingImg = img;
      img.onload = function () {
        if (bufferState.pendingImg !== img) return;
        try {
          sharpCtx.clearRect(0, 0, BUF_W, BUF_H);
          const sw = img.naturalWidth || BUF_W;
          const sh = img.naturalHeight || BUF_H;
          const sc = Math.max(BUF_W / sw, BUF_H / sh);
          const dw = sw * sc;
          const dh = sh * sc;
          sharpCtx.drawImage(img, (BUF_W - dw) * 0.5, (BUF_H - dh) * 0.5, dw, dh);
          const sharpImg = sharpCtx.getImageData(0, 0, BUF_W, BUF_H);
          bufferState.sharpPixels = sharpImg.data;
          bufferState.blurPixels = boxBlurRgba(sharpImg.data, BUF_W, BUF_H, 4);
          if (typeof onDecoded === 'function') onDecoded();
        } catch (_) {}
      };
      img.src = dataUrl;
    }
    return true;
  }

  function sampleBilinear(pixels, u, v, out) {
    const fx = clamp(u, 0, 1) * (BUF_W - 1);
    const fy = clamp(v, 0, 1) * (BUF_H - 1);
    const x0 = fx | 0;
    const y0 = fy | 0;
    const x1 = x0 + 1 < BUF_W ? x0 + 1 : x0;
    const y1 = y0 + 1 < BUF_H ? y0 + 1 : y0;
    const tx = fx - x0;
    const ty = fy - y0;
    const w00 = (1 - tx) * (1 - ty);
    const w10 = tx * (1 - ty);
    const w01 = (1 - tx) * ty;
    const w11 = tx * ty;

    const i00 = (y0 * BUF_W + x0) * 4;
    const i10 = (y0 * BUF_W + x1) * 4;
    const i01 = (y1 * BUF_W + x0) * 4;
    const i11 = (y1 * BUF_W + x1) * 4;

    out[0] = pixels[i00] * w00 + pixels[i10] * w10 + pixels[i01] * w01 + pixels[i11] * w11;
    out[1] = pixels[i00 + 1] * w00 + pixels[i10 + 1] * w10 + pixels[i01 + 1] * w01 + pixels[i11 + 1] * w11;
    out[2] = pixels[i00 + 2] * w00 + pixels[i10 + 2] * w10 + pixels[i01 + 2] * w01 + pixels[i11 + 2] * w11;
  }

  function renderOpticalPanelNow(cfg) {
    const { panelEl, canvasEl, payload, region, radiusCss, bevelCss, options } = cfg;
    if (!panelEl || !canvasEl) return;

    const opt = options || {};
    const enabled = opt.enabled !== false && !opt.isCompact;
    if (!enabled) {
      canvasEl.classList.add('refract-hidden');
      panelEl.classList.remove('has-optics');
      return;
    }

    const rect = panelEl.getBoundingClientRect();
    if (rect.width < 16 || rect.height < 16) return;

    ensureBuffers(payload, () => renderOpticalPanelNow(cfg));
    const sharpPixels = bufferState.sharpPixels;
    const blurPixels = bufferState.blurPixels;
    if (!sharpPixels || !blurPixels) return;

    // Render at crisp half-res (clamped) for fast ~2-4ms one-shot painting with zero idle CPU
    const scale = Math.min(0.5, 440 / rect.width, 380 / rect.height);
    const pw = Math.max(16, Math.round(rect.width * scale));
    const ph = Math.max(16, Math.round(rect.height * scale));
    if (canvasEl.width !== pw || canvasEl.height !== ph) {
      canvasEl.width = pw;
      canvasEl.height = ph;
    }

    const ctx = canvasEl.getContext('2d');
    if (!ctx) return;

    const clampedBevelCss = Math.min(8, Math.max(4, bevelCss || 7));
    const radiusPx = Math.max(2, (radiusCss || 22) * scale);
    const bevelPx = Math.max(2, clampedBevelCss * scale);
    const field = getPanelField(canvasEl, pw, ph, radiusPx, bevelPx);
    const { gxArr, gyArr, curveArr, maskArr } = field;

    const reg = region || { leftFrac: 0.25, topFrac: 0.25, widthFrac: 0.5, heightFrac: 0.5 };
    const strength = clamp(Number(opt.strength != null ? opt.strength : 78), 0, 100) / 100;
    const prism = clamp(Number(opt.prism != null ? opt.prism : 68), 0, 100) / 100;
    const caustic = clamp(Number(opt.caustic != null ? opt.caustic : 80), 0, 100) / 100;

    // Normalized vector from panel center toward wallpaper's brightest light source
    const pcx = reg.leftFrac + reg.widthFrac * 0.5;
    const pcy = reg.topFrac + reg.heightFrac * 0.5;
    let ldx = bufferState.lightX - pcx;
    let ldy = bufferState.lightY - pcy;
    const lLen = Math.hypot(ldx, ldy) || 1;
    ldx /= lLen;
    ldy /= lLen;

    const [lr, lg, lb] = bufferState.lightRgb;
    const isLightUi = typeof opt.isLightTheme === 'boolean' ? opt.isLightTheme : bufferState.isLight;

    // Uniform frosted veil across interior and edge (zero bright/milky perimeter band around panel corners)
    const veilRgb = isLightUi ? [246, 250, 255] : hexToRgb((payload && payload.bgA) || '#0e1030');
    const interiorVeil = isLightUi ? 0.82 : 0.85;
    const bevelVeil = interiorVeil;

    const dispU = (strength * 0.016);
    const prismU = (prism * 0.0045);
    const causticGain = caustic * 0.05;

    const outImg = ctx.createImageData(pw, ph);
    const dst = outImg.data;
    const sB = [0, 0, 0];
    const sR = [0, 0, 0];
    const sG = [0, 0, 0];
    const sBl = [0, 0, 0];

    for (let y = 0; y < ph; y++) {
      const vBase = reg.topFrac + (y / ph) * reg.heightFrac;
      const rowOff = y * pw;
      for (let x = 0; x < pw; x++) {
        const idx = rowOff + x;
        const mAlpha = maskArr[idx];
        const o = idx * 4;
        if (mAlpha === 0) {
          dst[o] = 0; dst[o + 1] = 0; dst[o + 2] = 0; dst[o + 3] = 0;
          continue;
        }

        const uBase = reg.leftFrac + (x / pw) * reg.widthFrac;
        const c = curveArr[idx];

        let rr, gg, bb;
        if (c > 0.002) {
          const gx = gxArr[idx];
          const gy = gyArr[idx];
          const baseDisp = c * dispU;
          const pDisp = c * prismU;

          // Optical chromatic dispersion across curved SDF bevel (R, G, B bend slightly differently)
          sampleBilinear(sharpPixels, uBase - gx * (baseDisp + pDisp), vBase - gy * (baseDisp + pDisp), sR);
          sampleBilinear(sharpPixels, uBase - gx * baseDisp, vBase - gy * baseDisp, sG);
          sampleBilinear(sharpPixels, uBase - gx * (baseDisp - pDisp), vBase - gy * (baseDisp - pDisp), sBl);
          sampleBilinear(blurPixels, uBase, vBase, sB);

          const sharpMix = c * 1.15 > 1 ? 1 : c * 1.15;
          const invMix = 1 - sharpMix;
          rr = sB[0] * invMix + sR[0] * sharpMix;
          gg = sB[1] * invMix + sG[1] * sharpMix;
          bb = sB[2] * invMix + sBl[2] * sharpMix;

          // Blend translucent frost veil (thinner on the curved optical bevel so light bends crisply)
          const veil = interiorVeil * (1 - c) + bevelVeil * c;
          const keep = 1 - veil;
          rr = rr * keep + veilRgb[0] * veil;
          gg = gg * keep + veilRgb[1] * veil;
          bb = bb * keep + veilRgb[2] * veil;

          // Subtle directional wallpaper warmth only (zero white/milky rim ring)
          const facing = Math.max(0, gx * ldx + gy * ldy);
          const rimSpec = (c * c * c * c) * (facing * facing * facing) * causticGain;
          if (rimSpec > 0.002) {
            rr += (lr - rr) * rimSpec;
            gg += (lg - gg) * rimSpec;
            bb += (lb - bb) * rimSpec;
          }
        } else {
          // Flat interior frosted glass body (subtle optical warmth + steady legibility)
          sampleBilinear(blurPixels, uBase, vBase, sB);
          const keep = 1 - interiorVeil;
          rr = sB[0] * keep + veilRgb[0] * interiorVeil;
          gg = sB[1] * keep + veilRgb[1] * interiorVeil;
          bb = sB[2] * keep + veilRgb[2] * interiorVeil;
        }

        dst[o] = rr > 255 ? 255 : (rr < 0 ? 0 : rr);
        dst[o + 1] = gg > 255 ? 255 : (gg < 0 ? 0 : gg);
        dst[o + 2] = bb > 255 ? 255 : (bb < 0 ? 0 : bb);
        dst[o + 3] = mAlpha;
      }
    }

    ctx.putImageData(outImg, 0, 0);
    canvasEl.classList.remove('refract-hidden');
    panelEl.classList.add('has-optics');
  }

  function regionForDock(edge, panelEl) {
    const e = (edge || 'bottom').toLowerCase();
    const rect = panelEl ? panelEl.getBoundingClientRect() : null;
    if (e === 'top') {
      const wf = rect ? clamp(rect.width / 1280, 0.28, 0.86) : 0.56;
      return { leftFrac: (1 - wf) * 0.5, topFrac: 0.015, widthFrac: wf, heightFrac: 0.075 };
    }
    if (e === 'left') {
      return { leftFrac: 0.01, topFrac: 0.16, widthFrac: 0.055, heightFrac: 0.68 };
    }
    if (e === 'right') {
      return { leftFrac: 0.935, topFrac: 0.16, widthFrac: 0.055, heightFrac: 0.68 };
    }
    const wf = rect ? clamp(rect.width / 1280, 0.28, 0.86) : 0.56;
    return { leftFrac: (1 - wf) * 0.5, topFrac: 0.91, widthFrac: wf, heightFrac: 0.075 };
  }

  function regionForPanel(orientation) {
    const m = (orientation || 'original').toLowerCase();
    if (m === 'top_center') {
      return { leftFrac: 0.31, topFrac: 0.03, widthFrac: 0.38, heightFrac: 0.72 };
    }
    if (m === 'central') {
      return { leftFrac: 0.30, topFrac: 0.12, widthFrac: 0.40, heightFrac: 0.76 };
    }
    return { leftFrac: 0.65, topFrac: 0.03, widthFrac: 0.33, heightFrac: 0.86 };
  }

  function regionForSpotlight() {
    return { leftFrac: 0.28, topFrac: 0.22, widthFrac: 0.44, heightFrac: 0.50 };
  }

  window.junoAnalyzeLightSource = analyzeLightSource;
  window.junoRenderOpticalPanel = renderOpticalPanelNow;
  window.junoRegionForDock = regionForDock;
  window.junoRegionForPanel = regionForPanel;
  window.junoRegionForSpotlight = regionForSpotlight;
})();
