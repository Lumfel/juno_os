#!/usr/bin/env bash
# Juno OS 1.0 — Phase 1 Base Provisioning Script (Debian 13.8 "Trixie" amd64)
# Idempotent setup for:
#   - niri Wayland compositor + seatd + PipeWire + BlueZ/OBEX + NetworkManager + xdg-desktop-portal
#   - Lightweight USB storage (udisks2/gvfs/exFAT/FAT/NTFS), Android MTP (mtp-tools), Bluetooth OBEX (blueman/bluez-obexd)
#   - Native Wayland env (/etc/environment.d/90-juno-wayland.conf)
#   - Hardware profile detection (HP Victus Full / Intel Celeron Compact / VirtualBox)
#   - udev Windows SSD isolation, sysctl vm.swappiness=10, zram (zstd), Timeshift rsync, fstab helper
#   - xdg-user-dirs (~/Juno/{Word,Slides,Gallery}) + ufw (Tailscale allowed)
#   - Zen Browser (Flatpak app.zen_browser.zen with tarball/AppImage fallback) in native Wayland
#
# Guardrail: ZERO hardcoded or pre-set passwords anywhere in this script.

set -euo pipefail
export RUSTUP_HOME="${RUSTUP_HOME:-/opt/rustup}"
export CARGO_HOME="${CARGO_HOME:-/opt/cargo}"
export PATH="/opt/cargo/bin:${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OS_BASE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

ENV_SRC="${OS_BASE_DIR}/env/90-juno-wayland.conf"
NIRI_SRC="${OS_BASE_DIR}/niri/config.kdl"
PKG_INSTALL_DESKTOP_SRC="${OS_BASE_DIR}/xdg/juno-pkg-install.desktop"
DETECT_SCRIPT="${SCRIPT_DIR}/detect-hardware-profile.sh"
HYBRID_IGPU_SCRIPT="${SCRIPT_DIR}/configure-hybrid-igpu.sh"
PRELOAD_SCRIPT="${SCRIPT_DIR}/juno-ui-preload.sh"
PRELOAD_SERVICE="${OS_BASE_DIR}/systemd/juno-ui-preload.service"
STORAGE_SCRIPT="${SCRIPT_DIR}/setup-storage-memory.sh"
USER_DIRS_SCRIPT="${SCRIPT_DIR}/setup-user-dirs.sh"
UFW_SCRIPT="${OS_BASE_DIR}/ufw/setup-ufw.sh"
ZEN_SCRIPT="${SCRIPT_DIR}/setup-zen-browser.sh"

DRY_RUN=0
CHECK_DEPS=0
TARGET_USER=""
ALLOW_SSH=0
FORCE_PROFILE=""
PREFER_BROWSER="flatpak"
APPLY_FSTAB=0
SKIP_NIRI_BUILD=0
NIRI_VERSION="v25.02"
FORCE_NIRI_CONFIG=0
WITH_NVIDIA=0
TIMEZONE_ARG=""
DEFAULT_TIMEZONE="Asia/Manila"

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: provision-base.sh [OPTIONS]

