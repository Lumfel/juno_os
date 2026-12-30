#!/usr/bin/env bash
# Juno OS 1.0 — Default Native Wayland Browser Setup (Zen Browser)
# Primary: Flatpak (app.zen_browser.zen) from Flathub with Wayland overrides.
# Fallback: Official Linux x86_64 tarball or AppImage at ~/Applications/zen-browser.AppImage.
# Installs /usr/local/bin/juno-browser and wires xdg-settings + xdg-mime + mimeapps.list.
# Zero hardcoded passwords, sync tokens, or credentials.

set -euo pipefail
export PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

DRY_RUN=0
TARGET_USER=""
PREFER="flatpak"

ZEN_FLATPAK_ID="app.zen_browser.zen"
ZEN_FLATPAK_DESKTOP="app.zen_browser.zen.desktop"
ZEN_LOCAL_DESKTOP="zen-browser.desktop"
ZEN_TARBALL_URL="https://github.com/zen-browser/desktop/releases/latest/download/zen.linux-x86_64.tar.xz"
ZEN_RELEASE_API="https://api.github.com/repos/zen-browser/desktop/releases/latest"

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: setup-zen-browser.sh [OPTIONS]

Options:
  --dry-run                         Print actions without installing or modifying files
  --target-user <user>              Target user account for overrides and XDG defaults
  --prefer <flatpak|tarball|appimage>
                                    Preferred install source (default: flatpak)
  --help                            Show this help message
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
        --prefer)
            [[ $# -lt 2 ]] && { log_err "--prefer requires flatpak, tarball, or appimage"; exit 2; }
            case "$2" in
                flatpak|tarball|appimage)
                    PREFER="$2"
                    ;;
                *)
                    log_err "Invalid --prefer value: $2 (expected flatpak, tarball, or appimage)"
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

run_as_target_user() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "(as ${TARGET_USER}) $*"
        return 0
    fi
    if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
        su -s /bin/bash "$TARGET_USER" -c "$(printf '%q ' "$@")"
    else
        "$@"
    fi
}

TARGET_USER="$(resolve_target_user)"
TARGET_HOME="$(resolve_user_home "$TARGET_USER")"
TARGET_GROUP="$(id -gn "$TARGET_USER" 2>/dev/null || printf '%s' "$TARGET_USER")"
APPIMAGE_PATH="${TARGET_HOME}/Applications/zen-browser.AppImage"
INSTALLED_DESKTOP=""
INSTALLED_EXEC=""

install_flatpak_zen() {
    local fp_scope="--user"
    [[ "$(id -u)" -eq 0 ]] && fp_scope="--system"

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "flatpak remote-add ${fp_scope} --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo"
        log_dry "flatpak install ${fp_scope} -y --noninteractive flathub ${ZEN_FLATPAK_ID}"
        if [[ "$fp_scope" == "--system" ]]; then
            log_dry "flatpak override --system --socket=wayland --filesystem=xdg-download --share=network --env=MOZ_ENABLE_WAYLAND=1 --env=MOZ_DBUS_REMOTE=1 ${ZEN_FLATPAK_ID}"
        fi
        log_dry "(as ${TARGET_USER}) flatpak override --user --socket=wayland --filesystem=xdg-download --share=network --env=MOZ_ENABLE_WAYLAND=1 --env=MOZ_DBUS_REMOTE=1 ${ZEN_FLATPAK_ID}"
        INSTALLED_DESKTOP="$ZEN_FLATPAK_DESKTOP"
        return 0
    fi

    if ! command -v flatpak >/dev/null 2>&1; then
        log_warn "flatpak command not available; falling back."
        return 1
    fi

    log_info "Configuring Flathub (${fp_scope}) and installing ${ZEN_FLATPAK_ID}..."
    flatpak remote-add "$fp_scope" --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo || return 1
    if ! flatpak info "$fp_scope" "$ZEN_FLATPAK_ID" >/dev/null 2>&1; then
        flatpak install "$fp_scope" -y --noninteractive flathub "$ZEN_FLATPAK_ID" || return 1
    else
        log_info "${ZEN_FLATPAK_ID} already installed (${fp_scope})."
    fi

    if [[ "$fp_scope" == "--system" ]]; then
        flatpak override --system \
            --socket=wayland \
            --filesystem=xdg-download \
            --share=network \
            --env=MOZ_ENABLE_WAYLAND=1 \
            --env=MOZ_DBUS_REMOTE=1 \
            "$ZEN_FLATPAK_ID" || true
    fi

    # Best-effort per-user override so headless TTY/D-Bus issues never abort shim/MIME setup
    run_as_target_user flatpak override --user \
        --socket=wayland \
        --filesystem=xdg-download \
        --share=network \
        --env=MOZ_ENABLE_WAYLAND=1 \
        --env=MOZ_DBUS_REMOTE=1 \
        "$ZEN_FLATPAK_ID" || log_warn "User-level flatpak override skipped; system override active."

    INSTALLED_DESKTOP="$ZEN_FLATPAK_DESKTOP"
    return 0
}

