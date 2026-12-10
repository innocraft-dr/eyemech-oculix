import threading
import logging

log = logging.getLogger("stan")

IDLE = "idle"
LISTENING = "listening"
THINKING = "thinking"
SPEAKING = "speaking"

_current = IDLE
_lock = threading.Lock()

def set(new_state):
	global _current
	with _lock:
		_current = new_state
	log.info("%s", new_state)

def get():
	with _lock:
		return _current
