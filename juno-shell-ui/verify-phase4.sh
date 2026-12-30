#!/usr/bin/env bash
# Juno OS 1.0 Phase 4 — Live Debian 13.8 VM Verification for `juno-shell-ui/`

set -euo pipefail
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"
export PYTHONDONTWRITEBYTECODE=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
DRY_RUN=0

if [[ "${1:-}" == "--dry-run" ]]; then
    DRY_RUN=1
fi

PASS=0
WARN=0
FAIL=0

ok()   { echo "[PASS] $*"; PASS=$((PASS + 1)); }
warn() { echo "[WARN] $*"; WARN=$((WARN + 1)); }
fail() { echo "[FAIL] $*"; FAIL=$((FAIL + 1)); }

if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[DRY-RUN] Would verify GI (GTK4/WebKit6/Gtk4LayerShell), binaries, dry-run outputs, unit tests, and vendor/juno_v2 cleanliness."
    exit 0
fi

# 1. Read-only vendor/juno_v2 check
if [[ -z "$(git -C "${REPO_DIR}/vendor/juno_v2" status --short 2>/dev/null || true)" ]]; then
    ok "vendor/juno_v2 is completely clean (zero writes)"
else
    fail "vendor/juno_v2 has uncommitted modifications"
fi

# 2. GI runtime check
if /usr/bin/python3 "${SCRIPT_DIR}/host/juno_shell_ui.py" --check-deps >/dev/null 2>&1; then
    ok "GTK 4.0 + WebKitGTK 6.0 + Gtk4LayerShell 1.0 GI imports OK"
else
    fail "GTK4 / WebKitGTK 6.0 / Gtk4LayerShell 1.0 GI check failed"
fi

# 3. Installed launchers & preserved Phase 1-3 binaries
for bin in /usr/local/bin/juno-shell-ui /usr/local/bin/juno-lock-ui /usr/local/bin/juno-terminal /usr/local/bin/juno-monitor /usr/local/bin/juno-devifer /usr/local/bin/juno-zen-theme-sync /usr/local/bin/juno-foot-theme-sync /usr/local/bin/juno-shell-launch /usr/local/bin/juno-shell /usr/local/bin/juno-app /usr/local/bin/jn /usr/local/bin/devifer; do
    if [[ -x "$bin" ]]; then
        ok "Executable present: ${bin}"
    else
        fail "Missing executable: ${bin}"
    fi
done

# 4. Dry-run checks for shell, lock & Zen theme sync
if /usr/bin/python3 "${SCRIPT_DIR}/host/juno_shell_ui.py" --dry-run >/dev/null 2>&1; then
    ok "juno_shell_ui.py --dry-run succeeded"
else
    fail "juno_shell_ui.py --dry-run failed"
fi

if /usr/bin/python3 "${SCRIPT_DIR}/host/juno_lock_ui.py" --dry-run >/dev/null 2>&1; then
    ok "juno_lock_ui.py --dry-run succeeded"
else
    fail "juno_lock_ui.py --dry-run failed"
fi

if /usr/bin/python3 "${SCRIPT_DIR}/zen-theme-sync.py" --dry-run >/dev/null 2>&1; then
    ok "zen-theme-sync.py --dry-run succeeded"
else
    fail "zen-theme-sync.py --dry-run failed"
fi

if /usr/bin/python3 "${SCRIPT_DIR}/foot-theme-sync.py" --dry-run >/dev/null 2>&1; then
    ok "foot-theme-sync.py --dry-run succeeded"
else
    fail "foot-theme-sync.py --dry-run failed"
fi

if /usr/bin/python3 "${SCRIPT_DIR}/host/juno_terminal.py" --dry-run >/dev/null 2>&1; then
    ok "juno_terminal.py --dry-run succeeded"
else
    fail "juno_terminal.py --dry-run failed"
fi

if /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_monitor.py" --dry-run >/dev/null 2>&1; then
    ok "juno_monitor.py --dry-run succeeded"
else
    fail "juno_monitor.py --dry-run failed"
fi

if /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_devifer.py" --dry-run >/dev/null 2>&1; then
    ok "juno_devifer.py --dry-run succeeded"
else
    fail "juno_devifer.py --dry-run failed"
fi

# 5. Offline unit tests
if /usr/bin/python3 -m unittest discover -s "${SCRIPT_DIR}/tests" -v >/dev/null 2>&1; then
    ok "juno-shell-ui unit tests passed"
else
    fail "juno-shell-ui unit tests failed"
fi

# 6. Live daemon / IPC check (WARN if run over SSH before launching inside niri)
if [[ -n "${XDG_RUNTIME_DIR:-}" && -S "${XDG_RUNTIME_DIR}/juno-shell.sock" ]]; then
    ok "Live juno-shell IPC socket active at ${XDG_RUNTIME_DIR}/juno-shell.sock"
else
    warn "Live IPC socket not active yet in XDG_RUNTIME_DIR (run 'juno-shell-launch &' inside niri Wayland)"
fi

echo "=== Phase 4 Verify Summary: ${PASS} PASS, ${WARN} WARN, ${FAIL} FAIL ==="
[[ "$FAIL" -eq 0 ]]
