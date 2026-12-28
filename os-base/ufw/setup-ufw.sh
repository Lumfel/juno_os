#!/usr/bin/env bash
# Juno OS 1.0 — UFW Firewall Configuration
# Default deny incoming, allow outgoing, explicitly allow Tailscale mesh traffic.
# Zero hardcoded passwords or credentials.

set -euo pipefail
export PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"

DRY_RUN=0
ALLOW_SSH=0

log_info() { printf '[INFO] %s\n' "$*"; }
log_dry()  { printf '[DRY-RUN] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERR] %s\n' "$*" >&2; }

usage() {
    cat <<'EOF'
Usage: setup-ufw.sh [OPTIONS]

Options:
  --dry-run    Print ufw commands without applying firewall changes
  --allow-ssh  Add a rate-limited SSH rule (ufw limit ssh)
  --help       Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --allow-ssh)
            ALLOW_SSH=1
            shift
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

run_ufw() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_dry "ufw $*"
        return 0
    fi
    ufw "$@"
}

if [[ "$DRY_RUN" -eq 0 ]]; then
    if ! command -v ufw >/dev/null 2>&1; then
        log_err "ufw is not installed. Install it first via apt-get install -y ufw"
        exit 1
    fi
    if [[ "$(id -u)" -ne 0 ]]; then
        log_err "setup-ufw.sh must be run as root (or pass --dry-run)"
        exit 1
    fi
fi

log_info "Configuring UFW defaults (deny incoming, allow outgoing) and Tailscale allowances..."

run_ufw default deny incoming
run_ufw default allow outgoing
run_ufw allow in on tailscale0 comment 'Tailscale mesh'
run_ufw allow 41641/udp comment 'Tailscale WireGuard'

if [[ "$ALLOW_SSH" -eq 1 ]]; then
    run_ufw limit ssh comment 'Optional SSH access'
fi

run_ufw --force enable

if [[ "$DRY_RUN" -eq 1 ]]; then
    log_dry "ufw status verbose"
else
    ufw status verbose
fi

log_info "UFW firewall configuration complete."
