#!/usr/bin/env bash
# Juno OS 1.0 — Phase 5 Silent tty1 Autologin Setup (Zero-Password Boot to Unlocked Desktop)
#
# Writes /etc/systemd/system/getty@tty1.service.d/autologin.conf so tty1 logs straight
# into the chosen user's niri Wayland session (unlocked desktop — does NOT spawn
# juno-lock-ui --boot; lock screen stays for manual lock, idle timeout, and suspend).
#
# Guardrails:
#   - Strict POSIX username validation: ^[a-z_][a-z0-9_-]{0,31}$ (refuses root)
#   - Zero hardcoded passwords or credentials
#   - Supports --dry-run and --disable

set -euo pipefail
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"

DROPIN_DIR="/etc/systemd/system/getty@tty1.service.d"
DROPIN_FILE="${DROPIN_DIR}/autologin.conf"
USERNAME_REGEX='^[a-z_][a-z0-9_-]{0,31}$'

DRY_RUN=0
DISABLE=0
TARGET_USER=""

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: os-base/setup-autologin.sh [OPTIONS] <username>
       os-base/setup-autologin.sh --disable [--dry-run]

Configure or remove silent systemd getty@tty1 autologin for an unlocked Juno OS desktop boot.

Options:
  --dry-run    Print planned changes without modifying the system
  --disable    Remove /etc/systemd/system/getty@tty1.service.d/autologin.conf and reload systemd
  -h, --help   Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --disable)
            DISABLE=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --password|-p|--passwd)
            log_err "Plaintext password CLI flags are forbidden in Juno OS."
            exit 2
            ;;
        -*)
            log_err "Unknown option: $1"
            usage >&2
            exit 2
            ;;
        *)
            if [[ -n "$TARGET_USER" ]]; then
                log_err "Unexpected extra argument: $1 (username already set to '${TARGET_USER}')"
                usage >&2
                exit 2
            fi
            TARGET_USER="$1"
            shift
            ;;
    esac
done

validate_username() {
    local user="$1"
    if [[ -z "$user" ]]; then
        log_err "Username is required (pass <username> or --disable)."
        return 1
    fi
    if [[ ! "$user" =~ $USERNAME_REGEX ]]; then
        log_err "Invalid POSIX username '${user}' (must match ${USERNAME_REGEX})."
        return 1
    fi
    if [[ "$user" == "root" ]]; then
        log_err "Refusing to configure silent tty1 autologin for 'root'."
        return 1
    fi
    return 0
}

reload_systemd() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "systemctl daemon-reload"
        return 0
    fi
    if [[ -d /run/systemd/system ]] && command -v systemctl >/dev/null 2>&1; then
        systemctl daemon-reload
        log_info "Reloaded systemd daemon."
    else
        log_warn "systemd is not active in this environment; skipping systemctl daemon-reload."
    fi
}

if [[ "$DISABLE" -eq 1 ]]; then
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "rm -f ${DROPIN_FILE}"
        log_dry "rmdir ${DROPIN_DIR} (if empty)"
        reload_systemd
        exit 0
    fi
    if [[ "$(id -u)" -ne 0 ]]; then
        log_err "Disabling tty1 autologin requires root (run with sudo or pass --dry-run)."
        exit 1
    fi
    if [[ -f "$DROPIN_FILE" ]]; then
        rm -f "$DROPIN_FILE"
        log_info "Removed ${DROPIN_FILE}"
    else
        log_info "${DROPIN_FILE} does not exist; autologin already disabled."
    fi
    rmdir "$DROPIN_DIR" 2>/dev/null || true
    reload_systemd
    exit 0
fi

validate_username "$TARGET_USER" || exit 2

# Build exact drop-in payload (keeping literal $TERM unexpanded for systemd)
DROPIN_CONTENT="$(printf '[Service]\nExecStart=\nExecStart=-/sbin/agetty --autologin %s --noclear %%I $TERM\n' "$TARGET_USER")"

if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "mkdir -p ${DROPIN_DIR}"
    log_dry "Write ${DROPIN_FILE}:"
    while IFS= read -r line; do
        log_dry "  ${line}"
    done <<< "$DROPIN_CONTENT"
    log_dry "Keep normal unlocked desktop boot (do NOT spawn juno-lock-ui --boot)"
    reload_systemd
    exit 0
fi

if [[ "$(id -u)" -ne 0 ]]; then
    log_err "Configuring tty1 autologin requires root (run with sudo or pass --dry-run)."
    exit 1
fi

if ! id "$TARGET_USER" >/dev/null 2>&1; then
    log_err "User '${TARGET_USER}' does not exist on this system. Create it first with scripts/juno-setup-user.sh."
    exit 1
fi

mkdir -p "$DROPIN_DIR"
printf '%s\n' "$DROPIN_CONTENT" > "$DROPIN_FILE"
chmod 0644 "$DROPIN_FILE"
log_info "Installed silent tty1 autologin drop-in for '${TARGET_USER}' at ${DROPIN_FILE}"
log_info "Boot remains unlocked directly into niri desktop (lock screen reserved for manual lock, idle, and sleep)."
reload_systemd
