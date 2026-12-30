// Juno OS Phase 3 — WebKitGTK 6.0 Preload Shim for Read-Only Juno v2
// Bridges `window.pywebview.api` to GTK4 over `window.webkit.messageHandlers.junoBridge`,
// routes the window directly to its target Juno v2 studio, and suspends 3D loops on blur/hide.
(function () {
  "use strict";

  const INITIAL_PAGE = __JUNO_INITIAL_PAGE__;
  const OPEN_SETTINGS = __JUNO_OPEN_SETTINGS__;
  const SUBMODE = __JUNO_SUBMODE__;
  const IS_COMPACT = __JUNO_IS_COMPACT__;
  const WINDOW_TITLE = __JUNO_WINDOW_TITLE__;

  let reqSeq = 1;
  const pending = new Map();

  function postToHost(method, args) {
    return new Promise((resolve) => {
      const id = reqSeq++;
      pending.set(id, resolve);
      try {
        if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.junoBridge) {
          window.webkit.messageHandlers.junoBridge.postMessage(
            JSON.stringify({ id, method, args: args || [] })
          );
          return;
        }
      } catch (_err) {
        // Fall through to safe fallback
      }
      pending.delete(id);
      resolve({ ok: false });
    });
  }

  window.__junoBridgeResolve = function (id, payload) {
    const fn = pending.get(id);
    if (fn) {
      pending.delete(id);
      fn(payload);
    }
  };

  // Expose 1-to-1 `window.pywebview.api` shim expected by vendor/juno_v2/frontend/src/lib/api/system.ts
  window.pywebview = {
    api: {
      get_window_state: () => postToHost("get_window_state", []),
      minimize: () => postToHost("minimize", []),
      toggle_maximize: () => postToHost("toggle_maximize", []),
      set_title: (title) => postToHost("set_title", [String(title || WINDOW_TITLE)]),
      close: () => postToHost("close", []),
      quit_app: () => postToHost("quit_app", []),
      hide_to_tray: () => postToHost("hide_to_tray", []),
      set_close_to_tray: (enabled) => postToHost("set_close_to_tray", [Boolean(enabled)]),
      configure_cross_app_dictation: (enabled, hotkey) =>
        postToHost("configure_cross_app_dictation", [Boolean(enabled), String(hotkey || "")]),
      paste_to_previous_window: (text) =>
        postToHost("paste_to_previous_window", [String(text || "")]),
    },
  };

  // Native GTK4 focus/visibility hook to suspend 3D engines & pause audio when unfocused
  window.__junoSetWindowActive = function (isActive) {
    if (!document.body) return;
    if (isActive) {
      document.body.classList.remove("juno-unfocused");
      window.dispatchEvent(new Event("focus"));
    } else {
      document.body.classList.add("juno-unfocused");
      window.dispatchEvent(new Event("blur"));
      window.dispatchEvent(new CustomEvent("juno:pause-audio"));
      if (typeof window.__junoPauseAudio === "function") {
        try {
          window.__junoPauseAudio();
        } catch (_e) {}
      }
    }
  };

  function injectChromeResetStyle() {
    const style = document.createElement("style");
    style.id = "juno-bridge-chrome-style";
    style.textContent = `
      /* Native GTK4 header owns frameless monochrome controls (-, [], x); hide duplicate web window buttons */
      .win-controls, .win-ctrl-group { display: none !important; }
      /* Keep Juno v2 titlebar actions (mic, music, settings) cleanly left of the GTK4 window capsule */
      header.pc-titlebar { padding-right: 104px !important; }
      html, body { overscroll-behavior: none; }
    `;
    (document.head || document.documentElement).appendChild(style);
  }

  function routeInitialView() {
    window.dispatchEvent(new Event("pywebviewready"));

    if (INITIAL_PAGE && INITIAL_PAGE !== "landing") {
      window.dispatchEvent(
        new CustomEvent("juno:navigate-studio", {
          detail: { page: INITIAL_PAGE, submode: SUBMODE || "" },
        })
      );
    }

    if (OPEN_SETTINGS) {
      // Open Juno v2's General Settings drawer after Svelte mounts
      const tryOpenSettings = () => {
        const gear = document.querySelector(
          'button[title*="Settings" i], button[aria-label*="Settings" i]'
        );
        if (gear && typeof gear.click === "function") {
          gear.click();
          return true;
        }
        return false;
      };
      if (!tryOpenSettings()) {
        setTimeout(tryOpenSettings, 450);
      }
    }

    if (IS_COMPACT && INITIAL_PAGE === "gallery") {
      setTimeout(() => {
        const closetBtn = Array.from(document.querySelectorAll("button")).find((b) =>
          (b.textContent || "").trim().toLowerCase().includes("closet")
        );
        if (closetBtn) closetBtn.click();
      }, 650);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      injectChromeResetStyle();
      setTimeout(routeInitialView, 160);
      setTimeout(routeInitialView, 650);
    });
  } else {
    injectChromeResetStyle();
    setTimeout(routeInitialView, 160);
  }
})();
