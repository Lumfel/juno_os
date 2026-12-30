/* Juno OS 1.0 Phase 4 — Lightweight 100% Offline VT100 / ANSI Terminal Screen Engine.
 * Supports primary screen + 2,000-line scrollback, alternate screen (?1049h/?1049l),
 * SGR 16/256/24-bit RGB colors mapped to active Juno theme palettes, CSI cursor/erase/scroll,
 * and OSC 0/2/7 title & working-directory notifications. Zero external dependencies.
 */
(function () {
  const THEME_ANSI = {
    sill: [
      '#1f2f45', '#f07178', '#68d3a8', '#e8cfa0', '#3b8ad9', '#a99cff', '#7fc0ff', '#d6e3f5',
      '#486380', '#ff8f94', '#8ce8c2', '#f5e2ba', '#7fc0ff', '#c7bdff', '#a8d8ff', '#eef3ff'
    ],
    paul: [
      '#0f2342', '#e05b50', '#3eb88a', '#e8a117', '#0b72a8', '#6a8fe0', '#2a8bd1', '#9fb9d8',
      '#1a3f6b', '#ff7c72', '#5ed9ab', '#f7c55f', '#b9d3ee', '#a2b8f5', '#6bc4f0', '#e8f0fb'
    ],
    warm: [
      '#221c5a', '#c9453b', '#55c595', '#f8b255', '#5b45c8', '#c43f78', '#e8604f', '#d6bccb',
      '#46399c', '#ff7a70', '#7ee0b4', '#ffd9a6', '#f8b255', '#e86ca0', '#f5a02a', '#fff1de'
    ],
    golden: [
      '#10146e', '#e05b50', '#4cc48e', '#e8a117', '#2f3fb5', '#7d5df0', '#f6a825', '#dccb92',
      '#2f35b8', '#ff8278', '#74e0b0', '#f7ba25', '#f7ba25', '#a58cff', '#ffe08a', '#fff0c2'
    ],
    far: [
      '#1d1b33', '#c9702e', '#3d8f9a', '#f2b04e', '#4a5cc0', '#7b5fb0', '#a04f86', '#aaa7c9',
      '#3b3c70', '#e89454', '#5db8c4', '#ffd082', '#f2b04e', '#a58ad9', '#cc78b0', '#e9e6f5'
    ],
    cool: [
      '#181b4a', '#e05b70', '#4ac4a3', '#e8b954', '#5a5fd6', '#7a62d4', '#4a8fd0', '#aeb4e8',
      '#353a9c', '#ff8296', '#73e0c2', '#ffd780', '#b6c0ff', '#a896f5', '#80c0ff', '#e9ecff'
    ],
    paris: [
      '#13233b', '#d95b66', '#288a9e', '#c9883a', '#286aa4', '#5868b8', '#4488c4', '#94afd0',
      '#365884', '#f5828c', '#4ab8cc', '#f2c572', '#82ccfc', '#8c9ce8', '#82ccfc', '#e8f2fc'
    ],
    mirage: [
      '#17171a', '#c97a7a', '#7db396', '#d9c484', '#888890', '#a0a0a8', '#8ea8b0', '#9e9ea6',
      '#36363d', '#e89c9c', '#a0d4b8', '#f0dfa6', '#e4e4df', '#d8d8d2', '#b8cfd6', '#f0f0ed'
    ],
    lantern: [
      '#21150e', '#b84c1e', '#596b3d', '#d9883d', '#cf762b', '#9e5834', '#c4923e', '#bfa082',
      '#593520', '#e07042', '#849c60', '#e6b86a', '#d9883d', '#c97d56', '#e8b864', '#f2e3ce'
    ],
    cherry: [
      '#2d1521', '#cf5672', '#5cc299', '#f5ad62', '#a83c58', '#d97288', '#e8826b', '#e0b0b8',
      '#7d3c50', '#f07a96', '#82e0ba', '#ffe0a8', '#ffba8c', '#f59cb0', '#ffaa94', '#fff0eb'
    ]
  };

  function xterm256Color(n, palette) {
    if (n < 16) return palette[n] || null;
    if (n >= 232) {
      const g = 8 + (n - 232) * 10;
      return `rgb(${g},${g},${g})`;
    }
    const idx = n - 16;
    const r = Math.floor(idx / 36);
    const g = Math.floor((idx % 36) / 6);
    const b = idx % 6;
    const steps = [0, 95, 135, 175, 215, 255];
    return `rgb(${steps[r]},${steps[g]},${steps[b]})`;
  }

  function escapeHtml(s) {
    return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  function cloneStyle(st) {
    return {
      fg: st.fg, bg: st.bg, bold: st.bold, dim: st.dim,
      italic: st.italic, underline: st.underline, inverse: st.inverse
    };
  }

  function defaultStyle() {
    return { fg: null, bg: null, bold: false, dim: false, italic: false, underline: false, inverse: false };
  }

  function styleKey(st) {
    return `${st.fg || ''}|${st.bg || ''}|${st.bold ? 1 : 0}${st.dim ? 1 : 0}${st.italic ? 1 : 0}${st.underline ? 1 : 0}${st.inverse ? 1 : 0}`;
  }

  function makeBlankRow(cols) {
    const row = new Array(cols);
    const st = defaultStyle();
    for (let i = 0; i < cols; i++) row[i] = { ch: ' ', st };
    return row;
  }

  class JunoTermEngine {
    constructor(cols, rows, opts) {
      this.cols = Math.max(20, cols || 88);
      this.rows = Math.max(6, rows || 24);
      this.maxScrollback = (opts && opts.maxScrollback) || 1800;
      this.onTitle = (opts && opts.onTitle) || null;
      this.onCwd = (opts && opts.onCwd) || null;
      this.themeKey = 'sill';

      this.scrollback = [];
      this.grid = this._allocGrid(this.rows, this.cols);
      this.altGrid = null;
      this.savedPrimary = null;
      this.inAlt = false;

      this.cx = 0;
      this.cy = 0;
      this.savedCx = 0;
      this.savedCy = 0;
      this.scrollTop = 0;
      this.scrollBottom = this.rows - 1;
      this.showCursor = true;
      this.wrapPending = false;
      this.curStyle = defaultStyle();

      this._state = 'normal';
      this._csiBuf = '';
      this._oscBuf = '';
    }

    _allocGrid(rows, cols) {
      const g = new Array(rows);
      for (let r = 0; r < rows; r++) g[r] = makeBlankRow(cols);
      return g;
    }

    setTheme(themeKey) {
      this.themeKey = THEME_ANSI[themeKey] ? themeKey : 'sill';
    }

    getPalette() {
      return THEME_ANSI[this.themeKey] || THEME_ANSI.sill;
    }

    clearAll() {
      this.scrollback = [];
      this.grid = this._allocGrid(this.rows, this.cols);
      this.cx = 0;
      this.cy = 0;
      this.wrapPending = false;
    }

    resize(newCols, newRows) {
      const c = Math.max(20, Math.min(320, Math.floor(newCols)));
      const r = Math.max(6, Math.min(120, Math.floor(newRows)));
      if (c === this.cols && r === this.rows) return false;

      const nextGrid = this._allocGrid(r, c);
      const copyRows = Math.min(this.rows, r);
      const copyCols = Math.min(this.cols, c);
      for (let y = 0; y < copyRows; y++) {
        for (let x = 0; x < copyCols; x++) {
          nextGrid[y][x] = this.grid[y][x];
        }
      }
      this.grid = nextGrid;
      this.cols = c;
      this.rows = r;
      this.scrollTop = 0;
      this.scrollBottom = r - 1;
      this.cx = Math.min(this.cx, c - 1);
      this.cy = Math.min(this.cy, r - 1);
      this.wrapPending = false;
      return true;
    }

    _scrollUp(lines) {
      const n = Math.max(1, lines || 1);
      for (let i = 0; i < n; i++) {
        const removed = this.grid.splice(this.scrollTop, 1)[0];
        if (!this.inAlt && this.scrollTop === 0 && this.scrollBottom === this.rows - 1) {
          this.scrollback.push(removed);
          if (this.scrollback.length > this.maxScrollback) {
            this.scrollback.shift();
          }
        }
        this.grid.splice(this.scrollBottom, 0, makeBlankRow(this.cols));
      }
    }

    _scrollDown(lines) {
      const n = Math.max(1, lines || 1);
      for (let i = 0; i < n; i++) {
        this.grid.splice(this.scrollBottom, 1);
        this.grid.splice(this.scrollTop, 0, makeBlankRow(this.cols));
      }
    }

    _lineFeed() {
      this.wrapPending = false;
      if (this.cy === this.scrollBottom) {
        this._scrollUp(1);
      } else if (this.cy < this.rows - 1) {
        this.cy++;
      }
    }

    _putChar(ch) {
      if (this.wrapPending) {
        this.cx = 0;
        this._lineFeed();
      }
      this.grid[this.cy][this.cx] = { ch, st: cloneStyle(this.curStyle) };
      if (this.cx >= this.cols - 1) {
        this.wrapPending = true;
      } else {
        this.cx++;
      }
    }

    write(str) {
      for (let i = 0; i < str.length; i++) {
        const ch = str[i];
        const code = str.charCodeAt(i);

        if (this._state === 'normal') {
          if (code === 0x1b) {
            this._state = 'esc';
          } else if (code === 0x0d) {
            this.cx = 0;
            this.wrapPending = false;
          } else if (code === 0x0a || code === 0x0b || code === 0x0c) {
            this._lineFeed();
          } else if (code === 0x08) {
            this.wrapPending = false;
            if (this.cx > 0) this.cx--;
          } else if (code === 0x09) {
            this.wrapPending = false;
            const nextTab = Math.min(this.cols - 1, (Math.floor(this.cx / 8) + 1) * 8);
            this.cx = nextTab;
          } else if (code === 0x07 || code === 0x00 || code === 0x0f || code === 0x0e) {
            // BEL / NUL / SI / SO ignored cleanly
          } else if (code >= 0x20) {
            this._putChar(ch);
          }
          continue;
        }

        if (this._state === 'esc') {
          if (ch === '[') {
            this._state = 'csi';
            this._csiBuf = '';
          } else if (ch === ']') {
            this._state = 'osc';
            this._oscBuf = '';
          } else if (ch === '(' || ch === ')') {
            this._state = 'charset';
          } else if (ch === '7') {
            this.savedCx = this.cx; this.savedCy = this.cy;
            this._state = 'normal';
          } else if (ch === '8') {
            this.cx = Math.min(this.cols - 1, this.savedCx);
            this.cy = Math.min(this.rows - 1, this.savedCy);
            this._state = 'normal';
          } else if (ch === 'M') {
            if (this.cy === this.scrollTop) this._scrollDown(1);
            else if (this.cy > 0) this.cy--;
            this._state = 'normal';
          } else if (ch === 'D') {
            this._lineFeed();
            this._state = 'normal';
          } else if (ch === 'c') {
            this.curStyle = defaultStyle();
            this.clearAll();
            this._state = 'normal';
          } else {
            this._state = 'normal';
          }
          continue;
        }

        if (this._state === 'charset') {
          this._state = 'normal';
          continue;
        }

        if (this._state === 'osc') {
          if (code === 0x07) {
            this._handleOsc(this._oscBuf);
            this._state = 'normal';
          } else if (code === 0x1b) {
            this._state = 'osc_esc';
          } else {
            this._oscBuf += ch;
          }
          continue;
        }

        if (this._state === 'osc_esc') {
          if (ch === '\\') this._handleOsc(this._oscBuf);
          this._state = 'normal';
          continue;
        }

        if (this._state === 'csi') {
          if (code >= 0x40 && code <= 0x7e) {
            this._handleCsi(this._csiBuf, ch);
            this._state = 'normal';
          } else {
            this._csiBuf += ch;
          }
        }
      }
    }

    _handleOsc(buf) {
      const idx = buf.indexOf(';');
      if (idx < 0) return;
      const cmd = buf.slice(0, idx);
      const val = buf.slice(idx + 1);
      if ((cmd === '0' || cmd === '2') && this.onTitle) {
        this.onTitle(val);
      } else if (cmd === '7' && this.onCwd) {
        try {
          const u = new URL(val);
          this.onCwd(decodeURIComponent(u.pathname));
        } catch (_) {}
      }
    }

    _enterAltScreen() {
      if (this.inAlt) return;
      this.savedPrimary = {
        grid: this.grid, cx: this.cx, cy: this.cy,
        scrollTop: this.scrollTop, scrollBottom: this.scrollBottom
      };
      this.grid = this._allocGrid(this.rows, this.cols);
      this.cx = 0; this.cy = 0;
      this.scrollTop = 0; this.scrollBottom = this.rows - 1;
      this.inAlt = true;
    }

    _leaveAltScreen() {
      if (!this.inAlt || !this.savedPrimary) return;
      this.grid = this.savedPrimary.grid;
      this.cx = Math.min(this.cols - 1, this.savedPrimary.cx);
      this.cy = Math.min(this.rows - 1, this.savedPrimary.cy);
      this.scrollTop = 0;
      this.scrollBottom = this.rows - 1;
      this.savedPrimary = null;
      this.inAlt = false;
    }

    _handleCsi(rawParams, finalCh) {
      const isPriv = rawParams.startsWith('?');
      const clean = isPriv ? rawParams.slice(1) : rawParams.replace(/^[>=!]/, '');
      const parts = clean ? clean.split(';').map((x) => parseInt(x, 10)) : [];
      const p0 = (def) => (parts.length && !Number.isNaN(parts[0]) && parts[0] > 0 ? parts[0] : def);
      const p0z = (def) => (parts.length && !Number.isNaN(parts[0]) ? parts[0] : def);
      const p1 = (def) => (parts.length > 1 && !Number.isNaN(parts[1]) && parts[1] > 0 ? parts[1] : def);

      if (isPriv) {
        if (finalCh === 'h' || finalCh === 'l') {
          const enable = finalCh === 'h';
          for (const mode of parts) {
            if (mode === 25) this.showCursor = enable;
            else if (mode === 1049 || mode === 47 || mode === 1047) {
              if (enable) this._enterAltScreen();
              else this._leaveAltScreen();
            }
          }
        }
        return;
      }

      this.wrapPending = false;
      switch (finalCh) {
        case 'A': this.cy = Math.max(this.scrollTop, this.cy - p0(1)); break;
        case 'B': this.cy = Math.min(this.scrollBottom, this.cy + p0(1)); break;
        case 'C': this.cx = Math.min(this.cols - 1, this.cx + p0(1)); break;
        case 'D': this.cx = Math.max(0, this.cx - p0(1)); break;
        case 'E': this.cy = Math.min(this.scrollBottom, this.cy + p0(1)); this.cx = 0; break;
        case 'F': this.cy = Math.max(this.scrollTop, this.cy - p0(1)); this.cx = 0; break;
        case 'G': this.cx = Math.max(0, Math.min(this.cols - 1, p0(1) - 1)); break;
        case 'd': this.cy = Math.max(0, Math.min(this.rows - 1, p0(1) - 1)); break;
        case 'H':
        case 'f':
          this.cy = Math.max(0, Math.min(this.rows - 1, p0(1) - 1));
          this.cx = Math.max(0, Math.min(this.cols - 1, p1(1) - 1));
          break;
        case 'J': {
          const mode = p0z(0);
          if (mode === 2 || mode === 3) {
            if (mode === 3) this.scrollback = [];
            this.grid = this._allocGrid(this.rows, this.cols);
          } else if (mode === 0) {
            for (let x = this.cx; x < this.cols; x++) this.grid[this.cy][x] = { ch: ' ', st: defaultStyle() };
            for (let y = this.cy + 1; y < this.rows; y++) this.grid[y] = makeBlankRow(this.cols);
          } else if (mode === 1) {
            for (let y = 0; y < this.cy; y++) this.grid[y] = makeBlankRow(this.cols);
            for (let x = 0; x <= this.cx; x++) this.grid[this.cy][x] = { ch: ' ', st: defaultStyle() };
          }
          break;
        }
        case 'K': {
          const mode = p0z(0);
          const row = this.grid[this.cy];
          if (mode === 0) {
            for (let x = this.cx; x < this.cols; x++) row[x] = { ch: ' ', st: defaultStyle() };
          } else if (mode === 1) {
            for (let x = 0; x <= this.cx; x++) row[x] = { ch: ' ', st: defaultStyle() };
          } else if (mode === 2) {
            this.grid[this.cy] = makeBlankRow(this.cols);
          }
          break;
        }
        case 'P': {
          const n = p0(1);
          const row = this.grid[this.cy];
          row.splice(this.cx, n);
          while (row.length < this.cols) row.push({ ch: ' ', st: defaultStyle() });
          break;
        }
        case '@': {
          const n = p0(1);
          const row = this.grid[this.cy];
          for (let i = 0; i < n; i++) row.splice(this.cx, 0, { ch: ' ', st: defaultStyle() });
          row.length = this.cols;
          break;
        }
        case 'X': {
          const n = p0(1);
          const row = this.grid[this.cy];
          for (let x = this.cx; x < Math.min(this.cols, this.cx + n); x++) {
            row[x] = { ch: ' ', st: defaultStyle() };
          }
          break;
        }
        case 'L': {
          const n = p0(1);
          for (let i = 0; i < n; i++) {
            this.grid.splice(this.scrollBottom, 1);
            this.grid.splice(this.cy, 0, makeBlankRow(this.cols));
          }
          break;
        }
        case 'M': {
          const n = p0(1);
          for (let i = 0; i < n; i++) {
            this.grid.splice(this.cy, 1);
            this.grid.splice(this.scrollBottom, 0, makeBlankRow(this.cols));
          }
          break;
        }
        case 'S': this._scrollUp(p0(1)); break;
        case 'T': this._scrollDown(p0(1)); break;
        case 'r': {
          const top = Math.max(1, p0(1)) - 1;
          const bot = Math.min(this.rows, p1(this.rows)) - 1;
          if (top < bot) {
            this.scrollTop = top;
            this.scrollBottom = bot;
            this.cx = 0; this.cy = 0;
          }
          break;
        }
        case 's': this.savedCx = this.cx; this.savedCy = this.cy; break;
        case 'u':
          this.cx = Math.min(this.cols - 1, this.savedCx);
          this.cy = Math.min(this.rows - 1, this.savedCy);
          break;
        case 'm':
          this._applySgr(parts.length ? parts : [0]);
          break;
        default:
          break;
      }
    }

    _applySgr(codes) {
      const pal = this.getPalette();
      for (let i = 0; i < codes.length; i++) {
        const c = Number.isNaN(codes[i]) ? 0 : codes[i];
        if (c === 0) this.curStyle = defaultStyle();
        else if (c === 1) this.curStyle.bold = true;
        else if (c === 2) this.curStyle.dim = true;
        else if (c === 3) this.curStyle.italic = true;
        else if (c === 4) this.curStyle.underline = true;
        else if (c === 7) this.curStyle.inverse = true;
        else if (c === 22) { this.curStyle.bold = false; this.curStyle.dim = false; }
        else if (c === 23) this.curStyle.italic = false;
        else if (c === 24) this.curStyle.underline = false;
        else if (c === 27) this.curStyle.inverse = false;
        else if (c >= 30 && c <= 37) this.curStyle.fg = { idx: c - 30 };
        else if (c === 39) this.curStyle.fg = null;
        else if (c >= 40 && c <= 47) this.curStyle.bg = { idx: c - 40 };
        else if (c === 49) this.curStyle.bg = null;
        else if (c >= 90 && c <= 97) this.curStyle.fg = { idx: 8 + (c - 90) };
        else if (c >= 100 && c <= 107) this.curStyle.bg = { idx: 8 + (c - 100) };
        else if (c === 38 || c === 48) {
          const isFg = c === 38;
          const mode = codes[i + 1];
          if (mode === 5 && i + 2 < codes.length) {
            const val = { idx256: codes[i + 2] };
            if (isFg) this.curStyle.fg = val; else this.curStyle.bg = val;
            i += 2;
          } else if (mode === 2 && i + 4 < codes.length) {
            const val = { rgb: `rgb(${codes[i + 2]},${codes[i + 3]},${codes[i + 4]})` };
            if (isFg) this.curStyle.fg = val; else this.curStyle.bg = val;
            i += 4;
          }
        }
      }
      void pal;
    }

    _resolveColor(spec, pal) {
      if (!spec) return null;
      if (typeof spec.idx === 'number') return pal[spec.idx] || null;
      if (typeof spec.idx256 === 'number') return xterm256Color(spec.idx256, pal);
      if (spec.rgb) return spec.rgb;
      return null;
    }

    _renderRowHtml(row, cursorCol, pal) {
      let lastNonSpace = -1;
      for (let i = row.length - 1; i >= 0; i--) {
        if (row[i].ch !== ' ' || row[i].st.bg || row[i].st.inverse || i === cursorCol) {
          lastNonSpace = i;
          break;
        }
      }
      if (lastNonSpace < 0) return '&nbsp;';

      let out = '';
      let spanBuf = '';
      let spanKey = null;
      let spanCss = '';

      const flush = () => {
        if (!spanBuf) return;
        const safe = escapeHtml(spanBuf);
        if (spanCss) out += `<span style="${spanCss}">${safe}</span>`;
        else out += safe;
        spanBuf = '';
      };

      for (let x = 0; x <= lastNonSpace; x++) {
        const cell = row[x];
        const isCur = x === cursorCol;
        if (isCur) {
          flush();
          const chSafe = escapeHtml(cell.ch || ' ');
          out += `<span class="term-cursor">${chSafe}</span>`;
          spanKey = null;
          continue;
        }
        const st = cell.st;
        const k = styleKey(st);
        if (k !== spanKey) {
          flush();
          spanKey = k;
          let fg = this._resolveColor(st.fg, pal);
          let bg = this._resolveColor(st.bg, pal);
          if (st.inverse) {
            const tmp = fg;
            fg = bg || 'var(--term-bg-solid)';
            bg = tmp || 'var(--term-ink)';
          }
          const parts = [];
          if (fg) parts.push(`color:${fg}`);
          if (bg) parts.push(`background:${bg}`);
          if (st.bold) parts.push('font-weight:600');
          if (st.dim) parts.push('opacity:0.65');
          if (st.italic) parts.push('font-style:italic');
          if (st.underline) parts.push('text-decoration:underline');
          spanCss = parts.join(';');
        }
        spanBuf += cell.ch;
      }
      flush();
      return out || '&nbsp;';
    }

    renderHtml() {
      const pal = this.getPalette();
      const lines = [];
      if (!this.inAlt && this.scrollback.length) {
        for (let i = 0; i < this.scrollback.length; i++) {
          lines.push(`<div class="t-row">${this._renderRowHtml(this.scrollback[i], -1, pal)}</div>`);
        }
      }
      for (let y = 0; y < this.rows; y++) {
        const curCol = (this.showCursor && y === this.cy) ? this.cx : -1;
        lines.push(`<div class="t-row">${this._renderRowHtml(this.grid[y], curCol, pal)}</div>`);
      }
      return lines.join('');
    }
  }

  window.JunoTermEngine = JunoTermEngine;
})();
