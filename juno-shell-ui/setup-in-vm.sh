#!/usr/bin/env bash
# Juno OS 1.0 Phase 4 — Transparent `gtk4-layer-shell` + WebKitGTK 6.0 Shell UI VM Installer
#
# Installs `gir1.2-gtk4layershell-1.0` + GTK4/WebKitGTK 6.0 GI deps, deploys
# `/usr/local/bin/juno-shell-ui`, `/usr/local/bin/juno-lock-ui`, and cleanly swaps
# `/usr/local/bin/juno-shell-launch` and `/usr/local/bin/juno-lock` over to the
# pixel-accurate Liquid Glass UI while preserving all Phase 1–3 binaries.
#
# Guardrails: idempotent, --dry-run supported, zero hardcoded passwords, zero writes to vendor/juno_v2.

set -euo pipefail
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"
export PYTHONDONTWRITEBYTECODE=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

DRY_RUN=0
SKIP_APT=0
SET_SILL_DEFAULT=0
TARGET_USER_ARG=""
TIMEZONE_ARG=""
DEFAULT_TIMEZONE="Asia/Manila"

usage() {
    cat <<'EOF'
Usage: juno-shell-ui/setup-in-vm.sh [OPTIONS]
  --dry-run             Print planned install actions without making changes
  --skip-apt            Skip apt-get dependency installation
  --set-sill-default    Set appearance.theme = "sill" & show_desktop_icons = true in ~/.config/juno/shell.toml
  --target-user <user>  Target non-root user account (default: $SUDO_USER or current user)
  --timezone <TZ>       Timezone to apply when system is still Etc/UTC (default: Asia/Manila)
  -h, --help            Show help
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)          DRY_RUN=1; shift ;;
        --skip-apt)         SKIP_APT=1; shift ;;
        --set-sill-default) SET_SILL_DEFAULT=1; shift ;;
        --target-user)
            [[ $# -lt 2 ]] && { echo "[ERROR] --target-user requires a username" >&2; exit 2; }
            TARGET_USER_ARG="$2"; shift 2 ;;
        --timezone)
            [[ $# -lt 2 ]] && { echo "[ERROR] --timezone requires a timezone (e.g. Asia/Manila)" >&2; exit 2; }
            TIMEZONE_ARG="$2"; shift 2 ;;
        -h|--help)          usage; exit 0 ;;
        *)                  echo "[ERROR] Unknown argument: $1" >&2; usage; exit 2 ;;
    esac
done

TARGET_USER="${TARGET_USER_ARG:-${SUDO_USER:-$(id -un)}}"
TARGET_HOME="$(getent passwd "$TARGET_USER" 2>/dev/null | cut -d: -f6 || echo "${HOME}")"
TARGET_GROUP="$(id -gn "$TARGET_USER" 2>/dev/null || echo "$TARGET_USER")"

log_info() { echo "[INFO] $*"; }
log_warn() { echo "[WARN] $*" >&2; }
log_dry()  { echo "[DRY-RUN] $*"; }

log_info "=== Juno OS Phase 4 Liquid Glass Shell UI Setup ==="
log_info "UI Root:     ${SCRIPT_DIR}"
log_info "Target User: ${TARGET_USER} (${TARGET_HOME})"

# 1. Verify read-only vendor/juno_v2 is untouched
if [[ -d "${REPO_DIR}/vendor/juno_v2/.git" ]] || [[ -f "${REPO_DIR}/vendor/juno_v2/.git" ]]; then
    if [[ -n "$(git -C "${REPO_DIR}/vendor/juno_v2" status --short 2>/dev/null || true)" ]]; then
        log_warn "vendor/juno_v2 has uncommitted changes (must stay read-only)."
    fi
fi

# 2. Install Debian 13.8 GI packages for transparent gtk4-layer-shell + WebKitGTK 6.0
APT_DEPS=(
    python3
    python3-gi
    gir1.2-gtk-4.0
    gir1.2-webkit-6.0
    gir1.2-gtk4layershell-1.0
    libgtk4-layer-shell0
    libwebkitgtk-6.0-4
    libpam0g
    loupe
    celluloid
    mpv
)

if [[ "$SKIP_APT" -eq 0 ]]; then
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "apt-get update && apt-get install -y --no-install-recommends ${APT_DEPS[*]}"
    elif [[ "$(id -u)" -eq 0 ]]; then
        log_info "Installing Debian 13.8 GTK4 + WebKitGTK 6.0 + Gtk4LayerShell GI packages..."
        DEBIAN_FRONTEND=noninteractive apt-get update -qq
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${APT_DEPS[@]}"
    else
        log_warn "Not root; skipping apt-get (re-run with sudo if GI deps are missing)."
    fi
fi

# 3. Verify GI runtime imports with system Python as $TARGET_USER (never writes root .pyc files)
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "(as ${TARGET_USER}) PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -B ${SCRIPT_DIR}/host/juno_shell_ui.py --check-deps"
elif [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
    su -s /bin/bash "$TARGET_USER" -c "PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -B '${SCRIPT_DIR}/host/juno_shell_ui.py' --check-deps"
else
    PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_shell_ui.py" --check-deps
fi

# 4. Install /usr/local/bin wrappers (preserving all Phase 1-3 binaries!)
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "Install /usr/local/bin/juno-shell-ui      -> ${SCRIPT_DIR}/host/juno_shell_ui.py"
    log_dry "Install /usr/local/bin/juno-lock-ui       -> ${SCRIPT_DIR}/host/juno_lock_ui.py"
    log_dry "Install /usr/local/bin/juno-terminal      -> ${SCRIPT_DIR}/host/juno_terminal.py"
    log_dry "Install /usr/local/bin/juno-files         -> ${SCRIPT_DIR}/host/juno_files.py"
    log_dry "Install /usr/local/bin/juno-monitor       -> ${SCRIPT_DIR}/host/juno_monitor.py"
    log_dry "Install /usr/local/bin/juno-devifer       -> ${SCRIPT_DIR}/host/juno_devifer.py"
    log_dry "Install /usr/local/bin/juno-game-mode     -> ${SCRIPT_DIR}/host/game_mode.py"
    log_dry "Install /usr/local/bin/juno-update        -> ${SCRIPT_DIR}/host/juno_update.py"
    log_dry "Install /usr/local/bin/juno-pkg-install   -> ${SCRIPT_DIR}/host/juno_pkg_install.py"
    log_dry "Install /usr/local/share/applications/juno-pkg-install.desktop and register MIME defaults (.deb, .flatpakref)"
    log_dry "Install optional daily user timer /usr/local/lib/systemd/user/juno-update-check.{service,timer}"
    log_dry "Install /usr/local/lib/juno/configure-hybrid-igpu.sh and /usr/local/lib/juno/juno-ui-preload.sh + juno-ui-preload.service (RAM-gated >= 8 GB)"
    log_dry "Record ${SCRIPT_DIR}/web -> /etc/juno/ui-web-dir for early-boot RAM/tmpfs preload"
    log_dry "Install /usr/local/bin/juno-zen-theme-sync -> ${SCRIPT_DIR}/zen-theme-sync.py"
    log_dry "Install /usr/local/bin/juno-foot-theme-sync -> ${SCRIPT_DIR}/foot-theme-sync.py"
    log_dry "Back up /usr/local/bin/juno-shell-launch -> juno-shell-launch.rust-gtk.bak (if not backed up)"
    log_dry "Swap /usr/local/bin/juno-shell-launch to launch juno-shell-ui with libgtk4-layer-shell preload"
    log_dry "Back up /usr/local/bin/juno-lock -> juno-lock-cairo (if ELF) and install juno-lock dispatcher"
    log_dry "Back up /usr/local/bin/devifer -> devifer-rust-gtk (if ELF) and install devifer dispatcher -> juno-devifer"
else
    if [[ "$(id -u)" -ne 0 ]]; then
        echo "[ERROR] Installing to /usr/local/bin requires root (run with sudo)." >&2
        exit 1
    fi

    # Install portable USB HDD hardware auto-detector and ensure juno-session-autostart
    # populates $XDG_RUNTIME_DIR/juno/hardware-profile.{toml,env} + swayidle juno-lock --lock
    if [[ -f "${REPO_DIR}/os-base/scripts/detect-hardware-profile.sh" ]]; then
        install -D -m 0755 "${REPO_DIR}/os-base/scripts/detect-hardware-profile.sh" /usr/local/lib/juno/detect-hardware-profile.sh
        log_info "Installed /usr/local/lib/juno/detect-hardware-profile.sh"
    fi

    if [[ -f "${REPO_DIR}/os-base/scripts/configure-hybrid-igpu.sh" ]]; then
        install -D -m 0755 "${REPO_DIR}/os-base/scripts/configure-hybrid-igpu.sh" /usr/local/lib/juno/configure-hybrid-igpu.sh
        log_info "Installed /usr/local/lib/juno/configure-hybrid-igpu.sh"
    fi

    if [[ -f "${REPO_DIR}/os-base/scripts/juno-ui-preload.sh" && -f "${REPO_DIR}/os-base/systemd/juno-ui-preload.service" ]]; then
        install -D -m 0755 "${REPO_DIR}/os-base/scripts/juno-ui-preload.sh" /usr/local/lib/juno/juno-ui-preload.sh
        install -D -m 0644 "${REPO_DIR}/os-base/systemd/juno-ui-preload.service" /etc/systemd/system/juno-ui-preload.service
        mkdir -p /etc/juno
        printf '%s\n' "${SCRIPT_DIR}/web" > /etc/juno/ui-web-dir
        chmod 0644 /etc/juno/ui-web-dir
        if [[ -d /run/systemd/system ]]; then
            systemctl daemon-reload || true
            systemctl enable juno-ui-preload.service >/dev/null 2>&1 || true
        fi
        log_info "Installed juno-ui-preload.service (RAM-gated >= 8 GB) with /etc/juno/ui-web-dir"
    fi

    if [[ ! -f /usr/local/bin/juno-session-autostart ]] || ! grep -q 'xdg-desktop-portal-gtk.service' /usr/local/bin/juno-session-autostart 2>/dev/null; then
        cat > /usr/local/bin/juno-session-autostart <<'EOF'
#!/usr/bin/env bash
# Juno OS Wayland session autostart helper (portable USB HDD runtime profile + portal GTK4 sync + swayidle lock)
set -u
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"

if [[ -n "${XDG_RUNTIME_DIR:-}" && -d "${XDG_RUNTIME_DIR}" ]]; then
    RUNTIME_JUNO_DIR="${XDG_RUNTIME_DIR}/juno"
    mkdir -p "$RUNTIME_JUNO_DIR"
    chmod 0700 "$RUNTIME_JUNO_DIR" 2>/dev/null || true
    if [[ -x /usr/local/lib/juno/detect-hardware-profile.sh ]]; then
        /usr/local/lib/juno/detect-hardware-profile.sh \
            --output "${RUNTIME_JUNO_DIR}/hardware-profile.toml" \
            --env-output "${RUNTIME_JUNO_DIR}/hardware-profile.env" >/dev/null 2>&1 || true
    fi
    if [[ -f "${RUNTIME_JUNO_DIR}/hardware-profile.env" ]]; then
        set -a
        # shellcheck disable=SC1091
        source "${RUNTIME_JUNO_DIR}/hardware-profile.env"
        set +a
    fi
elif [[ -f /etc/juno/hardware-profile.env ]]; then
    set -a
    # shellcheck disable=SC1091
    source /etc/juno/hardware-profile.env
    set +a
fi

# Propagate profile-aware GTK4 renderer vars to systemd --user & D-Bus activation bus
# so Nautilus (Home) and xdg-desktop-portal-gtk render visibly on VirtualBox (Cairo software)
# while keeping native hardware GPU rendering (ngl, no LIBGL_ALWAYS_SOFTWARE) on Victus & Celeron.
export GTK_A11Y="none"
if [[ "${JUNO_HARDWARE_PROFILE:-}" == "virtualbox" ]]; then
    export GSK_RENDERER="cairo"
    export LIBGL_ALWAYS_SOFTWARE="1"
    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user set-environment GSK_RENDERER=cairo LIBGL_ALWAYS_SOFTWARE=1 GTK_A11Y=none >/dev/null 2>&1 || true
        systemctl --user import-environment GSK_RENDERER LIBGL_ALWAYS_SOFTWARE GTK_A11Y >/dev/null 2>&1 || true
    fi
    if command -v dbus-update-activation-environment >/dev/null 2>&1; then
        dbus-update-activation-environment --systemd GSK_RENDERER LIBGL_ALWAYS_SOFTWARE GTK_A11Y >/dev/null 2>&1 || true
    fi
    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user try-restart xdg-desktop-portal-gtk.service >/dev/null 2>&1 || true
    fi
else
    export GSK_RENDERER="ngl"
    unset LIBGL_ALWAYS_SOFTWARE
    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user unset-environment LIBGL_ALWAYS_SOFTWARE >/dev/null 2>&1 || true
        systemctl --user set-environment GSK_RENDERER=ngl GTK_A11Y=none >/dev/null 2>&1 || true
        systemctl --user import-environment GSK_RENDERER GTK_A11Y >/dev/null 2>&1 || true
    fi
    if command -v dbus-update-activation-environment >/dev/null 2>&1; then
        dbus-update-activation-environment --systemd GSK_RENDERER GTK_A11Y >/dev/null 2>&1 || true
    fi
fi

if command -v wl-paste >/dev/null 2>&1 && command -v cliphist >/dev/null 2>&1; then
    wl-paste --watch cliphist store >/dev/null 2>&1 &
fi

for agent in \
    /usr/libexec/polkit-gnome-authentication-agent-1 \
    /usr/lib/policykit-1-gnome/polkit-gnome-authentication-agent-1 \
    /usr/lib/x86_64-linux-gnu/libexec/polkit-kde-authentication-agent-1 \
    /usr/libexec/polkit-mate-authentication-agent-1 \
    /usr/bin/lxpolkit; do
    if [[ -x "$agent" ]]; then
        "$agent" >/dev/null 2>&1 &
        break
    fi
done

if command -v swayidle >/dev/null 2>&1; then
    pkill -u "$(id -u)" -x swayidle >/dev/null 2>&1 || true
    swayidle -w \
        timeout 300 'if command -v juno-lock >/dev/null 2>&1; then juno-lock --lock & fi' \
        timeout 600 'niri msg action power-off-monitors || true' \
        resume 'niri msg action power-on-monitors || true' \
        before-sleep 'if command -v juno-lock >/dev/null 2>&1; then juno-lock --lock & sleep 0.3; fi' \
        >/dev/null 2>&1 &
fi
EOF
        chmod 0755 /usr/local/bin/juno-session-autostart
        log_info "Updated /usr/local/bin/juno-session-autostart (runtime hw detection + swayidle lock)"
    fi

    cat > /usr/local/bin/juno-shell-ui <<EOF
#!/usr/bin/env bash
# Juno OS Phase 4 — Transparent gtk4-layer-shell + WebKitGTK 6.0 Shell Launcher
set -euo pipefail
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:\${PATH:-}"
export PYTHONDONTWRITEBYTECODE=1
export GTK_A11Y="\${GTK_A11Y:-none}"

RUNTIME_BASE="\${XDG_RUNTIME_DIR:-/run/user/\$(id -u)}"
if [[ -d "\${RUNTIME_BASE}" && ! -f "\${RUNTIME_BASE}/juno/hardware-profile.env" ]]; then
    if [[ -x /usr/local/lib/juno/detect-hardware-profile.sh ]]; then
        mkdir -p "\${RUNTIME_BASE}/juno"
        chmod 0700 "\${RUNTIME_BASE}/juno" 2>/dev/null || true
        /usr/local/lib/juno/detect-hardware-profile.sh \
            --output "\${RUNTIME_BASE}/juno/hardware-profile.toml" \
            --env-output "\${RUNTIME_BASE}/juno/hardware-profile.env" >/dev/null 2>&1 || true
    fi
fi

if [[ -f "\${RUNTIME_BASE}/juno/hardware-profile.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "\${RUNTIME_BASE}/juno/hardware-profile.env"
    set +a
elif [[ -f /etc/juno/hardware-profile.env ]]; then
    set -a
    # shellcheck disable=SC1091
    source /etc/juno/hardware-profile.env
    set +a
fi

[[ "\${GSK_RENDERER:-}" == "gl" || "\${GSK_RENDERER:-}" == "cairo" ]] && unset GSK_RENDERER

# Profile-aware GTK4 + WebKitGTK 6.0 Wayland layer-shell renderer defaults (ngl replaces removed old gl)
case "\${JUNO_HARDWARE_PROFILE:-full_victus}" in
    virtualbox)
        export LIBGL_ALWAYS_SOFTWARE="\${LIBGL_ALWAYS_SOFTWARE:-1}"
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    celeron_compact)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    *)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        ;;
esac

# Hybrid Intel (0x8086) + NVIDIA (0x10de) PRIME stability: disable WebKit DMA-BUF cross-GPU sharing
_juno_intel=0; _juno_nvidia=0
for _vf in /sys/class/drm/card[0-9]*/device/vendor; do
    [[ -r "\$_vf" ]] || continue
    _v="\$(tr '[:upper:]' '[:lower:]' < "\$_vf" 2>/dev/null || true)"
    [[ "\$_v" == "0x8086" ]] && _juno_intel=1
    [[ "\$_v" == "0x10de" ]] && _juno_nvidia=1
done
if [[ "\$_juno_intel" -eq 1 && "\$_juno_nvidia" -eq 1 ]]; then
    export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
fi

# Dynamically resolve libgtk4-layer-shell.so.0 BEFORE libwayland-client loads
LAYER_LIB=""
for cand in /usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so.0 /usr/lib/aarch64-linux-gnu/libgtk4-layer-shell.so.0 /usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so; do
    if [[ -f "\$cand" ]]; then
        LAYER_LIB="\$cand"
        break
    fi
done
if [[ -z "\$LAYER_LIB" ]]; then
    LAYER_LIB="\$(ldconfig -p 2>/dev/null | awk '/libgtk4-layer-shell\.so(\.0)? / {print \$NF; exit}' || true)"
fi
if [[ -n "\$LAYER_LIB" && -f "\$LAYER_LIB" ]]; then
    export LD_PRELOAD="\${LAYER_LIB}\${LD_PRELOAD:+:\${LD_PRELOAD}}"
fi

exec /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_shell_ui.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-shell-ui
    log_info "Installed /usr/local/bin/juno-shell-ui"

    cat > /usr/local/bin/juno-lock-ui <<EOF
#!/usr/bin/env bash
# Juno OS Phase 4 — WebKitGTK 6.0 6.90s Boot & PAM Lockscreen Launcher
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
export GTK_A11Y="\${GTK_A11Y:-none}"

RUNTIME_BASE="\${XDG_RUNTIME_DIR:-/run/user/\$(id -u)}"
if [[ -d "\${RUNTIME_BASE}" && ! -f "\${RUNTIME_BASE}/juno/hardware-profile.env" ]]; then
    if [[ -x /usr/local/lib/juno/detect-hardware-profile.sh ]]; then
        mkdir -p "\${RUNTIME_BASE}/juno"
        chmod 0700 "\${RUNTIME_BASE}/juno" 2>/dev/null || true
        /usr/local/lib/juno/detect-hardware-profile.sh \
            --output "\${RUNTIME_BASE}/juno/hardware-profile.toml" \
            --env-output "\${RUNTIME_BASE}/juno/hardware-profile.env" >/dev/null 2>&1 || true
    fi
fi

if [[ -f "\${RUNTIME_BASE}/juno/hardware-profile.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "\${RUNTIME_BASE}/juno/hardware-profile.env"
    set +a
elif [[ -f /etc/juno/hardware-profile.env ]]; then
    set -a
    # shellcheck disable=SC1091
    source /etc/juno/hardware-profile.env
    set +a
fi

[[ "\${GSK_RENDERER:-}" == "gl" || "\${GSK_RENDERER:-}" == "cairo" ]] && unset GSK_RENDERER

case "\${JUNO_HARDWARE_PROFILE:-full_victus}" in
    virtualbox)
        export LIBGL_ALWAYS_SOFTWARE="\${LIBGL_ALWAYS_SOFTWARE:-1}"
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    celeron_compact)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    *)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        ;;
esac

