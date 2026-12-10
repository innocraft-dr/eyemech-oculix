"""Restart the user-owned app via its existing systemd on-failure policy.

For SSH accounts without sudo. Requires confirmed PWM off and verifies the
exact service PID/UID/command before signalling. Does not change systemd policy.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import urllib.request
from oculix_robot import __version__


def main():
    properties = subprocess.check_output(
        ['systemctl', 'show', 'oculix', '-p', 'MainPID', '-p', 'Restart'], text=True)
    values = dict(line.split('=', 1) for line in properties.splitlines())
    if values['Restart'] not in ('on-failure', 'always'):
        raise RuntimeError('Service does not have an automatic restart policy; use sudo systemctl restart oculix')
    pid = int(values['MainPID'])
    if pid <= 1 or Path(f'/proc/{pid}').stat().st_uid != os.getuid():
        raise RuntimeError('Service PID does not belong to this user')
    args = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
    if b'oculix_robot' not in args or b'/home/oculix/oculix-robot/config.json' not in args:
        raise RuntimeError('Unexpected service command')
    with urllib.request.urlopen('http://127.0.0.1:5000/api/status', timeout=5) as response:
        state = json.load(response)
    if state['hardware_active'] or state['hardware_uncertain'] or state['power']['pending']:
        raise RuntimeError('Stop motion before restarting')
    os.kill(pid, signal.SIGKILL)
    for _ in range(30):
        time.sleep(1)
        try:
            with urllib.request.urlopen('http://127.0.0.1:5000/api/status', timeout=1) as response:
                state = json.load(response)
            if state['version'] == __version__ and state['uptime'] < 35:
                print(json.dumps({'version': state['version'], 'camera': state['camera']['online'],
                                  'hardware_active': state['hardware_active']}))
                return
        except (OSError, ValueError):
            pass
    raise RuntimeError('Service did not return within 30 seconds; check journalctl -u oculix')


if __name__ == '__main__':
    main()
