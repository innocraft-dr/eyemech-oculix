#!/bin/bash
set -euo pipefail
cd /home/oculix/oculix-robot
mkdir -p data
if [ ! -f config.json ]; then
  cp config.example.json config.json
fi
.venv/bin/python -m unittest discover -s tests -v
systemd-analyze verify deploy/oculix.service
sudo -n install -m 644 deploy/oculix.service /etc/systemd/system/oculix.service
sudo -n systemctl daemon-reload
sudo -n systemctl enable oculix.service
sudo -n systemctl restart oculix.service
sleep 3
sudo -n systemctl status oculix.service --no-pager
