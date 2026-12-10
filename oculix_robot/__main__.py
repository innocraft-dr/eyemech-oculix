import argparse
import logging
import signal
import threading
from pathlib import Path

from waitress import create_server

from .control import EyeController
from .settings import load
from .vision import Vision
from .web import create_app
from .advanced import AdvancedControl
from .power import PowerControl
from .robot import RobotControl
from .voice import VoiceControl


def main():
    parser = argparse.ArgumentParser(description="Oculix — kamera i sterowanie oczami EyeMech")
    parser.add_argument("--config", default="config.json")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = load(args.config)
    stop = threading.Event()
    controller = EyeController(config)
    profile_path = Path(args.config).resolve().parent / "data" / "servo_profile.json"
    advanced = AdvancedControl(config, profile_path)
    if profile_path.exists():
        controller.apply_calibration(advanced.profile)
    vision = Vision(config, controller, stop)
    power = PowerControl(advanced)
    robot = RobotControl(controller, advanced)
    voice = VoiceControl(config, Path(args.config).resolve().parent, motion=robot)
    app = create_app(config, controller, vision, stop, advanced, power, robot, voice)

    def control_loop():
        while not stop.wait(0.02):
            controller.tick()
            advanced.tick()
            robot.tick()

    def presence_loop():
        while not stop.wait(0.25):
            voice.observe_presence(vision.status())

    workers = [threading.Thread(target=target, name=name, daemon=True)
               for name, target in (("camera", vision.capture_loop), ("vision", vision.detect_loop),
                                    ("eyes", control_loop), ('presence', presence_loop))]
    server = create_server(app, host=config["web"]["host"], port=config["web"]["port"], threads=8,
                           channel_timeout=30, outbuf_high_watermark=1_048_576,
                           max_request_body_size=8192, expose_tracebacks=False)

    def shutdown(signum, frame):
        # Waitress drains its worker threads inside run() before returning.
        # Release streaming generators before it starts waiting for those workers.
        stop.set()
        voice.close()
        advanced.close()
        with vision.lock:
            vision.lock.notify_all()
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    try:
        for worker in workers:
            worker.start()
        logging.info("Oculix uruchomiony; ruch serw wymaga polecenia z panelu, start w podglądzie")
        server.run()
    finally:
        stop.set()
        voice.close()
        advanced.close()
        with vision.lock:
            vision.lock.notify_all()
        server.close()
        for worker in workers:
            if worker.ident is not None:
                worker.join(timeout=2)


if __name__ == "__main__":
    main()