write_local_desktop_entry() {
    local exec_target="$1"
    local desktop_dir
    if [[ "$(id -u)" -eq 0 ]]; then
        desktop_dir="/usr/local/share/applications"
    else
        desktop_dir="${TARGET_HOME}/.local/share/applications"
    fi
    local desktop_file="${desktop_dir}/${ZEN_LOCAL_DESKTOP}"

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Write ${desktop_file} (Exec=env MOZ_ENABLE_WAYLAND=1 MOZ_DBUS_REMOTE=1 ${exec_target} %u)"
        return 0
    fi

    mkdir -p "$desktop_dir"
    cat > "$desktop_file" <<EOF
[Desktop Entry]
Name=Zen Browser
Comment=Juno OS Default Native Wayland Browser
Exec=env MOZ_ENABLE_WAYLAND=1 MOZ_DBUS_REMOTE=1 ${exec_target} %u
Terminal=false
Type=Application
Categories=Network;WebBrowser;
MimeType=text/html;application/xhtml+xml;x-scheme-handler/http;x-scheme-handler/https;
StartupWMClass=zen
EOF
    chmod 0644 "$desktop_file"
    if [[ "$(id -u)" -eq 0 && "$desktop_dir" == "${TARGET_HOME}"* && "$TARGET_USER" != "root" ]]; then
        chown "${TARGET_USER}:${TARGET_GROUP}" "$desktop_file"
    fi
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$desktop_dir" >/dev/null 2>&1 || true
    fi
}

install_tarball_zen() {
    local install_dir
    if [[ "$(id -u)" -eq 0 ]]; then
        install_dir="/opt/zen-browser"
    else
        install_dir="${TARGET_HOME}/.local/opt/zen-browser"
    fi

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "curl -fL ${ZEN_TARBALL_URL} -o <tmp>/zen.linux-x86_64.tar.xz"
        log_dry "tar -xf <tmp>/zen.linux-x86_64.tar.xz --strip-components=1 -C ${install_dir}"
        INSTALLED_EXEC="${install_dir}/zen"
        INSTALLED_DESKTOP="$ZEN_LOCAL_DESKTOP"
        write_local_desktop_entry "$INSTALLED_EXEC"
        return 0
    fi

    if [[ -x "${install_dir}/zen" ]]; then
        log_info "Zen Browser tarball already present at ${install_dir}/zen"
    else
        if ! command -v curl >/dev/null 2>&1 || ! command -v tar >/dev/null 2>&1; then
            log_warn "curl or tar missing; cannot download Zen Browser tarball."
            return 1
        fi
        if ! command -v xz >/dev/null 2>&1; then
            log_warn "xz utility missing (install xz-utils); attempting tar --xz extraction anyway."
        fi
        local tmpdir archive
        tmpdir="$(mktemp -d)"
        archive="${tmpdir}/zen.linux-x86_64.tar.xz"
        log_info "Downloading official Zen Browser Linux tarball..."
        if ! curl -fL --retry 3 "$ZEN_TARBALL_URL" -o "$archive"; then
            rm -rf "$tmpdir"
            return 1
        fi
        mkdir -p "$install_dir"
        if ! tar -xf "$archive" --strip-components=1 -C "$install_dir"; then
            rm -rf "$tmpdir"
            return 1
        fi
        rm -rf "$tmpdir"
    fi

    if [[ ! -x "${install_dir}/zen" ]]; then
        log_warn "Expected executable missing at ${install_dir}/zen"
        return 1
    fi

    INSTALLED_EXEC="${install_dir}/zen"
    INSTALLED_DESKTOP="$ZEN_LOCAL_DESKTOP"
    write_local_desktop_entry "$INSTALLED_EXEC"
    return 0
}

