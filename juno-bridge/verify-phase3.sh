#!/usr/bin/env bash
# Juno OS 1.0 — Phase 3 Non-Destructive Verification Script (`juno-bridge/`)
# Verifies read-only vendor/juno_v2, single shared loopback daemon on 127.0.0.1,
# same-origin CSRF protection, Linux XDG paths, out-of-tree frontend, and GTK4/WebKit 6.0 GI.

set -euo pipefail
export PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

BRIDGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${BRIDGE_DIR}/.." && pwd)"

DRY_RUN=0
TARGET_USER=""
PASS_COUNT=0
WARN_COUNT=0
FAIL_COUNT=0

log_pass() { PASS_COUNT=$((PASS_COUNT + 1)); printf '[PASS] %s\n' "$*"; }
log_warn() { WARN_COUNT=$((WARN_COUNT + 1)); printf '[WARN] %s\n' "$*"; }
log_fail() { FAIL_COUNT=$((FAIL_COUNT + 1)); printf '[FAIL] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] Would check: %s\n' "$*"; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: verify-phase3.sh [OPTIONS]

Options:
  --dry-run             List verification checks without probing live system state
  --target-user <user>  User account whose XDG paths will be checked
  --help                Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --target-user)
            [[ $# -lt 2 ]] && { log_err "--target-user requires a username"; exit 2; }
            TARGET_USER="$2"
            shift 2
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            log_err "Unknown option: $1"
            usage >&2
            exit 2
            ;;
    esac
done

resolve_target_user() {
    if [[ -n "$TARGET_USER" ]]; then
        printf '%s\n' "$TARGET_USER"
    elif [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
        printf '%s\n' "$SUDO_USER"
    else
        printf '%s\n' "${USER:-$(id -un)}"
    fi
}

resolve_user_home() {
    local user="$1"
    local home=""
    if command -v getent >/dev/null 2>&1; then
        home="$(getent passwd "$user" 2>/dev/null | cut -d: -f6 || true)"
    fi
    if [[ -z "$home" ]]; then
        home="${HOME:-/home/${user}}"
    fi
    printf '%s\n' "$home"
}

TARGET_USER="$(resolve_target_user)"
TARGET_HOME="$(resolve_user_home "$TARGET_USER")"

if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "git -C vendor/juno_v2 status --short is empty (ZERO writes to vendor/juno_v2)"
    log_dry "/usr/local/bin/juno-bridge-daemon and /usr/local/bin/juno-app installed"
    log_dry "Out-of-tree compiled frontend index.html exists (and NOT inside vendor/juno_v2/frontend/dist)"
    log_dry "System python3 can import gi Gtk 4.0 + WebKit 6.0 via juno-app --check-deps"
    log_dry "juno-bridge.service installed & active; runtime state JSON points strictly to 127.0.0.1"
    log_dry "GET /api/health == 200, GET /api/bridge/status == 200, cross-origin POST rejected with 403"
    log_dry "SQLite DB stored under ${TARGET_HOME}/.local/share/juno/data/juno.db (zero writes to vendor/juno_v2/data)"
    exit 0
fi

printf '=== Juno OS Phase 3 Bridge Verification (user: %s) ===\n' "$TARGET_USER"

# 1. Read-only vendor/juno_v2 integrity
if command -v git >/dev/null 2>&1 && [[ -e "${REPO_DIR}/vendor/juno_v2/.git" ]]; then
    VENDOR_DIRTY="$(git -C "${REPO_DIR}/vendor/juno_v2" status --short || true)"
    if [[ -z "$VENDOR_DIRTY" ]]; then
        log_pass "vendor/juno_v2 strictly untouched (git status --short empty)"
    else
        log_fail "vendor/juno_v2 has unexpected modifications!"
    fi
else
    log_warn "git submodule metadata not found at vendor/juno_v2"
fi

if [[ ! -e "${REPO_DIR}/vendor/juno_v2/frontend/dist" ]]; then
    log_pass "No build artifacts written inside vendor/juno_v2/frontend/dist"
else
    log_fail "Unexpected vendor/juno_v2/frontend/dist directory found!"
fi

# 2. Installed launchers & out-of-tree frontend
for bin in /usr/local/bin/juno-bridge-daemon /usr/local/bin/juno-app; do
    if [[ -x "$bin" ]]; then
        log_pass "Launcher installed: ${bin}"
    else
        log_fail "Launcher missing: ${bin}"
    fi
done

if [[ -f "${TARGET_HOME}/.local/share/juno/frontend-dist/index.html" || -f "${BRIDGE_DIR}/dist/frontend/index.html" ]]; then
    log_pass "Out-of-tree compiled Svelte frontend bundle found"
else
    log_fail "Compiled frontend index.html missing (run juno-bridge/scripts/build-frontend-out-of-tree.sh)"
fi

# 3. GTK4 + WebKitGTK 6.0 GI check (system /usr/bin/python3 + juno-app)
if /usr/bin/python3 -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("WebKit", "6.0"); from gi.repository import Gtk, WebKit' >/dev/null 2>&1; then
    log_pass "System /usr/bin/python3 GTK 4.0 + WebKitGTK 6.0 GI runtime available"
else
    log_fail "System /usr/bin/python3 GTK 4.0 + WebKitGTK 6.0 GI check failed (install python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0 libwebkitgtk-6.0-4)"
fi
if command -v juno-app >/dev/null 2>&1 && juno-app --check-deps >/dev/null 2>&1; then
    log_pass "juno-app --check-deps passed"
else
    log_fail "juno-app --check-deps failed (run 'juno-app --check-deps' for details)"
fi

# 4. systemd user service & runtime state JSON
if [[ -f "${TARGET_HOME}/.config/systemd/user/juno-bridge.service" ]]; then
    log_pass "User unit installed: ${TARGET_HOME}/.config/systemd/user/juno-bridge.service"
else
    log_fail "Missing ${TARGET_HOME}/.config/systemd/user/juno-bridge.service"
fi

if command -v systemctl >/dev/null 2>&1 && systemctl --user is-active --quiet juno-bridge.service 2>/dev/null; then
    log_pass "juno-bridge.service is active"
else
    log_warn "juno-bridge.service not active (start with: systemctl --user enable --now juno-bridge.service)"
fi

STATE_FILE="${XDG_RUNTIME_DIR:-/tmp}/juno-bridge.json"
[[ -f "$STATE_FILE" ]] || STATE_FILE="/tmp/juno-bridge-$(id -u).json"
DAEMON_URL="http://127.0.0.1:8000"
if [[ -f "$STATE_FILE" ]]; then
    if grep -qE '"host"[[:space:]]*:[[:space:]]*"127\.0\.0\.1"' "$STATE_FILE"; then
        log_pass "Runtime state file confirms strict loopback host 127.0.0.1 (${STATE_FILE})"
    else
        log_fail "Runtime state file does not specify loopback host 127.0.0.1"
    fi
    PARSED_URL="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['url'])" "$STATE_FILE" 2>/dev/null || true)"
    [[ -n "$PARSED_URL" ]] && DAEMON_URL="$PARSED_URL"
else
    log_warn "Runtime state file not found yet; probing default ${DAEMON_URL}"
fi

# 5. Live loopback HTTP & same-origin CSRF checks
if command -v curl >/dev/null 2>&1; then
    if curl -fsS --max-time 2 "${DAEMON_URL}/api/health" >/dev/null 2>&1; then
        log_pass "GET ${DAEMON_URL}/api/health returned 200 OK"
    else
        log_fail "GET ${DAEMON_URL}/api/health failed (is juno-bridge-daemon running?)"
    fi

    if curl -fsS --max-time 2 "${DAEMON_URL}/api/bridge/status" | grep -q '"ok":true\|"ok": true'; then
        log_pass "GET ${DAEMON_URL}/api/bridge/status returned bridge telemetry"
    else
        log_fail "GET ${DAEMON_URL}/api/bridge/status failed"
    fi

    CSRF_CODE="$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 -X POST -H 'Origin: https://evil.example' -H 'Content-Type: application/json' -d '{}' "${DAEMON_URL}/api/workspaces" || true)"
    if [[ "$CSRF_CODE" == "403" ]]; then
        log_pass "Same-origin CSRF guard active (cross-origin POST rejected with HTTP 403)"
    else
        log_fail "Expected HTTP 403 for cross-origin POST, got '${CSRF_CODE}'"
    fi
fi

# 6. Linux XDG database location check
if [[ -f "${TARGET_HOME}/.local/share/juno/data/juno.db" ]]; then
    log_pass "SQLite database stored cleanly at ${TARGET_HOME}/.local/share/juno/data/juno.db"
else
    log_warn "SQLite database not created yet at ${TARGET_HOME}/.local/share/juno/data/juno.db"
fi

printf '\nSummary: %d PASS, %d WARN, %d FAIL\n' "$PASS_COUNT" "$WARN_COUNT" "$FAIL_COUNT"
if [[ "$FAIL_COUNT" -gt 0 ]]; then
    exit 1
fi
exit 0
