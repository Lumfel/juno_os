#!/usr/bin/env bash
# Juno OS 1.0 — Phase 1 Non-Destructive Verification Script
# Checks Wayland/niri, seatd, PipeWire, BlueZ, NetworkManager, wlsunset, ufw,
# zram + vm.swappiness=10, Timeshift rsync, udev Windows SSD isolation, fstab,
# ~/Juno/{Word,Slides,Gallery}, Zen Browser Wayland default, and hardware profile.
# Zero hardcoded passwords or credentials.

set -euo pipefail
export PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

DRY_RUN=0
TARGET_USER=""
PASS_COUNT=0
WARN_COUNT=0
FAIL_COUNT=0

log_pass() { PASS_COUNT=$((PASS_COUNT + 1)); printf '[PASS] %s\n' "$*"; }
log_warn() { WARN_COUNT=$((WARN_COUNT + 1)); printf '[WARN] %s\n' "$*"; }
log_fail() { FAIL_COUNT=$((FAIL_COUNT + 1)); printf '[FAIL] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] Would check: %s\n' "$*"; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: verify-phase1.sh [OPTIONS]

Options:
  --dry-run             List verification checks without inspecting live system state
  --target-user <user>  User account whose home/config paths will be checked
  --help                Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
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

if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "niri binary, ~/.config/niri/config.kdl (Super_L, MOZ_ENABLE_WAYLAND), niri validate, active Wayland session"
    log_dry "seatd, NetworkManager, bluetooth, ufw (active + tailscale0/41641), PipeWire/WirePlumber, xdg-desktop-portal, wlsunset"
    log_dry "/etc/environment.d/90-juno-wayland.conf contains MOZ_ENABLE_WAYLAND=1"
    log_dry "zram0 active and sysctl -n vm.swappiness == 10"
    log_dry "timeshift installed and /etc/timeshift/timeshift.json has btrfs_mode == false"
    log_dry "/etc/udev/rules.d/99-juno-hide-windows-drives.rules has UDISKS_IGNORE=\"1\" and ID_BUS==\"usb\" skip"
    log_dry "/etc/fstab audit via setup-fstab-usb-hdd.sh --audit-only"
    log_dry "~/Downloads, ~/Documents, ~/Juno/Word, ~/Juno/Slides, ~/Juno/Gallery exist"
    log_dry "Zen Browser installed (Flatpak app.zen_browser.zen / tarball / AppImage) + /usr/local/bin/juno-browser + default browser/MIME"
    log_dry "Hardware profile present at /etc/juno/hardware-profile.toml or ${TARGET_HOME}/.config/juno/hardware-profile.toml"
    exit 0
fi

printf '=== Juno OS Phase 1 Verification (user: %s) ===\n' "$TARGET_USER"

# 1. niri & Wayland session
if command -v niri >/dev/null 2>&1; then
    log_pass "niri binary installed ($(command -v niri))"
else
    log_fail "niri binary not found in PATH"
fi

NIRI_CFG="${TARGET_HOME}/.config/niri/config.kdl"
if [[ -f "$NIRI_CFG" ]]; then
    if grep -q 'Super_L' "$NIRI_CFG" && grep -q 'MOZ_ENABLE_WAYLAND' "$NIRI_CFG"; then
        log_pass "niri config present with Super_L binding and MOZ_ENABLE_WAYLAND (${NIRI_CFG})"
    else
        log_fail "niri config missing Super_L or MOZ_ENABLE_WAYLAND (${NIRI_CFG})"
    fi
    if command -v niri >/dev/null 2>&1; then
        if niri validate -c "$NIRI_CFG" >/dev/null 2>&1; then
            log_pass "niri validate passed for ${NIRI_CFG}"
        else
            log_fail "niri validate failed for ${NIRI_CFG}"
        fi
    fi
else
    log_fail "niri config missing: ${NIRI_CFG}"
fi

if [[ "${XDG_SESSION_TYPE:-}" == "wayland" || -n "${WAYLAND_DISPLAY:-}" ]]; then
    log_pass "Active Wayland session detected (DISPLAY=${WAYLAND_DISPLAY:-set})"
else
    log_warn "Not inside an active Wayland session yet (run 'niri-session' from TTY1 to verify live)."
fi

# 2. Wayland environment drop-in
if [[ -f /etc/environment.d/90-juno-wayland.conf ]] && \
   grep -q '^MOZ_ENABLE_WAYLAND=1$' /etc/environment.d/90-juno-wayland.conf; then
    log_pass "/etc/environment.d/90-juno-wayland.conf configured"
else
    log_fail "Missing or incomplete /etc/environment.d/90-juno-wayland.conf"
fi

# 3. Core system services & tools
for svc in seatd NetworkManager bluetooth; do
    if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet "${svc}.service"; then
        log_pass "Service active: ${svc}.service"
    else
        log_warn "Service not active: ${svc}.service"
    fi
done

for bin in pipewire wireplumber wpctl wlsunset grim slurp flatpak; do
    if command -v "$bin" >/dev/null 2>&1; then
        log_pass "Tool installed: ${bin}"
    else
        log_fail "Tool missing: ${bin}"
    fi
done

if dpkg -s xdg-desktop-portal >/dev/null 2>&1; then
    log_pass "xdg-desktop-portal package installed"
else
    log_fail "xdg-desktop-portal package missing"
fi

# 4. UFW firewall
if command -v ufw >/dev/null 2>&1; then
    if [[ "$(id -u)" -eq 0 ]]; then
        if ufw status | grep -qi 'Status: active'; then
            log_pass "ufw firewall active"
        else
            log_fail "ufw firewall is not active"
        fi
        if ufw status | grep -qiE 'tailscale0|41641'; then
            log_pass "ufw Tailscale allowance present"
        else
            log_fail "ufw missing Tailscale rule (tailscale0 / 41641/udp)"
        fi
    else
        log_warn "Skipping live ufw status check (run with sudo to verify active rules)"
    fi
else
    log_fail "ufw command not found"
fi

# 5. zram & vm.swappiness=10
if [[ -f /etc/systemd/zram-generator.conf ]] && grep -q 'zstd' /etc/systemd/zram-generator.conf; then
    log_pass "/etc/systemd/zram-generator.conf configured with zstd"
else
    log_fail "Missing or invalid /etc/systemd/zram-generator.conf"
fi

if grep -q 'zram' /proc/swaps 2>/dev/null || (command -v zramctl >/dev/null 2>&1 && zramctl --noheadings 2>/dev/null | grep -q '.'); then
    log_pass "zram swap device active"
else
    log_warn "zram swap device not active yet (reboot after installing systemd-zram-generator)"
fi

if command -v sysctl >/dev/null 2>&1; then
    SWAPPINESS="$(sysctl -n vm.swappiness 2>/dev/null || true)"
    if [[ "$SWAPPINESS" == "10" ]]; then
        log_pass "vm.swappiness == 10"
    else
        log_fail "Expected vm.swappiness == 10, got '${SWAPPINESS}'"
    fi
fi

# 6. Timeshift rsync mode
if command -v timeshift >/dev/null 2>&1; then
    log_pass "timeshift binary installed"
else
    log_fail "timeshift binary missing"
fi
if [[ -f /etc/timeshift/timeshift.json ]] && \
   grep -q '"btrfs_mode"[[:space:]]*:[[:space:]]*"false"' /etc/timeshift/timeshift.json; then
    log_pass "/etc/timeshift/timeshift.json configured in rsync mode (btrfs_mode=false)"
else
    log_fail "Missing or non-rsync /etc/timeshift/timeshift.json"
fi

# 7. udev Windows SSD isolation & fstab audit
UDEV_RULE="/etc/udev/rules.d/99-juno-hide-windows-drives.rules"
if [[ -f "$UDEV_RULE" ]] && \
   grep -q 'ENV{UDISKS_IGNORE}="1"' "$UDEV_RULE" && \
   grep -q 'ENV{ID_BUS}=="usb"' "$UDEV_RULE"; then
    log_pass "udev Windows SSD isolation rule installed with USB skip"
else
    log_fail "Missing or incomplete ${UDEV_RULE}"
fi

if [[ -f "${SCRIPT_DIR}/setup-fstab-usb-hdd.sh" ]]; then
    if bash "${SCRIPT_DIR}/setup-fstab-usb-hdd.sh" --audit-only >/dev/null 2>&1; then
        log_pass "/etc/fstab audit passed (zero NTFS, zero HDD swap, ext4 noatime)"
    else
        log_warn "/etc/fstab audit flagged items (run setup-fstab-usb-hdd.sh --audit-only for details)"
    fi
fi

# 8. XDG & ~/Juno directories
for d in \
    "${TARGET_HOME}/Downloads" \
    "${TARGET_HOME}/Documents" \
    "${TARGET_HOME}/Juno/Word" \
    "${TARGET_HOME}/Juno/Slides" \
    "${TARGET_HOME}/Juno/Gallery"; do
    if [[ -d "$d" ]]; then
        log_pass "Directory exists: ${d}"
    else
        log_fail "Directory missing: ${d}"
    fi
done

# 9. Zen Browser native Wayland default
ZEN_FOUND=0
if command -v flatpak >/dev/null 2>&1 && flatpak info app.zen_browser.zen >/dev/null 2>&1; then
    ZEN_FOUND=1
    log_pass "Zen Browser installed via Flatpak (app.zen_browser.zen)"
elif [[ -x /opt/zen-browser/zen || -x "${TARGET_HOME}/.local/opt/zen-browser/zen" ]]; then
    ZEN_FOUND=1
    log_pass "Zen Browser installed via official Linux tarball"
elif [[ -x "${TARGET_HOME}/Applications/zen-browser.AppImage" ]]; then
    ZEN_FOUND=1
    log_pass "Zen Browser installed via AppImage"
fi
if [[ "$ZEN_FOUND" -eq 0 ]]; then
    log_fail "Zen Browser not found (Flatpak, tarball, or AppImage)"
fi

if [[ -x /usr/local/bin/juno-browser ]]; then
    log_pass "/usr/local/bin/juno-browser launcher installed"
else
    log_warn "/usr/local/bin/juno-browser not found"
fi

if [[ -f "${TARGET_HOME}/.config/mimeapps.list" ]] && \
   grep -qE 'zen_browser\.zen\.desktop|zen-browser\.desktop' "${TARGET_HOME}/.config/mimeapps.list"; then
    log_pass "Default browser MIME mappings point to Zen Browser (${TARGET_HOME}/.config/mimeapps.list)"
else
    log_warn "Zen Browser MIME mapping not found in ${TARGET_HOME}/.config/mimeapps.list"
fi

# 10. Hardware profile
if [[ -f /etc/juno/hardware-profile.toml || -f "${TARGET_HOME}/.config/juno/hardware-profile.toml" ]]; then
    PROFILE_PATH="/etc/juno/hardware-profile.toml"
    [[ -f "$PROFILE_PATH" ]] || PROFILE_PATH="${TARGET_HOME}/.config/juno/hardware-profile.toml"
    DETECTED="$(awk -F'"' '/^profile = / {print $2; exit}' "$PROFILE_PATH" 2>/dev/null || true)"
    log_pass "Hardware profile present (${PROFILE_PATH}: ${DETECTED:-unknown})"
else
    log_fail "Hardware profile TOML missing"
fi

printf '\nSummary: %d PASS, %d WARN, %d FAIL\n' "$PASS_COUNT" "$WARN_COUNT" "$FAIL_COUNT"
if [[ "$FAIL_COUNT" -gt 0 ]]; then
    exit 1
fi
exit 0
