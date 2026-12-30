#!/usr/bin/env bash
# Juno OS 1.0 — Phase 5 Read-Only Post-Install Verification Script
#
# Verifies:
#   1. getty@tty1 autologin drop-in exists and matches target user (unlocked boot)
#   2. JUNO_NIRI_STARTING guard in ~/.bash_profile and /etc/skel/.bash_profile
#   3. /etc/skel/.config/juno/ seeded with default TOMLs
#   4. /usr/local/bin/juno-shell-launch executable
#   5. juno-bridge.service installed & juno-bridge-daemon executable
#   6. Zen Browser --filesystem=xdg-download override active
#   7. juno-pkg-install binary, desktop entry & MIME defaults (.deb, .flatpakref)
#   8. vendor/juno_v2 strictly untouched (git status --short empty)
#
# Strictly read-only: modifies zero files. Exits 0 on pass, 1 on any gap.

set -euo pipefail
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

USERNAME_REGEX='^[a-z_][a-z0-9_-]{0,31}$'
ROOT_PREFIX=""
TARGET_USER=""
PASS_COUNT=0
WARN_COUNT=0
FAIL_COUNT=0

pass() { printf '[PASS] %s\n' "$*"; PASS_COUNT=$((PASS_COUNT + 1)); }
warn() { printf '[WARN] %s\n' "$*"; WARN_COUNT=$((WARN_COUNT + 1)); }
fail() { printf '[FAIL] %s\n' "$*"; FAIL_COUNT=$((FAIL_COUNT + 1)); }