# Hybrid Intel (0x8086) + NVIDIA (0x10de) PRIME stability: disable WebKit DMA-BUF cross-GPU sharing
_juno_intel=0; _juno_nvidia=0
for _vf in /sys/class/drm/card[0-9]*/device/vendor; do
    [[ -r "\$_vf" ]] || continue
    _v="\$(tr '[:upper:]' '[:lower:]' < "\$_vf" 2>/dev/null || true)"
    [[ "\$_v" == "0x8086" ]] && _juno_intel=1
    [[ "\$_v" == "0x10de" ]] && _juno_nvidia=1
done
if [[ "\$_juno_intel" -eq 1 && "\$_juno_nvidia" -eq 1 ]]; then
    export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
fi

# Dynamically resolve libgtk4-layer-shell.so.0 BEFORE libwayland-client loads
LAYER_LIB=""
for cand in /usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so.0 /usr/lib/aarch64-linux-gnu/libgtk4-layer-shell.so.0 /usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so; do
    if [[ -f "\$cand" ]]; then
        LAYER_LIB="\$cand"
        break
    fi
done
if [[ -z "\$LAYER_LIB" ]]; then
    LAYER_LIB="\$(ldconfig -p 2>/dev/null | awk '/libgtk4-layer-shell\.so(\.0)? / {print \$NF; exit}' || true)"