Options:
  --dry-run                         Print all actions without modifying the system
  --check-deps                      Verify USB storage, MTP, and Bluetooth OBEX tools (udisksctl, bluetoothctl, obexd)
  --target-user <user>              Non-root user account to configure (default: $SUDO_USER or $USER)
  --allow-ssh                       Allow rate-limited SSH through ufw
  --force-profile <profile>         Override hardware detection (full_victus|celeron_compact|virtualbox)
  --prefer-browser <mode>           Zen Browser source: flatpak | tarball | appimage (default: flatpak)
  --apply-fstab                     Apply ext4 noatime and disable disk swap in /etc/fstab
  --skip-niri-build                 Do not compile niri from source if apt package is absent
  --niri-version <tag>              Git tag to build if compiling niri from source (default: v25.02)
  --force-niri-config               Overwrite existing ~/.config/niri/config.kdl
  --with-nvidia                     Force proprietary NVIDIA driver install (nvidia-kernel-dkms, nvidia-driver, nvidia-smi)
  --timezone <TZ>                   Timezone to apply when system is still Etc/UTC (default: Asia/Manila)
  --help                            Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --check-deps)
            CHECK_DEPS=1
            shift
            ;;
        --target-user)
            [[ $# -lt 2 ]] && { log_err "--target-user requires a username"; exit 2; }
            TARGET_USER="$2"
            shift 2
            ;;
        --allow-ssh)
            ALLOW_SSH=1
            shift
            ;;
        --force-profile)
            [[ $# -lt 2 ]] && { log_err "--force-profile requires a profile name"; exit 2; }
            FORCE_PROFILE="$2"
            shift 2
            ;;
        --prefer-browser)
            [[ $# -lt 2 ]] && { log_err "--prefer-browser requires flatpak, tarball, or appimage"; exit 2; }
            PREFER_BROWSER="$2"
            shift 2
            ;;
        --apply-fstab)
            APPLY_FSTAB=1
            shift
            ;;
        --skip-niri-build)
            SKIP_NIRI_BUILD=1
            shift
            ;;
        --niri-version)
            [[ $# -lt 2 ]] && { log_err "--niri-version requires a git tag"; exit 2; }
            NIRI_VERSION="$2"
            shift 2
            ;;
        --force-niri-config)
            FORCE_NIRI_CONFIG=1
            shift
            ;;
        --with-nvidia)
            WITH_NVIDIA=1
            shift
            ;;
        --timezone)
            [[ $# -lt 2 ]] && { log_err "--timezone requires a timezone (e.g. Asia/Manila)"; exit 2; }
            TIMEZONE_ARG="$2"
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

run_cmd() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "$*"
        return 0
    fi
    "$@"
}

TARGET_USER="$(resolve_target_user)"
TARGET_HOME="$(resolve_user_home "$TARGET_USER")"
TARGET_GROUP="$(id -gn "$TARGET_USER" 2>/dev/null || printf '%s' "$TARGET_USER")"

if [[ "$CHECK_DEPS" -eq 1 ]]; then
    VERIFY_SCRIPT="${SCRIPT_DIR}/verify-phase1.sh"
    if [[ ! -f "$VERIFY_SCRIPT" ]]; then
        log_err "Missing verification script: ${VERIFY_SCRIPT}"
        exit 1
    fi
    CHECK_ARGS=(--check-deps --target-user "$TARGET_USER")
    [[ "$DRY_RUN" -eq 1 ]] && CHECK_ARGS+=(--dry-run)
    exec bash "$VERIFY_SCRIPT" "${CHECK_ARGS[@]}"
fi

if [[ "$DRY_RUN" -eq 0 && "$(id -u)" -ne 0 ]]; then
    log_err "provision-base.sh must be run as root (sudo bash os-base/scripts/provision-base.sh) or pass --dry-run"
    exit 1
fi
if [[ "$DRY_RUN" -eq 1 && "$(id -u)" -ne 0 ]]; then
    log_info "Dry-run mode active (non-root execution permitted; zero changes will be made)."
fi

for f in "$ENV_SRC" "$NIRI_SRC" "$DETECT_SCRIPT" "$STORAGE_SCRIPT" "$USER_DIRS_SCRIPT" "$UFW_SCRIPT" "$ZEN_SCRIPT"; do
    if [[ ! -f "$f" ]]; then
        log_err "Missing required Phase 1 file: ${f}"
        exit 1
    fi
done

log_info "=== Juno OS Phase 1 Provisioning (target user: ${TARGET_USER}, home: ${TARGET_HOME}) ==="

# 1. Core Debian 13.8 Wayland, audio, network, portal, storage & security packages
CORE_PACKAGES=(
    sudo
    seatd
    dbus-user-session
    pipewire
    pipewire-pulse
    pipewire-alsa
    wireplumber
    libspa-0.2-bluetooth
    network-manager
    bluez
    bluez-obexd
    blueman
    xdg-desktop-portal
    xdg-desktop-portal-gtk
    xdg-utils
    xdg-user-dirs
    wlsunset
    grim
    slurp
    swayidle
    wl-clipboard
    udisks2
    gvfs-backends
    gvfs-fuse
    exfatprogs
    dosfstools
    ntfs-3g
    mtp-tools
    polkitd
    ufw
    systemd-zram-generator
    timeshift
    rsync
    flatpak
    foot
    loupe
    celluloid
    mpv
    curl
    ca-certificates
    xz-utils
    jq
    pciutils
    usbutils
    libgl1-mesa-dri
    mesa-vulkan-drivers
    brightnessctl
)

# Universal laptop firmware pack (requires contrib non-free non-free-firmware)
FIRMWARE_PACKAGES=(
    firmware-linux
    firmware-intel-graphics
    firmware-iwlwifi
    firmware-realtek
    firmware-mediatek
    firmware-misc-nonfree
    firmware-sof-signed
    intel-microcode
    amd64-microcode
    brightnessctl
)

OPTIONAL_PACKAGES=(
    systemd-timesyncd
    xdg-desktop-portal-gnome
    cliphist
    dmidecode
    libnotify-bin
)

POLKIT_AGENT_CANDIDATES=(
    polkit-kde-agent-1
    mate-polkit
    lxpolkit
    policykit-1-gnome
)

enable_debian_nonfree_repos() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Enable contrib non-free non-free-firmware in /etc/apt/sources.list (and /etc/apt/sources.list.d/debian.sources if present)"
        return 0
    fi

    if command -v python3 >/dev/null 2>&1; then
        python3 - <<'PY'
from pathlib import Path

REQUIRED = ["contrib", "non-free", "non-free-firmware"]

sources_list = Path("/etc/apt/sources.list")
if sources_list.is_file():
    lines = sources_list.read_text(encoding="utf-8", errors="ignore").splitlines()
    changed = False
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("deb ") or stripped.startswith("deb-src "):
            parts = stripped.split()
            if len(parts) >= 4:
                comps = parts[3:]
                missing = [c for c in REQUIRED if c not in comps]
                if missing:
                    line = line.rstrip() + " " + " ".join(missing)
                    changed = True
        new_lines.append(line)
    if changed:
        sources_list.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

deb822 = Path("/etc/apt/sources.list.d/debian.sources")
if deb822.is_file():
    lines = deb822.read_text(encoding="utf-8", errors="ignore").splitlines()
    changed = False
    new_lines = []
    for line in lines:
        if line.lstrip().startswith("Components:"):
            prefix, rest = line.split(":", 1)
            comps = rest.split()
            missing = [c for c in REQUIRED if c not in comps]
            if missing:
                line = f"{prefix}: {' '.join(comps + missing)}"
                changed = True
        new_lines.append(line)
    if changed:
        deb822.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
PY
    elif [[ -f /etc/apt/sources.list ]]; then
        sed -i -E '/^[[:space:]]*deb[[:space:]]+/{/non-free-firmware/!s/[[:space:]]*$/ contrib non-free non-free-firmware/}' /etc/apt/sources.list
    fi
    log_info "Ensured Debian contrib, non-free, and non-free-firmware repositories are enabled."
}

