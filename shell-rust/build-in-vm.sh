#!/usr/bin/env bash
# Juno OS 1.0 — Debian 13.8 ("Trixie") Build & Install Script for `shell-rust/`
# Compiles and installs: juno-shell, juno-lock, jn, and devifer.
# Zero hardcoded passwords or credentials.

set -euo pipefail
export RUSTUP_HOME="${RUSTUP_HOME:-/opt/rustup}"
export CARGO_HOME="${CARGO_HOME:-/opt/cargo}"
export PATH="/opt/cargo/bin:${PATH}:/usr/local/sbin:/usr/sbin:/sbin:${HOME}/.cargo/bin"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

DRY_RUN=0
SKIP_APT=0
DO_INSTALL=1
TEST_ONLY=0
TARGET_USER=""

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: build-in-vm.sh [OPTIONS]

Options:
  --dry-run             Print all build and install actions without running them
  --skip-apt            Skip installing Debian 13.8 build packages via apt
  --no-install          Compile and test only; do not copy binaries into /usr/local/bin
  --install             Install release binaries into /usr/local/bin (default)
  --test-only           Run `cargo test --workspace` only
  --target-user <user>  User account to seed ~/.config/juno/*.toml (default: $SUDO_USER or $USER)
  --help                Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --skip-apt)
            SKIP_APT=1
            shift
            ;;
        --no-install)
            DO_INSTALL=0
            shift
            ;;
        --install)
            DO_INSTALL=1
            shift
            ;;
        --test-only)
            TEST_ONLY=1
            shift
            ;;
        --target-user)
            [[ $# -lt 2 ]] && { log_err "--target-user requires a username"; exit 2; }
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

TARGET_USER="$(resolve_target_user)"
TARGET_HOME="$(resolve_user_home "$TARGET_USER")"
TARGET_GROUP="$(id -gn "$TARGET_USER" 2>/dev/null || printf '%s' "$TARGET_USER")"

APT_DEPS=(
    build-essential
    pkg-config
    libgtk-4-dev
    libgtk4-layer-shell-dev
    libcairo2-dev
    libpam0g-dev
    libnotify-bin
    curl
    ca-certificates
)

run_cmd() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "$*"
        return 0
    fi
    "$@"
}

log_info "=== Juno OS Phase 2 Rust Shell Build (workspace: ${SCRIPT_DIR}) ==="
log_info "Target user: ${TARGET_USER} (home: ${TARGET_HOME})"

# 1. Debian 13.8 build dependencies
if [[ "$SKIP_APT" -eq 0 ]]; then
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "DEBIAN_FRONTEND=noninteractive apt-get update"
        log_dry "DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ${APT_DEPS[*]}"
    elif [[ "$(id -u)" -eq 0 ]]; then
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y --no-install-recommends "${APT_DEPS[@]}"
    else
        log_warn "Not root; skipping apt install (pass sudo or install deps manually)."
    fi
fi

# 2. Ensure cargo/rustc is available
if ! command -v cargo >/dev/null 2>&1; then
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Install minimal Rust toolchain via rustup (https://sh.rustup.rs)"
    else
        log_info "Installing minimal Rust toolchain via rustup..."
        curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
        export PATH="${HOME}/.cargo/bin:/opt/cargo/bin:${PATH}"
    fi
fi

# 3. Test & compile workspace
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "(cd ${SCRIPT_DIR} && cargo test --workspace)"
    if [[ "$TEST_ONLY" -eq 0 ]]; then
        log_dry "(cd ${SCRIPT_DIR} && cargo build --release --workspace)"
    fi
else
    (
        cd "$SCRIPT_DIR"
        cargo test --workspace
        if [[ "$TEST_ONLY" -eq 0 ]]; then
            cargo build --release --workspace
        fi
    )
fi

if [[ "$TEST_ONLY" -eq 1 ]]; then
    log_info "Test-only run complete."
    exit 0
fi

# 4. Install binaries + VirtualBox-safe launcher shim
if [[ "$DO_INSTALL" -eq 1 ]]; then
    BINS=(juno-shell juno-lock jn devifer)
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Back up existing Phase 1 /usr/local/bin/juno-shell stub if present"
        for b in "${BINS[@]}"; do
            log_dry "install -m 0755 ${SCRIPT_DIR}/target/release/${b} /usr/local/bin/${b}"
        done
        log_dry "Install /usr/local/bin/juno-shell-launch (sets GSK_RENDERER=cairo on VirtualBox and preloads libgtk4-layer-shell.so)"
    else
        if [[ "$(id -u)" -ne 0 ]]; then
            log_err "Installing to /usr/local/bin requires root (re-run with sudo or pass --no-install)."
            exit 1
        fi
        if [[ -f /usr/local/bin/juno-shell ]] && grep -q 'Phase 1 Shell stub' /usr/local/bin/juno-shell 2>/dev/null; then
            cp -p /usr/local/bin/juno-shell /usr/local/bin/juno-shell.phase1-stub.bak
            log_info "Backed up Phase 1 stub to /usr/local/bin/juno-shell.phase1-stub.bak"
        fi
        for b in "${BINS[@]}"; do
            install -m 0755 "${SCRIPT_DIR}/target/release/${b}" "/usr/local/bin/${b}"
            log_info "Installed /usr/local/bin/${b}"
        done

        cat > /usr/local/bin/juno-shell-launch <<'EOF'
#!/usr/bin/env bash
# Juno OS Phase 2 Launcher — ensures libgtk4-layer-shell preload, safe VM renderer & single daemon instance
set -euo pipefail

# Prevent duplicate top bar / dock daemons from stacking on top of each other
if [[ "$#" -eq 0 || "${1:-}" == "--daemon" ]]; then
    if pgrep -u "$(id -u)" -x juno-shell >/dev/null 2>&1; then
        echo "[juno-shell-launch] juno-shell is already running; skipping duplicate launch." >&2
        exit 0
    fi
fi

export GTK_A11Y="${GTK_A11Y:-none}"
RUNTIME_BASE="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
if [[ -f "${RUNTIME_BASE}/juno/hardware-profile.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "${RUNTIME_BASE}/juno/hardware-profile.env"
    set +a
elif [[ -f /etc/juno/hardware-profile.env ]]; then
    set -a
    # shellcheck disable=SC1091
    source /etc/juno/hardware-profile.env
    set +a
fi
[[ "${GSK_RENDERER:-}" == "gl" ]] && unset GSK_RENDERER

if [[ "${JUNO_HARDWARE_PROFILE:-}" == "virtualbox" ]]; then
    export LIBGL_ALWAYS_SOFTWARE="${LIBGL_ALWAYS_SOFTWARE:-1}"
    export GSK_RENDERER="${GSK_RENDERER:-cairo}"
else
    export GSK_RENDERER="${GSK_RENDERER:-ngl}"
fi

if [[ -f /usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so ]]; then
    export LD_PRELOAD="/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so${LD_PRELOAD:+:${LD_PRELOAD}}"
fi

exec /usr/local/bin/juno-shell "$@"
EOF
        chmod 0755 /usr/local/bin/juno-shell-launch
        log_info "Installed /usr/local/bin/juno-shell-launch"
    fi
fi

# 5. Seed default TOML configs non-destructively
seed_file() {
    local src="$1"
    local dst="$2"
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Seed ${dst} from ${src} (if absent)"
        return 0
    fi
    if [[ ! -f "$dst" ]]; then
        mkdir -p "$(dirname "$dst")"
        cp "$src" "$dst"
        chmod 0644 "$dst"
        if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
            chown "${TARGET_USER}:${TARGET_GROUP}" "$(dirname "$dst")" "$dst"
        fi
        log_info "Seeded ${dst}"
    else
        log_info "Preserving existing ${dst}"
    fi
}

seed_file "${SCRIPT_DIR}/schemas/boot.toml" "${TARGET_HOME}/.config/juno/boot.toml"
seed_file "${SCRIPT_DIR}/schemas/shell.toml" "${TARGET_HOME}/.config/juno/shell.toml"
seed_file "${SCRIPT_DIR}/schemas/commands.toml" "${TARGET_HOME}/.config/juno/commands.toml"
seed_file "${SCRIPT_DIR}/schemas/devifer-notes.toml" "${TARGET_HOME}/.local/share/juno/devifer/notes.toml"

log_info "=== Build & setup finished ==="
log_info "Repo root: ${REPO_DIR}"
log_info "Inside niri Wayland session, run:"
log_info "  juno-shell-launch &              # top bar, dock, Super_L panel & notifications"
log_info "  juno-lock --preview-boot         # preview 6.90s 4-stage boot animation"
log_info "  jn ?                             # personal CLI guide"
log_info "  devifer                          # 3-pane Devifer workbench"
