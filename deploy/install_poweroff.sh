#!/bin/bash
set -euo pipefail
cd /home/oculix/oculix-robot
mkdir -p build backups
stage="$(mktemp -d build/poweroff-check.XXXXXX)"
tar -xzf oculix-poweroff.tar.gz -C "$stage"
(
  cd "$stage"
  /home/oculix/oculix-robot/.venv/bin/python -m unittest discover -s tests -v
  systemd-analyze verify deploy/oculix.service deploy/oculix-poweroff.path deploy/oculix-poweroff.service
)
.venv/bin/python -c 'import json, urllib.request; state=json.load(urllib.request.urlopen("http://127.0.0.1:5000/api/advanced", timeout=5)); assert not state["armed"], "Calibration is active; end the session before installing"'
backup="backups/before-poweroff-$(date +%Y%m%d-%H%M%S).tar.gz"
items=(oculix_robot tests deploy README.md config.json config.example.json)
[ ! -f data/servo_profile.json ] || items+=(data/servo_profile.json)
tar -czf "$backup" "${items[@]}"
echo "Backup: $backup"
tar -xzf oculix-poweroff.tar.gz
echo 'Code installed. Activate with: sudo bash /home/oculix/oculix-robot/deploy/activate_poweroff.sh'