detect_nvidia_gpu() {
    if command -v lspci >/dev/null 2>&1; then
        if lspci -nn 2>/dev/null | grep -Ei '(VGA|3D|Display)' | grep -Eqi '10de:|nvidia'; then
            return 0
        fi
    fi
    local vf vendor
    for vf in /sys/class/drm/card[0-9]*/device/vendor; do
        [[ -r "$vf" ]] || continue
        vendor="$(tr '[:upper:]' '[:lower:]' < "$vf" 2>/dev/null || true)"
        if [[ "$vendor" == "0x10de" ]]; then
            return 0
        fi
    done
    return 1
}

install_apt_packages() {
    enable_debian_nonfree_repos

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "DEBIAN_FRONTEND=noninteractive apt-get update"
        log_dry "DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ${CORE_PACKAGES[*]}"
        log_dry "Universal laptop firmware pack: ${FIRMWARE_PACKAGES[*]}"
        log_dry "Best-effort optional packages (if in Debian 13 apt): ${OPTIONAL_PACKAGES[*]}"
        log_dry "First available polkit agent from: ${POLKIT_AGENT_CANDIDATES[*]}"
        return 0
    fi

    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install -y --no-install-recommends "${CORE_PACKAGES[@]}"

    local fw_install=()
    for pkg in "${FIRMWARE_PACKAGES[@]}"; do
        if apt-cache show "$pkg" >/dev/null 2>&1; then
            fw_install+=("$pkg")
        else
            log_warn "Firmware package '${pkg}' not available in configured apt repos; skipping."
        fi
    done
    if [[ "${#fw_install[@]}" -gt 0 ]]; then
        apt-get install -y --no-install-recommends "${fw_install[@]}"
    fi

    local opt_install=()
    for pkg in "${OPTIONAL_PACKAGES[@]}"; do
        if apt-cache show "$pkg" >/dev/null 2>&1; then
            opt_install+=("$pkg")
        else
            log_warn "Optional package '${pkg}' not available in configured apt repos; skipping."
        fi
    done

    for agent in "${POLKIT_AGENT_CANDIDATES[@]}"; do
        if apt-cache show "$agent" >/dev/null 2>&1; then
            opt_install+=("$agent")
            break
        fi
    done

    if [[ "${#opt_install[@]}" -gt 0 ]]; then
        apt-get install -y --no-install-recommends "${opt_install[@]}"
    fi
}

install_nvidia_proprietary() {
    local should_install=0
    local reason=""
    if [[ "$WITH_NVIDIA" -eq 1 ]]; then
        should_install=1
        reason="--with-nvidia"
    elif detect_nvidia_gpu; then
        should_install=1
        reason="auto-detected NVIDIA GPU"
    fi

    if [[ "$should_install" -eq 0 ]]; then
        log_info "No NVIDIA GPU detected and --with-nvidia not set; skipping NVIDIA driver install."
        return 0
    fi

    # Explicitly install proprietary nvidia-kernel-dkms (avoid open kernel module due to Debian 13
    # kernel 6.12.100+ compile bug #1143204).
    local nvidia_pkgs=(
        linux-headers-amd64
        nvidia-kernel-dkms
        nvidia-driver
        nvidia-smi
    )

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "NVIDIA proprietary driver install (${reason}): apt-get install -y ${nvidia_pkgs[*]}"
        log_dry "Write 'options nvidia-drm modeset=1 fbdev=1' -> /etc/modprobe.d/nvidia-drm.conf"
        log_dry "update-initramfs -u"
        return 0
    fi

    log_info "Installing proprietary NVIDIA drivers (${reason})..."
    DEBIAN_FRONTEND=noninteractive apt-get install -y "${nvidia_pkgs[@]}"
    mkdir -p /etc/modprobe.d
    printf 'options nvidia-drm modeset=1 fbdev=1\n' > /etc/modprobe.d/nvidia-drm.conf
    chmod 0644 /etc/modprobe.d/nvidia-drm.conf
    update-initramfs -u
    log_info "Configured /etc/modprobe.d/nvidia-drm.conf and refreshed initramfs."
}