fi
if [[ -n "\$LAYER_LIB" && -f "\$LAYER_LIB" ]]; then
    export LD_PRELOAD="\${LAYER_LIB}\${LD_PRELOAD:+:\${LD_PRELOAD}}"
fi

exec /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_lock_ui.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-lock-ui
    log_info "Installed /usr/local/bin/juno-lock-ui"

    cat > /usr/local/bin/juno-zen-theme-sync <<EOF
#!/usr/bin/env bash
# Juno OS Phase 4 — Zen Browser Live Juno Theme Sync
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
exec /usr/bin/python3 -B "${SCRIPT_DIR}/zen-theme-sync.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-zen-theme-sync
    log_info "Installed /usr/local/bin/juno-zen-theme-sync"

    cat > /usr/local/bin/juno-foot-theme-sync <<EOF
#!/usr/bin/env bash
# Juno OS Phase 4 — Foot Fallback Terminal Live Juno Theme Sync
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
exec /usr/bin/python3 -B "${SCRIPT_DIR}/foot-theme-sync.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-foot-theme-sync
    log_info "Installed /usr/local/bin/juno-foot-theme-sync"

    cat > /usr/local/bin/juno-game-mode <<EOF
#!/usr/bin/env bash
# Juno OS Stage A — Juno Game Mode CLI (on | off | status | run)
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
exec /usr/bin/python3 -B "${SCRIPT_DIR}/host/game_mode.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-game-mode
    log_info "Installed /usr/local/bin/juno-game-mode"

    cat > /usr/local/bin/juno-update <<EOF
