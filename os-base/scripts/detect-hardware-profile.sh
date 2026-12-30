#!/usr/bin/env bash
# Juno OS 1.0 — Hardware Profile Auto-Detection Script
# Detects:
#   - full_victus     (HP Victus / RTX 4050 class, >= 12 GB RAM)
#   - celeron_compact (Intel Celeron/Pentium/Atom or <= 6 GB RAM)
#   - virtualbox      (Oracle VirtualBox VM for safe Phase 1-4 testing)
# Emits TOML matching os-base/schemas/hardware-profile.toml + companion .env file.
# Zero hardcoded passwords or credentials.

set -euo pipefail
export PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

DRY_RUN=0
PRINT_ONLY=0
OUTPUT_TOML="/etc/juno/hardware-profile.toml"
OUTPUT_ENV="/etc/juno/hardware-profile.env"
FORCE_PROFILE=""

log_info() { printf '[INFO] %s\n' "$*" >&2; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: detect-hardware-profile.sh [OPTIONS]

Options:
  --dry-run                         Print detected TOML without writing files
  --print-only                      Same as --dry-run (print TOML to stdout only)
  --output <path>                   Output TOML path (default: /etc/juno/hardware-profile.toml)
  --env-output <path>               Output env path (default: /etc/juno/hardware-profile.env)
  --force-profile <profile>         Override detection: full_victus | celeron_compact | virtualbox
  --help                            Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --print-only)
            PRINT_ONLY=1
            shift
            ;;
        --output)
            [[ $# -lt 2 ]] && { log_err "--output requires a file path"; exit 2; }
            OUTPUT_TOML="$2"
            shift 2
            ;;
        --env-output)
            [[ $# -lt 2 ]] && { log_err "--env-output requires a file path"; exit 2; }
            OUTPUT_ENV="$2"
            shift 2
            ;;
        --force-profile)
            [[ $# -lt 2 ]] && { log_err "--force-profile requires a profile name"; exit 2; }
            case "$2" in
                full_victus|celeron_compact|virtualbox)
                    FORCE_PROFILE="$2"
                    ;;
                *)
                    log_err "Invalid profile: $2 (expected full_victus, celeron_compact, or virtualbox)"
                    exit 2
                    ;;
            esac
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

read_sys_file() {
    local path="$1"
    if [[ -r "$path" ]]; then
        tr -d '\r\n' < "$path" 2>/dev/null || true
    fi
}

escape_toml() {
    local s="$1"
    s="${s//\\/\\\\}"
    s="${s//\"/\\\"}"
    printf '%s' "$s"
}

detect_virt() {
    local virt="none"
    if command -v systemd-detect-virt >/dev/null 2>&1; then
        virt="$(systemd-detect-virt 2>/dev/null || printf 'none')"
    fi
    printf '%s' "$virt"
}

detect_mem_mb() {
    if [[ -r /proc/meminfo ]]; then
        local kb
        kb="$(awk '/^MemTotal:/ {print $2; exit}' /proc/meminfo 2>/dev/null || true)"
        if [[ -n "$kb" && "$kb" =~ ^[0-9]+$ ]]; then
            printf '%s' "$((kb / 1024))"
            return 0
        fi
    fi
    printf '0'
}

detect_cpu_model() {
    if [[ -r /proc/cpuinfo ]]; then
        awk -F: '/^model name[[:space:]]*:/ {sub(/^[ \t]+/, "", $2); print $2; exit}' /proc/cpuinfo 2>/dev/null || true
    fi
}

detect_gpus() {
    if command -v lspci >/dev/null 2>&1; then
        lspci -nn 2>/dev/null | grep -Ei 'VGA|3D|Display' | tr '\n' '; ' || true
    fi
}

VIRT="$(detect_virt)"
VENDOR="$(read_sys_file /sys/class/dmi/id/sys_vendor)"
PRODUCT="$(read_sys_file /sys/class/dmi/id/product_name)"
MEM_MB="$(detect_mem_mb)"
CPU_MODEL="$(detect_cpu_model)"
GPU_INFO="$(detect_gpus)"
GPU_INFO="${GPU_INFO%; }"

PROFILE=""
REASON=""

if [[ -n "$FORCE_PROFILE" ]]; then
    PROFILE="$FORCE_PROFILE"
    REASON="forced via --force-profile"
elif [[ "$VIRT" == "oracle" ]] || \
     [[ "${VENDOR} ${PRODUCT}" =~ [Vv]irtual[Bb]ox|[Ii]nnotek ]] || \
     [[ "$GPU_INFO" =~ 80ee:|[Vv]irtual[Bb]ox ]]; then
    PROFILE="virtualbox"
    REASON="VirtualBox VM environment detected"
elif [[ "${VENDOR} ${PRODUCT}" =~ [Vv]ictus ]] || \
     { [[ "$GPU_INFO" =~ RTX[[:space:]]*4050|10de: ]] && [[ "$MEM_MB" -ge 12000 ]]; }; then
    PROFILE="full_victus"
    REASON="HP Victus / discrete RTX GPU with >= 12 GB RAM detected"
elif [[ "$CPU_MODEL" =~ [Cc]eleron|[Pp]entium|[Aa]tom ]] || \
     [[ "$MEM_MB" -gt 0 && "$MEM_MB" -le 6144 ]]; then
    PROFILE="celeron_compact"
    REASON="Low-RAM (<= 6 GB) or Celeron-class CPU detected"
else
    # Conservative safe default for unknown hardware until tuned on-device
    PROFILE="celeron_compact"
    REASON="Unknown hardware profile; defaulting safely to celeron_compact"
fi

case "$PROFILE" in
    full_victus)
        UI_EDITION="full_victus"
        DESCRIPTION="HP Victus (16 GB RAM, RTX 4050) - Golden Ratio Full Edition"
        ENABLE_3D="true"
        ENABLE_VIDEO="true"
        HP_WMI_FAN="true"
        RAM_IDLE=500
        RAM_OFFICE=1100
        WLR_NO_HW_CURSORS=0
        WLR_ALLOW_SW=0
        ;;
    celeron_compact)
        UI_EDITION="celeron_compact"
        DESCRIPTION="Intel Celeron Laptop (4 GB RAM) - Celeron Compact Edition"
        ENABLE_3D="false"
        ENABLE_VIDEO="false"
        HP_WMI_FAN="false"
        RAM_IDLE=400
        RAM_OFFICE=900
        WLR_NO_HW_CURSORS=0
        WLR_ALLOW_SW=0
        ;;
    virtualbox)
        UI_EDITION="celeron_compact"
        DESCRIPTION="VirtualBox VM Test Profile (safe software rendering, Compact defaults)"
        ENABLE_3D="false"
        ENABLE_VIDEO="false"
        HP_WMI_FAN="false"
        RAM_IDLE=450
        RAM_OFFICE=1000
        WLR_NO_HW_CURSORS=1
        WLR_ALLOW_SW=1
        ;;