usage() {
    cat <<'EOF'
Usage: scripts/verify-install.sh [OPTIONS]

Read-only post-install verification for Juno OS 1.0.

Options:
  --user <name>       Target non-root username to verify (default: $SUDO_USER or current user)
  --repo-dir <dir>    Path to Juno OS repository checkout (default: auto-detected)
  --root <dir>        Optional filesystem root prefix for offline/chroot verification
  -h, --help          Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --user)
            [[ $# -lt 2 ]] && { printf '[ERR] --user requires a username\n' >&2; exit 2; }
            TARGET_USER="$2"
            shift 2
            ;;
        --repo-dir)
            [[ $# -lt 2 ]] && { printf '[ERR] --repo-dir requires a path\n' >&2; exit 2; }
            REPO_DIR="$2"
            shift 2
            ;;
        --root)
            [[ $# -lt 2 ]] && { printf '[ERR] --root requires a directory path\n' >&2; exit 2; }
            [[ ! -d "$2" ]] && { printf '[ERR] --root directory does not exist: %s\n' "$2" >&2; exit 2; }
            ROOT_PREFIX="${2%/}"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            printf '[ERR] Unknown option: %s\n' "$1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if [[ -z "$TARGET_USER" ]]; then
    if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
        TARGET_USER="$SUDO_USER"
    else
        TARGET_USER="${USER:-$(id -un)}"
    fi
fi

validate_username() {
    local user="$1"
    if [[ -z "$user" || ! "$user" =~ $USERNAME_REGEX ]]; then
        printf '[FAIL] Invalid POSIX username '\''%s'\'' (must match %s)\n' "$user" "$USERNAME_REGEX" >&2
        return 1
    fi
    if [[ "$user" == "root" ]]; then
        printf '[FAIL] Refusing to verify '\''root'\'' as desktop user; pass a non-root --user <name>\n' >&2
        return 1
    fi
    return 0
}

validate_username "$TARGET_USER" || exit 2

resolve_user_home() {
    local user="$1"
    local home=""
    if [[ -n "$ROOT_PREFIX" ]]; then
        printf '%s/home/%s\n' "$ROOT_PREFIX" "$user"
        return 0
    fi
    if command -v getent >/dev/null 2>&1; then
        home="$(getent passwd "$user" 2>/dev/null | cut -d: -f6 || true)"
    fi
    if [[ -z "$home" ]]; then
        if [[ "$user" == "${USER:-}" && -n "${HOME:-}" ]]; then
            home="${HOME}"
        elif [[ "$user" == "root" ]]; then
            home="/root"
        else
            home="/home/${user}"
        fi
    fi
    printf '%s\n' "$home"
}

TARGET_HOME="$(resolve_user_home "$TARGET_USER")"
printf '=== Juno OS Post-Install Verification (user: %s, home: %s) ===\n' "$TARGET_USER" "$TARGET_HOME"

# 1. getty@tty1 autologin drop-in exists and has consecutive blank ExecStart= reset + exact agetty line
DROPIN_FILE="${ROOT_PREFIX}/etc/systemd/system/getty@tty1.service.d/autologin.conf"
EXPECTED_EXEC="ExecStart=-/sbin/agetty --autologin ${TARGET_USER} --noclear %I \$TERM"
if [[ -f "$DROPIN_FILE" ]]; then
    if EXPECTED_EXEC="$EXPECTED_EXEC" awk '
        BEGIN { expected = ENVIRON["EXPECTED_EXEC"]; found = 0; prev = "" }
        {
            sub(/\r$/, "", $0)
            if (prev == "ExecStart=" && $0 == expected) {
                found = 1
                exit 0
            }
            prev = $0
        }
        END { exit(found ? 0 : 1) }
    ' "$DROPIN_FILE"; then
        pass "getty@tty1 autologin drop-in has consecutive 'ExecStart=' reset and matches user '${TARGET_USER}' (${DROPIN_FILE})"
    else
        fail "getty@tty1 autologin drop-in missing consecutive 'ExecStart=' reset and '${EXPECTED_EXEC}' (${DROPIN_FILE})"
    fi
    if grep -Fq "juno-lock-ui --boot" "$DROPIN_FILE"; then
        fail "getty@tty1 drop-in unexpectedly references 'juno-lock-ui --boot'"
    fi
else
    fail "Missing getty@tty1 autologin drop-in: ${DROPIN_FILE}"
fi

# 2. JUNO_NIRI_STARTING guard in ~/.bash_profile and /etc/skel/.bash_profile
USER_PROFILE="${TARGET_HOME}/.bash_profile"
SKEL_PROFILE="${ROOT_PREFIX}/etc/skel/.bash_profile"
for pfile in "$USER_PROFILE" "$SKEL_PROFILE"; do
    if [[ -f "$pfile" ]] && grep -Fq "JUNO_NIRI_STARTING" "$pfile" && grep -Fq "exec niri-session" "$pfile"; then
        pass "JUNO_NIRI_STARTING tty1 autostart guard present in ${pfile}"
    else
        fail "Missing JUNO_NIRI_STARTING tty1 autostart guard in ${pfile}"
    fi
done

# 3. /etc/skel/.config/juno/ seeded with default TOMLs
SKEL_JUNO_DIR="${ROOT_PREFIX}/etc/skel/.config/juno"
SKEL_MISSING=()
for f in shell.toml boot.toml commands.toml bridge.toml; do
    if [[ ! -f "${SKEL_JUNO_DIR}/${f}" ]]; then
        SKEL_MISSING+=("$f")
    fi
done
if [[ "${#SKEL_MISSING[@]}" -eq 0 ]]; then
    pass "/etc/skel/.config/juno/ seeded (shell.toml, boot.toml, commands.toml, bridge.toml)"
else
    fail "/etc/skel/.config/juno/ missing seeded TOML(s): ${SKEL_MISSING[*]}"
fi

# 4. juno-shell-launch executable
SHELL_LAUNCH_BIN="${ROOT_PREFIX}/usr/local/bin/juno-shell-launch"
if [[ -x "$SHELL_LAUNCH_BIN" ]]; then
    pass "/usr/local/bin/juno-shell-launch is installed and executable"
else
    fail "/usr/local/bin/juno-shell-launch missing or not executable (${SHELL_LAUNCH_BIN})"
fi

# 5. juno-bridge.service & daemon binary
BRIDGE_SERVICE_USER="${TARGET_HOME}/.config/systemd/user/juno-bridge.service"
BRIDGE_SERVICE_SYS="${ROOT_PREFIX}/usr/local/lib/systemd/user/juno-bridge.service"
if [[ -f "$BRIDGE_SERVICE_USER" || -f "$BRIDGE_SERVICE_SYS" ]]; then
    pass "juno-bridge.service unit file installed"
else
    fail "juno-bridge.service not found at ${BRIDGE_SERVICE_USER} or ${BRIDGE_SERVICE_SYS}"
fi
BRIDGE_DAEMON_BIN="${ROOT_PREFIX}/usr/local/bin/juno-bridge-daemon"
if [[ -x "$BRIDGE_DAEMON_BIN" ]]; then
    pass "/usr/local/bin/juno-bridge-daemon is installed and executable"
else
    fail "/usr/local/bin/juno-bridge-daemon missing or not executable (${BRIDGE_DAEMON_BIN})"
fi

# 6. Zen Browser --filesystem=xdg-download override
ZEN_OVERRIDE_OK=0
for ov in \
    "${ROOT_PREFIX}/var/lib/flatpak/overrides/app.zen_browser.zen" \
    "${TARGET_HOME}/.local/share/flatpak/overrides/app.zen_browser.zen"; do
    if [[ -f "$ov" ]] && grep -Fq "xdg-download" "$ov"; then
        ZEN_OVERRIDE_OK=1
        pass "Zen Browser xdg-download Flatpak override present (${ov})"
        break
    fi
done
if [[ "$ZEN_OVERRIDE_OK" -eq 0 && -z "$ROOT_PREFIX" ]] && command -v flatpak >/dev/null 2>&1; then
    if flatpak override --show app.zen_browser.zen 2>/dev/null | grep -Fq "xdg-download" || \
       flatpak override --user --show app.zen_browser.zen 2>/dev/null | grep -Fq "xdg-download"; then
        ZEN_OVERRIDE_OK=1
        pass "Zen Browser xdg-download Flatpak override reported by flatpak override --show"
    fi
fi
if [[ "$ZEN_OVERRIDE_OK" -eq 0 ]]; then
    fail "Zen Browser Flatpak --filesystem=xdg-download override not found"
fi

# 7. juno-pkg-install binary, desktop entry & MIME defaults
PKG_INSTALL_BIN="${ROOT_PREFIX}/usr/local/bin/juno-pkg-install"
PKG_INSTALL_DESKTOP="${ROOT_PREFIX}/usr/local/share/applications/juno-pkg-install.desktop"
if [[ -x "$PKG_INSTALL_BIN" && -f "$PKG_INSTALL_DESKTOP" ]]; then
    pass "juno-pkg-install binary and desktop entry installed"
else
    fail "juno-pkg-install binary (/usr/local/bin/juno-pkg-install) or desktop entry missing"
fi

MIMEAPPS_FILE="${TARGET_HOME}/.config/mimeapps.list"
PKG_MIMES=(
    application/vnd.debian.binary-package
    application/x-deb
    application/vnd.flatpak.ref
)
MISSING_MIMES=()
for mime in "${PKG_MIMES[@]}"; do
    MIME_OK=0
    if [[ -f "$MIMEAPPS_FILE" ]] && grep -Eq "^${mime}=juno-pkg-install\.desktop" "$MIMEAPPS_FILE"; then
        MIME_OK=1
    elif [[ -z "$ROOT_PREFIX" ]] && command -v xdg-mime >/dev/null 2>&1; then
        qval="$(xdg-mime query default "$mime" 2>/dev/null || true)"
        [[ "$qval" == "juno-pkg-install.desktop" ]] && MIME_OK=1
    fi
    [[ "$MIME_OK" -eq 0 ]] && MISSING_MIMES+=("$mime")
done
if [[ "${#MISSING_MIMES[@]}" -eq 0 ]]; then
    pass "juno-pkg-install MIME defaults registered for .deb and .flatpakref"
else
    fail "Missing juno-pkg-install MIME default(s): ${MISSING_MIMES[*]}"
fi

# 8. vendor/juno_v2 strictly untouched (fail-closed)
VENDOR_DIR="${REPO_DIR}/vendor/juno_v2"
GIT_CMD="${JUNO_GIT_BIN:-git}"
if ! command -v "$GIT_CMD" >/dev/null 2>&1; then
    fail "git binary ('${GIT_CMD}') not found; cannot verify read-only vendor/juno_v2 integrity"
elif [[ ! -d "${VENDOR_DIR}/.git" && ! -f "${VENDOR_DIR}/.git" ]]; then
    fail "vendor/juno_v2/.git missing at ${VENDOR_DIR}"
else
    if VSTATUS="$("$GIT_CMD" -C "$VENDOR_DIR" status --short 2>&1)"; then
        if [[ -z "$VSTATUS" ]]; then
            pass "vendor/juno_v2 is strictly untouched (clean git status)"
        else
            fail "vendor/juno_v2 has local modifications (must remain read-only): ${VSTATUS}"
        fi
    else
        fail "git status failed inside ${VENDOR_DIR}: ${VSTATUS}"
    fi
fi

printf '\nSummary: %d PASS, %d WARN, %d FAIL\n' "$PASS_COUNT" "$WARN_COUNT" "$FAIL_COUNT"
if [[ "$FAIL_COUNT" -gt 0 ]]; then
    exit 1
fi
exit 0