#!/usr/bin/env bash
# Juno OS Cloud Updates — Smart Diff Updater & Timeshift Rollback CLI
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
exec /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_update.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-update
    log_info "Installed /usr/local/bin/juno-update"

    cat > /usr/local/bin/juno-pkg-install <<EOF
#!/usr/bin/env bash
# Juno OS — Lightweight Click-to-Install Package Handler (.deb / .flatpakref)
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
exec /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_pkg_install.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-pkg-install
    log_info "Installed /usr/local/bin/juno-pkg-install"

    if [[ -f "${REPO_DIR}/os-base/xdg/juno-pkg-install.desktop" ]]; then
        install -D -m 0644 "${REPO_DIR}/os-base/xdg/juno-pkg-install.desktop" /usr/local/share/applications/juno-pkg-install.desktop
        if command -v update-desktop-database >/dev/null 2>&1; then
            update-desktop-database /usr/local/share/applications >/dev/null 2>&1 || true
        fi
        log_info "Installed /usr/local/share/applications/juno-pkg-install.desktop"
    fi

    # Install optional lightweight daily user systemd timer (zero idle RAM)
    if [[ -f "${REPO_DIR}/os-base/systemd/juno-update-check.service" && -f "${REPO_DIR}/os-base/systemd/juno-update-check.timer" ]]; then
        install -D -m 0644 "${REPO_DIR}/os-base/systemd/juno-update-check.service" /usr/local/lib/systemd/user/juno-update-check.service
        install -D -m 0644 "${REPO_DIR}/os-base/systemd/juno-update-check.timer" /usr/local/lib/systemd/user/juno-update-check.timer
        log_info "Installed optional daily timer /usr/local/lib/systemd/user/juno-update-check.timer (enable with: systemctl --user enable --now juno-update-check.timer)"
    fi

    cat > /usr/local/bin/juno-terminal <<EOF
#!/usr/bin/env bash
# Juno OS Phase 4 — Liquid Glass Terminal (Real Bash PTY + ? Guide)
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
export GTK_A11Y="\${GTK_A11Y:-none}"

RUNTIME_BASE="\${XDG_RUNTIME_DIR:-/run/user/\$(id -u)}"
if [[ -f "\${RUNTIME_BASE}/juno/hardware-profile.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "\${RUNTIME_BASE}/juno/hardware-profile.env"
    set +a
elif [[ -f /etc/juno/hardware-profile.env ]]; then
    set -a
    # shellcheck disable=SC1091
    source /etc/juno/hardware-profile.env
    set +a
fi

[[ "\${GSK_RENDERER:-}" == "gl" || "\${GSK_RENDERER:-}" == "cairo" ]] && unset GSK_RENDERER

case "\${JUNO_HARDWARE_PROFILE:-full_victus}" in
    virtualbox)
        export LIBGL_ALWAYS_SOFTWARE="\${LIBGL_ALWAYS_SOFTWARE:-1}"
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    celeron_compact)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    *)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        ;;
esac

# Hybrid Intel (0x8086) + NVIDIA (0x10de) PRIME stability
_juno_intel=0; _juno_nvidia=0
for _vf in /sys/class/drm/card[0-9]*/device/vendor; do
    [[ -r "\$_vf" ]] || continue
    _v="\$(tr '[:upper:]' '[:lower:]' < "\$_vf" 2>/dev/null || true)"
    [[ "\$_v" == "0x8086" ]] && _juno_intel=1
    [[ "\$_v" == "0x10de" ]] && _juno_nvidia=1
done
if [[ "\$_juno_intel" -eq 1 && "\$_juno_nvidia" -eq 1 ]]; then
    export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
fi

