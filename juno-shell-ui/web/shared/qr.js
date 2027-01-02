/* Juno OS 1.0 Phase 6 — 100% Local Offline ISO/IEC 18004 QR Code Generator (SVG).
 * Supports UTF-8 byte mode up to Version 8 (ECC Level L, up to 192 bytes) for
 * Wi-Fi Share (`WIFI:T:WPA;S:...;P:...;;`) and Local LAN File Sharing URLs.
 * Zero external CDNs or network requests.
 */
(function () {
  'use strict';

  // GF(256) log/exp tables with primitive polynomial 0x11D
  const EXP = new Uint8Array(512);
  const LOG = new Uint8Array(256);
  (function initGF() {
    let x = 1;
    for (let i = 0; i < 255; i++) {
      EXP[i] = x;
      LOG[x] = i;
      x <<= 1;
      if (x & 0x100) x ^= 0x11d;
    }
    for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
  })();

  function gfMul(a, b) {
    return (a === 0 || b === 0) ? 0 : EXP[LOG[a] + LOG[b]];
  }

  function rsGenerator(degree) {
    let poly = [1];
    for (let i = 0; i < degree; i++) {
      const next = new Array(poly.length + 1).fill(0);
      const factor = EXP[i];
      for (let j = 0; j < poly.length; j++) {
        next[j] ^= poly[j];
        next[j + 1] ^= gfMul(poly[j], factor);
      }
      poly = next;
    }
    return poly;
  }

  function rsCompute(data, ecCount) {
    const gen = rsGenerator(ecCount);
    const rem = new Uint8Array(ecCount);
    for (let i = 0; i < data.length; i++) {
      const factor = data[i] ^ rem[0];
      rem.copyWithin(0, 1);
      rem[ecCount - 1] = 0;
      if (factor !== 0) {
        for (let j = 0; j < ecCount; j++) {
          rem[j] ^= gfMul(gen[j + 1], factor);
        }
      }
    }
    return rem;
  }

  // Version table for ECC Level L (1..8): [ver, totalDataCodewords, ecPerBlock, blocks, alignPositions]
  const VERSIONS_L = [
    null,
    { size: 21, dataCW: 19,  ecPerBlk: 7,  blocks: 1, align: [] },
    { size: 25, dataCW: 34,  ecPerBlk: 10, blocks: 1, align: [6, 18] },
    { size: 29, dataCW: 55,  ecPerBlk: 15, blocks: 1, align: [6, 22] },
    { size: 33, dataCW: 80,  ecPerBlk: 20, blocks: 1, align: [6, 26] },
    { size: 37, dataCW: 108, ecPerBlk: 26, blocks: 1, align: [6, 30] },
    { size: 41, dataCW: 136, ecPerBlk: 18, blocks: 2, align: [6, 34] },
    { size: 45, dataCW: 156, ecPerBlk: 20, blocks: 2, align: [6, 22, 38] },
    { size: 49, dataCW: 194, ecPerBlk: 24, blocks: 2, align: [6, 24, 42] }
  ];

  function toUtf8Bytes(str) {
    if (typeof TextEncoder !== 'undefined') {
      return Array.from(new TextEncoder().encode(String(str || '')));
    }
    const out = [];
    const s = unescape(encodeURIComponent(String(str || '')));
    for (let i = 0; i < s.length; i++) out.push(s.charCodeAt(i) & 0xff);
    return out;
  }

  function encodeQrMatrix(text) {
    const bytes = toUtf8Bytes(text);
    let ver = 1;
    while (ver <= 8 && (bytes.length + 2) > VERSIONS_L[ver].dataCW) ver++;
    if (ver > 8) {
      ver = 8;
      bytes.length = VERSIONS_L[8].dataCW - 2;
    }
    const spec = VERSIONS_L[ver];
    const size = spec.size;

    // 1. Build bit buffer: Mode 0100 (Byte), 8-bit length, payload, terminator, pad bytes
    const bits = [];
    const pushBits = (val, len) => {
      for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1);
    };
    pushBits(0b0100, 4);
    pushBits(bytes.length, 8);
    for (let i = 0; i < bytes.length; i++) pushBits(bytes[i], 8);
    const maxBits = spec.dataCW * 8;
    const term = Math.min(4, maxBits - bits.length);
    pushBits(0, term);
    while (bits.length % 8 !== 0) bits.push(0);

    const dataCW = [];
    for (let i = 0; i < bits.length; i += 8) {
      let b = 0;
      for (let j = 0; j < 8; j++) b = (b << 1) | bits[i + j];
      dataCW.push(b);
    }
    let padToggle = 0;
    while (dataCW.length < spec.dataCW) {
      dataCW.push(padToggle ? 0x11 : 0xec);
      padToggle ^= 1;
    }

    // 2. Split into blocks + compute Reed-Solomon EC codewords + interleave
    const blkSize = Math.floor(spec.dataCW / spec.blocks);
    const dataBlocks = [];
    const ecBlocks = [];
    let offset = 0;
    for (let b = 0; b < spec.blocks; b++) {
      const slice = dataCW.slice(offset, offset + blkSize);
      offset += blkSize;
      dataBlocks.push(slice);
      ecBlocks.push(Array.from(rsCompute(slice, spec.ecPerBlk)));
    }
    const finalCW = [];
    for (let i = 0; i < blkSize; i++) {
      for (let b = 0; b < spec.blocks; b++) finalCW.push(dataBlocks[b][i]);
    }
    for (let i = 0; i < spec.ecPerBlk; i++) {
      for (let b = 0; b < spec.blocks; b++) finalCW.push(ecBlocks[b][i]);
    }

    // 3. Allocate matrix (0 = unset, 1 = light, 2 = dark) + reserved mask
    const mod = Array.from({ length: size }, () => new Uint8Array(size));
    const res = Array.from({ length: size }, () => new Uint8Array(size));
    const setFn = (r, c, dark) => {
      if (r >= 0 && r < size && c >= 0 && c < size) {
        mod[r][c] = dark ? 2 : 1;
        res[r][c] = 1;
      }
    };

    // Finder patterns + separators
    const drawFinder = (r0, c0) => {
      for (let dr = -1; dr <= 7; dr++) {
        for (let dc = -1; dc <= 7; dc++) {
          const inBox = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
          const dark = inBox && (
            dr === 0 || dr === 6 || dc === 0 || dc === 6 ||
            (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4)
          );
          setFn(r0 + dr, c0 + dc, dark);
        }
      }
    };
    drawFinder(0, 0);
    drawFinder(0, size - 7);
    drawFinder(size - 7, 0);

    // Alignment patterns
    const pos = spec.align;
    for (let i = 0; i < pos.length; i++) {
      for (let j = 0; j < pos.length; j++) {
        const r = pos[i], c = pos[j];
        if (res[r][c]) continue;
        for (let dr = -2; dr <= 2; dr++) {
          for (let dc = -2; dc <= 2; dc++) {
            const dark = Math.max(Math.abs(dr), Math.abs(dc)) !== 1;
            setFn(r + dr, c + dc, dark);
          }
        }
      }
    }

    // Timing patterns
    for (let i = 8; i < size - 8; i++) {
      setFn(6, i, i % 2 === 0);
      setFn(i, 6, i % 2 === 0);
    }

    // Dark module + reserve format info areas
    setFn(size - 8, 8, true);
    for (let i = 0; i < 9; i++) {
      if (!res[8][i]) res[8][i] = 1;
      if (!res[i][8]) res[i][8] = 1;
    }
    for (let i = 0; i < 8; i++) {
      if (!res[8][size - 1 - i]) res[8][size - 1 - i] = 1;
      if (!res[size - 1 - i][8]) res[size - 1 - i][8] = 1;
    }
    // Version info area (ver >= 7)
    if (ver >= 7) {
      let vBits = ver << 12;
      for (let i = 0; i < 6; i++) {
        if (vBits & (1 << (17 - i))) vBits ^= 0x1f25 << (5 - i);
      }
      const vFull = (ver << 12) | vBits;
      for (let i = 0; i < 18; i++) {
        const dark = Boolean((vFull >>> i) & 1);
        const a = Math.floor(i / 3), b = size - 11 + (i % 3);
        setFn(a, b, dark);
        setFn(b, a, dark);
      }
    }

    // 4. Zig-zag data placement with Mask 0 ((r + c) % 2 === 0)
    const allBits = [];
    for (let i = 0; i < finalCW.length; i++) {
      for (let b = 7; b >= 0; b--) allBits.push((finalCW[i] >>> b) & 1);
    }
    let bitIdx = 0;
    let upward = true;
    for (let col = size - 1; col >= 1; col -= 2) {
      if (col === 6) col = 5;
      for (let step = 0; step < size; step++) {
        const r = upward ? (size - 1 - step) : step;
        for (let dx = 0; dx < 2; dx++) {
          const c = col - dx;
          if (res[r][c]) continue;
          const bit = bitIdx < allBits.length ? allBits[bitIdx++] : 0;
          const masked = ((r + c) % 2 === 0) ? (bit ^ 1) : bit;
          mod[r][c] = masked ? 2 : 1;
        }
      }
      upward = !upward;
    }

    // 5. Format information for ECC Level L (01) + Mask 0 (000) -> 5-bit data 01000
    const fmtData = 0b01000;
    let fmt = fmtData << 10;
    for (let i = 0; i < 5; i++) {
      if (fmt & (1 << (14 - i))) fmt ^= 0x537 << (4 - i);
    }
    const fmtBits = ((fmtData << 10) | fmt) ^ 0x5412;
    const fbit = (i) => Boolean((fmtBits >>> i) & 1);
    const coordsA = [
      [8, 0], [8, 1], [8, 2], [8, 3], [8, 4], [8, 5], [8, 7], [8, 8],
      [7, 8], [5, 8], [4, 8], [3, 8], [2, 8], [1, 8], [0, 8]
    ];
    for (let i = 0; i < 15; i++) {
      const dark = fbit(14 - i);
      mod[coordsA[i][0]][coordsA[i][1]] = dark ? 2 : 1;
    }
    for (let i = 0; i < 7; i++) {
      mod[size - 1 - i][8] = fbit(i) ? 2 : 1;
    }
    for (let i = 0; i < 8; i++) {
      mod[8][size - 8 + i] = fbit(7 + i) ? 2 : 1;
    }

    return { size, mod };
  }

  function renderQrSvg(text, opts) {
    const o = opts || {};
    const px = Number(o.size || 156);
    const fg = String(o.fg || '#102033');
    const bg = String(o.bg || '#ffffff');
    const quiet = Number(o.quiet != null ? o.quiet : 3);
    const { size, mod } = encodeQrMatrix(text);
    const total = size + quiet * 2;
    let d = '';
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (mod[r][c] === 2) {
          d += `M${c + quiet},${r + quiet}h1v1h-1z`;
        }
      }
    }
    return (
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${total} ${total}" ` +
      `width="${px}" height="${px}" shape-rendering="crispEdges" role="img" aria-label="QR Code">` +
      `<rect width="${total}" height="${total}" rx="2" fill="${bg}"/>` +
      `<path d="${d}" fill="${fg}"/>` +
      `</svg>`
    );
  }

  window.junoEncodeQr = encodeQrMatrix;
  window.junoRenderQrSvg = renderQrSvg;
})();