esac

TOML_CONTENT="$(cat <<EOF
# Auto-generated by os-base/scripts/detect-hardware-profile.sh
# Matches schema contract in os-base/schemas/hardware-profile.toml
# Zero hardcoded passwords or credentials.

schema_version = 1

[detected]
profile = "$(escape_toml "$PROFILE")"
reason = "$(escape_toml "$REASON")"
virtualization = "$(escape_toml "${VIRT:-none}")"
sys_vendor = "$(escape_toml "${VENDOR:-unknown}")"
product_name = "$(escape_toml "${PRODUCT:-unknown}")"
cpu_model = "$(escape_toml "${CPU_MODEL:-unknown}")"
gpu_summary = "$(escape_toml "${GPU_INFO:-unknown}")"
memory_mb = ${MEM_MB}

[edition]
name = "$(escape_toml "$UI_EDITION")"
description = "$(escape_toml "$DESCRIPTION")"
enable_3d_effects = ${ENABLE_3D}
enable_video_wallpapers = ${ENABLE_VIDEO}
hp_wmi_fan_control = ${HP_WMI_FAN}
ram_budget_idle_mb = ${RAM_IDLE}
ram_budget_office_mb = ${RAM_OFFICE}

[memory]
zram_enabled = true
zram_compression = "zstd"
vm_swappiness = 10

[wayland]
wlr_no_hardware_cursors = ${WLR_NO_HW_CURSORS}
wlr_renderer_allow_software = ${WLR_ALLOW_SW}
EOF
)"

ENV_CONTENT="$(cat <<EOF
# Auto-generated by os-base/scripts/detect-hardware-profile.sh
JUNO_HARDWARE_PROFILE=${PROFILE}
JUNO_UI_EDITION=${UI_EDITION}
JUNO_ENABLE_3D_EFFECTS=${ENABLE_3D}
JUNO_ENABLE_VIDEO_WALLPAPERS=${ENABLE_VIDEO}
JUNO_HP_WMI_FAN_CONTROL=${HP_WMI_FAN}
EOF
)"
if [[ "$PROFILE" == "virtualbox" ]]; then
    ENV_CONTENT+=$'\nWLR_NO_HARDWARE_CURSORS=1\nWLR_RENDERER_ALLOW_SOFTWARE=1'
fi

if [[ "$DRY_RUN" -eq 1 || "$PRINT_ONLY" -eq 1 ]]; then
    log_dry "Would write ${OUTPUT_TOML} and ${OUTPUT_ENV} (profile=${PROFILE})"
    printf '%s\n' "$TOML_CONTENT"
    exit 0
fi

mkdir -p "$(dirname "$OUTPUT_TOML")" "$(dirname "$OUTPUT_ENV")"
TMP_TOML="$(mktemp "${OUTPUT_TOML}.tmp.XXXXXX")"
TMP_ENV="$(mktemp "${OUTPUT_ENV}.tmp.XXXXXX")"
printf '%s\n' "$TOML_CONTENT" > "$TMP_TOML"
printf '%s\n' "$ENV_CONTENT" > "$TMP_ENV"
chmod 0644 "$TMP_TOML" "$TMP_ENV"
mv -f "$TMP_TOML" "$OUTPUT_TOML"
mv -f "$TMP_ENV" "$OUTPUT_ENV"

log_info "Detected profile '${PROFILE}' (${REASON})."
log_info "Wrote ${OUTPUT_TOML} and ${OUTPUT_ENV}."