exec /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_terminal.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-terminal
    log_info "Installed /usr/local/bin/juno-terminal"

    cat > /usr/local/bin/juno-files <<EOF
#!/usr/bin/env bash
# Juno OS Phase 6.5 — Frosted Liquid Glass File Manager
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
export GTK_A11Y="\${GTK_A11Y:-none}"

RUNTIME_BASE="\${XDG_RUNTIME_DIR:-/run/user/\$(id -u)}"
if [[ -f "\${RUNTIME_BASE}/juno/hardware-profile.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "\${RUNTIME_BASE}/juno/hardware-profile.env"
    set +a
elif [[ -f /etc/juno/hardware-profile.env ]]; then
    set -a
    # shellcheck disable=SC1091
    source /etc/juno/hardware-profile.env
    set +a
fi

[[ "\${GSK_RENDERER:-}" == "gl" || "\${GSK_RENDERER:-}" == "cairo" ]] && unset GSK_RENDERER

case "\${JUNO_HARDWARE_PROFILE:-full_victus}" in
    virtualbox)
        export LIBGL_ALWAYS_SOFTWARE="\${LIBGL_ALWAYS_SOFTWARE:-1}"
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    celeron_compact)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    *)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        ;;
esac

_juno_intel=0; _juno_nvidia=0
for _vf in /sys/class/drm/card[0-9]*/device/vendor; do
    [[ -r "\$_vf" ]] || continue
    _v="\$(tr '[:upper:]' '[:lower:]' < "\$_vf" 2>/dev/null || true)"
    [[ "\$_v" == "0x8086" ]] && _juno_intel=1
    [[ "\$_v" == "0x10de" ]] && _juno_nvidia=1
done
if [[ "\$_juno_intel" -eq 1 && "\$_juno_nvidia" -eq 1 ]]; then
    export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
fi

exec /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_files.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-files
    log_info "Installed /usr/local/bin/juno-files"

    cat > /usr/local/bin/juno-monitor <<EOF
#!/usr/bin/env bash
# Juno OS Phase 4 — Windows 11-Style Liquid Glass Task Manager
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
export GTK_A11Y="\${GTK_A11Y:-none}"

RUNTIME_BASE="\${XDG_RUNTIME_DIR:-/run/user/\$(id -u)}"
if [[ -f "\${RUNTIME_BASE}/juno/hardware-profile.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "\${RUNTIME_BASE}/juno/hardware-profile.env"
    set +a
elif [[ -f /etc/juno/hardware-profile.env ]]; then
    set -a
    # shellcheck disable=SC1091
    source /etc/juno/hardware-profile.env
    set +a
fi

[[ "\${GSK_RENDERER:-}" == "gl" || "\${GSK_RENDERER:-}" == "cairo" ]] && unset GSK_RENDERER

case "\${JUNO_HARDWARE_PROFILE:-full_victus}" in
    virtualbox)
        export LIBGL_ALWAYS_SOFTWARE="\${LIBGL_ALWAYS_SOFTWARE:-1}"
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    celeron_compact)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    *)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        ;;
esac

# Hybrid Intel (0x8086) + NVIDIA (0x10de) PRIME stability
_juno_intel=0; _juno_nvidia=0
for _vf in /sys/class/drm/card[0-9]*/device/vendor; do
    [[ -r "\$_vf" ]] || continue
    _v="\$(tr '[:upper:]' '[:lower:]' < "\$_vf" 2>/dev/null || true)"
    [[ "\$_v" == "0x8086" ]] && _juno_intel=1
    [[ "\$_v" == "0x10de" ]] && _juno_nvidia=1
done
if [[ "\$_juno_intel" -eq 1 && "\$_juno_nvidia" -eq 1 ]]; then
    export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
fi

exec /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_monitor.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-monitor
    log_info "Installed /usr/local/bin/juno-monitor"

    cat > /usr/local/bin/juno-devifer <<EOF
#!/usr/bin/env bash
# Juno OS Phase 4 — Liquid Glass Devifer 3-Pane Code-Project Workbench
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
export GTK_A11Y="\${GTK_A11Y:-none}"

RUNTIME_BASE="\${XDG_RUNTIME_DIR:-/run/user/\$(id -u)}"
if [[ -f "\${RUNTIME_BASE}/juno/hardware-profile.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "\${RUNTIME_BASE}/juno/hardware-profile.env"
    set +a
elif [[ -f /etc/juno/hardware-profile.env ]]; then
    set -a
    # shellcheck disable=SC1091
    source /etc/juno/hardware-profile.env
    set +a
fi

[[ "\${GSK_RENDERER:-}" == "gl" || "\${GSK_RENDERER:-}" == "cairo" ]] && unset GSK_RENDERER

case "\${JUNO_HARDWARE_PROFILE:-full_victus}" in
    virtualbox)
        export LIBGL_ALWAYS_SOFTWARE="\${LIBGL_ALWAYS_SOFTWARE:-1}"
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    celeron_compact)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
        ;;
    *)
        export GSK_RENDERER="\${GSK_RENDERER:-ngl}"
        ;;
esac

# Hybrid Intel (0x8086) + NVIDIA (0x10de) PRIME stability
_juno_intel=0; _juno_nvidia=0
for _vf in /sys/class/drm/card[0-9]*/device/vendor; do
    [[ -r "\$_vf" ]] || continue
    _v="\$(tr '[:upper:]' '[:lower:]' < "\$_vf" 2>/dev/null || true)"
    [[ "\$_v" == "0x8086" ]] && _juno_intel=1
    [[ "\$_v" == "0x10de" ]] && _juno_nvidia=1
done
if [[ "\$_juno_intel" -eq 1 && "\$_juno_nvidia" -eq 1 ]]; then
    export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
fi

exec /usr/bin/python3 -B "${SCRIPT_DIR}/host/juno_devifer.py" "\$@"
EOF
    chmod 0755 /usr/local/bin/juno-devifer
    log_info "Installed /usr/local/bin/juno-devifer"

    # Non-destructive swap of /usr/local/bin/devifer (preserves Phase 3 Rust binary at devifer-rust-gtk)
    if [[ -f /usr/local/bin/devifer ]] && [[ ! -f /usr/local/bin/devifer-rust-gtk ]]; then
        if ! head -c 2 /usr/local/bin/devifer 2>/dev/null | grep -q '#!'; then
            cp -p /usr/local/bin/devifer /usr/local/bin/devifer-rust-gtk
            log_info "Preserved Rust devifer binary at /usr/local/bin/devifer-rust-gtk"
        fi
    fi

    cat > /usr/local/bin/devifer <<'EOF'
