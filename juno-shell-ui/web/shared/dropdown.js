/* Juno OS 1.0 Phase 4 — Shared In-DOM Liquid Glass Dropdown (`role="listbox"` / `role="option"`).
 * Renders trigger inline and mounts the active listbox in a top-level in-DOM body portal (`z-index: 9999`)
 * so menus are NEVER clipped by `overflow: hidden` / `overflow-y: auto` containers and WebKitGTK 6.0
 * NEVER spawns a separate Wayland `xdg_popup` surface that steals `is-active` window focus.
 */
(function () {
  let activeWrap = null;
  let portalEl = null;
  const registry = new Map();

  function escHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function ensurePortal() {
    if (portalEl && document.body.contains(portalEl)) return portalEl;
    portalEl = document.createElement('div');
    portalEl.id = 'junoDropdownPortal';
    portalEl.className = 'juno-dd-portal';
    portalEl.setAttribute('role', 'listbox');
    portalEl.addEventListener('pointerdown', (ev) => {
      ev.stopPropagation();
    });
    portalEl.addEventListener('mousedown', (ev) => {
      ev.stopPropagation();
    });
    portalEl.addEventListener('click', (ev) => {
      ev.stopPropagation();
    });
    document.body.appendChild(portalEl);
    return portalEl;
  }

  function closeDropdowns(exceptWrap) {
    if (!activeWrap || activeWrap === exceptWrap) {
      let closedStale = false;
      document.querySelectorAll('.juno-select.open').forEach((dd) => {
        if (dd !== exceptWrap) {
          dd.classList.remove('open');
          const b = dd.querySelector('.juno-dd-btn');
          if (b) b.setAttribute('aria-expanded', 'false');
          closedStale = true;
        }
      });
      if (!exceptWrap && portalEl) {
        portalEl.classList.remove('open');
        portalEl.innerHTML = '';
      }
      return closedStale;
    }
    const prevBtn = activeWrap.querySelector('.juno-dd-btn');
    if (prevBtn) prevBtn.setAttribute('aria-expanded', 'false');
    activeWrap.classList.remove('open');
    activeWrap = null;
    if (portalEl) {
      portalEl.classList.remove('open');
      portalEl.innerHTML = '';
    }
    return true;
  }

  function hasOpenDropdown() {
    return Boolean(activeWrap && document.body.contains(activeWrap));
  }

  function positionPortal(btn, portal) {
    const bRect = btn.getBoundingClientRect();
    const boundaryEl = btn.closest('#controlPanel, .spotlight-box, #appsPopover') || document.documentElement;
    const cRect = boundaryEl === document.documentElement
      ? { top: 6, bottom: window.innerHeight - 6, left: 6, right: window.innerWidth - 6 }
      : boundaryEl.getBoundingClientRect();

    const pad = 8;
    const minW = Math.max(132, Math.round(bRect.width));
    portal.style.minWidth = `${minW}px`;
    portal.style.maxHeight = '216px';

    // Measure natural height after content render
    const naturalH = Math.min(216, portal.scrollHeight || 180);
    const spaceBelow = (cRect.bottom - pad) - (bRect.bottom + 4);
    const spaceAbove = (bRect.top - 4) - (cRect.top + pad);

    let openUp = false;
    let maxH = 216;
    if (spaceBelow < naturalH && spaceAbove > spaceBelow) {
      openUp = true;
      maxH = Math.max(96, Math.min(216, Math.floor(spaceAbove)));
    } else {
      maxH = Math.max(96, Math.min(216, Math.floor(Math.max(spaceBelow, 120))));
    }
    portal.style.maxHeight = `${maxH}px`;

    const finalH = Math.min(maxH, portal.scrollHeight || naturalH);
    const finalW = Math.max(minW, portal.offsetWidth || minW);

    let left = bRect.right - finalW;
    if (left < cRect.left + pad) left = bRect.left;
    if (left + finalW > cRect.right - pad) left = Math.max(cRect.left + pad, cRect.right - pad - finalW);

    let top = openUp ? (bRect.top - 4 - finalH) : (bRect.bottom + 4);
    if (top < cRect.top + pad) top = cRect.top + pad;
    if (top + finalH > cRect.bottom - pad) top = Math.max(cRect.top + pad, cRect.bottom - pad - finalH);

    portal.style.left = `${Math.round(left)}px`;
    portal.style.top = `${Math.round(top)}px`;
  }

  function renderDropdown({ id, ariaLabel, value, options, className, style }) {
    const opts = Array.isArray(options) ? options : [];
    const strVal = String(value == null ? '' : value);
    const activePair = opts.find(([v]) => String(v) === strVal) || opts[0] || ['', ''];
    const encodedOpts = escHtml(JSON.stringify(opts));
    const extraCls = className ? ` ${escHtml(className)}` : '';
    const styleAttr = style ? ` style="${escHtml(style)}"` : '';
    return (
      `<div class="juno-select${extraCls}" id="${escHtml(id)}" data-value="${escHtml(strVal)}" data-aria="${escHtml(ariaLabel || '')}" data-options="${encodedOpts}"${styleAttr}>` +
        `<button type="button" class="juno-dd-btn" aria-haspopup="listbox" aria-expanded="false" aria-label="${escHtml(ariaLabel || '')}">` +
          `<span class="juno-dd-lbl">${escHtml(activePair[1])}</span>` +
          `<i data-icon="chevron-down"></i>` +
        `</button>` +
      `</div>`
    );
  }

  function readWrapOptions(wrap) {
    const meta = registry.get(wrap.id);
    if (meta && Array.isArray(meta.options)) return meta.options;
    try {
      const parsed = JSON.parse(wrap.getAttribute('data-options') || '[]');
      if (Array.isArray(parsed)) return parsed;
    } catch (_) {}
    return [];
  }

  function bindDropdown(root, id, onChange) {
    const scope = root || document;
    const wrap = scope.querySelector ? scope.querySelector(`#${id}`) : document.getElementById(id);
    if (!wrap) return;
    const btn = wrap.querySelector('.juno-dd-btn');
    if (!btn) return;
    if (window.junoRenderIcons) window.junoRenderIcons(wrap);

    const initialOpts = readWrapOptions(wrap);
    registry.set(id, {
      options: initialOpts,
      onChange: typeof onChange === 'function' ? onChange : (registry.get(id) && registry.get(id).onChange) || null
    });

    if (wrap.dataset.ddBound === '1') return;
    wrap.dataset.ddBound = '1';

    let focusedIdx = 0;

    const getOptButtons = () => (portalEl ? Array.from(portalEl.querySelectorAll('.juno-dd-opt')) : []);

    const setFocusIdx = (idx) => {
      const optBtns = getOptButtons();
      if (!optBtns.length) return 0;
      focusedIdx = ((idx % optBtns.length) + optBtns.length) % optBtns.length;
      optBtns.forEach((o, i) => o.classList.toggle('focused', i === focusedIdx));
      if (typeof optBtns[focusedIdx].scrollIntoView === 'function') {
        optBtns[focusedIdx].scrollIntoView({ block: 'nearest' });
      }
      return focusedIdx;
    };

    const pickValue = (nextVal, nextLabel) => {
      const prevVal = wrap.getAttribute('data-value') || '';
      wrap.setAttribute('data-value', nextVal);
      const lblEl = wrap.querySelector('.juno-dd-lbl');
      if (lblEl) lblEl.textContent = nextLabel;
      closeDropdowns();
      if (window.JunoSounds) window.JunoSounds.playBubbleClick();
      try {
        btn.focus({ preventScroll: true });
      } catch (_) {}
      const reg = registry.get(id);
      if (nextVal !== prevVal && reg && typeof reg.onChange === 'function') {
        reg.onChange(nextVal);
      }
    };

    const openMenu = () => {
      if (activeWrap && activeWrap !== wrap) {
        closeDropdowns();
      }
      const opts = readWrapOptions(wrap);
      if (!opts.length) return;
      const curVal = String(wrap.getAttribute('data-value') || '');
      const portal = ensurePortal();
      portal.setAttribute('aria-label', wrap.getAttribute('data-aria') || '');
      portal.innerHTML = opts.map(([v, lbl]) => {
        const sv = String(v);
        const isSel = sv === curVal;
        return `<button type="button" role="option" class="juno-dd-opt${isSel ? ' active' : ''}" aria-selected="${isSel}" data-val="${escHtml(sv)}"><span>${escHtml(lbl)}</span></button>`;
      }).join('');

      portal.querySelectorAll('.juno-dd-opt').forEach((optBtn) => {
        optBtn.addEventListener('pointerdown', (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
        });
        optBtn.addEventListener('click', (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          pickValue(optBtn.getAttribute('data-val') || '', optBtn.textContent || '');
        });
      });

      activeWrap = wrap;
      wrap.classList.add('open');
      btn.setAttribute('aria-expanded', 'true');
      portal.classList.add('open');
      positionPortal(btn, portal);

      const startIdx = Math.max(0, opts.findIndex(([v]) => String(v) === curVal));
      setFocusIdx(startIdx);
    };

    btn.addEventListener('pointerdown', (ev) => {
      ev.stopPropagation();
    });
    btn.addEventListener('mousedown', (ev) => {
      ev.stopPropagation();
    });
    btn.addEventListener('click', (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      if (activeWrap === wrap && wrap.classList.contains('open')) {
        closeDropdowns();
      } else {
        openMenu();
      }
    });

    btn.addEventListener('keydown', (ev) => {
      const isOpen = activeWrap === wrap && wrap.classList.contains('open');
      if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
        ev.preventDefault();
        ev.stopPropagation();
        if (!isOpen) {
          openMenu();
          return;
        }
        setFocusIdx(focusedIdx + (ev.key === 'ArrowDown' ? 1 : -1));
      } else if (isOpen && (ev.key === 'Home' || ev.key === 'End')) {
        ev.preventDefault();
        ev.stopPropagation();
        const optBtns = getOptButtons();
        setFocusIdx(ev.key === 'Home' ? 0 : Math.max(0, optBtns.length - 1));
      } else if (isOpen && (ev.key === 'Enter' || ev.key === ' ')) {
        ev.preventDefault();
        ev.stopPropagation();
        const optBtns = getOptButtons();
        const target = optBtns[focusedIdx] || optBtns.find((o) => o.classList.contains('active')) || optBtns[0];
        if (target) pickValue(target.getAttribute('data-val') || '', target.textContent || '');
      } else if (isOpen && ev.key === 'Escape') {
        ev.preventDefault();
        ev.stopPropagation();
        closeDropdowns();
      }
    });
  }

  function getDropdownValue(id) {
    const wrap = document.getElementById(id);
    return wrap ? (wrap.getAttribute('data-value') || '') : '';
  }

  function setDropdownOptions(id, options, value, onChange) {
    const wrap = document.getElementById(id);
    if (!wrap) return;
    const opts = Array.isArray(options) ? options : [];
    const strVal = String(value == null ? (wrap.getAttribute('data-value') || '') : value);
    const activePair = opts.find(([v]) => String(v) === strVal) || opts[0] || ['', ''];
    wrap.setAttribute('data-value', String(activePair[0] == null ? '' : activePair[0]));
    wrap.setAttribute('data-options', JSON.stringify(opts));
    const lbl = wrap.querySelector('.juno-dd-lbl');
    if (lbl) lbl.textContent = activePair[1] || '';
    const existing = registry.get(id);
    registry.set(id, {
      options: opts,
      onChange: typeof onChange === 'function' ? onChange : (existing && existing.onChange) || null
    });
    if (wrap.dataset.ddBound !== '1') {
      bindDropdown(document, id, onChange);
    }
  }

  // Global outside-click & ancestor-scroll dismissal (closes ONLY the dropdown menu, never the parent panel)
  document.addEventListener('pointerdown', (ev) => {
    if (!activeWrap) return;
    const t = ev.target;
    if (t && t.closest && (t.closest('.juno-select.open') || t.closest('#junoDropdownPortal'))) {
      return;
    }
    closeDropdowns();
  });

  window.addEventListener('scroll', (ev) => {
    if (!activeWrap) return;
    if (portalEl && (ev.target === portalEl || portalEl.contains(ev.target))) return;
    closeDropdowns();
  }, true);

  window.addEventListener('resize', () => {
    if (activeWrap) closeDropdowns();
  });

  window.junoRenderDropdown = renderDropdown;
  window.junoBindDropdown = bindDropdown;
  window.junoCloseDropdowns = closeDropdowns;
  window.junoHasOpenDropdown = hasOpenDropdown;
  window.junoGetDropdownValue = getDropdownValue;
  window.junoSetDropdownOptions = setDropdownOptions;
})();
