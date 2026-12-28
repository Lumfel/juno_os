#!/usr/bin/env bash
# Juno OS 1.0 — XDG User Directories & Juno Workspace Setup
# Idempotent setup for ~/Downloads, ~/Documents, ~/Pictures/Screenshots, and ~/Juno/{Word,Slides,Gallery}.
# Zero hardcoded passwords or credentials.

set -euo pipefail
export PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OS_BASE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
XDG_DEFAULTS_SRC="${OS_BASE_DIR}/xdg/user-dirs.defaults"

DRY_RUN=0
TARGET_USER=""

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: setup-user-dirs.sh [OPTIONS]

Options:
  --dry-run             Print actions without modifying the system
  --target-user <user>  User account whose home directories will be created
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
            if [[ $# -lt 2 ]]; then
                log_err "--target-user requires a username argument"
                exit 2
            fi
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
        if [[ "$user" == "${USER:-}" || -z "$user" ]]; then
            home="${HOME:-}"
        elif [[ "$user" == "root" ]]; then
            home="/root"
        else
            home="/home/${user}"
        fi
    fi
    printf '%s\n' "$home"
}

run_cmd() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "$*"
        return 0
    fi
    "$@"
}

TARGET_USER="$(resolve_target_user)"
TARGET_HOME="$(resolve_user_home "$TARGET_USER")"

if [[ -z "$TARGET_HOME" ]]; then
    log_err "Could not resolve home directory for user '${TARGET_USER}'"
    exit 1
fi

if [[ ! -f "$XDG_DEFAULTS_SRC" ]]; then
    log_err "Missing source file: ${XDG_DEFAULTS_SRC}"
    exit 1
fi

log_info "Target user: ${TARGET_USER} (home: ${TARGET_HOME})"

# Install system-wide /etc/xdg/user-dirs.defaults when root (or simulate in dry-run)
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "install -D -m 0644 ${XDG_DEFAULTS_SRC} /etc/xdg/user-dirs.defaults"
elif [[ "$(id -u)" -eq 0 ]]; then
    install -D -m 0644 "$XDG_DEFAULTS_SRC" /etc/xdg/user-dirs.defaults
    log_info "Installed /etc/xdg/user-dirs.defaults"
else
    log_warn "Not running as root; skipping /etc/xdg/user-dirs.defaults install"
fi

DIRS=(
    "${TARGET_HOME}/Downloads"
    "${TARGET_HOME}/Documents"
    "${TARGET_HOME}/Pictures/Screenshots"
    "${TARGET_HOME}/Juno/Word"
    "${TARGET_HOME}/Juno/Slides"
    "${TARGET_HOME}/Juno/Gallery"
)

for dir in "${DIRS[@]}"; do
    run_cmd mkdir -p "$dir"
done

if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "chown -R ${TARGET_USER}:${TARGET_USER} ${TARGET_HOME}/Downloads ${TARGET_HOME}/Documents ${TARGET_HOME}/Pictures ${TARGET_HOME}/Juno"
    log_dry "mkdir -p ${TARGET_HOME}/.config && chown ${TARGET_USER}:${TARGET_USER} ${TARGET_HOME}/.config (plus user-dirs.dirs/user-dirs.locale if present)"
elif [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
    TARGET_GROUP="$(id -gn "$TARGET_USER" 2>/dev/null || printf '%s' "$TARGET_USER")"
    chown -R "${TARGET_USER}:${TARGET_GROUP}" \
        "${TARGET_HOME}/Downloads" \
        "${TARGET_HOME}/Documents" \
        "${TARGET_HOME}/Pictures" \
        "${TARGET_HOME}/Juno"
    # Ensure ~/.config and existing xdg-user-dirs files are user-owned so xdg-user-dirs-update can save cleanly
    mkdir -p "${TARGET_HOME}/.config"
    chown "${TARGET_USER}:${TARGET_GROUP}" "${TARGET_HOME}/.config"
    for f in "${TARGET_HOME}/.config/user-dirs.dirs" "${TARGET_HOME}/.config/user-dirs.locale"; do
        if [[ -e "$f" ]]; then
            chown "${TARGET_USER}:${TARGET_GROUP}" "$f"
        fi
    done
fi

if command -v xdg-user-dirs-update >/dev/null 2>&1; then
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "xdg-user-dirs-update (as ${TARGET_USER})"
    elif [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
        su -s /bin/sh "$TARGET_USER" -c 'xdg-user-dirs-update'
    else
        xdg-user-dirs-update
    fi
else
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "xdg-user-dirs-update (not installed yet; would run after package install)"
    else
        log_warn "xdg-user-dirs-update not found; directories created directly"
    fi
fi

log_info "XDG user directories and ~/Juno workspace ready."
