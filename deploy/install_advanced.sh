#!/bin/bash
set -euo pipefail
cd /home/oculix/oculix-robot
mkdir -p backups data
backup="backups/before-advanced-$(date +%Y%m%d-%H%M%S).tar.gz"
items=(oculix_robot tests config.json config.example.json deploy README.md KALIBRACJA.md)
[ ! -f calibration_draft.json ] || items+=(calibration_draft.json)
[ ! -f data/servo_profile.json ] || items+=(data/servo_profile.json)
tar -czf "$backup" "${items[@]}"
echo "Backup: $backup"
tar -xzf oculix-advanced.tar.gz
.venv/bin/python -m unittest discover -s tests -v
systemd-analyze verify deploy/oculix.service
sudo -n install -m 644 deploy/oculix.service /etc/systemd/system/oculix.service
sudo -n systemctl daemon-reload
sudo -n systemctl restart oculix.service
curl --silent --fail --retry 20 --retry-all-errors --retry-delay 1 --max-time 2 http://127.0.0.1:5000/healthz
sudo -n systemctl is-active oculix.service
echo
echo 'Installed advanced calibration UI. No position commands sent by installer.'
