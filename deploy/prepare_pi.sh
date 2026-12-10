#!/bin/bash
set -euo pipefail
sudo -n apt-get update
sudo -n env DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv python3-opencv opencv-data python3-flask python3-waitress python3-smbus2 v4l-utils i2c-tools
sudo -n raspi-config nonint do_i2c 0
mkdir -p /home/oculix/oculix-robot
python3 -m venv --system-site-packages /home/oculix/oculix-robot/.venv
v4l2-ctl --list-devices
v4l2-ctl --device=/dev/video0 --list-formats-ext
/usr/sbin/i2cdetect -l
ls -l /dev/i2c-1 || true
/home/oculix/oculix-robot/.venv/bin/python -c "import cv2, flask, smbus2, waitress; print('OpenCV:', cv2.__version__); print('Biblioteki gotowe')"
