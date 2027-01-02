#!/usr/bin/env bash
# Juno OS 1.0 — Phase 5 Top-Level Fresh-User Installer
#
# Chains the full Juno OS deployment sequence cleanly for a fresh Debian 13.8 install
# (bare-metal USB 3.0+ external HDD or VirtualBox VM with --vm):
#   1) scripts/juno-setup-user.sh
#   2) os-base/scripts/provision-base.sh
#   3) os-base/scripts/setup-user-dirs.sh
#   4) os-base/scripts/setup-storage-memory.sh
#   5) os-base/scripts/setup-fstab-usb-hdd.sh (skipped when --vm)
#   6) os-base/scripts/setup-zen-browser.sh
#   7) shell-rust/build-in-vm.sh (Rust shell build/install)
#   8) juno-bridge/setup-in-vm.sh
#   9) juno-shell-ui/setup-in-vm.sh
#  10) os-base/setup-autologin.sh <user>
#  11) Seed /etc/skel/.config/juno/ with clean default TOMLs
#  12) Copy supported media files from --wallpapers <dir> into ~<user>/Pictures/Wallpapers
#
# Guardrails:
#   - ZERO edits to vendor/juno_v2
#   - ZERO hardcoded passwords; NEVER accepts plaintext password CLI flags
#   - Supports --dry-run and --vm

set -euo pipefail
export RUSTUP_HOME="${RUSTUP_HOME:-/opt/rustup}"
export CARGO_HOME="${CARGO_HOME:-/opt/cargo}"
export PATH="/opt/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

USERNAME_REGEX='^[a-z_][a-z0-9_-]{0,31}$'
TIMEZONE_REGEX='^[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*$'

TARGET_USER=""
DISPLAY_NAME=""
DISPLAY_NAME_SET=0
TIMEZONE="Asia/Manila"
WALLPAPERS_DIR=""
ROOT_PREFIX=""
WALLPAPERS_ONLY=0
VM_MODE=0
WITH_NVIDIA=0
WITH_GAMING=0
SKIP_PASSWD=0
DRY_RUN=0

log_info() { printf '[INFO] %s\n' "$*"; }
log_step() { printf '\n[STEP %s] %s\n' "$1" "$2"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: sudo bash scripts/install-juno-os.sh [OPTIONS]

Full fresh-user installer for Juno OS 1.0 on Debian 13.8 ("Trixie").

Options:
  --user <name>           Target non-root POSIX username (default: $SUDO_USER or current non-root user)
  --display-name <name>   Full display name for GECOS and ~/.config/juno/profile.toml
  --timezone <tz>         System timezone (default: Asia/Manila)
  --wallpapers <dir>      Optional directory of photos/videos to copy into ~<user>/Pictures/Wallpapers
  --vm                    VirtualBox / VM mode (skips physical USB HDD fstab tweaks)
  --with-nvidia           Install proprietary NVIDIA driver stack (nvidia-kernel-dkms, nvidia-driver, nvidia-smi)
  --with-gaming           Opt-in gaming & dev pack (i386 multiarch, gamemode, mangohud, xwayland-satellite, Steam, Heroic, VS Code)
  --skip-passwd           Skip interactive `passwd <user>` inside juno-setup-user.sh (existing users only)
  --root <dir>            Optional filesystem root prefix for sandboxed wallpaper import
  --import-wallpapers-only  Run only Step 12 wallpaper import into ~<user>/Pictures/Wallpapers
  --dry-run               Simulate the entire 12-step install without modifying the system
  -h, --help              Show this help message

Security:
  Plaintext password CLI flags are forbidden. Passwords are set interactively via `passwd`.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --user)
            [[ $# -lt 2 ]] && { log_err "--user requires a username"; exit 2; }
            TARGET_USER="$2"
            shift 2
            ;;
        --display-name)
            [[ $# -lt 2 ]] && { log_err "--display-name requires a value"; exit 2; }
            DISPLAY_NAME="$2"
            DISPLAY_NAME_SET=1
            shift 2
            ;;
        --timezone)
            [[ $# -lt 2 ]] && { log_err "--timezone requires a timezone"; exit 2; }
            TIMEZONE="$2"
            shift 2
            ;;
        --wallpapers)
            [[ $# -lt 2 ]] && { log_err "--wallpapers requires a directory path"; exit 2; }
            WALLPAPERS_DIR="$2"
            shift 2
            ;;
        --vm)
            VM_MODE=1
            shift
            ;;
        --with-nvidia)
            WITH_NVIDIA=1
            shift
            ;;
        --with-gaming)
            WITH_GAMING=1
            shift
            ;;
        --skip-passwd)
            SKIP_PASSWD=1
            shift
            ;;
        --root)
            [[ $# -lt 2 ]] && { log_err "--root requires a directory path"; exit 2; }
            [[ ! -d "$2" ]] && { log_err "--root directory does not exist: $2"; exit 2; }
            ROOT_PREFIX="${2%/}"
            shift 2
            ;;
        --import-wallpapers-only)
            WALLPAPERS_ONLY=1
            shift
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --password|--passwd|-p|--pass)
            log_err "Refusing plaintext password CLI flag '$1'. Use interactive 'passwd' instead."
            exit 2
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