#!/usr/bin/env bash
# Juno OS Phase 4 — Liquid Glass Devifer Dispatcher (--rust-gtk for Phase 3 GTK4 fallback)
set -euo pipefail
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
if [[ "${1:-}" == "--rust-gtk" ]]; then
    shift
    if [[ "${JUNO_HARDWARE_PROFILE:-}" == "virtualbox" ]]; then
        export LIBGL_ALWAYS_SOFTWARE="${LIBGL_ALWAYS_SOFTWARE:-1}"
        export GSK_RENDERER="${GSK_RENDERER:-cairo}"
    else
        export GSK_RENDERER="${GSK_RENDERER:-ngl}"
    fi
    exec /usr/local/bin/devifer-rust-gtk "$@"
fi
exec /usr/local/bin/juno-devifer "$@"
EOF
    chmod 0755 /usr/local/bin/devifer
    log_info "Updated /usr/local/bin/devifer -> juno-devifer"

    # Ensure juno-browser syncs the active Juno theme & Gecko light/dark prefs before launching Zen
    if [[ -f /usr/local/bin/juno-browser ]] && ! grep -q 'juno-zen-theme-sync' /usr/local/bin/juno-browser 2>/dev/null; then
        sed -i '/export MOZ_DBUS_REMOTE=1/a\
\
# Sync active Juno OS theme & light/dark Gecko prefs before launching Zen Browser\
if command -v juno-zen-theme-sync >/dev/null 2>&1; then\
    juno-zen-theme-sync --quiet >/dev/null 2>&1 || true\
fi' /usr/local/bin/juno-browser
        log_info "Updated /usr/local/bin/juno-browser to sync Juno theme before launch"
    fi

    # Non-destructive swap of juno-shell-launch (preserves Rust /usr/local/bin/juno-shell!)
    if [[ -f /usr/local/bin/juno-shell-launch ]] && [[ ! -f /usr/local/bin/juno-shell-launch.rust-gtk.bak ]]; then
        if ! grep -q 'juno-shell-ui' /usr/local/bin/juno-shell-launch 2>/dev/null; then
            cp -p /usr/local/bin/juno-shell-launch /usr/local/bin/juno-shell-launch.rust-gtk.bak
            log_info "Backed up Rust GTK launcher to /usr/local/bin/juno-shell-launch.rust-gtk.bak"
        fi
    fi

    cat > /usr/local/bin/juno-shell-launch <<'EOF'
#!/usr/bin/env bash
# Juno OS Phase 4 — Default Liquid Glass Shell Entrypoint (single-instance safe)
set -euo pipefail

# Pass --rust-gtk to launch the Phase 2 pure-Rust GTK4 shell fallback
if [[ "${1:-}" == "--rust-gtk" ]]; then
    shift
    exec /usr/local/bin/juno-shell-launch.rust-gtk.bak "$@"
fi

if [[ "$#" -eq 0 || "${1:-}" == "--daemon" ]]; then
    if pgrep -u "$(id -u)" -f "juno_shell_ui.py" >/dev/null 2>&1; then
        echo "[juno-shell-launch] juno-shell-ui is already running; skipping duplicate launch." >&2
        exit 0
    fi
fi

# Hybrid Intel (0x8086) + NVIDIA (0x10de) PRIME stability: prevent WebKit DMA-BUF boot dropouts
_juno_intel=0; _juno_nvidia=0
for _vf in /sys/class/drm/card[0-9]*/device/vendor; do
    [[ -r "$_vf" ]] || continue
    _v="$(tr '[:upper:]' '[:lower:]' < "$_vf" 2>/dev/null || true)"
    [[ "$_v" == "0x8086" ]] && _juno_intel=1
    [[ "$_v" == "0x10de" ]] && _juno_nvidia=1
done
if [[ "$_juno_intel" -eq 1 && "$_juno_nvidia" -eq 1 ]]; then
    export WEBKIT_DISABLE_DMABUF_RENDERER="${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
fi

exec /usr/local/bin/juno-shell-ui "$@"
EOF
    chmod 0755 /usr/local/bin/juno-shell-launch
    log_info "Updated /usr/local/bin/juno-shell-launch -> juno-shell-ui"

    # Non-destructive swap of juno-lock (preserves Phase 2 Rust binary at juno-lock-cairo)
    if [[ -f /usr/local/bin/juno-lock ]] && [[ ! -f /usr/local/bin/juno-lock-cairo ]]; then
        if ! head -c 2 /usr/local/bin/juno-lock 2>/dev/null | grep -q '#!'; then
            cp -p /usr/local/bin/juno-lock /usr/local/bin/juno-lock-cairo
            log_info "Preserved Rust juno-lock binary at /usr/local/bin/juno-lock-cairo"
        fi
    fi

    cat > /usr/local/bin/juno-lock <<'EOF'
#!/usr/bin/env bash
# Juno OS Phase 4 — WebKitGTK 6.0 Boot & PAM Lockscreen Dispatcher (--cairo for Rust fallback)
set -euo pipefail
if [[ "${1:-}" == "--cairo" ]]; then
    shift
    exec /usr/local/bin/juno-lock-cairo "$@"
fi
exec /usr/local/bin/juno-lock-ui "$@"
EOF
    chmod 0755 /usr/local/bin/juno-lock
    log_info "Updated /usr/local/bin/juno-lock -> juno-lock-ui"
fi

# 5. Seed or optionally switch shell.toml to airy Window Sill default & register jn /game commands
SHELL_TOML="${TARGET_HOME}/.config/juno/shell.toml"
BOOT_TOML="${TARGET_HOME}/.config/juno/boot.toml"
COMMANDS_TOML="${TARGET_HOME}/.config/juno/commands.toml"
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "Ensure ${SHELL_TOML} & ${BOOT_TOML} exist (set Sill default if absent or --set-sill-default)"
    log_dry "Register jn /game and jn /update entries in ${COMMANDS_TOML} (preserving existing user entries)"
    log_dry "Ensure ~/.config/niri/config.kdl has workspace \"juno-minimized\" and spawn-at-startup juno-shell-launch with GTK_A11Y=none"
    log_dry "Ensure idempotent tty1 niri-session autostart block in ${TARGET_HOME}/.bash_profile and /etc/skel/.bash_profile"
    log_dry "Configure Windows-safe local RTC (timedatectl set-local-rtc 1 --adjust-system-clock), NTP sync (timedatectl set-ntp true), and timezone (${TIMEZONE_ARG:-$DEFAULT_TIMEZONE} if UTC)"
else
    mkdir -p "${TARGET_HOME}/.config/juno"
    if [[ ! -f "$SHELL_TOML" || "$SET_SILL_DEFAULT" -eq 1 ]]; then
        PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -B - "$SCRIPT_DIR" "$SHELL_TOML" "$BOOT_TOML" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from host.config import save_shell_updates
