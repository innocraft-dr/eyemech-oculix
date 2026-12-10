#!/bin/bash
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then
  echo 'Run: sudo bash /home/oculix/oculix-robot/deploy/activate_poweroff.sh' >&2
  exit 1
fi
cd /home/oculix/oculix-robot
systemd-analyze verify deploy/oculix.service deploy/oculix-poweroff.path deploy/oculix-poweroff.service
install -m 644 deploy/oculix.service deploy/oculix-poweroff.path deploy/oculix-poweroff.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now oculix-poweroff.path
systemctl restart oculix.service
echo 'Power off installed. Raspberry Pi remains on; no shutdown request sent.'
