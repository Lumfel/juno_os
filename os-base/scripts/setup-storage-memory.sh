#!/usr/bin/env bash
# Juno OS 1.0 — Storage, Isolation & Memory Tuning Installer
# Installs udev Windows SSD isolation, sysctl vm.swappiness=10, zram-generator (zstd),
# Timeshift rsync configuration (never btrfs CoW), and audits/applies USB HDD fstab policy.
# Zero hardcoded passwords or credentials.

set -euo pipefail
export PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OS_BASE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

UDEV_SRC="${OS_BASE_DIR}/udev/99-juno-hide-windows-drives.rules"
SYSCTL_SRC="${OS_BASE_DIR}/sysctl/99-juno-memory.conf"
ZRAM_SRC="${OS_BASE_DIR}/systemd/zram-generator.conf"
TIMESHIFT_SRC="${OS_BASE_DIR}/timeshift/timeshift.json"
FSTAB_HELPER="${SCRIPT_DIR}/setup-fstab-usb-hdd.sh"

DRY_RUN=0
APPLY_FSTAB=0

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: setup-storage-memory.sh [OPTIONS]

Options:
  --dry-run      Print actions without modifying the system
  --apply-fstab  Apply ext4 noatime and disable disk swap in /etc/fstab
  --help         Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --apply-fstab)
            APPLY_FSTAB=1
            shift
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

for src in "$UDEV_SRC" "$SYSCTL_SRC" "$ZRAM_SRC" "$TIMESHIFT_SRC" "$FSTAB_HELPER"; do
    if [[ ! -f "$src" ]]; then
        log_err "Missing required file: ${src}"
        exit 1
    fi
done

if [[ "$DRY_RUN" -eq 0 && "$(id -u)" -ne 0 ]]; then
    log_err "setup-storage-memory.sh must be run as root (or pass --dry-run)"
    exit 1
fi

detect_root_uuid() {
    local uuid=""
    if command -v findmnt >/dev/null 2>&1; then
        uuid="$(findmnt -no UUID / 2>/dev/null || true)"
    fi
    if [[ -z "$uuid" ]] && command -v blkid >/dev/null 2>&1 && command -v findmnt >/dev/null 2>&1; then
        local root_src
        root_src="$(findmnt -no SOURCE / 2>/dev/null || true)"
        if [[ -n "$root_src" ]]; then
            uuid="$(blkid -s UUID -o value "$root_src" 2>/dev/null || true)"
        fi
    fi
    printf '%s\n' "$uuid"
}

run_cmd() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "$*"
        return 0
    fi
    "$@"
}

# 1. udev internal Windows SSD isolation (ENV{UDISKS_IGNORE}="1", skipping USB bus)
log_info "Installing udev Windows SSD isolation rule..."
run_cmd install -D -m 0644 "$UDEV_SRC" /etc/udev/rules.d/99-juno-hide-windows-drives.rules
if command -v udevadm >/dev/null 2>&1 || [[ "$DRY_RUN" -eq 1 ]]; then
    run_cmd udevadm control --reload-rules
    run_cmd udevadm trigger --subsystem-match=block
fi

# 2. sysctl memory & swap tuning (vm.swappiness = 10 on all machines)
log_info "Installing sysctl memory tuning (vm.swappiness=10)..."
run_cmd install -D -m 0644 "$SYSCTL_SRC" /etc/sysctl.d/99-juno-memory.conf
if command -v sysctl >/dev/null 2>&1 || [[ "$DRY_RUN" -eq 1 ]]; then
    run_cmd sysctl --system
fi

# 3. systemd-zram-generator (zstd compressed RAM swap on all machines)
log_info "Installing systemd-zram-generator config (zstd)..."
run_cmd install -D -m 0644 "$ZRAM_SRC" /etc/systemd/zram-generator.conf
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "systemctl daemon-reload"
    log_dry "systemctl restart systemd-zram-setup@zram0.service"
elif [[ -d /run/systemd/system ]]; then
    systemctl daemon-reload
    systemctl restart systemd-zram-setup@zram0.service || \
        log_warn "zram0 restart deferred until next boot or after systemd-zram-generator install."
else
    log_warn "systemd not active; zram0 will activate on next boot."
fi

# 4. Timeshift rsync configuration (strictly non-btrfs)
log_info "Installing Timeshift rsync configuration (btrfs_mode=false)..."
ROOT_UUID="$(detect_root_uuid)"
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "mkdir -p /etc/timeshift"
    log_dry "Render ${TIMESHIFT_SRC} -> /etc/timeshift/timeshift.json (backup_device_uuid=${ROOT_UUID:-<detected-at-runtime>}, btrfs_mode=false)"
else
    mkdir -p /etc/timeshift
    if [[ -n "$ROOT_UUID" ]]; then
        sed "s|REPLACE_WITH_JUNO_EXT4_ROOT_UUID|${ROOT_UUID}|g" "$TIMESHIFT_SRC" > /etc/timeshift/timeshift.json
    else
        cp "$TIMESHIFT_SRC" /etc/timeshift/timeshift.json
        log_warn "Could not auto-detect ext4 root UUID; edit /etc/timeshift/timeshift.json before scheduling backups."
    fi
    chmod 0644 /etc/timeshift/timeshift.json
    if ! grep -q '"btrfs_mode"[[:space:]]*:[[:space:]]*"false"' /etc/timeshift/timeshift.json; then
        log_err "Safety check failed: btrfs_mode is not false in /etc/timeshift/timeshift.json"
        exit 1
    fi
fi

# 5. fstab audit (or apply when explicitly requested)
log_info "Running USB 3.0+ HDD fstab helper..."
FSTAB_ARGS=()
if [[ "$DRY_RUN" -eq 1 ]]; then
    FSTAB_ARGS+=(--dry-run)
fi
if [[ "$APPLY_FSTAB" -eq 1 ]]; then
    FSTAB_ARGS+=(--apply)
else
    FSTAB_ARGS+=(--audit-only)
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
    bash "$FSTAB_HELPER" "${FSTAB_ARGS[@]}"
else
    bash "$FSTAB_HELPER" "${FSTAB_ARGS[@]}" || \
        log_warn "fstab audit flagged items above. Re-run with --apply-fstab (or review /etc/fstab) to enforce noatime and zram-only swap."
fi

log_info "Storage, isolation, and memory tuning complete."