install_niri() {
    if command -v niri >/dev/null 2>&1; then
        log_info "niri already installed: $(command -v niri)"
        return 0
    fi

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "If apt has 'niri': apt-get install -y niri"
        if [[ "$SKIP_NIRI_BUILD" -eq 0 ]]; then
            log_dry "Fallback: install niri build deps + rustup, build https://github.com/YaLTeR/niri.git (${NIRI_VERSION}) -> /usr/local/bin/niri"
        else
            log_dry "Fallback build skipped (--skip-niri-build set)"
        fi
        return 0
    fi

    if apt-cache show niri >/dev/null 2>&1; then
        log_info "Installing niri from Debian apt repositories..."
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends niri
        return 0
    fi

    if [[ "$SKIP_NIRI_BUILD" -eq 1 ]]; then
        log_warn "niri package not in apt and --skip-niri-build was passed; install niri manually before starting Wayland."
        return 0
    fi

    log_info "niri not found in apt; building pinned ${NIRI_VERSION} from source..."
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        gcc clang git pkg-config make \
        libudev-dev libgbm-dev libxkbcommon-dev libegl1-mesa-dev \
        libwayland-dev libinput-dev libdbus-1-dev libsystemd-dev \
        libseat-dev libpipewire-0.3-dev libpango1.0-dev libdisplay-info-dev

    # Use rustup when cargo is absent to satisfy niri's MSRV on Debian 13
    if ! command -v cargo >/dev/null 2>&1; then
        export RUSTUP_HOME=/opt/rustup
        export CARGO_HOME=/opt/cargo
        curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --no-modify-path --profile minimal
        export PATH="/opt/cargo/bin:${PATH}"
    fi

    local build_dir="/var/tmp/juno-niri-build"
    rm -rf "$build_dir"
    git clone --depth 1 --branch "$NIRI_VERSION" https://github.com/YaLTeR/niri.git "$build_dir"
    (
        cd "$build_dir"
        cargo build --locked --release
        install -m 0755 target/release/niri /usr/local/bin/niri
        install -m 0755 resources/niri-session /usr/local/bin/niri-session
        mkdir -p /usr/local/lib/systemd/user /usr/local/share/wayland-sessions
        install -D -m 0644 resources/niri.desktop /usr/local/share/wayland-sessions/niri.desktop
        if [[ -f resources/niri.service ]]; then
            sed 's|/usr/bin/niri|/usr/local/bin/niri|g' resources/niri.service > /usr/local/lib/systemd/user/niri.service
            chmod 0644 /usr/local/lib/systemd/user/niri.service
        fi
        if [[ -f resources/niri-shutdown.target ]]; then
            install -D -m 0644 resources/niri-shutdown.target /usr/local/lib/systemd/user/niri-shutdown.target
        fi
    )
    rm -rf "$build_dir"
    log_info "Built and installed niri ${NIRI_VERSION} to /usr/local/bin/niri."
}

ensure_niri_service_paths() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Ensure /usr/local/lib/systemd/user/niri.service references /usr/local/bin/niri (when built from source)"
        log_dry "Ensure symlinks /usr/bin/niri -> /usr/local/bin/niri and /usr/bin/niri-session -> /usr/local/bin/niri-session if absent"
        return 0
    fi

    if [[ -x /usr/local/bin/niri ]]; then
        if [[ -f /usr/local/lib/systemd/user/niri.service ]] && \
           grep -q '/usr/bin/niri' /usr/local/lib/systemd/user/niri.service; then
            sed -i 's|/usr/bin/niri|/usr/local/bin/niri|g' /usr/local/lib/systemd/user/niri.service
            log_info "Updated /usr/local/lib/systemd/user/niri.service to execute /usr/local/bin/niri"
        fi
        if [[ ! -e /usr/bin/niri || -L /usr/bin/niri ]]; then
            ln -sfn /usr/local/bin/niri /usr/bin/niri
            log_info "Ensured symlink /usr/bin/niri -> /usr/local/bin/niri"
        fi
        if [[ -x /usr/local/bin/niri-session ]] && \
           [[ ! -e /usr/bin/niri-session || -L /usr/bin/niri-session ]]; then
            ln -sfn /usr/local/bin/niri-session /usr/bin/niri-session
            log_info "Ensured symlink /usr/bin/niri-session -> /usr/local/bin/niri-session"
        fi
    fi
}

configure_services_and_groups() {
    # Note: 'input' group intentionally omitted so unprivileged user apps cannot read
    # /dev/input/event* directly; seatd brokers Wayland input access securely.
    local groups=(sudo _seatd seat video render audio netdev)
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "systemctl enable --now seatd NetworkManager bluetooth udisks2"
        log_dry "Add ${TARGET_USER} to existing groups among: ${groups[*]}"
        log_dry "systemctl --global enable pipewire.socket pipewire-pulse.socket wireplumber.service obex.service"
        return 0
    fi

    if [[ -d /run/systemd/system ]]; then
        for svc in seatd NetworkManager bluetooth udisks2; do
            if systemctl list-unit-files "${svc}.service" >/dev/null 2>&1; then
                # udisks2.service is D-Bus/static on Debian; fall back cleanly to start when enable is static
                systemctl enable --now "${svc}.service" 2>/dev/null || \
                    systemctl start "${svc}.service" 2>/dev/null || \
                    log_warn "Could not enable/start ${svc}.service right now."
            fi
        done
        # Enable PipeWire user sockets and bluez-obexd obex.service globally for automatic audio & Bluetooth file transfer
        systemctl --global enable pipewire.socket pipewire-pulse.socket wireplumber.service || true
        if [[ -f /usr/lib/systemd/user/obex.service ]] || systemctl --global list-unit-files obex.service >/dev/null 2>&1; then
            systemctl --global enable obex.service 2>/dev/null || true
        fi
    fi

    if [[ "$TARGET_USER" != "root" ]] && id "$TARGET_USER" >/dev/null 2>&1; then
        for grp in "${groups[@]}"; do
            if getent group "$grp" >/dev/null 2>&1; then
                usermod -aG "$grp" "$TARGET_USER"
            fi
        done
    fi
}

