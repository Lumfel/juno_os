/* Juno OS 1.0 Phase 4 — Shared Optical Liquid Glass SDF Refraction & Auto-Contrast Engine.
 * Reference-grounded in docs/juno_os_liquid_glass_optical_light_refraction_prototype.html.
 * Zero bundled paintings, zero backdrop-filter, zero continuous requestAnimationFrame loops:
 * renders one-shot on panel open, resize, wallpaper/light change, or live optics slider drag (0% idle CPU).
 */
(function () {
  const BUF_W = 360;
  const BUF_H = 225;
  const LUM_THRESHOLD = 0.58;

  const sharpCanvas = document.createElement('canvas');
  sharpCanvas.width = BUF_W;
  sharpCanvas.height = BUF_H;
  const sharpCtx = sharpCanvas.getContext('2d', { willReadFrequently: true });

  const fieldCache = new WeakMap();
  const bufferState = {
    sig: '',
    sharpPixels: null,
    blurPixels: null,
    glassBlurPixels: null,
    glassBlurPx: -1,
    lightX: 0.28,
    lightY: 0.20,
    lightRgb: [255, 248, 232],
    avgLum: 0.84,
    clockLum: 0.84,
    panelLum: 0.84,
    dockLum: 0.84,
    isLight: true,
    source: 'theme',
    fit: 'fill',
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

  /* Fast 2-pass separable box blur on RGBA Uint8ClampedArray (zero Cairo ctx.filter quirks) */
  function boxBlurRgba(src, w, h, radius) {
    const r = Math.max(1, Math.min(24, radius | 0));
    const tmp = new Uint8ClampedArray(src.length);
    const dst = new Uint8ClampedArray(src.length);
    const win = r * 2 + 1;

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

  /* Configurable multi-pass Gaussian-approximating blur for see-through Glass Dynamic surfaces (0..28 px) */
  function gaussianLikeBlurRgba(src, w, h, blurPx) {
    const px = clamp(Math.round(Number(blurPx != null ? blurPx : 14)), 0, 28);
    if (px <= 0) return src;
    // Scale 0..28 CSS px smoothly into downscaled 360x225 optical buffer radii across 2 separable passes
    const r1 = Math.max(1, Math.round(px * 0.42));
    const r2 = Math.max(1, Math.round(px * 0.30));
    const pass1 = boxBlurRgba(src, w, h, r1);
    return boxBlurRgba(pass1, w, h, r2);
  }

  function samplePixelsLuminance(pixels, w, h, rectFrac) {
    if (!pixels || w <= 0 || h <= 0) return 0.25;
    const rf = rectFrac || { leftFrac: 0, topFrac: 0, widthFrac: 1, heightFrac: 1 };
    const x0 = clamp(Math.floor(rf.leftFrac * w), 0, w - 1);
    const y0 = clamp(Math.floor(rf.topFrac * h), 0, h - 1);
    const x1 = clamp(Math.ceil((rf.leftFrac + rf.widthFrac) * w), x0 + 1, w);
    const y1 = clamp(Math.ceil((rf.topFrac + rf.heightFrac) * h), y0 + 1, h);

    let lumSum = 0;
    let count = 0;
    for (let y = y0; y < y1; y += 2) {
      const rowOff = y * w;
      for (let x = x0; x < x1; x += 2) {
        const i = (rowOff + x) * 4;
        lumSum += (0.2126 * pixels[i] + 0.7152 * pixels[i + 1] + 0.0722 * pixels[i + 2]) / 255;
        count++;
      }
    }
    return count > 0 ? Number((lumSum / count).toFixed(4)) : 0.25;
  }

  /* Sample ITU-R BT.709 perceived luminance (`0.2126*R + 0.7152*G + 0.0722*B`) over a normalized sub-rectangle */
  function sampleRegionLuminance(imgData, w, h, rectFrac) {
    if (!imgData || !imgData.data || w <= 0 || h <= 0) return 0.25;
    const d = imgData.data;
    const rf = rectFrac || { leftFrac: 0, topFrac: 0, widthFrac: 1, heightFrac: 1 };
    const x0 = clamp(Math.floor(rf.leftFrac * w), 0, w - 1);
    const y0 = clamp(Math.floor(rf.topFrac * h), 0, h - 1);
    const x1 = clamp(Math.ceil((rf.leftFrac + rf.widthFrac) * w), x0 + 1, w);
    const y1 = clamp(Math.ceil((rf.topFrac + rf.heightFrac) * h), y0 + 1, h);

    let lumSum = 0;
    let count = 0;
    for (let y = y0; y < y1; y += 2) {
      const rowOff = y * w;
      for (let x = x0; x < x1; x += 2) {
        const i = (rowOff + x) * 4;
        lumSum += (0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2]) / 255;
        count++;
      }
    }
    return count > 0 ? Number((lumSum / count).toFixed(4)) : 0.25;
  }

  /* Analyze a downscaled wallpaper ImageData for dominant light source + regional luminances (clock, panel, dock) */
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
    const avgLum = Number((count > 0 ? (lumTotal / count) : 0.25).toFixed(4));
    const clockLum = sampleRegionLuminance(imgData, w, h, {
      leftFrac: 0.22, topFrac: 0.28, widthFrac: 0.56, heightFrac: 0.38
    });
    const panelLum = sampleRegionLuminance(imgData, w, h, {
      leftFrac: 0.62, topFrac: 0.04, widthFrac: 0.36, heightFrac: 0.86
    });
    const dockLum = sampleRegionLuminance(imgData, w, h, {
      leftFrac: 0.14, topFrac: 0.87, widthFrac: 0.72, heightFrac: 0.12
    });

    if (sumW > 0.001) {
      return {
        lightX: Number((sumX / sumW).toFixed(4)),
        lightY: Number((sumY / sumW).toFixed(4)),
        lightRgb: [
          clamp(Math.round(rSum / sumW), 0, 255),
          clamp(Math.round(gSum / sumW), 0, 255),
          clamp(Math.round(bSum / sumW), 0, 255)
        ],
        avgLum,
        clockLum,
        panelLum,
        dockLum,
        isLight: avgLum > LUM_THRESHOLD
      };
    }
    return {
      lightX: 0.30,
      lightY: 0.22,
      lightRgb: [220, 232, 255],
      avgLum,
      clockLum,
      panelLum,
      dockLum,
      isLight: avgLum > LUM_THRESHOLD
    };
  }

  /* Rounded-rectangle Signed Distance Field (SDF) + curved optical bevel normal/curvature cache */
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
        // Fill full canvas alpha (242) so CSS `border-radius: inherit; overflow: hidden` clips corners
        // at native full DPI without any half-res SDF corner stair-step or milky halo fringe.
        maskArr[idx] = 242;

        const distFromEdge = sdf < 0 ? -sdf : 0;
        if (distFromEdge < bev) {
          const u = 1 - distFromEdge / bev;
          curveArr[idx] = u * u * (2.0 - u);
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

  function drawImageWithFit(ctx, img, fit, matColor) {
    const sw = img.naturalWidth || BUF_W;
    const sh = img.naturalHeight || BUF_H;
    ctx.fillStyle = matColor || '#0e1030';
    ctx.fillRect(0, 0, BUF_W, BUF_H);
    const f = String(fit || 'fill').toLowerCase();
    if (f === 'stretch') {
      ctx.drawImage(img, 0, 0, BUF_W, BUF_H);
    } else if (f === 'tile') {
      const pat = ctx.createPattern(img, 'repeat');
      if (pat) {
        ctx.fillStyle = pat;
        ctx.fillRect(0, 0, BUF_W, BUF_H);
      } else {
        ctx.drawImage(img, 0, 0, BUF_W, BUF_H);
      }
    } else if (f === 'fit') {
      const sc = Math.min(BUF_W / sw, BUF_H / sh);
      const dw = sw * sc, dh = sh * sc;
      ctx.drawImage(img, (BUF_W - dw) * 0.5, (BUF_H - dh) * 0.5, dw, dh);
    } else if (f === 'center') {
      const sc = Math.min(1, Math.min(BUF_W / sw, BUF_H / sh));
      const dw = sw * sc, dh = sh * sc;
      ctx.drawImage(img, (BUF_W - dw) * 0.5, (BUF_H - dh) * 0.5, dw, dh);
    } else {
      const sc = Math.max(BUF_W / sw, BUF_H / sh);
      const dw = sw * sc, dh = sh * sc;
      ctx.drawImage(img, (BUF_W - dw) * 0.5, (BUF_H - dh) * 0.5, dw, dh);
    }
  }

  function paintProceduralWallpaper(payload) {
    const solidCol = String((payload && payload.solidColor) || '').trim();
    const bgA = solidCol || (payload && payload.bgA) || '#c2d3e6';
    const bgB = solidCol || (payload && payload.bgB) || '#d9e5f2';
    const bgC = solidCol || (payload && payload.bgC) || '#eef4fa';
    const lx = clamp(Number(payload && payload.lightX != null ? payload.lightX : 0.28), 0, 1);
    const ly = clamp(Number(payload && payload.lightY != null ? payload.lightY : 0.20), 0, 1);
    const lrgb = (payload && Array.isArray(payload.lightRgb) && payload.lightRgb.length === 3)
      ? payload.lightRgb
      : [255, 248, 232];

    if (solidCol) {
      sharpCtx.fillStyle = solidCol;
      sharpCtx.fillRect(0, 0, BUF_W, BUF_H);
    } else {
      const grad = sharpCtx.createLinearGradient(0, 0, BUF_W, BUF_H);
      grad.addColorStop(0, bgA);
      grad.addColorStop(0.55, bgB);
      grad.addColorStop(1, bgC);
      sharpCtx.fillStyle = grad;
      sharpCtx.fillRect(0, 0, BUF_W, BUF_H);
    }

    // Dominant light source + chromatic horizon band so bevel lens visibly bends structured detail on procedural themes too
    const glow = sharpCtx.createRadialGradient(
      lx * BUF_W, ly * BUF_H, 4,
      lx * BUF_W, ly * BUF_H, BUF_W * 0.62
    );
    glow.addColorStop(0, `rgba(${lrgb[0]}, ${lrgb[1]}, ${lrgb[2]}, ${solidCol ? 0.36 : 0.78})`);
    glow.addColorStop(0.48, `rgba(${lrgb[0]}, ${lrgb[1]}, ${lrgb[2]}, ${solidCol ? 0.10 : 0.26})`);
    glow.addColorStop(1, `rgba(${lrgb[0]}, ${lrgb[1]}, ${lrgb[2]}, 0)`);
    sharpCtx.fillStyle = glow;
    sharpCtx.fillRect(0, 0, BUF_W, BUF_H);

    const sharpImg = sharpCtx.getImageData(0, 0, BUF_W, BUF_H);
    bufferState.sharpPixels = sharpImg.data;
    bufferState.blurPixels = boxBlurRgba(sharpImg.data, BUF_W, BUF_H, 6);
    bufferState.glassBlurPixels = null;
    bufferState.glassBlurPx = -1;
  }

  function payloadSig(payload) {
    if (!payload) return 'none';
    const du = String(payload.dataUrl || '');
    const iu = String(payload.imageUrl || '');
    const lrgb = Array.isArray(payload.lightRgb) ? payload.lightRgb.join(',') : '';
    return [
      payload.source || '',
      payload.fit || 'fill',
      payload.solidColor || '',
      payload.bgA || '',
      payload.bgB || '',
      payload.bgC || '',
      payload.lightX || '',
      payload.lightY || '',
      lrgb,
      iu,
      du.length,
      du ? du.slice(-24) : ''
    ].join('|');
  }

  function syncBufferMeta(payload) {
    bufferState.source = String((payload && payload.source) || 'theme');
    bufferState.fit = String((payload && payload.fit) || 'fill');
    bufferState.lightX = clamp(Number(payload && payload.lightX != null ? payload.lightX : 0.28), 0, 1);
    bufferState.lightY = clamp(Number(payload && payload.lightY != null ? payload.lightY : 0.20), 0, 1);
    bufferState.lightRgb = (payload && Array.isArray(payload.lightRgb) && payload.lightRgb.length === 3)
      ? payload.lightRgb.map((c) => clamp(Math.round(Number(c) || 0), 0, 255))
      : [255, 248, 232];
    bufferState.avgLum = clamp(Number(payload && payload.avgLum != null ? payload.avgLum : 0.82), 0, 1);
    bufferState.clockLum = clamp(Number(payload && payload.clockLum != null ? payload.clockLum : bufferState.avgLum), 0, 1);
    bufferState.panelLum = clamp(Number(payload && payload.panelLum != null ? payload.panelLum : bufferState.avgLum), 0, 1);
    bufferState.dockLum = clamp(Number(payload && payload.dockLum != null ? payload.dockLum : bufferState.avgLum), 0, 1);
    bufferState.isLight = Boolean(
      payload && typeof payload.isLight === 'boolean'
        ? payload.isLight
        : bufferState.avgLum > LUM_THRESHOLD
    );
  }

  function ensureBuffers(payload, onDecoded) {
    const sig = payloadSig(payload);
    if (sig === bufferState.sig && bufferState.sharpPixels && bufferState.blurPixels) {
      return true;
    }
    bufferState.sig = sig;
    syncBufferMeta(payload);
    paintProceduralWallpaper(payload);

    // Prefer direct CORS-safe `juno-media://wallpaper/...` image URL for crisp real-wallpaper bevel refraction,
    // falling back cleanly to desktop.html's `data:image/...` snapshot.
    const imageUrl = String((payload && payload.imageUrl) || '').trim();
    const dataUrl = String((payload && payload.dataUrl) || '').trim();
    const primarySrc = (imageUrl && imageUrl.startsWith('juno-media:'))
      ? imageUrl
      : ((dataUrl && dataUrl.startsWith('data:image/')) ? dataUrl : '');

    if (primarySrc) {
      const img = new Image();
      if (primarySrc.startsWith('juno-media:')) {
        img.crossOrigin = 'anonymous';
      }
      bufferState.pendingImg = img;
      img.onload = function () {
        if (bufferState.pendingImg !== img) return;
        try {
          sharpCtx.clearRect(0, 0, BUF_W, BUF_H);
          if (primarySrc.startsWith('juno-media:')) {
            drawImageWithFit(sharpCtx, img, bufferState.fit, (payload && payload.bgA) || '#0e1030');
          } else {
            sharpCtx.drawImage(img, 0, 0, BUF_W, BUF_H);
          }
          const sharpImg = sharpCtx.getImageData(0, 0, BUF_W, BUF_H);
          bufferState.sharpPixels = sharpImg.data;
          bufferState.blurPixels = boxBlurRgba(sharpImg.data, BUF_W, BUF_H, 6);
          bufferState.glassBlurPixels = null;
          bufferState.glassBlurPx = -1;
          if (typeof onDecoded === 'function') onDecoded();
        } catch (_) {}
      };
      img.onerror = function () {
        if (bufferState.pendingImg !== img) return;
        if (primarySrc !== dataUrl && dataUrl && dataUrl.startsWith('data:image/')) {
          img.src = dataUrl;
        }
      };
      img.src = primarySrc;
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
    // Strict Celeron Compact exclusion: never run Glass Dynamic blur or SDF glass refraction on celeron_compact
    const isCompact = Boolean(opt.isCompact);
    const enabled = !isCompact && opt.enabled !== false;
    if (!enabled) {
      canvasEl.classList.add('refract-hidden');
      panelEl.classList.remove('has-optics');
      return null;
    }

    const rect = panelEl.getBoundingClientRect();
    if (rect.width < 16 || rect.height < 16) return null;

    ensureBuffers(payload, () => renderOpticalPanelNow(cfg));
    const sharpPixels = bufferState.sharpPixels;
    const isGlassDynamic = Boolean(opt.glassDynamic);
    const reqBlurPx = clamp(Math.round(Number(opt.blurPx != null ? opt.blurPx : 14)), 0, 28);
    if (isGlassDynamic && sharpPixels && (!bufferState.glassBlurPixels || bufferState.glassBlurPx !== reqBlurPx)) {
      bufferState.glassBlurPixels = gaussianLikeBlurRgba(sharpPixels, BUF_W, BUF_H, reqBlurPx);
      bufferState.glassBlurPx = reqBlurPx;
    }
    const blurPixels = isGlassDynamic
      ? (bufferState.glassBlurPixels || bufferState.blurPixels)
      : bufferState.blurPixels;
    if (!sharpPixels || !blurPixels) return null;

    const scale = Math.min(0.55, 480 / rect.width, 420 / rect.height);
    const pw = Math.max(16, Math.round(rect.width * scale));
    const ph = Math.max(16, Math.round(rect.height * scale));
    if (canvasEl.width !== pw || canvasEl.height !== ph) {
      canvasEl.width = pw;
      canvasEl.height = ph;
    }

    const ctx = canvasEl.getContext('2d');
    if (!ctx) return null;

    const strength = clamp(Number(opt.strength != null ? opt.strength : 78), 0, 100) / 100;
    const prism = clamp(Number(opt.prism != null ? opt.prism : 68), 0, 100) / 100;
    const caustic = clamp(Number(opt.caustic != null ? opt.caustic : 80), 0, 100) / 100;

    // Bevel lens width scales subtly with Strength so curved edge refraction is crisp and responsive
    const baseBevel = bevelCss || 18;
    const effBevelCss = clamp(baseBevel * (isGlassDynamic ? (0.85 + 0.65 * strength) : (0.65 + 0.55 * strength)), 8, 28);
    const radiusPx = Math.max(2, (radiusCss || 22) * scale);
    const bevelPx = Math.max(2, effBevelCss * scale);
    const field = getPanelField(canvasEl, pw, ph, radiusPx, bevelPx);
    const { gxArr, gyArr, curveArr, maskArr } = field;

    const reg = region || { leftFrac: 0.25, topFrac: 0.25, widthFrac: 0.5, heightFrac: 0.5 };
    const regionLum = samplePixelsLuminance(blurPixels, BUF_W, BUF_H, reg);
    const regionIsLight = regionLum > LUM_THRESHOLD;

    if (isGlassDynamic && typeof opt.onRegionLuminance === 'function') {
      opt.onRegionLuminance(regionLum, regionIsLight, bufferState.lightRgb);
    }

    // Normalized vector from panel center toward wallpaper's brightest light source
    const pcx = reg.leftFrac + reg.widthFrac * 0.5;
    const pcy = reg.topFrac + reg.heightFrac * 0.5;
    let ldx = bufferState.lightX - pcx;
    let ldy = bufferState.lightY - pcy;
    const lLen = Math.hypot(ldx, ldy) || 1;
    ldx /= lLen;
    ldy /= lLen;

    const [lr, lg, lb] = bufferState.lightRgb;
    const isLightUi = isGlassDynamic
      ? regionIsLight
      : (typeof opt.isLightTheme === 'boolean' ? opt.isLightTheme : (bufferState.panelLum > LUM_THRESHOLD));

    // Glass Dynamic: genuinely see-through (~18-22% translucent glass veil over 2-pass Gaussian blur)
    // vs. standard themes' deeper frosted tint; bevel thins further into a clear curved optical lens.
    const veilRgb = isGlassDynamic
      ? (isLightUi ? [246, 251, 255] : [12, 16, 28])
      : (isLightUi ? [245, 250, 255] : hexToRgb((payload && payload.bgA) || '#0e1030'));
    const interiorVeil = isGlassDynamic
      ? (isLightUi ? 0.22 : 0.19)
      : (isLightUi ? 0.72 : 0.74);
    const bevelVeil = isGlassDynamic
      ? Math.max(0.05, interiorVeil - 0.12 * strength)
      : (isLightUi ? (interiorVeil - 0.34 * strength) : (interiorVeil - 0.38 * strength));

    // Responsive real-time optical displacement, chromatic dispersion (Edge glow), and directional specular (Rim light)
    const dispU = strength * (isGlassDynamic ? 0.115 : 0.095);
    const prismU = prism * (isGlassDynamic ? 0.040 : 0.032);
    const edgeGlowGain = prism * (isGlassDynamic ? 0.38 : 0.30);
    const causticGain = caustic * (isGlassDynamic ? 0.54 : 0.46);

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

          // Optical chromatic dispersion across curved SDF bevel (R, G, B bend at distinct refractive indices)
          sampleBilinear(sharpPixels, uBase - gx * (baseDisp + pDisp), vBase - gy * (baseDisp + pDisp), sR);
          sampleBilinear(sharpPixels, uBase - gx * baseDisp, vBase - gy * baseDisp, sG);
          sampleBilinear(sharpPixels, uBase - gx * (baseDisp - pDisp), vBase - gy * (baseDisp - pDisp), sBl);
          sampleBilinear(blurPixels, uBase, vBase, sB);

          const sharpMix = clamp(c * (0.35 + 1.15 * Math.max(strength, prism * 0.6)), 0, 1);
          const invMix = 1 - sharpMix;
          rr = sB[0] * invMix + sR[0] * sharpMix;
          gg = sB[1] * invMix + sG[1] * sharpMix;
          bb = sB[2] * invMix + sBl[2] * sharpMix;

          const veil = interiorVeil * (1 - c) + bevelVeil * c;
          const keep = 1 - veil;
          rr = rr * keep + veilRgb[0] * veil;
          gg = gg * keep + veilRgb[1] * veil;
          bb = bb * keep + veilRgb[2] * veil;

          // Edge glow: subtle chromatic prism bloom peaking inside the curved lens (bell curve 4*c*(1-c), zero hard outer band)
          if (edgeGlowGain > 0.002) {
            const bell = 4 * c * (1 - c) * edgeGlowGain;
            rr += (sR[0] - rr) * bell * 0.85 + (lr - rr) * bell * 0.25;
            gg += (sG[1] - gg) * bell * 0.55 + (lg - gg) * bell * 0.22;
            bb += (sBl[2] - bb) * bell * 0.95 + (lb - bb) * bell * 0.30;
          }

          // Rim light: directional caustic gleam strictly on bevel normals facing the wallpaper's dominant light source
          if (causticGain > 0.002) {
            const facing = Math.max(0, gx * ldx + gy * ldy);
            const rimSpec = (c * c) * Math.pow(facing, 1.65) * causticGain;
            if (rimSpec > 0.002) {
              rr += (lr - rr) * rimSpec;
              gg += (lg - gg) * rimSpec;
              bb += (lb - bb) * rimSpec;
            }
          }
        } else {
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
    return { regionLum, isLight: regionIsLight };
  }

  function regionForDock(edge, panelEl) {
    const e = (edge || 'bottom').toLowerCase();
    const rect = panelEl ? panelEl.getBoundingClientRect() : null;
    const screenW = Math.max(window.screen && window.screen.width ? window.screen.width : 1280, 800);
    const screenH = Math.max(window.screen && window.screen.height ? window.screen.height : 800, 600);
    if (e === 'top') {
      const wf = rect ? clamp(rect.width / screenW, 0.24, 0.88) : 0.56;
      return { leftFrac: (1 - wf) * 0.5, topFrac: 0.012, widthFrac: wf, heightFrac: clamp(56 / screenH, 0.05, 0.10) };
    }
    if (e === 'left') {
      const hf = rect ? clamp(rect.height / screenH, 0.30, 0.82) : 0.68;
      return { leftFrac: 0.008, topFrac: (1 - hf) * 0.5, widthFrac: clamp(56 / screenW, 0.035, 0.07), heightFrac: hf };
    }
    if (e === 'right') {
      const hf = rect ? clamp(rect.height / screenH, 0.30, 0.82) : 0.68;
      const wf = clamp(56 / screenW, 0.035, 0.07);
      return { leftFrac: 1 - wf - 0.008, topFrac: (1 - hf) * 0.5, widthFrac: wf, heightFrac: hf };
    }
    const wf = rect ? clamp(rect.width / screenW, 0.24, 0.88) : 0.56;
    const hf = clamp(56 / screenH, 0.05, 0.10);
    return { leftFrac: (1 - wf) * 0.5, topFrac: 1 - hf - 0.012, widthFrac: wf, heightFrac: hf };
  }

  function regionForPanel(orientation, dockEdge, panelEl) {
    const m = (orientation || 'original').toLowerCase();
    const edge = (dockEdge || 'bottom').toLowerCase();
    const screenW = Math.max(window.screen && window.screen.width ? window.screen.width : 1280, 800);
    const screenH = Math.max(window.screen && window.screen.height ? window.screen.height : 800, 600);
    const rect = panelEl ? panelEl.getBoundingClientRect() : null;
    const wf = rect && rect.width > 40 ? clamp(rect.width / screenW, 0.24, 0.52) : 0.34;
    const hf = rect && rect.height > 40 ? clamp(rect.height / screenH, 0.45, 0.88) : 0.82;
    const topOff = edge === 'top' ? clamp(88 / screenH, 0.08, 0.15) : clamp(24 / screenH, 0.02, 0.05);
    const rightOff = edge === 'right' ? clamp(88 / screenW, 0.06, 0.12) : clamp(24 / screenW, 0.015, 0.04);

    if (m === 'top_center') {
      return { leftFrac: (1 - wf) * 0.5, topFrac: topOff, widthFrac: wf, heightFrac: hf };
    }
    if (m === 'central') {
      return { leftFrac: (1 - wf) * 0.5, topFrac: (1 - hf) * 0.5, widthFrac: wf, heightFrac: hf };
    }
    return {
      leftFrac: clamp(1 - wf - rightOff, 0.05, 0.90),
      topFrac: topOff,
      widthFrac: wf,
      heightFrac: hf
    };
  }

  function regionForSpotlight() {
    return { leftFrac: 0.28, topFrac: 0.22, widthFrac: 0.44, heightFrac: 0.50 };
  }

  function regionForAppsPopover(edge, panelEl) {
    const e = (edge || 'bottom').toLowerCase();
    const screenW = Math.max(window.screen && window.screen.width ? window.screen.width : 1280, 800);
    const screenH = Math.max(window.screen && window.screen.height ? window.screen.height : 800, 600);
    const rect = panelEl ? panelEl.getBoundingClientRect() : null;
    const wf = rect && rect.width > 40 ? clamp(rect.width / screenW, 0.28, 0.58) : 0.42;
    const hf = rect && rect.height > 40 ? clamp(rect.height / screenH, 0.28, 0.58) : 0.40;
    if (e === 'top') {
      return { leftFrac: (1 - wf) * 0.5, topFrac: 0.11, widthFrac: wf, heightFrac: hf };
    }
    if (e === 'left') {
      return { leftFrac: 0.08, topFrac: (1 - hf) * 0.5, widthFrac: wf, heightFrac: hf };
    }
    if (e === 'right') {
      return { leftFrac: clamp(1 - wf - 0.08, 0.05, 0.85), topFrac: (1 - hf) * 0.5, widthFrac: wf, heightFrac: hf };
    }
    return { leftFrac: (1 - wf) * 0.5, topFrac: clamp(1 - hf - 0.12, 0.08, 0.82), widthFrac: wf, heightFrac: hf };
  }

  window.junoSampleRegionLuminance = sampleRegionLuminance;
  window.junoAnalyzeLightSource = analyzeLightSource;
  window.junoRenderOpticalPanel = renderOpticalPanelNow;
  window.junoRegionForDock = regionForDock;
  window.junoRegionForPanel = regionForPanel;
  window.junoRegionForSpotlight = regionForSpotlight;
  window.junoRegionForAppsPopover = regionForAppsPopover;
})();
