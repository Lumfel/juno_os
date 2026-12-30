#!/usr/bin/env bash
# Juno OS 1.0 — Phase 5 Interactive Fresh-User Name, Password & Timezone Setup
#
# Configures a non-root user account cleanly on-device:
#   - Uses existing user or creates a new sudo-enabled user (when run as root)
#   - Prompts for Display Name -> updates GECOS via `chfn -f` + writes ~/.config/juno/profile.toml
#   - Runs native interactive `passwd <user>` (never accepts plaintext password flags!)
#   - Prompts for Timezone (default: Asia/Manila) -> timedatectl set-timezone + local RTC for Windows dual-boot
#
# Guardrails: ZERO hardcoded passwords, NEVER accepts plaintext password CLI flags.

set -euo pipefail
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"

USERNAME_REGEX='^[a-z_][a-z0-9_-]{0,31}$'
TIMEZONE_REGEX='^[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*$'
DEFAULT_TIMEZONE="Asia/Manila"

DRY_RUN=0
SKIP_PASSWD=0
TARGET_USER=""
DISPLAY_NAME=""
DISPLAY_NAME_SET=0
TIMEZONE=""
TIMEZONE_SET=0

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: scripts/juno-setup-user.sh [OPTIONS]

Interactive name, password, and timezone setup for a fresh Juno OS user.

Options:
  --user <name>           Target POSIX username (default: $SUDO_USER or current non-root user)
  --display-name <name>   Full display name (updates GECOS via chfn -f and ~/.config/juno/profile.toml)
  --timezone <tz>         System timezone (default: Asia/Manila)
  --skip-passwd           Skip running interactive `passwd <user>`
  --dry-run               Print planned actions without modifying the system
  -h, --help              Show this help message

