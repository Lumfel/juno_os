#!/usr/bin/env bash
# Juno OS 1.0 — Phase 3 Debian 13.8 ("Trixie") Setup Script for `juno-bridge/`
# Installs Python venv + GTK4/WebKitGTK 6.0 deps, compiles Juno v2 frontend out-of-tree
# (ZERO writes to vendor/juno_v2), installs `/usr/local/bin/juno-bridge-daemon` and
# `/usr/local/bin/juno-app`, seeds `~/.config/juno/bridge.toml`, and enables `juno-bridge.service`.
# Guardrail: ZERO hardcoded passwords, ZERO writes to vendor/juno_v2.

set -euo pipefail
export PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

BRIDGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${BRIDGE_DIR}/.." && pwd)"
FRONTEND_SCRIPT="${BRIDGE_DIR}/scripts/build-frontend-out-of-tree.sh"
SERVICE_SRC="${BRIDGE_DIR}/systemd/juno-bridge.service"
BRIDGE_SCHEMA="${BRIDGE_DIR}/schemas/bridge.toml"

DRY_RUN=0
SKIP_APT=0
SKIP_FRONTEND=0
SKIP_VOICE=0
TARGET_USER=""

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: setup-in-vm.sh [OPTIONS]

Options:
  --dry-run             Print all setup steps without modifying the system
  --skip-apt            Skip installing Debian 13.8 apt packages
  --skip-frontend       Skip building vendor/juno_v2 Svelte frontend out-of-tree
  --skip-voice          Skip optional faster-whisper STT pip install
  --target-user <user>  Non-root user account to configure (default: $SUDO_USER or $USER)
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
        --skip-frontend)
            SKIP_FRONTEND=1
            shift
            ;;
        --skip-voice)
            SKIP_VOICE=1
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

VENV_DIR="${TARGET_HOME}/.local/share/juno/bridge-venv"
USER_FRONTEND_DIST="${TARGET_HOME}/.local/share/juno/frontend-dist"
REPO_FRONTEND_DIST="${BRIDGE_DIR}/dist/frontend"
USER_SYSTEMD_DIR="${TARGET_HOME}/.config/systemd/user"
BRIDGE_CFG_DST="${TARGET_HOME}/.config/juno/bridge.toml"

APT_DEPS=(
    python3
    python3-venv
    python3-pip
    python3-gi
    python3-gi-cairo
    gir1.2-gtk-4.0
    gir1.2-webkit-6.0
    libwebkitgtk-6.0-4
    librsvg2-common
    nodejs
    npm
    curl
    wl-clipboard
    rsync
)

# Linux-safe Juno v2 backend dependencies (strictly excludes Windows pywebview & pystray)
PIP_CORE_DEPS=(
    "fastapi>=0.115.0"
    "uvicorn>=0.34.0"
    "httpx>=0.27.0"
    "pillow>=11.0.0"
    "python-multipart>=0.0.20"
    "python-docx>=1.1.2"
    "python-pptx>=1.0.2"
    "xlsxwriter>=3.2.0"
    "pytest>=8.0.0"
)

if [[ "$DRY_RUN" -eq 0 && "$(id -u)" -ne 0 ]]; then
    log_err "setup-in-vm.sh must be run with sudo (or pass --dry-run)"
    exit 1
fi

log_info "=== Juno OS Phase 3 Bridge Setup (repo: ${REPO_DIR}, user: ${TARGET_USER}) ==="

# 1. Debian 13.8 APT packages (GTK4, WebKitGTK 6.0, Python GI, Node/npm)
if [[ "$SKIP_APT" -eq 0 ]]; then
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "DEBIAN_FRONTEND=noninteractive apt-get update"
        log_dry "DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ${APT_DEPS[*]}"
    else
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y --no-install-recommends "${APT_DEPS[@]}"
    fi
fi

# 2. Isolated Python virtual environment for Juno v2 FastAPI backend
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "Create Python venv at ${VENV_DIR}"
    log_dry "Install Linux Juno v2 backend deps: ${PIP_CORE_DEPS[*]}"
    if [[ "$SKIP_VOICE" -eq 0 ]]; then
        log_dry "Best-effort install optional faster-whisper>=1.1.0"
    fi
else
    mkdir -p "$(dirname "$VENV_DIR")"
    if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
        python3 -m venv --system-site-packages "$VENV_DIR"
    fi
    "${VENV_DIR}/bin/pip" install --upgrade pip
    "${VENV_DIR}/bin/pip" install "${PIP_CORE_DEPS[@]}"
    if [[ "$SKIP_VOICE" -eq 0 ]]; then
        "${VENV_DIR}/bin/pip" install "faster-whisper>=1.1.0" || \
            log_warn "Optional faster-whisper install skipped; core Juno v2 studios remain unaffected."
    fi
    if [[ "$TARGET_USER" != "root" ]]; then
        chown -R "${TARGET_USER}:${TARGET_GROUP}" "${TARGET_HOME}/.local/share/juno"
    fi
fi

