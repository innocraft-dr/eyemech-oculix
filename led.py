import board
import neopixel
import stan
import time
import math
import random
import logging

log = logging.getLogger("led")


pixels = neopixel.NeoPixel(board.MOSI, 12, auto_write=False, brightness=0.2)
NUM_LEDS = 12
_current_color = (255, 255, 255)
_listening_state = {
	'order': [0, 1, 2, 3],
	'current': 0,
	'last_switch': 0,
	'interval': 0.3
}

def turn_off():
	pixels.fill((0, 0, 0))
	pixels.show()

def set_color(r, g, b):
	global _current_color
	_current_color = (r, g, b)

def _breathing(color, speed=1.0):
	r, g, b = color
	t = time.time()
	brightness = (math.sin(t * speed) + 1) / 2
	pixels.fill((int(r * brightness), int(g * brightness), int(b * brightness)))
	pixels.show()

def _comet(color, speed = 0.08):
	r, g, b = color
	TAIL = 4
	t = time.time()
	head = int((t / speed) % NUM_LEDS)
	pixels.fill((0, 0, 0))
	for i in range(TAIL):
		pos = (head - i) % NUM_LEDS
		fade = (TAIL - i) / TAIL
		pixels[pos] = (int(r * fade), int(g * fade), int(b * fade))
	pixels.show()

def _wave(color, speed=1.0):
	r, g, b = color
	t = time.time()
	for i in range(NUM_LEDS):
		phase = (i / NUM_LEDS) * 2 * math.pi
		brightness = (math.sin(t * speed * -phase) + 1) / 2
		pixels[i] = (int(r * brightness), int(g * brightness), int(b * brightness))
	pixels.show()

def _listening(color):
	r, g, b = color
	state = _listening_state
	t = time.time()

	if t - state['last_switch'] > state['interval']:
		state['current'] = (state['current'] + 1) % 4
		if state['current'] == 0:
			random.shuffle(state['order'])
		state['last_switch'] = t
		state['interval'] = random.uniform(0.2, 0.5)

	pixels.fill((0, 0, 0))
	active = state['order'][state['current']]
	start = active * 3
	for i in range(3):
		pixels[start + i] = (r, g, b)
	pixels.show()

def led_loop():
	while True:
		s = stan.get()
		if s == stan.IDLE:
			_breathing(_current_color, speed=1.0)
		elif s == stan.LISTENING:
			_listening(_current_color)
		elif s == stan.THINKING:
			_comet(_current_color, speed=0.08)
		elif s == stan.SPEAKING:
			_wave(_current_color, speed=1.0)
		else:
			pixels.fill((0, 0, 0))
			pixels.show()
		time.sleep(0.02)

if __name__ == "__main__":
	try:
		time.sleep(10)
		print("Breathing")
		for _ in range(300):
			_breathing(_current_color, speed=1.0)
			time.sleep(0.02)
		print("Listening")
		for _ in range(300):
			_listening(_current_color)
			time.sleep(0.02)
		print("Comet")
		for _ in range(300):
			_comet(_current_color, speed=0.08)
			time.sleep(0.02)
		print("Wave")
		for _ in range(300):
			_wave(_current_color, speed=1.0)
			time.sleep(0.02)

	except KeyboardInterrupt:
		pass
	finally:
		pixels.fill((0, 0, 0))
		pixels.show()
