#!/usr/bin/env bash
# Juno OS 1.0 — Portable USB 3.0+ External HDD fstab Helper
# Enforces ext4 + noatime, zero internal NTFS auto-mounts, and zero HDD swap (zram handles swap).
# Zero hardcoded passwords or credentials.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OS_BASE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
TEMPLATE_FILE="${OS_BASE_DIR}/templates/fstab-usb-hdd.template"

DRY_RUN=0
MODE="audit"
FSTAB_PATH="/etc/fstab"
STRIP_NTFS=0
ROOT_UUID=""
EFI_UUID=""

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: setup-fstab-usb-hdd.sh [OPTIONS]

Modes (mutually exclusive; default is --audit-only):
  --audit-only          Inspect fstab for NTFS, disk swap, and ext4 noatime policy
  --apply               Back up fstab, add noatime to ext4 /, disable disk swap
  --generate            Print a clean ext4 + noatime fstab from template

Options:
  --dry-run             Simulate changes without writing any file
  --fstab <path>        Target fstab path (default: /etc/fstab)
  --strip-ntfs          With --apply, comment out any internal NTFS auto-mount lines
  --root-uuid <uuid>    With --generate, UUID of the Juno OS ext4 root partition
  --efi-uuid <uuid>     With --generate, optional UUID of the Juno OS EFI vfat partition
  --help                Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --audit-only)
            MODE="audit"
            shift
            ;;
        --apply)
            MODE="apply"
            shift
            ;;
        --generate)
            MODE="generate"
            shift
            ;;
        --strip-ntfs)
            STRIP_NTFS=1
            shift
            ;;
        --fstab)
            [[ $# -lt 2 ]] && { log_err "--fstab requires a path"; exit 2; }
            FSTAB_PATH="$2"
            shift 2
            ;;
        --root-uuid)
            [[ $# -lt 2 ]] && { log_err "--root-uuid requires a UUID"; exit 2; }
            ROOT_UUID="$2"
            shift 2
            ;;
        --efi-uuid)
            [[ $# -lt 2 ]] && { log_err "--efi-uuid requires a UUID"; exit 2; }
            EFI_UUID="$2"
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

generate_fstab() {
    if [[ -z "$ROOT_UUID" ]]; then
        log_err "--generate requires --root-uuid <uuid>"
        exit 2
    fi
    if [[ ! -f "$TEMPLATE_FILE" ]]; then
        log_err "Missing template: ${TEMPLATE_FILE}"
        exit 1
    fi
    while IFS= read -r line; do
        if [[ "$line" == *"REPLACE_WITH_JUNO_EXT4_ROOT_UUID"* ]]; then
            printf '%s\n' "${line//<REPLACE_WITH_JUNO_EXT4_ROOT_UUID>/$ROOT_UUID}"
        elif [[ "$line" == *"REPLACE_WITH_JUNO_EFI_VFAT_UUID"* ]]; then
            if [[ -n "$EFI_UUID" ]]; then
                printf '%s\n' "${line//<REPLACE_WITH_JUNO_EFI_VFAT_UUID>/$EFI_UUID}"
            else
                printf '# %s\n' "$line"
            fi
        else
            printf '%s\n' "$line"
        fi
    done < "$TEMPLATE_FILE"
}

audit_fstab() {
    local issues=0
    local found_root_ext4=0

    if [[ ! -r "$FSTAB_PATH" ]]; then
        if [[ "$DRY_RUN" -eq 1 ]]; then
            log_dry "Would audit ${FSTAB_PATH} (not readable in this environment)"
            log_dry "Checks: zero NTFS auto-mounts, zero non-zram swap entries, ext4 / uses noatime"
            return 0
        fi
        log_err "Cannot read fstab file: ${FSTAB_PATH}"
        return 1
    fi

    while IFS= read -r raw_line || [[ -n "$raw_line" ]]; do
        local line="${raw_line#"${raw_line%%[![:space:]]*}"}"
        [[ -z "$line" || "$line" == \#* ]] && continue

        local spec mp fstype opts _rest
        read -r spec mp fstype opts _rest <<< "$line" || true
        [[ -z "${fstype:-}" ]] && continue

        # Guardrail: zero NTFS mounts in /etc/fstab
        case "$fstype" in
            ntfs|ntfs3|ntfs-3g|fuseblk)
                log_warn "NTFS/Windows-style entry detected in ${FSTAB_PATH}: ${line}"
                issues=$((issues + 1))
                ;;
        esac

        # Guardrail: zero disk/HDD-backed swap (zram handles swap)
        if [[ "$fstype" == "swap" && "$spec" != *zram* ]]; then
            log_warn "Non-zram swap entry detected in ${FSTAB_PATH}: ${line}"
            issues=$((issues + 1))
        fi

        # Guardrail: ext4 root must include noatime
        if [[ "$mp" == "/" && "$fstype" == "ext4" ]]; then
            found_root_ext4=1
            if [[ ",${opts}," != *",noatime,"* ]]; then
                log_warn "ext4 root mount missing 'noatime': ${line}"
                issues=$((issues + 1))
            else
                log_info "OK: ext4 root mount has noatime (${opts})"
            fi
        fi
    done < "$FSTAB_PATH"

    if [[ "$found_root_ext4" -eq 0 ]]; then
        log_info "Note: no ext4 '/' entry matched in ${FSTAB_PATH}"
    fi

    if [[ "$issues" -eq 0 ]]; then
        log_info "fstab audit passed (${FSTAB_PATH}): zero NTFS, zero HDD swap, ext4 noatime OK."
        return 0
    fi

    log_warn "fstab audit reported ${issues} policy warning(s) in ${FSTAB_PATH}."
    return 1
}

apply_fstab() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Would back up ${FSTAB_PATH} to ${FSTAB_PATH}.juno-backup.<timestamp>"
        log_dry "Would add 'noatime' to ext4 '/' entry if missing"
        log_dry "Would comment out non-zram 'swap' entries (zram handles swap)"
        if [[ "$STRIP_NTFS" -eq 1 ]]; then
            log_dry "Would comment out internal NTFS entries (--strip-ntfs enabled)"
        else
            log_dry "Would warn on any NTFS entries (pass --strip-ntfs to comment them out)"
        fi
        if [[ -r "$FSTAB_PATH" ]]; then
            audit_fstab || true
        fi
        return 0
    fi

    if [[ ! -w "$FSTAB_PATH" ]]; then
        log_err "Cannot write to ${FSTAB_PATH}. Run as root or pass --dry-run."
        exit 1
    fi

    local ts backup tmpfile changed=0
    ts="$(date +%Y%m%d-%H%M%S)"
    backup="${FSTAB_PATH}.juno-backup.${ts}"
    tmpfile="$(mktemp)"

    while IFS= read -r raw_line || [[ -n "$raw_line" ]]; do
        local stripped="${raw_line#"${raw_line%%[![:space:]]*}"}"
        if [[ -z "$stripped" || "$stripped" == \#* ]]; then
            printf '%s\n' "$raw_line" >> "$tmpfile"
            continue
        fi

        local spec mp fstype opts dump pass extra
        read -r spec mp fstype opts dump pass extra <<< "$stripped" || true
        dump="${dump:-0}"
        pass="${pass:-0}"

        if [[ "$fstype" == "swap" && "$spec" != *zram* ]]; then
            printf '# Disabled by Juno OS (zram handles swap): %s\n' "$raw_line" >> "$tmpfile"
            changed=1
            continue
        fi

        case "$fstype" in
            ntfs|ntfs3|ntfs-3g|fuseblk)
                if [[ "$STRIP_NTFS" -eq 1 ]]; then
                    printf '# Disabled by Juno OS (Windows SSD isolation): %s\n' "$raw_line" >> "$tmpfile"
                    changed=1
                    continue
                else
                    log_warn "NTFS entry left untouched (pass --strip-ntfs to disable): ${raw_line}"
                fi
                ;;
        esac

        if [[ "$mp" == "/" && "$fstype" == "ext4" && ",${opts}," != *",noatime,"* ]]; then
            local new_opts="${opts},noatime"
            printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$spec" "$mp" "$fstype" "$new_opts" "$dump" "$pass" >> "$tmpfile"
            changed=1
            continue
        fi

        printf '%s\n' "$raw_line" >> "$tmpfile"
    done < "$FSTAB_PATH"

    if [[ "$changed" -eq 1 ]]; then
        cp -p "$FSTAB_PATH" "$backup"
        install -m 0644 "$tmpfile" "$FSTAB_PATH"
        log_info "Updated ${FSTAB_PATH} (backup saved to ${backup})."
    else
        log_info "No fstab edits needed; ${FSTAB_PATH} already compliant."
    fi
    rm -f "$tmpfile"
}

case "$MODE" in
    audit)
        if [[ "$DRY_RUN" -eq 1 ]]; then
            audit_fstab || true
            exit 0
        fi
        audit_fstab
        ;;
    apply)
        apply_fstab
        ;;
    generate)
        generate_fstab
        ;;
esac