# 3. Build read-only vendor/juno_v2 frontend out-of-tree
if [[ "$SKIP_FRONTEND" -eq 0 ]]; then
    BUILD_ARGS=(
        --vendor-dir "${REPO_DIR}/vendor/juno_v2"
        --out-dir "$REPO_FRONTEND_DIST"
        --extra-out-dir "$USER_FRONTEND_DIST"
    )
    [[ "$DRY_RUN" -eq 1 ]] && BUILD_ARGS+=(--dry-run)
    bash "$FRONTEND_SCRIPT" "${BUILD_ARGS[@]}"
    if [[ "$DRY_RUN" -eq 0 && "$TARGET_USER" != "root" ]]; then
        chown -R "${TARGET_USER}:${TARGET_GROUP}" "$USER_FRONTEND_DIST"
    fi
fi

# 4. Install /usr/local/bin/juno-bridge-daemon and /usr/local/bin/juno-app launchers
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "Install /usr/local/bin/juno-bridge-daemon (uses ${VENV_DIR}/bin/python + JUNO_BRIDGE_REPO_DIR=${REPO_DIR})"
    log_dry "Install /usr/local/bin/juno-app (uses system /usr/bin/python3 for GTK4 + WebKitGTK 6.0 GI)"
else
    cat > /usr/local/bin/juno-bridge-daemon <<EOF
#!/usr/bin/env bash
# Juno OS Phase 3 — Shared Loopback FastAPI Daemon Wrapper
set -euo pipefail
export JUNO_BRIDGE_REPO_DIR="\${JUNO_BRIDGE_REPO_DIR:-${REPO_DIR}}"
export JUNO_BRIDGE_FRONTEND_DIST="\${JUNO_BRIDGE_FRONTEND_DIST:-${USER_FRONTEND_DIST}}"
VENV_PY="\${HOME}/.local/share/juno/bridge-venv/bin/python"
if [[ ! -x "\$VENV_PY" ]]; then
    VENV_PY="${VENV_DIR}/bin/python"
fi
exec "\$VENV_PY" "\${JUNO_BRIDGE_REPO_DIR}/juno-bridge/daemon/juno_bridge_daemon.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-bridge-daemon
    log_info "Installed /usr/local/bin/juno-bridge-daemon"

    cat > /usr/local/bin/juno-app <<EOF
#!/usr/bin/env bash
# Juno OS Phase 3 — Native Wayland GTK4 + WebKitGTK 6.0 App Wrapper
set -euo pipefail
export JUNO_BRIDGE_REPO_DIR="\${JUNO_BRIDGE_REPO_DIR:-${REPO_DIR}}"
export JUNO_BRIDGE_FRONTEND_DIST="\${JUNO_BRIDGE_FRONTEND_DIST:-${USER_FRONTEND_DIST}}"
exec /usr/bin/python3 "\${JUNO_BRIDGE_REPO_DIR}/juno-bridge/wrapper/juno_app.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-app
    log_info "Installed /usr/local/bin/juno-app"
fi

# 5. Seed ~/.config/juno/bridge.toml non-destructively + install user systemd service
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "Seed ${BRIDGE_CFG_DST} from ${BRIDGE_SCHEMA} (if absent)"
    log_dry "Install ${USER_SYSTEMD_DIR}/juno-bridge.service from ${SERVICE_SRC}"
    log_dry "Enable juno-bridge.service for user ${TARGET_USER}"
else
    mkdir -p "$(dirname "$BRIDGE_CFG_DST")" "$USER_SYSTEMD_DIR"
    if [[ ! -f "$BRIDGE_CFG_DST" ]]; then
        cp "$BRIDGE_SCHEMA" "$BRIDGE_CFG_DST"
        chmod 0644 "$BRIDGE_CFG_DST"
        log_info "Seeded ${BRIDGE_CFG_DST}"
    else
        log_info "Preserving existing ${BRIDGE_CFG_DST}"
    fi
    install -m 0644 "$SERVICE_SRC" "${USER_SYSTEMD_DIR}/juno-bridge.service"
    if [[ "$TARGET_USER" != "root" ]]; then
        chown -R "${TARGET_USER}:${TARGET_GROUP}" "${TARGET_HOME}/.config/juno" "${TARGET_HOME}/.config/systemd"
    fi

    # Enable systemd user unit cleanly (best-effort if user session bus is available)
    TARGET_UID="$(id -u "$TARGET_USER" 2>/dev/null || true)"
    if [[ -n "$TARGET_UID" && -S "/run/user/${TARGET_UID}/bus" ]]; then
        su -s /bin/bash "$TARGET_USER" -c \
            "XDG_RUNTIME_DIR=/run/user/${TARGET_UID} DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/${TARGET_UID}/bus systemctl --user daemon-reload && XDG_RUNTIME_DIR=/run/user/${TARGET_UID} DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/${TARGET_UID}/bus systemctl --user enable --now juno-bridge.service" \
            || log_warn "Could not start user service from sudo; run 'systemctl --user enable --now juno-bridge.service' as ${TARGET_USER}."
    else
        log_info "Enable service after login as ${TARGET_USER}: systemctl --user enable --now juno-bridge.service"
    fi
fi

log_info "=== Phase 3 juno-bridge setup complete ==="