resolve_target_user() {
    if [[ -n "$TARGET_USER" ]]; then
        printf '%s\n' "$TARGET_USER"
    elif [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
        printf '%s\n' "$SUDO_USER"
    elif [[ -n "${USER:-}" && "${USER}" != "root" ]]; then
        printf '%s\n' "$USER"
    else
        printf '%s\n' ""
    fi
}

resolve_user_home() {
    local user="$1"
    local home=""
    if [[ -n "$ROOT_PREFIX" ]]; then
        printf '%s/home/%s\n' "$ROOT_PREFIX" "$user"
        return 0
    fi
    if command -v getent >/dev/null 2>&1; then
        home="$(getent passwd "$user" 2>/dev/null | cut -d: -f6 || true)"
    fi
    if [[ -z "$home" ]]; then
        if [[ "$user" == "${USER:-}" && -n "${HOME:-}" ]]; then
            home="${HOME}"
        else
            home="/home/${user}"
        fi
    fi
    printf '%s\n' "$home"
}

import_wallpapers_dir() {
    local src_dir="$1"
    local dst_dir="$2"
    local target_user="$3"

    if [[ -z "$src_dir" ]]; then
        log_info "No --wallpapers directory specified; skipping custom wallpaper copy."
        return 0
    fi
    if [[ ! -d "$src_dir" ]]; then
        if [[ "$DRY_RUN" -eq 1 ]]; then
            log_dry "Wallpaper source '${src_dir}' not found locally; would copy supported media (.png .jpg .jpeg .webp .gif .avif .mp4 .webm) -> ${dst_dir}"
            return 0
        fi
        log_err "Wallpaper directory does not exist: ${src_dir}"
        return 1
    fi
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "mkdir -p ${dst_dir}"
        log_dry "Copy supported media (.png .jpg .jpeg .webp .gif .avif .mp4 .webm) from ${src_dir} -> ${dst_dir}"
        log_dry "chown -R ${target_user}:${target_user} ${dst_dir}"
        return 0
    fi

    mkdir -p "$dst_dir"
    local find_root="$src_dir"
    [[ "$find_root" == -* ]] && find_root="./${find_root}"

    local src_real dst_real
    src_real="$(cd "$src_dir" && pwd -P)"
    dst_real="$(cd "$dst_dir" && pwd -P)"

    local copied=0
    local media_file base
    while IFS= read -r -d '' media_file; do
        base="$(basename -- "$media_file")"
        if [[ "$src_real" == "$dst_real" && "$(dirname -- "$media_file")" == "$src_dir" ]]; then
            copied=$((copied + 1))
            continue
        fi
        install -m 0644 -- "$media_file" "${dst_dir}/${base}"
        copied=$((copied + 1))
    done < <(
        find "$find_root" -maxdepth 2 -type f \( \
            -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' -o \
            -iname '*.webp' -o -iname '*.gif' -o -iname '*.avif' -o \
            -iname '*.mp4' -o -iname '*.webm' \
        \) -print0
    )

    if [[ -z "$ROOT_PREFIX" && "$(id -u)" -eq 0 ]]; then
        local target_group
        target_group="$(id -gn "$target_user" 2>/dev/null || printf '%s' "$target_user")"
        chown -R "${target_user}:${target_group}" "$(dirname -- "$dst_dir")"
    fi
    log_info "Copied ${copied} supported wallpaper file(s) into ${dst_dir}"
}

resolve_os_base_script() {
    local name="$1"
    if [[ -f "${REPO_DIR}/os-base/scripts/${name}" ]]; then
        printf '%s\n' "${REPO_DIR}/os-base/scripts/${name}"
    elif [[ -f "${REPO_DIR}/os-base/${name}" ]]; then
        printf '%s\n' "${REPO_DIR}/os-base/${name}"
    else
        log_err "Missing required os-base script: ${name}"
        exit 1
    fi
}

TARGET_USER="$(resolve_target_user)"
if [[ -z "$TARGET_USER" || ! "$TARGET_USER" =~ $USERNAME_REGEX || "$TARGET_USER" == "root" ]]; then
    log_err "A valid non-root POSIX username is required (pass --user <name>, matching ${USERNAME_REGEX})."
    exit 2
fi

if [[ -z "$TIMEZONE" || "$TIMEZONE" == *".."* || ! "$TIMEZONE" =~ $TIMEZONE_REGEX ]]; then
    log_err "Invalid timezone '${TIMEZONE}'."
    exit 2
fi

if [[ "$WALLPAPERS_ONLY" -eq 1 ]]; then
    if [[ "$DRY_RUN" -eq 0 && -z "$ROOT_PREFIX" && "$(id -u)" -ne 0 ]]; then
        log_err "--import-wallpapers-only without --root/--dry-run requires root privileges."
        exit 1
    fi
    TARGET_HOME="$(resolve_user_home "$TARGET_USER")"
    import_wallpapers_dir "$WALLPAPERS_DIR" "${TARGET_HOME}/Pictures/Wallpapers" "$TARGET_USER"
    exit 0
fi

if [[ "$DRY_RUN" -eq 0 && "$SKIP_PASSWD" -eq 1 ]]; then
    if ! id "$TARGET_USER" >/dev/null 2>&1; then
        log_err "Refusing --skip-passwd when creating brand-new user '${TARGET_USER}': --skip-passwd is only allowed for an already-existing user."
        exit 2
    fi
fi

if [[ "$DRY_RUN" -eq 0 && "$(id -u)" -ne 0 ]]; then
    log_err "install-juno-os.sh must be run as root (sudo bash scripts/install-juno-os.sh ...) or pass --dry-run."
    exit 1
fi

SETUP_USER_SCRIPT="${REPO_DIR}/scripts/juno-setup-user.sh"
PROVISION_BASE_SCRIPT="$(resolve_os_base_script provision-base.sh)"
SETUP_USER_DIRS_SCRIPT="$(resolve_os_base_script setup-user-dirs.sh)"
SETUP_STORAGE_SCRIPT="$(resolve_os_base_script setup-storage-memory.sh)"
SETUP_FSTAB_SCRIPT="$(resolve_os_base_script setup-fstab-usb-hdd.sh)"
SETUP_ZEN_SCRIPT="$(resolve_os_base_script setup-zen-browser.sh)"
RUST_BUILD_SCRIPT="${REPO_DIR}/shell-rust/build-in-vm.sh"
BRIDGE_SETUP_SCRIPT="${REPO_DIR}/juno-bridge/setup-in-vm.sh"
SHELL_UI_SETUP_SCRIPT="${REPO_DIR}/juno-shell-ui/setup-in-vm.sh"
AUTOLOGIN_SCRIPT="$(resolve_os_base_script setup-autologin.sh)"

for req in \
    "$SETUP_USER_SCRIPT" \
    "$PROVISION_BASE_SCRIPT" \
    "$SETUP_USER_DIRS_SCRIPT" \
    "$SETUP_STORAGE_SCRIPT" \
    "$SETUP_FSTAB_SCRIPT" \
    "$SETUP_ZEN_SCRIPT" \
    "$RUST_BUILD_SCRIPT" \
    "$BRIDGE_SETUP_SCRIPT" \
    "$SHELL_UI_SETUP_SCRIPT" \
    "$AUTOLOGIN_SCRIPT"; do
    if [[ ! -f "$req" ]]; then
        log_err "Missing required installer component: ${req}"
        exit 1
    fi
done

log_info "=== Juno OS 1.0 Fresh-User Installer ==="
log_info "Repo:        ${REPO_DIR}"
log_info "Target User: ${TARGET_USER}"
log_info "Timezone:    ${TIMEZONE}"
log_info "Mode:        $([[ "$VM_MODE" -eq 1 ]] && printf 'VM (--vm: skips physical USB HDD fstab tweaks)' || printf 'Bare-Metal USB 3.0+ External HDD')"
[[ -n "$WALLPAPERS_DIR" ]] && log_info "Wallpapers:  ${WALLPAPERS_DIR}"
[[ "$DRY_RUN" -eq 1 ]] && log_info "Dry-Run:     ENABLED (zero system modifications)"

# 1. Interactive user, display name, password & timezone setup
log_step "1/12" "scripts/juno-setup-user.sh"
STEP1_ARGS=(--user "$TARGET_USER" --timezone "$TIMEZONE")
[[ "$DISPLAY_NAME_SET" -eq 1 ]] && STEP1_ARGS+=(--display-name "$DISPLAY_NAME")
[[ "$SKIP_PASSWD" -eq 1 ]] && STEP1_ARGS+=(--skip-passwd)
[[ "$DRY_RUN" -eq 1 ]] && STEP1_ARGS+=(--dry-run)
bash "$SETUP_USER_SCRIPT" "${STEP1_ARGS[@]}"

# 2. Core Debian 13.8 + niri Wayland base provisioning
log_step "2/12" "os-base/scripts/provision-base.sh"
STEP2_ARGS=(--target-user "$TARGET_USER" --timezone "$TIMEZONE")
[[ "$VM_MODE" -eq 0 ]] && STEP2_ARGS+=(--apply-fstab)
[[ "$WITH_NVIDIA" -eq 1 ]] && STEP2_ARGS+=(--with-nvidia)
[[ "$DRY_RUN" -eq 1 ]] && STEP2_ARGS+=(--dry-run)
bash "$PROVISION_BASE_SCRIPT" "${STEP2_ARGS[@]}"
if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "usermod -aG sudo ${TARGET_USER} (guaranteed after provision-base.sh installs sudo)"
else
    if ! command -v sudo >/dev/null 2>&1 || ! getent group sudo >/dev/null 2>&1; then
        log_err "'sudo' package or 'sudo' group is missing after provision-base.sh; cannot grant sudo privileges to '${TARGET_USER}'."
        exit 1
    fi
    usermod -aG sudo "$TARGET_USER"
    log_info "Ensured '${TARGET_USER}' is a member of the 'sudo' group."
fi

# 3. XDG user directories + ~/Juno/{Word,Slides,Gallery}
log_step "3/12" "os-base/scripts/setup-user-dirs.sh"
STEP3_ARGS=(--target-user "$TARGET_USER")
[[ "$DRY_RUN" -eq 1 ]] && STEP3_ARGS+=(--dry-run)
bash "$SETUP_USER_DIRS_SCRIPT" "${STEP3_ARGS[@]}"

# 4. Storage isolation (Windows SSD udev), zram (zstd) + vm.swappiness=10, Timeshift rsync
log_step "4/12" "os-base/scripts/setup-storage-memory.sh"
STEP4_ARGS=()
[[ "$VM_MODE" -eq 0 ]] && STEP4_ARGS+=(--apply-fstab)
[[ "$DRY_RUN" -eq 1 ]] && STEP4_ARGS+=(--dry-run)
bash "$SETUP_STORAGE_SCRIPT" "${STEP4_ARGS[@]}"

# 5. Portable USB 3.0+ external HDD fstab tuning (ext4 noatime, zero NTFS/HDD swap)
if [[ "$VM_MODE" -eq 1 ]]; then
    log_step "5/12" "Skipping os-base/scripts/setup-fstab-usb-hdd.sh (--vm mode)"
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Skipped physical USB HDD fstab tweaks (--vm)"
    fi
else
    log_step "5/12" "os-base/scripts/setup-fstab-usb-hdd.sh"
    STEP5_ARGS=(--apply --strip-ntfs)
    [[ "$DRY_RUN" -eq 1 ]] && STEP5_ARGS+=(--dry-run)
    bash "$SETUP_FSTAB_SCRIPT" "${STEP5_ARGS[@]}"
fi

# 6. Default Zen Browser (Flatpak with Wayland + xdg-download overrides / fallback)
log_step "6/12" "os-base/scripts/setup-zen-browser.sh"
STEP6_ARGS=(--target-user "$TARGET_USER")
[[ "$DRY_RUN" -eq 1 ]] && STEP6_ARGS+=(--dry-run)
bash "$SETUP_ZEN_SCRIPT" "${STEP6_ARGS[@]}"

# 7. Rust shell build & install (juno-shell, juno-lock, jn, devifer)
log_step "7/12" "shell-rust/build-in-vm.sh"
STEP7_ARGS=(--target-user "$TARGET_USER")
[[ "$DRY_RUN" -eq 1 ]] && STEP7_ARGS+=(--dry-run)
bash "$RUST_BUILD_SCRIPT" "${STEP7_ARGS[@]}"

# 8. Juno v2 App Bridge (shared loopback FastAPI daemon + out-of-tree frontend + juno-app)
log_step "8/12" "juno-bridge/setup-in-vm.sh"
STEP8_ARGS=(--target-user "$TARGET_USER")
[[ "$DRY_RUN" -eq 1 ]] && STEP8_ARGS+=(--dry-run)
bash "$BRIDGE_SETUP_SCRIPT" "${STEP8_ARGS[@]}"

# 9. Phase 4 Liquid Glass Shell UI (gtk4-layer-shell + WebKitGTK 6.0 + juno-pkg-install MIME)
log_step "9/12" "juno-shell-ui/setup-in-vm.sh"
STEP9_ARGS=(--target-user "$TARGET_USER" --set-sill-default --timezone "$TIMEZONE")
[[ "$DRY_RUN" -eq 1 ]] && STEP9_ARGS+=(--dry-run)
bash "$SHELL_UI_SETUP_SCRIPT" "${STEP9_ARGS[@]}"

# 10. Silent tty1 autologin (unlocked desktop boot)
log_step "10/12" "os-base/setup-autologin.sh"
STEP10_ARGS=()
[[ "$DRY_RUN" -eq 1 ]] && STEP10_ARGS+=(--dry-run)
STEP10_ARGS+=("$TARGET_USER")
bash "$AUTOLOGIN_SCRIPT" "${STEP10_ARGS[@]}"

# 11. Seed /etc/skel/.config/juno/ with clean default TOMLs for future users
log_step "11/12" "Seed /etc/skel/.config/juno/ default TOMLs"
SKEL_JUNO_DIR="/etc/skel/.config/juno"
SKEL_SOURCES=(
    "${REPO_DIR}/shell-rust/schemas/shell.toml:shell.toml"
    "${REPO_DIR}/shell-rust/schemas/boot.toml:boot.toml"
    "${REPO_DIR}/shell-rust/schemas/commands.toml:commands.toml"
    "${REPO_DIR}/shell-rust/schemas/devifer-notes.toml:devifer-notes.toml"
    "${REPO_DIR}/juno-bridge/schemas/bridge.toml:bridge.toml"
)

if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "mkdir -p ${SKEL_JUNO_DIR}"
    for entry in "${SKEL_SOURCES[@]}"; do
        src="${entry%%:*}"
        name="${entry##*:}"
        log_dry "install -D -m 0644 ${src} ${SKEL_JUNO_DIR}/${name}"
    done
else
    mkdir -p "$SKEL_JUNO_DIR"
    for entry in "${SKEL_SOURCES[@]}"; do
        src="${entry%%:*}"
        name="${entry##*:}"
        if [[ -f "$src" ]]; then
            install -D -m 0644 "$src" "${SKEL_JUNO_DIR}/${name}"
            log_info "Seeded ${SKEL_JUNO_DIR}/${name}"
        else
            log_warn "Missing schema source for skel: ${src}"
        fi
    done
fi

# 12. Optional wallpaper import into ~<user>/Pictures/Wallpapers
log_step "12/12" "Optional Wallpapers Import"
TARGET_HOME="$(resolve_user_home "$TARGET_USER")"
WALLPAPERS_DST="${TARGET_HOME}/Pictures/Wallpapers"
import_wallpapers_dir "$WALLPAPERS_DIR" "$WALLPAPERS_DST" "$TARGET_USER"

# Optional Gaming & Dev stack (--with-gaming)
install_gaming_stack() {
    local has_nvidia="$WITH_NVIDIA"
    if [[ "$has_nvidia" -eq 0 ]] && command -v lspci >/dev/null 2>&1; then
        if lspci -nn 2>/dev/null | grep -Ei '(VGA|3D|Display)' | grep -Eqi '10de:|nvidia'; then
            has_nvidia=1
        fi
    fi

    local gaming_pkgs=(
        gamemode
        mangohud
        xwayland-satellite
        steam-installer
    )
    if [[ "$has_nvidia" -eq 1 ]]; then
        gaming_pkgs+=(nvidia-driver-libs:i386)
    fi

    log_step "OPTIONAL" "Gaming & Dev Stack (--with-gaming)"
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "dpkg --add-architecture i386 && apt-get update"
        log_dry "DEBIAN_FRONTEND=noninteractive apt-get install -y ${gaming_pkgs[*]}"
        log_dry "flatpak remote-add --system --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo"
        log_dry "flatpak install --system -y --noninteractive flathub com.heroicgameslauncher.hgl"
        log_dry "Configure Microsoft VS Code apt repo (if absent) and install: code"
        return 0
    fi

    export DEBIAN_FRONTEND=noninteractive
    dpkg --add-architecture i386
    apt-get update
    apt-get install -y "${gaming_pkgs[@]}"

    if command -v flatpak >/dev/null 2>&1; then
        flatpak remote-add --system --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
        flatpak install --system -y --noninteractive flathub com.heroicgameslauncher.hgl || \
            log_warn "Heroic Games Launcher Flatpak install failed; retry later with: flatpak install flathub com.heroicgameslauncher.hgl"
    fi

    if ! apt-cache show code >/dev/null 2>&1; then
        if ! command -v gpg >/dev/null 2>&1; then
            apt-get install -y --no-install-recommends gnupg
        fi
        mkdir -p /usr/share/keyrings /etc/apt/sources.list.d
        curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor > /usr/share/keyrings/packages.microsoft.gpg
        chmod 0644 /usr/share/keyrings/packages.microsoft.gpg
        printf 'deb [arch=amd64 signed-by=/usr/share/keyrings/packages.microsoft.gpg] https://packages.microsoft.com/repos/code stable main\n' \
            > /etc/apt/sources.list.d/vscode.list
        apt-get update
    fi
    apt-get install -y code || log_warn "VS Code (code) install failed; check apt repo connectivity."
    log_info "Installed optional gaming & dev stack."
}

if [[ "$WITH_GAMING" -eq 1 ]]; then
    install_gaming_stack
fi

log_info "=== Juno OS 1.0 Installation Sequence Complete ==="
log_info "Verify installation with: bash scripts/verify-install.sh --user ${TARGET_USER}"