Security:
  Plaintext password CLI flags are intentionally NOT supported. Passwords are only set
  interactively via native Linux `passwd <user>`.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --user)
            [[ $# -lt 2 ]] && { log_err "--user requires a username"; exit 2; }
            TARGET_USER="$2"
            shift 2
            ;;
        --display-name)
            [[ $# -lt 2 ]] && { log_err "--display-name requires a value"; exit 2; }
            DISPLAY_NAME="$2"
            DISPLAY_NAME_SET=1
            shift 2
            ;;
        --timezone)
            [[ $# -lt 2 ]] && { log_err "--timezone requires a timezone (e.g. Asia/Manila)"; exit 2; }
            TIMEZONE="$2"
            TIMEZONE_SET=1
            shift 2
            ;;
        --skip-passwd)
            SKIP_PASSWD=1
            shift
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --password|--passwd|-p|--pass)
            log_err "Refusing plaintext password CLI flag '$1'. Use interactive 'passwd' instead."
            exit 2
            ;;
        -h|--help)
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

validate_username() {
    local user="$1"
    if [[ -z "$user" || ! "$user" =~ $USERNAME_REGEX ]]; then
        log_err "Invalid POSIX username '${user}' (must match ${USERNAME_REGEX})."
        return 1
    fi
    if [[ "$user" == "root" ]]; then
        log_err "Refusing to configure 'root' as the desktop user; specify a non-root --user <name>."
        return 1
    fi
    return 0
}

validate_timezone() {
    local tz="$1"
    if [[ -z "$tz" || "$tz" == *".."* || ! "$tz" =~ $TIMEZONE_REGEX ]]; then
        log_err "Invalid timezone '${tz}'."
        return 1
    fi
    return 0
}

sanitize_display_name() {
    # GECOS fields cannot contain colons, commas, equals, or newlines
    local raw="$1"
    local clean
    clean="$(printf '%s' "$raw" | tr -d '\r\n:,=')"
    # Trim leading/trailing whitespace
    clean="${clean#"${clean%%[![:space:]]*}"}"
    clean="${clean%"${clean##*[![:space:]]}"}"
    printf '%s' "$clean"
}

resolve_user_home() {
    local user="$1"
    local home=""
    if command -v getent >/dev/null 2>&1; then
        home="$(getent passwd "$user" 2>/dev/null | cut -d: -f6 || true)"
    fi
    if [[ -z "$home" ]]; then
        if [[ "$user" == "${USER:-}" && -n "${HOME:-}" ]]; then
            home="${HOME}"
        else
            home="/home/${user}"
        fi
    fi
    printf '%s\n' "$home"
}

# 1. Resolve target username
if [[ -z "$TARGET_USER" ]]; then
    if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
        TARGET_USER="$SUDO_USER"
    elif [[ -n "${USER:-}" && "${USER}" != "root" ]]; then
        TARGET_USER="$USER"
    elif [[ "$DRY_RUN" -eq 0 && -t 0 ]]; then
        read -r -p "Enter Juno OS username (lowercase POSIX name): " TARGET_USER
    else
        log_err "No non-root username specified; pass --user <name>."
        exit 2
    fi
fi
validate_username "$TARGET_USER" || exit 2

# 2. Resolve Display Name (prompt interactively when TTY and not passed via flag)
if [[ "$DISPLAY_NAME_SET" -eq 0 ]]; then
    EXISTING_GECOS=""
    if command -v getent >/dev/null 2>&1; then
        EXISTING_GECOS="$(getent passwd "$TARGET_USER" 2>/dev/null | cut -d: -f5 | cut -d, -f1 || true)"
    fi
    DEFAULT_DISPLAY="${EXISTING_GECOS:-$TARGET_USER}"
    if [[ "$DRY_RUN" -eq 0 && -t 0 ]]; then
        read -r -p "Display Name [${DEFAULT_DISPLAY}]: " INPUT_DISPLAY || true
        DISPLAY_NAME="${INPUT_DISPLAY:-$DEFAULT_DISPLAY}"
    else
        DISPLAY_NAME="$DEFAULT_DISPLAY"
    fi
fi
DISPLAY_NAME="$(sanitize_display_name "$DISPLAY_NAME")"
if [[ -z "$DISPLAY_NAME" ]]; then
    DISPLAY_NAME="$TARGET_USER"
fi

# 3. Resolve Timezone (prompt interactively when TTY and not passed via flag)
if [[ "$TIMEZONE_SET" -eq 0 ]]; then
    if [[ "$DRY_RUN" -eq 0 && -t 0 ]]; then
        read -r -p "Timezone [${DEFAULT_TIMEZONE}]: " INPUT_TZ || true
        TIMEZONE="${INPUT_TZ:-$DEFAULT_TIMEZONE}"
    else
        TIMEZONE="$DEFAULT_TIMEZONE"
    fi
fi
validate_timezone "$TIMEZONE" || exit 2

TARGET_HOME="$(resolve_user_home "$TARGET_USER")"
PROFILE_TOML="${TARGET_HOME}/.config/juno/profile.toml"
BOOT_TOML="${TARGET_HOME}/.config/juno/boot.toml"

log_info "=== Juno OS User Setup ==="
log_info "Username:     ${TARGET_USER}"
log_info "Display Name: ${DISPLAY_NAME}"
log_info "Home:         ${TARGET_HOME}"
log_info "Timezone:     ${TIMEZONE}"

# 4. Ensure user account exists and has sudo access
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "Ensure user '${TARGET_USER}' exists (create with useradd -m -s /bin/bash -G sudo if missing; ensure sudo group membership)"
    log_dry "chfn -f '${DISPLAY_NAME}' '${TARGET_USER}'"
    log_dry "Write ${PROFILE_TOML} (username='${TARGET_USER}', display_name='${DISPLAY_NAME}', timezone='${TIMEZONE}')"
    if [[ "$SKIP_PASSWD" -eq 1 ]]; then
        log_dry "Skip interactive passwd (--skip-passwd set)"
    else
        log_dry "Run native interactive: passwd ${TARGET_USER}"
    fi
    log_dry "timedatectl set-timezone ${TIMEZONE}"
    log_dry "timedatectl set-local-rtc 1 --adjust-system-clock"
    log_dry "timedatectl set-ntp true"
    exit 0
fi

USER_EXISTS=0
if id "$TARGET_USER" >/dev/null 2>&1; then
    USER_EXISTS=1
fi

if [[ "$USER_EXISTS" -eq 0 ]]; then
    if [[ "$(id -u)" -ne 0 ]]; then
        log_err "User '${TARGET_USER}' does not exist and root privileges are required to create it (re-run with sudo)."
        exit 1
    fi
    if getent group sudo >/dev/null 2>&1; then
        useradd -m -s /bin/bash -G sudo "$TARGET_USER"
    else
        useradd -m -s /bin/bash "$TARGET_USER"
    fi
    log_info "Created new sudo-enabled user '${TARGET_USER}'."
    TARGET_HOME="$(resolve_user_home "$TARGET_USER")"
    PROFILE_TOML="${TARGET_HOME}/.config/juno/profile.toml"
    BOOT_TOML="${TARGET_HOME}/.config/juno/boot.toml"
else
    log_info "Using existing user '${TARGET_USER}'."
    if [[ "$(id -u)" -eq 0 ]] && getent group sudo >/dev/null 2>&1; then
        usermod -aG sudo "$TARGET_USER"
        log_info "Ensured '${TARGET_USER}' is a member of the sudo group."
    fi
fi

TARGET_GROUP="$(id -gn "$TARGET_USER" 2>/dev/null || printf '%s' "$TARGET_USER")"

# 5. Update GECOS display name via chfn -f
if command -v chfn >/dev/null 2>&1; then
    if [[ "$(id -u)" -eq 0 ]]; then
        chfn -f "$DISPLAY_NAME" "$TARGET_USER" || log_warn "chfn -f failed; profile.toml still stores Display Name."
    elif [[ "$TARGET_USER" == "$(id -un)" ]]; then
        chfn -f "$DISPLAY_NAME" || log_warn "chfn -f failed; profile.toml still stores Display Name."
    else
        log_warn "Not root; skipping chfn -f for another user '${TARGET_USER}'."
    fi
else
    log_warn "chfn not found; skipping GECOS update."
fi

# 6. Write ~/.config/juno/profile.toml (and sync owner_display_name in boot.toml if present)
mkdir -p "${TARGET_HOME}/.config/juno"
ESCAPED_DISPLAY="${DISPLAY_NAME//\\/\\\\}"
ESCAPED_DISPLAY="${ESCAPED_DISPLAY//\"/\\\"}"

cat > "$PROFILE_TOML" <<EOF
# Juno OS User Profile (managed by scripts/juno-setup-user.sh)
# Zero passwords or secrets are ever stored in this file.
schema_version = 1

[profile]
username = "${TARGET_USER}"
display_name = "${ESCAPED_DISPLAY}"
timezone = "${TIMEZONE}"
EOF
chmod 0644 "$PROFILE_TOML"
log_info "Saved Display Name to ${PROFILE_TOML}"

if [[ -f "$BOOT_TOML" ]] && command -v python3 >/dev/null 2>&1; then
    PYTHONDONTWRITEBYTECODE=1 python3 -B - "$BOOT_TOML" "$DISPLAY_NAME" <<'PY' 2>/dev/null || true
import re
import sys
from pathlib import Path

boot_path = Path(sys.argv[1])
display = sys.argv[2]
escaped = display.replace("\\", "\\\\").replace('"', '\\"')
text = boot_path.read_text(encoding="utf-8")
if re.search(r'(?m)^\s*owner_display_name\s*=\s*""\s*$', text):
    updated = re.sub(
        r'(?m)^(\s*owner_display_name\s*=\s*)""\s*$',
        lambda m: f'{m.group(1)}"{escaped}"',
        text,
        count=1,
    )
    boot_path.write_text(updated, encoding="utf-8", newline="\n")
PY
fi

if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
    chown -R "${TARGET_USER}:${TARGET_GROUP}" "${TARGET_HOME}/.config/juno"
fi

# 7. Native interactive password setup (never echoed or persisted in plaintext)
if [[ "$SKIP_PASSWD" -eq 1 ]]; then
    log_info "Skipping interactive password setup (--skip-passwd)."
else
    log_info "Launching interactive Linux 'passwd' for '${TARGET_USER}' (for sudo, juno-pkg-install, and Lock Screen)..."
    if [[ "$(id -u)" -eq 0 ]]; then
        passwd "$TARGET_USER"
    elif [[ "$TARGET_USER" == "$(id -un)" ]]; then
        passwd
    else
        log_err "Run with sudo to set password for another user '${TARGET_USER}'."
        exit 1
    fi
fi

# 8. Configure timezone & Windows-safe local RTC clock
if [[ "$(id -u)" -eq 0 ]] && command -v timedatectl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
    if timedatectl set-timezone "$TIMEZONE"; then
        log_info "Set system timezone to ${TIMEZONE}."
    else
        log_warn "Could not apply timezone '${TIMEZONE}'."
    fi
    timedatectl set-local-rtc 1 --adjust-system-clock || log_warn "Could not set hardware RTC to local time."
    timedatectl set-ntp true || log_warn "Could not enable NTP time sync."
else
    log_warn "Skipping timedatectl timezone/RTC setup (requires root + active systemd)."
fi

log_info "=== User setup complete for '${TARGET_USER}' (${DISPLAY_NAME}) ==="
