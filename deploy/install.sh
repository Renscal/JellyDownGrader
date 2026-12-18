#!/usr/bin/env bash
# Installs the JellyDownGrader worker on Debian as a systemd service.
#
# Run as root from a checkout of the repository:
#   sudo JDG_LIBRARY_SHARE=/mnt/jellyfin-media JDG_API_HOST=192.168.1.20 ./deploy/install.sh
#
# Safe to re-run: existing config and state are kept; code and the unit are refreshed.
#
# Environment (all optional):
#   JDG_LIBRARY_SHARE  mount point of the Jellyfin library          [/mnt/jellyfin-media]
#   JDG_API_HOST       address the plugin API binds to              [127.0.0.1]
#   JDG_API_PORT       port of the plugin API                       [8787]
#   JDG_SUBTITLES      1 to install faster-whisper and enable subs  [1]
#   JDG_NO_START       1 to install and enable but not start        [0]
#
# Test hooks (used to exercise the script without root):
#   JDG_ROOT, JDG_ETC, JDG_STATE, JDG_CACHE, JDG_UNIT_DIR  override install paths
#   JDG_SKIP_SYSTEM=1  skip apt, the user, ownership and systemctl

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="${JDG_ROOT:-/opt/jdg}"
ETC="${JDG_ETC:-/etc/jdg}"
STATE="${JDG_STATE:-/var/lib/jdg}"
CACHE="${JDG_CACHE:-/var/cache/jdg}"
UNIT_DIR="${JDG_UNIT_DIR:-/etc/systemd/system}"
SHARE="${JDG_LIBRARY_SHARE:-/mnt/jellyfin-media}"
API_HOST="${JDG_API_HOST:-127.0.0.1}"
API_PORT="${JDG_API_PORT:-8787}"
SUBTITLES="${JDG_SUBTITLES:-1}"
NO_START="${JDG_NO_START:-0}"
SKIP_SYSTEM="${JDG_SKIP_SYSTEM:-0}"

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mwarning:\033[0m %s\n' "$*" >&2; }
die() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

if [[ "$SKIP_SYSTEM" != "1" ]]; then
    [[ "$(id -u)" -eq 0 ]] || die "run as root (sudo)"
    [[ -r /etc/debian_version ]] || die "this script targets Debian"
fi

# --- preflight -------------------------------------------------------------

PY="$(command -v python3 || true)"
[[ -n "$PY" ]] || die "python3 not found"
"$PY" -c 'import sys, tomllib' 2>/dev/null || die "python3 must be 3.11 or newer (tomllib missing)"

[[ -d "$REPO/worker/jdg" ]] || die "cannot find worker/jdg in $REPO"
[[ "$API_PORT" =~ ^[0-9]+$ ]] || die "JDG_API_PORT must be a number"

if [[ ! -d "$SHARE" ]]; then
    warn "library share $SHARE is not a directory. Mount it before starting the worker."
elif ! mountpoint -q "$SHARE" 2>/dev/null; then
    warn "$SHARE exists but is not a mount point. Make sure the library is mounted there."
fi

# --- system packages and user ----------------------------------------------

if [[ "$SKIP_SYSTEM" != "1" ]]; then
    log "installing Debian packages"
    apt-get update -qq
    apt-get install -y -qq ffmpeg python3 python3-venv >/dev/null

    if ! id -u jdg >/dev/null 2>&1; then
        log "creating system user jdg"
        useradd --system --home-dir "$STATE" --shell /usr/sbin/nologin jdg
    fi
fi

# --- code ------------------------------------------------------------------

log "installing worker code to $ROOT/worker"
install -d -m 0755 "$ROOT"
rm -rf "$ROOT/worker"
cp -a "$REPO/worker" "$ROOT/worker"
rm -rf "$ROOT/worker/tests"
find "$ROOT/worker" -name '__pycache__' -type d -prune -exec rm -rf {} +

# --- subtitles environment ---------------------------------------------------

SUBS_PY="$ROOT/subs-venv/bin/python"
if [[ "$SUBTITLES" == "1" ]]; then
    if [[ ! -x "$SUBS_PY" ]]; then
        log "creating subtitle environment at $ROOT/subs-venv (this downloads faster-whisper)"
        "$PY" -m venv "$ROOT/subs-venv"
    fi
    # av<16 is required: faster-whisper 1.2 does not work with PyAV 16 and later.
    "$ROOT/subs-venv/bin/pip" install --quiet --upgrade pip
    "$ROOT/subs-venv/bin/pip" install --quiet faster-whisper "av<16"
else
    warn "subtitles disabled (JDG_SUBTITLES=0); the config will turn them off"
fi

# --- directories and config ------------------------------------------------

log "preparing $ETC, $STATE and $CACHE"
install -d -m 0750 "$ETC" "$STATE" "$CACHE/scratch"

CONFIG="$ETC/jdg.toml"
if [[ -f "$CONFIG" ]]; then
    log "keeping existing config $CONFIG"
else
    log "writing $CONFIG"
    TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
    cp "$REPO/worker/jdg.example.toml" "$CONFIG"
    sed -i \
        -e "s|^library_share = .*|library_share = \"$SHARE\"|" \
        -e "s|^scratch_dir = .*|scratch_dir = \"$CACHE/scratch\"|" \
        -e "s|^state_db = .*|state_db = \"$STATE/state.db\"|" \
        -e "s|^ffmpeg = .*|ffmpeg = \"/usr/bin/ffmpeg\"|" \
        -e "s|^ffprobe = .*|ffprobe = \"/usr/bin/ffprobe\"|" \
        -e "s|^python = .*|python = \"$SUBS_PY\"|" \
        -e "s|^enabled = true|enabled = $([[ "$SUBTITLES" == "1" ]] && echo true || echo false)|" \
        -e "s|^api_host = .*|api_host = \"$API_HOST\"|" \
        -e "s|^api_port = .*|api_port = $API_PORT|" \
        -e "s|^api_token = .*|api_token = \"$TOKEN\"|" \
        "$CONFIG"
    NEW_TOKEN=1
fi

# Config holds the API token, so it's readable by the service user only.
if [[ "$SKIP_SYSTEM" != "1" ]]; then
    chown root:jdg "$ETC" "$CONFIG"
    chmod 0750 "$ETC"
    chmod 0640 "$CONFIG"
    chown -R jdg:jdg "$STATE" "$CACHE"
    chown -R root:root "$ROOT"
fi

# --- systemd unit ------------------------------------------------------------

log "installing systemd unit"
install -d -m 0755 "$UNIT_DIR"
sed \
    -e "s|@ROOT@|$ROOT|g" \
    -e "s|@ETC@|$ETC|g" \
    -e "s|@STATE@|$STATE|g" \
    -e "s|@SCRATCH@|$CACHE/scratch|g" \
    -e "s|@LIBRARY_SHARE@|$SHARE|g" \
    "$REPO/deploy/jdg.service.in" > "$UNIT_DIR/jdg.service"
chmod 0644 "$UNIT_DIR/jdg.service"

if [[ "$SKIP_SYSTEM" != "1" ]]; then
    systemctl daemon-reload
    systemctl enable jdg.service >/dev/null
    if [[ "$NO_START" == "1" ]]; then
        log "installed and enabled; not started (JDG_NO_START=1)"
    else
        systemctl restart jdg.service
        sleep 2
        systemctl --no-pager --lines=5 status jdg.service || true
    fi
fi

# --- summary -----------------------------------------------------------------

echo
log "JellyDownGrader worker installed"
echo "  config:   $CONFIG"
echo "  state:    $STATE/state.db"
echo "  logs:     journalctl -u jdg -f"
echo "  status:   systemctl status jdg"
echo "  API:      http://$API_HOST:$API_PORT"
if [[ "${NEW_TOKEN:-0}" == "1" ]]; then
    echo "  token:    $(grep '^api_token' "$CONFIG" | cut -d'"' -f2)"
    echo "            enter this in the plugin's settings page as the API token."
fi
if [[ "$API_HOST" == "127.0.0.1" ]]; then
    warn "the API is bound to 127.0.0.1. Set JDG_API_HOST to this machine's LAN address so the Jellyfin plugin can reach it."
fi
