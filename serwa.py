from smbus2 import SMBus, i2c_msg
import time
import random
import threading
import stan
import logging

log = logging.getLogger("serwa")


CONTROLLER = 0x80
BUS = SMBus(1)
_servo_lock = threading.Lock()

def _move_unsafe(position, angle):
	angle = max(0, min(180, angle))
	msg = i2c_msg.write(CONTROLLER, [position, angle, 0x0D, 0x0A])
	BUS.i2c_rdwr(msg)

def move(position, angle):
	with _servo_lock:
		_move_unsafe(position, angle)

def move_all(angle): #DO NOT USE
	msg = i2c_msg.write(CONTROLLER, [0xFD] + [angle]*20 + [0x0D, 0x0A])
	BUS.i2c_rdwr(msg)

#Set servo positions to look straight, eyes closed
def calibration():
	acquired = _servo_lock.acquire(timeout=1.0)
	if not acquired:
		log.warning("calibration() - nie można zdobyć locka!")
		return
	try:
		log.debug("Wysyłam pozycje...")
		_move_unsafe(15, 90)  #Left/Right
		_move_unsafe(12, 90)  #Up/Down
		_move_unsafe(9, 0)    #Top Right
		_move_unsafe(6, 180)  #Bottom Right
		_move_unsafe(3, 0)    #Bottom Left
		_move_unsafe(0, 180)  #Top Left
		log.debug("Gotowe")
	finally:
		_servo_lock.release()

#Set default position - look straight, eyes opened
def default():
	log.debug("Default start")
	acquired = _servo_lock.acquire(timeout=1.0)
	if not acquired:
		log.warning("Default() - nie można zdobyć locka!")
		return
	log.debug("Default wysyłam pozycje")
	try:
		_move_unsafe(15, 90)
		_move_unsafe(12, 90)
		_move_unsafe(9, 40)
		_move_unsafe(6, 140)
		_move_unsafe(3, 40)
		_move_unsafe(0, 140)
	finally:
		_servo_lock.release()

def blink():
	_move_unsafe(9, 20)
	_move_unsafe(6, 160)
	_move_unsafe(3, 20)
	_move_unsafe(0, 160)
	time.sleep(0.05)

	_move_unsafe(9, 0)
	_move_unsafe(6, 180)
	_move_unsafe(3, 0)
	_move_unsafe(0, 180)
	time.sleep(0.15)

	_move_unsafe(9, 20)
	_move_unsafe(6, 160)
	_move_unsafe(3, 20)
	_move_unsafe(0, 160)
	time.sleep(0.05)

	_move_unsafe(9, 40)
	_move_unsafe(6, 140)
	_move_unsafe(3, 40)
	_move_unsafe(0, 140)

def blink_loop():
	while True:
		if stan.get() == stan.IDLE:
			time.sleep(0.5)
			continue
		time.sleep(random.uniform(6,12))
		with _servo_lock:
			if stan.get() == stan.IDLE:
				continue
			blink()

if __name__ == "__main__":
	try:
		while True:
			print("przed mrugnieciem")
			blink()
			print("po mrugnieciu")
			time.sleep(2)
	except KeyboardInterrupt:
		pass

	finally:
		default()
