#!/usr/bin/env bash
# Stops and removes the JellyDownGrader service and its code.
# Keeps /etc/jdg (config and token), /var/lib/jdg (queue state) and the
# library itself. Delete those by hand if you want them gone.
#
#   sudo ./deploy/uninstall.sh

set -euo pipefail
[[ "$(id -u)" -eq 0 ]] || { echo "run as root (sudo)" >&2; exit 1; }

systemctl disable --now jdg.service 2>/dev/null || true
rm -f /etc/systemd/system/jdg.service
systemctl daemon-reload
rm -rf /opt/jdg
echo "removed jdg.service and /opt/jdg. Kept /etc/jdg, /var/lib/jdg and /var/cache/jdg."