install_appimage_zen() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Check existing ${APPIMAGE_PATH} or query ${ZEN_RELEASE_API} for x86_64 AppImage"
        INSTALLED_EXEC="$APPIMAGE_PATH"
        INSTALLED_DESKTOP="$ZEN_LOCAL_DESKTOP"
        write_local_desktop_entry "$INSTALLED_EXEC"
        return 0
    fi

    if [[ -x "$APPIMAGE_PATH" ]]; then
        log_info "Found existing Zen Browser AppImage at ${APPIMAGE_PATH}"
        INSTALLED_EXEC="$APPIMAGE_PATH"
        INSTALLED_DESKTOP="$ZEN_LOCAL_DESKTOP"
        write_local_desktop_entry "$INSTALLED_EXEC"
        return 0
    fi

    if command -v curl >/dev/null 2>&1 && command -v jq >/dev/null 2>&1; then
        local url=""
        url="$(curl -fsSL "$ZEN_RELEASE_API" 2>/dev/null | \
            jq -r '.assets[]?.browser_download_url | select(test("x86_64.*\\.AppImage$"; "i"))' | head -n 1 || true)"
        if [[ -n "$url" ]]; then
            mkdir -p "$(dirname "$APPIMAGE_PATH")"
            log_info "Downloading Zen Browser AppImage from ${url}..."
            if curl -fL --retry 3 "$url" -o "$APPIMAGE_PATH"; then
                chmod 0755 "$APPIMAGE_PATH"
                if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
                    chown "${TARGET_USER}:${TARGET_GROUP}" "$APPIMAGE_PATH"
                fi
                INSTALLED_EXEC="$APPIMAGE_PATH"
                INSTALLED_DESKTOP="$ZEN_LOCAL_DESKTOP"
                write_local_desktop_entry "$INSTALLED_EXEC"
                return 0
            fi
        fi
    fi

    log_warn "No Zen Browser AppImage found at ${APPIMAGE_PATH} or in latest GitHub release assets."
    return 1
}

install_launcher_shim() {
    local shim_path="/usr/local/bin/juno-browser"
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Install ${shim_path} (exports MOZ_ENABLE_WAYLAND=1, MOZ_DBUS_REMOTE=1; skipped if already installed)"
        return 0
    fi
    if [[ "$(id -u)" -ne 0 ]]; then
        shim_path="${TARGET_HOME}/.local/bin/juno-browser"
        mkdir -p "$(dirname "$shim_path")"
    fi
    if [[ -e "$shim_path" ]]; then
        log_info "Preserving existing launcher shim: ${shim_path}"
        return 0
    fi

    cat > "$shim_path" <<'EOF'
#!/usr/bin/env bash
# Juno OS 1.0 — Native Wayland Zen Browser Launcher
set -euo pipefail
export PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

export MOZ_ENABLE_WAYLAND=1
export MOZ_DBUS_REMOTE=1

# Sync active Juno OS theme & light/dark Gecko prefs before launching Zen Browser
if command -v juno-zen-theme-sync >/dev/null 2>&1; then
    juno-zen-theme-sync --quiet >/dev/null 2>&1 || true
fi

if command -v flatpak >/dev/null 2>&1 && flatpak info app.zen_browser.zen >/dev/null 2>&1; then
    exec flatpak run --socket=wayland --filesystem=xdg-download --share=network --env=MOZ_ENABLE_WAYLAND=1 --env=MOZ_DBUS_REMOTE=1 app.zen_browser.zen "$@"
fi
if [[ -x /opt/zen-browser/zen ]]; then
    exec /opt/zen-browser/zen "$@"
fi
if [[ -x "${HOME}/.local/opt/zen-browser/zen" ]]; then
    exec "${HOME}/.local/opt/zen-browser/zen" "$@"
fi
if [[ -x "${HOME}/Applications/zen-browser.AppImage" ]]; then
    exec "${HOME}/Applications/zen-browser.AppImage" "$@"
fi

printf 'Zen Browser not found. Run os-base/scripts/setup-zen-browser.sh\n' >&2
exit 1
EOF
    chmod 0755 "$shim_path"
    log_info "Installed launcher shim: ${shim_path}"
}