save_shell_updates(
    {
        "theme": "sill",
        "edition": "auto",
        "orientation": "original",
        "dockEdge": "bottom",
        "showDesktopIcons": True,
        "iconSize": "medium",
        "showDesktopClock": True,
        "finalLandingTheme": "sill",
    },
    shell_path=Path(sys.argv[2]),
    boot_path=Path(sys.argv[3]),
    sync_bridge=False,
)
PY
        log_info "Configured Window Sill default (edition = auto) in ${SHELL_TOML}"
    fi
    PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -B - "$SCRIPT_DIR" "$COMMANDS_TOML" "${REPO_DIR}/shell-rust/schemas/commands.toml" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from host.pty_backend import ensure_game_mode_commands, ensure_update_commands
added_gm = ensure_game_mode_commands(Path(sys.argv[2]), Path(sys.argv[3]))
added_upd = ensure_update_commands(Path(sys.argv[2]), Path(sys.argv[3]))
if added_gm:
    print(f"[INFO] Registered Game Mode commands in {sys.argv[2]}: {', '.join(added_gm)}")
if added_upd:
    print(f"[INFO] Registered System Updates commands in {sys.argv[2]}: {', '.join(added_upd)}")
PY
    if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
        chown -R "${TARGET_USER}:${TARGET_GROUP}" "${TARGET_HOME}/.config/juno"
    fi

    # Ensure existing ~/.config/niri/config.kdl declares the juno-minimized background workspace
    # and auto-starts /usr/local/bin/juno-shell-launch with GTK_A11Y=none
    NIRI_CFG="${TARGET_HOME}/.config/niri/config.kdl"
    if [[ -f "$NIRI_CFG" ]]; then
        NIRI_UPDATED=0
        if ! grep -q 'workspace "juno-minimized"' "$NIRI_CFG" 2>/dev/null; then
            printf '\n// Dedicated background parking workspace for Juno minimize-to-tab\nworkspace "juno-minimized"\n' >> "$NIRI_CFG"
            NIRI_UPDATED=1
            log_info "Added workspace \"juno-minimized\" to ${NIRI_CFG}"
        fi
        if ! grep -Eq 'spawn-at-startup[[:space:]].*juno-shell-(launch|ui)' "$NIRI_CFG" 2>/dev/null; then
            printf '\n// Auto-start Juno Liquid Glass shell on login with GTK_A11Y=none\nspawn-at-startup "env" "GTK_A11Y=none" "/usr/local/bin/juno-shell-launch"\n' >> "$NIRI_CFG"
            NIRI_UPDATED=1
            log_info "Added juno-shell-launch spawn-at-startup to ${NIRI_CFG}"
        fi
        if ! grep -q 'Super+Shift+G' "$NIRI_CFG" 2>/dev/null; then
            sed -i '/Super_L[[:space:]]*{/a\    Super+Shift+G { spawn "juno-game-mode" "toggle"; }' "$NIRI_CFG" 2>/dev/null || true
            NIRI_UPDATED=1
            log_info "Added Super+Shift+G Game Mode toggle shortcut to ${NIRI_CFG}"
        fi
        if grep -Eq '^[[:space:]]*Print[[:space:]]*\{[[:space:]]*spawn[[:space:]]+"grim"[[:space:]]*;[[:space:]]*\}' "$NIRI_CFG" 2>/dev/null; then
            sed -i 's|^[[:space:]]*Print[[:space:]]*{[[:space:]]*spawn[[:space:]]\+"grim"[[:space:]]*;[[:space:]]*}|    Print { spawn "sh" "-c" "mkdir -p \\"$HOME/Pictures/Screenshots\\" \&\& grim \\"$HOME/Pictures/Screenshots/screenshot-$(date +%Y%m%d-%H%M%S).png\\""; }|' "$NIRI_CFG" 2>/dev/null || true
            NIRI_UPDATED=1
            log_info "Updated Print screenshot binding in ${NIRI_CFG} to save timestamped PNGs in ~/Pictures/Screenshots"
        fi
        if [[ -x /usr/local/lib/juno/configure-hybrid-igpu.sh ]]; then
            /usr/local/lib/juno/configure-hybrid-igpu.sh --niri-config "$NIRI_CFG" || true
            NIRI_UPDATED=1
        fi
        if [[ "$NIRI_UPDATED" -eq 1 && "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
            chown "${TARGET_USER}:${TARGET_GROUP}" "$NIRI_CFG"
        fi
    fi

    # 5b. Register default xdg-mime handlers for image/* (Loupe), video/* (Celluloid / mpv),
    # and local .deb / .flatpakref packages (juno-pkg-install.desktop)
    USER_MIMEAPPS="${TARGET_HOME}/.config/mimeapps.list"
    IMG_DESKTOP="org.gnome.Loupe.desktop"
    VID_DESKTOP="io.github.celluloid_player.Celluloid.desktop"
    PKG_DESKTOP="juno-pkg-install.desktop"
    if [[ ! -f "/usr/share/applications/${VID_DESKTOP}" && -f "/usr/share/applications/mpv.desktop" ]]; then
        VID_DESKTOP="mpv.desktop"
    fi
    PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -B - "$USER_MIMEAPPS" "$IMG_DESKTOP" "$VID_DESKTOP" "$PKG_DESKTOP" <<'PY' 2>/dev/null || true
import configparser
import sys
from pathlib import Path

path = Path(sys.argv[1])
img_app, vid_app, pkg_app = sys.argv[2], sys.argv[3], sys.argv[4]
cp = configparser.ConfigParser(interpolation=None)
cp.optionxform = str
if path.is_file():
    try:
        cp.read(path, encoding="utf-8")
    except Exception:
        pass
if "Default Applications" not in cp:
    cp["Default Applications"] = {}
sec = cp["Default Applications"]
for m in ("image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp", "image/svg+xml", "image/tiff", "image/avif"):
    sec.setdefault(m, img_app)
for m in ("video/mp4", "video/webm", "video/x-matroska", "video/quicktime", "video/x-msvideo", "video/ogg", "video/mpeg"):
    sec.setdefault(m, vid_app)
for m in ("application/vnd.debian.binary-package", "application/x-deb", "application/vnd.flatpak.ref"):
    sec[m] = pkg_app
with path.open("w", encoding="utf-8") as fh:
    cp.write(fh, space_around_delimiters=False)
PY
    if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
        chown "${TARGET_USER}:${TARGET_GROUP}" "$USER_MIMEAPPS" 2>/dev/null || true
    fi
    if command -v xdg-mime >/dev/null 2>&1; then
        for m in image/png image/jpeg image/webp image/gif video/mp4 video/webm video/x-matroska; do
            app_id="$IMG_DESKTOP"
            [[ "$m" == video/* ]] && app_id="$VID_DESKTOP"
            if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
                su -s /bin/bash "$TARGET_USER" -c "xdg-mime default '${app_id}' '${m}'" >/dev/null 2>&1 || true
            else
                xdg-mime default "$app_id" "$m" >/dev/null 2>&1 || true
            fi
        done
        for m in application/vnd.debian.binary-package application/x-deb application/vnd.flatpak.ref; do
            if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
                su -s /bin/bash "$TARGET_USER" -c "xdg-mime default '${PKG_DESKTOP}' '${m}'" >/dev/null 2>&1 || true
            else
                xdg-mime default "$PKG_DESKTOP" "$m" >/dev/null 2>&1 || true
            fi
        done
    fi

    # 6. Auto-start niri-session on local tty1 login (never over SSH, tty2+, or nested niri-session bash -l)
    ensure_tty1_niri_profile() {
        local pfile="$1"
        local powner="${2:-}"
        local marker="# >>> juno-tty1-niri-session >>>"
        mkdir -p "$(dirname "$pfile")"
        if [[ -f "$pfile" ]] && grep -Fq "$marker" "$pfile" 2>/dev/null; then
            if grep -Fq "JUNO_NIRI_STARTING" "$pfile" 2>/dev/null && grep -Fq "configure-hybrid-igpu.sh" "$pfile" 2>/dev/null; then
                log_info "tty1 niri-session autostart (loop-guarded + hybrid-iGPU check) already present in ${pfile}"
                return 0
            fi
            local tmp_p="${pfile}.juno.tmp"
            awk '
                /^# >>> juno-tty1-niri-session >>>/ {
                    print "# >>> juno-tty1-niri-session >>>"
                    print "# Auto-start niri Wayland session strictly on local tty1 (never over SSH, tty2+, or nested niri-session bash -l)"
                    print "if [ -z \"${WAYLAND_DISPLAY:-}\" ] && [ -z \"${JUNO_NIRI_STARTING:-}\" ] && [ \"$(tty 2>/dev/null)\" = \"/dev/tty1\" ]; then"
                    print "    export JUNO_NIRI_STARTING=1"
                    print "    [ -x /usr/local/lib/juno/configure-hybrid-igpu.sh ] && /usr/local/lib/juno/configure-hybrid-igpu.sh --niri-config \"$HOME/.config/niri/config.kdl\" >/dev/null 2>&1 || true"
                    print "    exec niri-session"
                    print "fi"
                    print "# <<< juno-tty1-niri-session <<<"
                    skip=1
                    next
                }
                /^# <<< juno-tty1-niri-session <<</ { skip=0; next }
                !skip { print }
            ' "$pfile" > "$tmp_p" && mv "$tmp_p" "$pfile"
            if [[ -n "$powner" ]]; then
                chown "$powner" "$pfile" 2>/dev/null || true
            fi
            log_info "Upgraded tty1 niri-session autostart block with loop guard + hybrid-iGPU hook in ${pfile}"
            return 0
        fi
        if [[ ! -f "$pfile" ]]; then
            cat > "$pfile" <<'EOF'
# Juno OS login shell profile (preserves Debian ~/.profile PATH & ~/.bashrc)
if [ -f "$HOME/.profile" ]; then
    . "$HOME/.profile"
fi
EOF
        fi
        cat >> "$pfile" <<'EOF'

# >>> juno-tty1-niri-session >>>
# Auto-start niri Wayland session strictly on local tty1 (never over SSH, tty2+, or nested niri-session bash -l)
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -z "${JUNO_NIRI_STARTING:-}" ] && [ "$(tty 2>/dev/null)" = "/dev/tty1" ]; then
    export JUNO_NIRI_STARTING=1
    [ -x /usr/local/lib/juno/configure-hybrid-igpu.sh ] && /usr/local/lib/juno/configure-hybrid-igpu.sh --niri-config "$HOME/.config/niri/config.kdl" >/dev/null 2>&1 || true
    exec niri-session
fi
# <<< juno-tty1-niri-session <<<
EOF
        if [[ -n "$powner" ]]; then
            chown "$powner" "$pfile" 2>/dev/null || true
        fi
        log_info "Added tty1 niri-session autostart block to ${pfile}"
    }

    ensure_tty1_niri_profile "${TARGET_HOME}/.bash_profile" "$([[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]] && printf '%s:%s' "$TARGET_USER" "$TARGET_GROUP" || true)"
    if [[ "$(id -u)" -eq 0 ]]; then
        ensure_tty1_niri_profile "/etc/skel/.bash_profile"
    fi

    # 7. Windows-safe hardware clock (local RTC) & automatic NTP time sync (root + systemd only)
    if [[ "$(id -u)" -eq 0 ]] && command -v timedatectl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
        timedatectl set-local-rtc 1 --adjust-system-clock || log_warn "Could not set hardware RTC to local time."
        if systemctl list-unit-files systemd-timesyncd.service >/dev/null 2>&1; then
            systemctl enable --now systemd-timesyncd.service || log_warn "Could not enable systemd-timesyncd.service."
        fi
        timedatectl set-ntp true || log_warn "Could not enable automatic NTP time sync."
        DESIRED_TZ="${TIMEZONE_ARG:-$DEFAULT_TIMEZONE}"
        CUR_TZ="$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || true)"
        CUR_TZ="${CUR_TZ//[[:space:]]/}"
        if [[ -z "$CUR_TZ" || "$CUR_TZ" == "UTC" || "$CUR_TZ" == "Etc/UTC" ]]; then
            if timedatectl set-timezone "$DESIRED_TZ" 2>/dev/null; then
                log_info "Set system timezone from '${CUR_TZ:-unset}' to '${DESIRED_TZ}'."
            else
                log_warn "Could not set timezone '${DESIRED_TZ}'."
            fi
        else
            log_info "Preserving already-configured local timezone: ${CUR_TZ}"
        fi
    else
        log_info "Skipping clock/NTP setup (requires root + active systemd timedatectl)."
    fi

    # Apply active Juno theme to Zen Browser and Foot fallback terminal
    if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
        su -s /bin/bash "$TARGET_USER" -c "/usr/local/bin/juno-zen-theme-sync --home '${TARGET_HOME}' --quiet" || true
        su -s /bin/bash "$TARGET_USER" -c "/usr/local/bin/juno-foot-theme-sync --home '${TARGET_HOME}' --quiet" || true
    else
        /usr/bin/python3 "${SCRIPT_DIR}/zen-theme-sync.py" --home "${TARGET_HOME}" --quiet || true
        /usr/bin/python3 "${SCRIPT_DIR}/foot-theme-sync.py" --home "${TARGET_HOME}" --quiet || true
    fi
    log_info "Synced Zen Browser and Foot fallback terminal themes"
fi

log_info "=== Phase 4 Liquid Glass Shell UI Setup Complete ==="
log_info "Inside niri Wayland session, run:"
log_info "  pkill -x juno-shell || true; pkill -f juno_shell_ui.py || true"
log_info "  juno-shell-launch &"
log_info "  juno-lock --preview-boot"
