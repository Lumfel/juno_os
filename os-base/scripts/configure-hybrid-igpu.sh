#!/usr/bin/env bash
# Juno OS 1.0 — Phase 7.2 Hybrid Intel iGPU Pinning for niri
#
# Detects hybrid Intel (0x8086) + NVIDIA (0x10de) laptops and pins niri's
# `debug { render-drm-device "/dev/dri/renderD..." }` to the Intel iGPU so the
# Liquid Glass desktop runs silently on Intel iGPU + shared RAM while keeping
# the NVIDIA dGPU asleep with 100% VRAM free for PRIME offload.
#
# On single-GPU hardware (Intel Celeron laptop, VirtualBox VM, or dGPU-only),
# cleanly removes any stale managed hybrid-iGPU block so niri uses its default.

set -euo pipefail

DRM_ROOT="/sys/class/drm"
NIRI_CONFIG="${HOME:-/root}/.config/niri/config.kdl"
DRY_RUN=0

MARKER_BEGIN="// >>> juno-hybrid-igpu >>>"
MARKER_END="// <<< juno-hybrid-igpu <<<"

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: configure-hybrid-igpu.sh [OPTIONS]

Options:
  --drm-root <dir>       Sysfs DRM directory to inspect (default: /sys/class/drm)
  --niri-config <path>   Path to niri config.kdl (default: ~/.config/niri/config.kdl)
  --dry-run              Report detected GPU topology and planned edit without modifying files
  -h, --help             Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --drm-root)
            [[ $# -lt 2 ]] && { log_err "--drm-root requires a directory path"; exit 2; }
            DRM_ROOT="$2"
            shift 2
            ;;
        --niri-config)
            [[ $# -lt 2 ]] && { log_err "--niri-config requires a file path"; exit 2; }
            NIRI_CONFIG="$2"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=1
            shift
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

INTEL_RENDER_NODE=""
HAS_INTEL=0
HAS_NVIDIA=0

if [[ -d "$DRM_ROOT" ]]; then
    shopt -s nullglob
    for card_path in "${DRM_ROOT}"/card[0-9]*; do
        card_name="$(basename "$card_path")"
        # Skip connector subdirectories such as card0-eDP-1
        [[ "$card_name" == *-* ]] && continue
        vendor_file="${card_path}/device/vendor"
        [[ -r "$vendor_file" ]] || continue
        vendor="$(tr '[:upper:]' '[:lower:]' < "$vendor_file" 2>/dev/null | tr -d '[:space:]')"
        if [[ "$vendor" == "0x8086" ]]; then
            HAS_INTEL=1
            if [[ -z "$INTEL_RENDER_NODE" ]]; then
                # Prefer explicit sysfs renderD* mapping under device/drm/
                for rnode in "${card_path}"/device/drm/renderD*; do
                    if [[ -e "$rnode" ]]; then
                        INTEL_RENDER_NODE="/dev/dri/$(basename "$rnode")"
                        break
                    fi
                done
                if [[ -z "$INTEL_RENDER_NODE" ]]; then
                    card_num="${card_name#card}"
                    if [[ "$card_num" =~ ^[0-9]+$ ]]; then
                        INTEL_RENDER_NODE="/dev/dri/renderD$((128 + card_num))"
                    fi
                fi
            fi
        elif [[ "$vendor" == "0x10de" ]]; then
            HAS_NVIDIA=1
        fi
    done
    shopt -u nullglob
fi

strip_managed_block() {
    local cfg="$1"
    local tmp="${cfg}.juno.tmp"
    awk -v begin="$MARKER_BEGIN" -v end="$MARKER_END" '
        $0 == begin { skip=1; next }
        $0 == end   { skip=0; next }
        !skip       { print }
    ' "$cfg" > "$tmp"
    # Trim trailing blank lines cleanly
    awk '
        { lines[NR] = $0 }
        END {
            last = NR
            while (last > 0 && lines[last] ~ /^[[:space:]]*$/) last--
            for (i = 1; i <= last; i++) print lines[i]
        }
    ' "$tmp" > "$cfg"
    rm -f "$tmp"
}

if [[ "$HAS_INTEL" -eq 1 && "$HAS_NVIDIA" -eq 1 && -n "$INTEL_RENDER_NODE" ]]; then
    log_info "Detected hybrid Intel + NVIDIA GPU topology -> pinning niri render-drm-device to ${INTEL_RENDER_NODE}"
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Write managed debug { render-drm-device \"${INTEL_RENDER_NODE}\" } block into ${NIRI_CONFIG}"
        exit 0
    fi
    if [[ ! -f "$NIRI_CONFIG" ]]; then
        log_warn "niri config not found at ${NIRI_CONFIG}; skipping hybrid iGPU pin."
        exit 0
    fi
    strip_managed_block "$NIRI_CONFIG"
    cat >> "$NIRI_CONFIG" <<EOF

${MARKER_BEGIN}
// Pin niri compositor to Intel iGPU on hybrid Intel + NVIDIA laptops so the
// NVIDIA dGPU stays asleep with 100% VRAM free for __NV_PRIME_RENDER_OFFLOAD=1.
debug {
    render-drm-device "${INTEL_RENDER_NODE}"
}
${MARKER_END}
EOF
    log_info "Updated ${NIRI_CONFIG} with hybrid Intel iGPU render-drm-device=${INTEL_RENDER_NODE}"
else
    log_info "Single-GPU / non-hybrid hardware detected (intel=${HAS_INTEL}, nvidia=${HAS_NVIDIA}); using default niri GPU selection."
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Remove any stale ${MARKER_BEGIN} block from ${NIRI_CONFIG} (single-GPU fallback)"
        exit 0
    fi
    if [[ -f "$NIRI_CONFIG" ]] && grep -Fq "$MARKER_BEGIN" "$NIRI_CONFIG" 2>/dev/null; then
        strip_managed_block "$NIRI_CONFIG"
        log_info "Removed stale hybrid iGPU block from ${NIRI_CONFIG} (safe single-GPU fallback)."
    fi
fi