update_mimeapps_list() {
    local desktop="$1"
    local mime_dir="${TARGET_HOME}/.config"
    local mime_file="${mime_dir}/mimeapps.list"

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "Update ${mime_file} [Default Applications] for text/html, application/xhtml+xml, http, https -> ${desktop}"
        return 0
    fi

    mkdir -p "$mime_dir"
    if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
        chown "${TARGET_USER}:${TARGET_GROUP}" "$mime_dir"
    fi
    local keys=(
        "text/html"
        "application/xhtml+xml"
        "x-scheme-handler/http"
        "x-scheme-handler/https"
    )
    local tmpfile
    tmpfile="$(mktemp)"

    if [[ -f "$mime_file" ]]; then
        local in_default=0
        local saw_default=0
        while IFS= read -r line || [[ -n "$line" ]]; do
            if [[ "$line" == "[Default Applications]" ]]; then
                in_default=1
                saw_default=1
                printf '%s\n' "$line" >> "$tmpfile"
                for k in "${keys[@]}"; do
                    printf '%s=%s\n' "$k" "$desktop" >> "$tmpfile"
                done
                continue
            fi
            if [[ "$line" == \[*\] ]]; then
                in_default=0
            fi
            if [[ "$in_default" -eq 1 ]]; then
                local skip=0
                for k in "${keys[@]}"; do
                    if [[ "$line" == "${k}="* ]]; then
                        skip=1
                        break
                    fi
                done
                [[ "$skip" -eq 1 ]] && continue
            fi
            printf '%s\n' "$line" >> "$tmpfile"
        done < "$mime_file"
        if [[ "$saw_default" -eq 0 ]]; then
            printf '\n[Default Applications]\n' >> "$tmpfile"
            for k in "${keys[@]}"; do
                printf '%s=%s\n' "$k" "$desktop" >> "$tmpfile"
            done
        fi
    else
        printf '[Default Applications]\n' > "$tmpfile"
        for k in "${keys[@]}"; do
            printf '%s=%s\n' "$k" "$desktop" >> "$tmpfile"
        done
    fi

    install -m 0644 "$tmpfile" "$mime_file"
    rm -f "$tmpfile"
    if [[ "$(id -u)" -eq 0 && "$TARGET_USER" != "root" ]]; then
        chown "${TARGET_USER}:${TARGET_GROUP}" "$mime_file"
    fi
}

wire_xdg_defaults() {
    local desktop="$1"
    local mimes=(
        "text/html"
        "application/xhtml+xml"
        "x-scheme-handler/http"
        "x-scheme-handler/https"
    )

    update_mimeapps_list "$desktop"

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "(as ${TARGET_USER}) xdg-settings set default-web-browser ${desktop}"
        for m in "${mimes[@]}"; do
            log_dry "(as ${TARGET_USER}) xdg-mime default ${desktop} ${m}"
        done
        return 0
    fi

    if command -v xdg-settings >/dev/null 2>&1; then
        run_as_target_user xdg-settings set default-web-browser "$desktop" || \
            log_warn "xdg-settings deferred (expected on headless TTY before Wayland session)."
    fi
    if command -v xdg-mime >/dev/null 2>&1; then
        for m in "${mimes[@]}"; do
            run_as_target_user xdg-mime default "$desktop" "$m" || true
        done
    fi
}

log_info "Setting up Zen Browser (preference: ${PREFER}) for user '${TARGET_USER}'..."

case "$PREFER" in
    flatpak)
        if ! install_flatpak_zen; then
            log_warn "Flatpak installation failed; trying official Linux tarball fallback..."
            if ! install_tarball_zen; then
                log_warn "Tarball fallback failed; checking AppImage fallback..."
                install_appimage_zen || {
                    log_err "All Zen Browser install methods failed."
                    exit 1
                }
            fi
        fi
        ;;
    tarball)
        if ! install_tarball_zen; then
            log_warn "Tarball install failed; trying AppImage fallback..."
            if ! install_appimage_zen; then
                log_warn "AppImage fallback failed; trying Flatpak fallback..."
                install_flatpak_zen || {
                    log_err "All Zen Browser install methods failed."
                    exit 1
                }
            fi
        fi
        ;;
    appimage)
        if ! install_appimage_zen; then
            log_warn "AppImage fallback unavailable; trying official Linux tarball..."
            if ! install_tarball_zen; then
                log_warn "Tarball fallback failed; trying Flatpak..."
                install_flatpak_zen || {
                    log_err "All Zen Browser install methods failed."
                    exit 1
                }
            fi
        fi
        ;;
esac

install_launcher_shim
wire_xdg_defaults "$INSTALLED_DESKTOP"

log_info "Zen Browser setup complete (desktop: ${INSTALLED_DESKTOP}, Wayland native enforced)."