install_wayland_env_and_shims() {
    log_info "Installing native Wayland environment drop-in and Phase 1 helper shims..."
    run_cmd install -D -m 0644 "$ENV_SRC" /etc/environment.d/90-juno-wayland.conf
    run_cmd install -D -m 0755 "$DETECT_SCRIPT" /usr/local/lib/juno/detect-hardware-profile.sh
    if [[ -f "$HYBRID_IGPU_SCRIPT" ]]; then
        run_cmd install -D -m 0755 "$HYBRID_IGPU_SCRIPT" /usr/local/lib/juno/configure-hybrid-igpu.sh
    fi
    if [[ -f "$PRELOAD_SCRIPT" && -f "$PRELOAD_SERVICE" ]]; then
        run_cmd install -D -m 0755 "$PRELOAD_SCRIPT" /usr/local/lib/juno/juno-ui-preload.sh
        run_cmd install -D -m 0644 "$PRELOAD_SERVICE" /etc/systemd/system/juno-ui-preload.service
        if [[ "$DRY_RUN" -eq 1 ]]; then
            log_dry "systemctl daemon-reload && systemctl enable juno-ui-preload.service (RAM-gated >= 8 GB)"
        elif [[ -d /run/systemd/system ]]; then
            systemctl daemon-reload || true
            systemctl enable juno-ui-preload.service >/dev/null 2>&1 || true
        fi
    fi

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Install /usr/local/bin/juno-terminal (launches foot; skipped if already installed)"
        log_dry "Install /usr/local/bin/juno-shell (Phase 1 stub; skipped if already installed)"
        log_dry "Install /usr/local/bin/juno-session-autostart (runtime hw detect, polkit, cliphist, swayidle lock; skipped if already installed)"
        return 0
    fi

    if [[ -e /usr/local/bin/juno-terminal ]]; then
        log_info "Preserving existing /usr/local/bin/juno-terminal"
    else
        cat > /usr/local/bin/juno-terminal <<'EOF'
#!/usr/bin/env bash
# Juno OS Phase 1 Terminal shim (replaced by Liquid Glass Terminal in Phase 3/4)
set -euo pipefail
export RUSTUP_HOME="${RUSTUP_HOME:-/opt/rustup}"
export CARGO_HOME="${CARGO_HOME:-/opt/cargo}"
export PATH="/opt/cargo/bin:${PATH}:/usr/local/sbin:/usr/sbin:/sbin"
exec foot "$@"
EOF
        chmod 0755 /usr/local/bin/juno-terminal
    fi

    if [[ -e /usr/local/bin/juno-shell ]]; then
        log_info "Preserving existing /usr/local/bin/juno-shell"
    else
        cat > /usr/local/bin/juno-shell <<'EOF'
#!/usr/bin/env bash
# Juno OS Phase 1 Shell stub (keeps niri Super_L binding valid until Phase 3/4)
set -euo pipefail
export RUSTUP_HOME="${RUSTUP_HOME:-/opt/rustup}"
export CARGO_HOME="${CARGO_HOME:-/opt/cargo}"
export PATH="/opt/cargo/bin:${PATH}:/usr/local/sbin:/usr/sbin:/sbin"
if command -v notify-send >/dev/null 2>&1; then
    notify-send "Juno OS" "Productivity Panel arrives in Phase 3 (shell-rust)." || true
else
    printf '[Juno OS] Super_L hook triggered (%s) — Productivity Panel arrives in Phase 3.\n' "$*"
fi
EOF
        chmod 0755 /usr/local/bin/juno-shell
    fi

    if [[ -e /usr/local/bin/juno-session-autostart ]]; then
        log_info "Preserving existing /usr/local/bin/juno-session-autostart"
    else
        cat > /usr/local/bin/juno-session-autostart <<'EOF'
#!/usr/bin/env bash
# Juno OS Wayland session autostart helper (portable USB HDD runtime profile + swayidle lock)
set -u
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"

# 1. Dynamically detect current host hardware into $XDG_RUNTIME_DIR/juno/ on every boot
# so moving the portable USB 3.0+ HDD between VirtualBox, HP Victus RTX 4050, and 4 GB Celeron
# always picks the right profile automatically without root writes to /etc/juno/.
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

# 1b. Export profile-aware GTK4 renderer vars to systemd --user & D-Bus activation bus
# so Nautilus (Home) and xdg-desktop-portal-gtk render visibly on VirtualBox (Cairo software)
# while staying hardware-accelerated (ngl, zero LIBGL_ALWAYS_SOFTWARE) on Victus & Celeron.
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

# 2. Clipboard history watcher (Phase 1+)
if command -v wl-paste >/dev/null 2>&1 && command -v cliphist >/dev/null 2>&1; then
    wl-paste --watch cliphist store >/dev/null 2>&1 &
fi

# 3. Polkit authentication agent (first installed path)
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

# 4. Idle & suspend lock watcher (locks via juno-lock --lock on idle and before-sleep)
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
    fi
}

