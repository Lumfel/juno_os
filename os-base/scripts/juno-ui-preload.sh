#!/usr/bin/env bash
# Juno OS 1.0 — Phase 7.2 Early-Boot RAM / tmpfs UI Preloader
#
# Warms juno-shell-ui web assets and WebKitGTK/GTK4 shared libraries into Linux
# RAM page cache and mirrors juno-shell-ui/web/ into /run/juno-ui-cache/web (tmpfs)
# to minimize USB 3.0+ external HDD boot latency.
#
# Safety gate:
#   - Automatically enabled on >= 8 GB RAM (7168 MiB usable MemTotal threshold
#     to account for Intel iGPU UMA carveout) when not in celeron_compact mode.
#   - Safely skipped on <= 4 GB RAM or celeron_compact profiles.

set -euo pipefail

MEMINFO_PATH="/proc/meminfo"
PROFILE_OVERRIDE=""
WEB_DIR=""
CACHE_DIR="/run/juno-ui-cache/web"
MIN_RAM_MB=7168
MAX_WEB_CACHE_KB=65536
DRY_RUN=0

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: juno-ui-preload.sh [OPTIONS]

Options:
  --meminfo <path>     Path to meminfo file (default: /proc/meminfo)
  --profile <name>     Override hardware profile (full_victus|celeron_compact|virtualbox)
  --web-dir <dir>      Path to juno-shell-ui/web directory
  --cache-dir <dir>    Target tmpfs mirror directory (default: /run/juno-ui-cache/web)
  --min-ram-mb <mb>    Minimum usable RAM in MiB to enable preload (default: 7168)
  --dry-run            Evaluate RAM/profile gate and log actions without reading/copying
  -h, --help           Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --meminfo)
            [[ $# -lt 2 ]] && { log_err "--meminfo requires a path"; exit 2; }
            MEMINFO_PATH="$2"
            shift 2
            ;;
        --profile)
            [[ $# -lt 2 ]] && { log_err "--profile requires a profile name"; exit 2; }
            PROFILE_OVERRIDE="$2"
            shift 2
            ;;
        --web-dir)
            [[ $# -lt 2 ]] && { log_err "--web-dir requires a directory"; exit 2; }
            WEB_DIR="$2"
            shift 2
            ;;
        --cache-dir)
            [[ $# -lt 2 ]] && { log_err "--cache-dir requires a directory"; exit 2; }
            CACHE_DIR="$2"
            shift 2
            ;;
        --min-ram-mb)
            [[ $# -lt 2 ]] && { log_err "--min-ram-mb requires an integer"; exit 2; }
            MIN_RAM_MB="$2"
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

detect_profile() {
    if [[ -n "$PROFILE_OVERRIDE" ]]; then
        printf '%s\n' "$PROFILE_OVERRIDE"
        return 0
    fi
    if [[ -n "${JUNO_HARDWARE_PROFILE:-}" ]]; then
        printf '%s\n' "$JUNO_HARDWARE_PROFILE"
        return 0
    fi
    if [[ -r /etc/juno/hardware-profile.env ]]; then
        local prof
        prof="$(awk -F= '/^JUNO_HARDWARE_PROFILE=/{gsub(/"/, "", $2); print $2; exit}' /etc/juno/hardware-profile.env 2>/dev/null || true)"
        if [[ -n "$prof" ]]; then
            printf '%s\n' "$prof"
            return 0
        fi
    fi
    printf '%s\n' "auto"
}

detect_mem_mb() {
    if [[ ! -r "$MEMINFO_PATH" ]]; then
        printf '0\n'
        return 0
    fi
    local mem_kb
    mem_kb="$(awk '/^MemTotal:/{print $2; exit}' "$MEMINFO_PATH" 2>/dev/null || printf '0')"
    if [[ ! "$mem_kb" =~ ^[0-9]+$ ]]; then
        printf '0\n'
        return 0
    fi
    printf '%d\n' $((mem_kb / 1024))
}

resolve_web_dir() {
    if [[ -n "$WEB_DIR" ]]; then
        printf '%s\n' "$WEB_DIR"
        return 0
    fi
    if [[ -r /etc/juno/ui-web-dir ]]; then
        local configured
        configured="$(head -n 1 /etc/juno/ui-web-dir 2>/dev/null | tr -d '\r\n')"
        if [[ -n "$configured" ]]; then
            printf '%s\n' "$configured"
            return 0
        fi
    fi
    local script_dir repo_dir
    script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    repo_dir="$(cd "${script_dir}/../.." 2>/dev/null && pwd || true)"
    if [[ -n "$repo_dir" && -d "${repo_dir}/juno-shell-ui/web" ]]; then
        printf '%s\n' "${repo_dir}/juno-shell-ui/web"
        return 0
    fi
    printf '%s\n' ""
}

ACTIVE_PROFILE="$(detect_profile)"
TOTAL_RAM_MB="$(detect_mem_mb)"

if [[ "$ACTIVE_PROFILE" == "celeron_compact" ]]; then
    log_info "Skipping RAM UI preload (profile=${ACTIVE_PROFILE}, ram=${TOTAL_RAM_MB}MiB — Celeron Compact safe mode)."
    exit 0
fi

if [[ "$TOTAL_RAM_MB" -lt "$MIN_RAM_MB" ]]; then
    log_info "Skipping RAM UI preload (profile=${ACTIVE_PROFILE}, ram=${TOTAL_RAM_MB}MiB < ${MIN_RAM_MB}MiB threshold)."
    exit 0
fi

RESOLVED_WEB_DIR="$(resolve_web_dir)"
log_info "RAM UI preload enabled (profile=${ACTIVE_PROFILE}, ram=${TOTAL_RAM_MB}MiB >= ${MIN_RAM_MB}MiB)."

PRELOAD_LIB_PATTERNS=(
    "/usr/lib/x86_64-linux-gnu/libwebkitgtk-6.0.so*"
    "/usr/lib/x86_64-linux-gnu/libjavascriptcoregtk-6.0.so*"
    "/usr/lib/x86_64-linux-gnu/libgtk-4.so*"
    "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so*"
)

if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "Warm shared libraries into RAM page cache: ${PRELOAD_LIB_PATTERNS[*]}"
    if [[ -n "$RESOLVED_WEB_DIR" ]]; then
        log_dry "Warm web assets and mirror ${RESOLVED_WEB_DIR} -> ${CACHE_DIR} (tmpfs, cap ${MAX_WEB_CACHE_KB} KiB)"
    else
        log_dry "No juno-shell-ui/web directory configured yet; only library page-cache warmup would run."
    fi
    exit 0
fi

# 1. Warm WebKitGTK 6.0 / GTK4 / gtk4-layer-shell shared libraries into page cache
warmed_libs=0
shopt -s nullglob
for pattern in "${PRELOAD_LIB_PATTERNS[@]}"; do
    for lib_file in $pattern; do
        [[ -f "$lib_file" && -r "$lib_file" ]] || continue
        cat "$lib_file" > /dev/null 2>&1 || true
        warmed_libs=$((warmed_libs + 1))
    done
done
shopt -u nullglob

# 2. Warm juno-shell-ui/web assets and mirror into tmpfs cache if within safety cap
if [[ -n "$RESOLVED_WEB_DIR" && -d "$RESOLVED_WEB_DIR" ]]; then
    web_kb="$(du -sk "$RESOLVED_WEB_DIR" 2>/dev/null | awk '{print $1}' || printf '0')"
    if [[ "$web_kb" =~ ^[0-9]+$ && "$web_kb" -le "$MAX_WEB_CACHE_KB" ]]; then
        mkdir -p "$CACHE_DIR"
        chmod 0755 "$(dirname "$CACHE_DIR")" "$CACHE_DIR" 2>/dev/null || true
        if command -v rsync >/dev/null 2>&1; then
            rsync -a --delete "${RESOLVED_WEB_DIR%/}/" "${CACHE_DIR%/}/" >/dev/null 2>&1 || true
        else
            rm -rf "${CACHE_DIR:?}/"* 2>/dev/null || true
            cp -a "${RESOLVED_WEB_DIR%/}/." "${CACHE_DIR%/}/" 2>/dev/null || true
        fi
        log_info "Preloaded ${warmed_libs} UI shared library file(s) and mirrored ${RESOLVED_WEB_DIR} (${web_kb} KiB) -> ${CACHE_DIR}."
    else
        log_warn "Skipping tmpfs mirror of ${RESOLVED_WEB_DIR} (${web_kb} KiB exceeds ${MAX_WEB_CACHE_KB} KiB safety cap)."
    fi
else
    log_info "Preloaded ${warmed_libs} UI shared library file(s) into RAM page cache."
fi
