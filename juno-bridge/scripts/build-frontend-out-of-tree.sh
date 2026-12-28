#!/usr/bin/env bash
# Juno OS 1.0 — Out-of-Tree Frontend Builder for Read-Only `vendor/juno_v2`
# Copies `vendor/juno_v2/frontend` into a clean temp staging dir, runs npm build there,
# and copies compiled static assets into `juno-bridge/dist/frontend` (or --out-dir).
# Guardrail: ZERO writes inside `vendor/juno_v2`. Zero hardcoded passwords.

set -euo pipefail
export PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BRIDGE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_DIR="$(cd "${BRIDGE_DIR}/.." && pwd)"

DRY_RUN=0
VENDOR_DIR="${REPO_DIR}/vendor/juno_v2"
OUT_DIR="${BRIDGE_DIR}/dist/frontend"
EXTRA_OUT_DIR=""

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: build-frontend-out-of-tree.sh [OPTIONS]

Options:
  --dry-run                Print build steps without modifying files
  --vendor-dir <path>      Read-only vendor/juno_v2 path (default: <repo>/vendor/juno_v2)
  --out-dir <path>         Output directory for compiled frontend (default: juno-bridge/dist/frontend)
  --extra-out-dir <path>   Optional second copy destination (e.g. ~/.local/share/juno/frontend-dist)
  --help                   Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --vendor-dir)
            [[ $# -lt 2 ]] && { log_err "--vendor-dir requires a path"; exit 2; }
            VENDOR_DIR="$2"
            shift 2
            ;;
        --out-dir)
            [[ $# -lt 2 ]] && { log_err "--out-dir requires a path"; exit 2; }
            OUT_DIR="$2"
            shift 2
            ;;
        --extra-out-dir)
            [[ $# -lt 2 ]] && { log_err "--extra-out-dir requires a path"; exit 2; }
            EXTRA_OUT_DIR="$2"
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

SRC_FRONTEND="${VENDOR_DIR}/frontend"
if [[ ! -f "${SRC_FRONTEND}/package.json" ]]; then
    log_err "Read-only Juno v2 frontend not found at: ${SRC_FRONTEND}"
    exit 1
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "Create temporary staging directory outside vendor/juno_v2"
    log_dry "Copy ${SRC_FRONTEND} -> <staging>/frontend (excluding node_modules and dist)"
    log_dry "Sanitize staged <staging>/frontend/package.json (remove Windows npm:@rollup/wasm-node override; ZERO writes to vendor/juno_v2)"
    log_dry "Run npm install --no-audit --no-fund && npm run build inside <staging>/frontend"
    log_dry "Sync <staging>/frontend/dist/ -> ${OUT_DIR}/"
    if [[ -n "$EXTRA_OUT_DIR" ]]; then
        log_dry "Sync <staging>/frontend/dist/ -> ${EXTRA_OUT_DIR}/"
    fi
    log_dry "Remove temporary staging directory and verify vendor/juno_v2 has zero changes"
    exit 0
fi

for bin in node npm; do
    if ! command -v "$bin" >/dev/null 2>&1; then
        log_err "Required tool missing: ${bin}. Install nodejs and npm first."
        exit 1
    fi
done

STAGING_DIR="$(mktemp -d "${TMPDIR:-/tmp}/juno-frontend-build.XXXXXX")"
cleanup() {
    rm -rf "$STAGING_DIR"
}
trap cleanup EXIT

log_info "Staging read-only copy of ${SRC_FRONTEND} in ${STAGING_DIR}/frontend..."
mkdir -p "${STAGING_DIR}/frontend"
if command -v rsync >/dev/null 2>&1; then
    rsync -a --exclude 'node_modules' --exclude 'dist' "${SRC_FRONTEND}/" "${STAGING_DIR}/frontend/"
else
    cp -a "${SRC_FRONTEND}/." "${STAGING_DIR}/frontend/"
    rm -rf "${STAGING_DIR}/frontend/node_modules" "${STAGING_DIR}/frontend/dist"
fi

log_info "Sanitizing staged package.json for Debian 13 npm compatibility (zero writes to vendor/juno_v2)..."
SANITIZED_PKG=0
if node -e '
const fs = require("fs");
const p = process.argv[1];
const pkg = JSON.parse(fs.readFileSync(p, "utf8"));
let changed = false;
if (pkg.overrides && typeof pkg.overrides.rollup === "string" && pkg.overrides.rollup.startsWith("npm:@rollup/wasm-node")) {
    delete pkg.overrides.rollup;
    if (Object.keys(pkg.overrides).length === 0) delete pkg.overrides;
    changed = true;
}
if (changed) {
    fs.writeFileSync(p, JSON.stringify(pkg, null, 2) + "\n", "utf8");
    process.stdout.write("SANITIZED\n");
}
' "${STAGING_DIR}/frontend/package.json" | grep -q "SANITIZED"; then
    SANITIZED_PKG=1
    log_info "Removed npm:@rollup/wasm-node override from staged package.json (using native Linux x86_64 Rollup)."
fi

log_info "Installing frontend packages and building Svelte 5 bundle out-of-tree..."
(
    cd "${STAGING_DIR}/frontend"
    if [[ "$SANITIZED_PKG" -eq 0 && -f package-lock.json ]]; then
        npm ci --no-audit --no-fund || npm install --no-audit --no-fund
    else
        npm install --no-audit --no-fund
    fi
    npm run build
)

if [[ ! -f "${STAGING_DIR}/frontend/dist/index.html" ]]; then
    log_err "Frontend build failed: dist/index.html missing in staging dir"
    exit 1
fi

mkdir -p "$OUT_DIR"
rm -rf "${OUT_DIR:?}/"*
cp -a "${STAGING_DIR}/frontend/dist/." "${OUT_DIR}/"
log_info "Wrote compiled frontend bundle to ${OUT_DIR}"

if [[ -n "$EXTRA_OUT_DIR" ]]; then
    mkdir -p "$EXTRA_OUT_DIR"
    rm -rf "${EXTRA_OUT_DIR:?}/"*
    cp -a "${STAGING_DIR}/frontend/dist/." "${EXTRA_OUT_DIR}/"
    log_info "Mirrored compiled frontend bundle to ${EXTRA_OUT_DIR}"
fi

# Verify read-only vendor/juno_v2 guardrail
if command -v git >/dev/null 2>&1 && [[ -e "${VENDOR_DIR}/.git" ]]; then
    DIRTY="$(git -C "$VENDOR_DIR" status --short || true)"
    if [[ -n "$DIRTY" ]]; then
        log_err "Guardrail violation: vendor/juno_v2 is dirty after build!"
        printf '%s\n' "$DIRTY" >&2
        exit 1
    fi
    log_info "Verified vendor/juno_v2 remains strictly untouched."
fi