install_niri_config() {
    local dst="${TARGET_HOME}/.config/niri/config.kdl"
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "install -D -m 0644 ${NIRI_SRC} ${dst} (skip if customized unless --force-niri-config)"
        return 0
    fi

    if [[ -f "$dst" && "$FORCE_NIRI_CONFIG" -eq 0 ]]; then
        log_info "${dst} already exists; preserving user config (pass --force-niri-config to replace)."
        return 0
    fi

    install -D -m 0644 "$NIRI_SRC" "$dst"
    if [[ -f "$HYBRID_IGPU_SCRIPT" ]]; then
        bash "$HYBRID_IGPU_SCRIPT" --niri-config "$dst" || true
    fi
    if [[ "$TARGET_USER" != "root" ]]; then
        chown -R "${TARGET_USER}:${TARGET_GROUP}" "${TARGET_HOME}/.config/niri"
    fi
    log_info "Installed niri config: ${dst}"
}

ensure_tty1_niri_autostart() {
    local target_file="$1"
    local owner_spec="${2:-}"
    local marker_begin="# >>> juno-tty1-niri-session >>>"

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Ensure idempotent tty1 niri-session autostart block in ${target_file}"
        return 0
    fi

    mkdir -p "$(dirname "$target_file")"
    if [[ -f "$target_file" ]] && grep -Fq "$marker_begin" "$target_file" 2>/dev/null; then
        if grep -Fq "JUNO_NIRI_STARTING" "$target_file" 2>/dev/null && grep -Fq "configure-hybrid-igpu.sh" "$target_file" 2>/dev/null; then
            log_info "tty1 niri-session autostart (loop-guarded + hybrid-iGPU check) already present in ${target_file}"
            return 0
        fi
        # Upgrade legacy block in-place so niri-session's internal `bash -l` never loops and hybrid iGPU pin updates pre-launch
        local tmp_prof="${target_file}.juno.tmp"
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
        ' "$target_file" > "$tmp_prof" && mv "$tmp_prof" "$target_file"
        if [[ -n "$owner_spec" ]]; then
            chown "$owner_spec" "$target_file" 2>/dev/null || true
        fi
        log_info "Upgraded tty1 niri-session autostart block with loop guard + hybrid-iGPU hook in ${target_file}"
        return 0
    fi

    if [[ ! -f "$target_file" ]]; then
        cat > "$target_file" <<'EOF'
# Juno OS login shell profile (preserves Debian ~/.profile PATH & ~/.bashrc)
if [ -f "$HOME/.profile" ]; then
    . "$HOME/.profile"
fi
EOF
    fi

    cat >> "$target_file" <<'EOF'

# >>> juno-tty1-niri-session >>>
# Auto-start niri Wayland session strictly on local tty1 (never over SSH, tty2+, or nested niri-session bash -l)
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -z "${JUNO_NIRI_STARTING:-}" ] && [ "$(tty 2>/dev/null)" = "/dev/tty1" ]; then
    export JUNO_NIRI_STARTING=1
    [ -x /usr/local/lib/juno/configure-hybrid-igpu.sh ] && /usr/local/lib/juno/configure-hybrid-igpu.sh --niri-config "$HOME/.config/niri/config.kdl" >/dev/null 2>&1 || true
    exec niri-session
fi
# <<< juno-tty1-niri-session <<<
EOF

    if [[ -n "$owner_spec" ]]; then
        chown "$owner_spec" "$target_file" 2>/dev/null || true
    fi
    log_info "Added tty1 niri-session autostart block to ${target_file}"
}

configure_windows_safe_clock() {
    local desired_tz="${TIMEZONE_ARG:-$DEFAULT_TIMEZONE}"
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "timedatectl set-local-rtc 1 --adjust-system-clock"
        log_dry "systemctl enable --now systemd-timesyncd.service (if installed) && timedatectl set-ntp true"
        log_dry "If system timezone is UTC/Etc/UTC, timedatectl set-timezone ${desired_tz} (preserving non-UTC local timezones)"
        return 0
    fi

    if [[ "$(id -u)" -ne 0 ]] || ! command -v timedatectl >/dev/null 2>&1 || [[ ! -d /run/systemd/system ]]; then
        log_warn "Skipping clock/NTP configuration (requires root + active systemd timedatectl)."
        return 0
    fi

    timedatectl set-local-rtc 1 --adjust-system-clock || log_warn "Could not set hardware RTC to local time."

    if systemctl list-unit-files systemd-timesyncd.service >/dev/null 2>&1; then
        systemctl enable --now systemd-timesyncd.service || log_warn "Could not enable systemd-timesyncd.service."
    fi
    timedatectl set-ntp true || log_warn "Could not enable automatic NTP time sync."

    local cur_tz
    cur_tz="$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || true)"
    cur_tz="${cur_tz//[[:space:]]/}"
    if [[ -z "$cur_tz" || "$cur_tz" == "UTC" || "$cur_tz" == "Etc/UTC" ]]; then
        if timedatectl set-timezone "$desired_tz" 2>/dev/null; then
            log_info "Set system timezone from '${cur_tz:-unset}' to '${desired_tz}'."
        else
            log_warn "Could not set timezone '${desired_tz}'."
        fi
    else
        log_info "Preserving already-configured local timezone: ${cur_tz}"
    fi
}

configure_default_media_mime_handlers() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Register default xdg-mime handlers for image/* (org.gnome.Loupe.desktop) and video/* (io.github.celluloid_player.Celluloid.desktop / mpv.desktop)"
        return 0
    fi

    local img_desktop="org.gnome.Loupe.desktop"
    local vid_desktop="io.github.celluloid_player.Celluloid.desktop"
    if [[ ! -f "/usr/share/applications/${vid_desktop}" && -f "/usr/share/applications/mpv.desktop" ]]; then
        vid_desktop="mpv.desktop"
    fi

    local image_mimes=(
        image/png
        image/jpeg
        image/webp
        image/gif
        image/bmp
        image/svg+xml
        image/tiff
        image/avif
    )
    local video_mimes=(
        video/mp4
        video/webm
        video/x-matroska
        video/quicktime
        video/x-msvideo
        video/ogg
        video/mpeg
    )

    local user_mimeapps="${TARGET_HOME}/.config/mimeapps.list"
    mkdir -p "${TARGET_HOME}/.config"
    /usr/bin/python3 - "$user_mimeapps" "$img_desktop" "$vid_desktop" "${image_mimes[*]}" "${video_mimes[*]}" <<'PY' 2>/dev/null || true
import configparser
import sys
from pathlib import Path

path = Path(sys.argv[1])
img_app, vid_app = sys.argv[2], sys.argv[3]
img_mimes = sys.argv[4].split()
vid_mimes = sys.argv[5].split()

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
for m in img_mimes:
    sec.setdefault(m, img_app)
for m in vid_mimes:
    sec.setdefault(m, vid_app)
with path.open("w", encoding="utf-8") as fh:
    cp.write(fh, space_around_delimiters=False)
PY

    if [[ "$TARGET_USER" != "root" ]]; then
        chown "${TARGET_USER}:${TARGET_GROUP}" "$user_mimeapps" 2>/dev/null || true
    fi

    if command -v xdg-mime >/dev/null 2>&1; then
        for m in "${image_mimes[@]}"; do
            if [[ "$TARGET_USER" != "root" ]]; then
                su -s /bin/bash "$TARGET_USER" -c "xdg-mime default '${img_desktop}' '${m}'" >/dev/null 2>&1 || true
            else
                xdg-mime default "$img_desktop" "$m" >/dev/null 2>&1 || true
            fi
        done
        for m in "${video_mimes[@]}"; do
            if [[ "$TARGET_USER" != "root" ]]; then
                su -s /bin/bash "$TARGET_USER" -c "xdg-mime default '${vid_desktop}' '${m}'" >/dev/null 2>&1 || true
            else
                xdg-mime default "$vid_desktop" "$m" >/dev/null 2>&1 || true
            fi
        done
    fi
    log_info "Registered default xdg-mime handlers (${img_desktop} for image/*, ${vid_desktop} for video/*)"
}

configure_package_installer_mime_handler() {
    local pkg_desktop="juno-pkg-install.desktop"
    local pkg_mimes=(
        application/vnd.debian.binary-package
        application/x-deb
        application/vnd.flatpak.ref
    )

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Install ${PKG_INSTALL_DESKTOP_SRC} -> /usr/local/share/applications/${pkg_desktop}"
        log_dry "Install /usr/local/bin/juno-pkg-install (if juno-shell-ui/host/juno_pkg_install.py is present)"
        log_dry "Register xdg-mime default ${pkg_desktop} for ${pkg_mimes[*]} and update ~/.config/mimeapps.list"
        return 0
    fi

    local repo_root
    repo_root="$(cd "${OS_BASE_DIR}/.." && pwd)"
    local pkg_host_py="${repo_root}/juno-shell-ui/host/juno_pkg_install.py"
    if [[ -f "$pkg_host_py" && ! -e /usr/local/bin/juno-pkg-install ]]; then
        cat > /usr/local/bin/juno-pkg-install <<EOF
#!/usr/bin/env bash
# Juno OS — Lightweight Click-to-Install Package Handler (.deb / .flatpakref)
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
exec /usr/bin/python3 -B "${pkg_host_py}" "\$@"
EOF
        chmod 0755 /usr/local/bin/juno-pkg-install
        log_info "Installed /usr/local/bin/juno-pkg-install"
    fi

    if [[ -f "$PKG_INSTALL_DESKTOP_SRC" ]]; then
        install -D -m 0644 "$PKG_INSTALL_DESKTOP_SRC" "/usr/local/share/applications/${pkg_desktop}"
        if command -v update-desktop-database >/dev/null 2>&1; then
            update-desktop-database /usr/local/share/applications >/dev/null 2>&1 || true
        fi
        log_info "Installed /usr/local/share/applications/${pkg_desktop}"
    fi

    local user_mimeapps="${TARGET_HOME}/.config/mimeapps.list"
    mkdir -p "${TARGET_HOME}/.config"
    /usr/bin/python3 - "$user_mimeapps" "$pkg_desktop" "${pkg_mimes[*]}" <<'PY' 2>/dev/null || true
import configparser
import sys
from pathlib import Path

path = Path(sys.argv[1])
pkg_app = sys.argv[2]
pkg_mimes = sys.argv[3].split()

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
for m in pkg_mimes:
    sec[m] = pkg_app
with path.open("w", encoding="utf-8") as fh:
    cp.write(fh, space_around_delimiters=False)
PY

    if [[ "$TARGET_USER" != "root" ]]; then
        chown "${TARGET_USER}:${TARGET_GROUP}" "$user_mimeapps" 2>/dev/null || true
    fi

    if command -v xdg-mime >/dev/null 2>&1; then
        for m in "${pkg_mimes[@]}"; do
            if [[ "$TARGET_USER" != "root" ]]; then
                su -s /bin/bash "$TARGET_USER" -c "xdg-mime default '${pkg_desktop}' '${m}'" >/dev/null 2>&1 || true
            else
                xdg-mime default "$pkg_desktop" "$m" >/dev/null 2>&1 || true
            fi
        done
    fi
    log_info "Registered default xdg-mime handler (${pkg_desktop} for .deb and .flatpakref)"
}

# Execute provisioning steps
install_apt_packages
install_nvidia_proprietary
install_niri
ensure_niri_service_paths
configure_services_and_groups
install_wayland_env_and_shims
install_niri_config
configure_default_media_mime_handlers
configure_package_installer_mime_handler
ensure_tty1_niri_autostart "${TARGET_HOME}/.bash_profile" "$([[ "$TARGET_USER" != "root" ]] && printf '%s:%s' "$TARGET_USER" "$TARGET_GROUP" || true)"
ensure_tty1_niri_autostart "/etc/skel/.bash_profile"
configure_windows_safe_clock

# Detect hardware profile (Victus Full vs Celeron Compact vs VirtualBox)
log_info "Detecting hardware profile..."
DETECT_ARGS=()
[[ "$DRY_RUN" -eq 1 ]] && DETECT_ARGS+=(--dry-run)
[[ -n "$FORCE_PROFILE" ]] && DETECT_ARGS+=(--force-profile "$FORCE_PROFILE")
bash "$DETECT_SCRIPT" "${DETECT_ARGS[@]}" >/dev/null

if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "Sync /etc/juno/hardware-profile.{toml,env} -> ${TARGET_HOME}/.config/juno/"
elif [[ -f /etc/juno/hardware-profile.toml ]]; then
    install -D -m 0644 /etc/juno/hardware-profile.toml "${TARGET_HOME}/.config/juno/hardware-profile.toml"
    install -D -m 0644 /etc/juno/hardware-profile.env "${TARGET_HOME}/.config/juno/hardware-profile.env"
    if [[ "$TARGET_USER" != "root" ]]; then
        chown -R "${TARGET_USER}:${TARGET_GROUP}" "${TARGET_HOME}/.config/juno"
    fi
fi

# Storage, Windows SSD isolation, zram + vm.swappiness=10, Timeshift rsync, fstab helper
STORAGE_ARGS=()
[[ "$DRY_RUN" -eq 1 ]] && STORAGE_ARGS+=(--dry-run)
[[ "$APPLY_FSTAB" -eq 1 ]] && STORAGE_ARGS+=(--apply-fstab)
bash "$STORAGE_SCRIPT" "${STORAGE_ARGS[@]}"

# XDG user directories + ~/Juno/{Word,Slides,Gallery}
USER_DIR_ARGS=(--target-user "$TARGET_USER")
[[ "$DRY_RUN" -eq 1 ]] && USER_DIR_ARGS+=(--dry-run)
bash "$USER_DIRS_SCRIPT" "${USER_DIR_ARGS[@]}"

# UFW firewall (default deny incoming, Tailscale allowed)
UFW_ARGS=()
[[ "$DRY_RUN" -eq 1 ]] && UFW_ARGS+=(--dry-run)
[[ "$ALLOW_SSH" -eq 1 ]] && UFW_ARGS+=(--allow-ssh)
bash "$UFW_SCRIPT" "${UFW_ARGS[@]}"

# Zen Browser default native Wayland browser setup
ZEN_ARGS=(--target-user "$TARGET_USER" --prefer "$PREFER_BROWSER")
[[ "$DRY_RUN" -eq 1 ]] && ZEN_ARGS+=(--dry-run)
bash "$ZEN_SCRIPT" "${ZEN_ARGS[@]}"

log_info "=== Phase 1 provisioning complete ==="
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "No changes were written. Run on Debian 13.8 VM with: sudo bash os-base/scripts/provision-base.sh"
else
    log_info "Next steps:"
    log_info "  1. Reboot (recommended so seatd, zram, sysctl, udev, and group memberships apply)."
    log_info "  2. Log in on TTY1 with your on-device passphrase and run: niri-session"
    log_info "  3. Inside niri (Mod+Return), run: bash os-base/scripts/verify-phase1.sh"
    log_info "  4. Press Mod+B to launch Zen Browser and check about:support -> Window Protocol = wayland"
fi
