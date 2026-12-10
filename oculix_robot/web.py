import hmac
import secrets
import threading
import time

from flask import Flask, Response, jsonify, render_template, request

from . import __version__


def create_app(config, controller, vision, stop_event, advanced=None, power=None, robot=None, voice=None):
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=8192, TRUSTED_HOSTS=config["web"]["trusted_hosts"])
    token = secrets.token_urlsafe(32)
    streams = threading.BoundedSemaphore(3)
    started = time.monotonic()

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/")
    def index():
        return render_template("index.html", token=token, version=__version__)

    @app.get("/api/status")
    def status():
        state = controller.status()
        if advanced is not None:
            physical = advanced.state()
            state["hardware_active"] = physical["output"] == "on"
            state["hardware_uncertain"] = physical["output"] == "unknown"
            state["calibration_armed"] = physical["armed"] and not physical["robot_session"]
        if robot is not None:
            state["backend"] = "lu9685"
            state["robot"] = robot.state(request.headers.get("X-Oculix-Robot"))
        return jsonify(version=__version__, uptime=round(time.monotonic() - started),
                       power=power.state() if power else {"available": False, "pending": False},
                       camera=vision.status(), **state)

    @app.post("/api/poweroff")
    def poweroff():
        if not hmac.compare_digest(request.headers.get("X-Oculix-Token", ""), token):
            return jsonify(error="Odśwież panel przed wysłaniem polecenia."), 403
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Wymagane polecenie JSON"), 400
        if power is None:
            return jsonify(error="Wyłączanie systemu jest niedostępne."), 503
        try:
            power.request(data.get("confirmed"))
            if voice is not None:
                voice.close()
        except (ValueError, TypeError) as exc:
            return jsonify(error=str(exc)), 400
        except OSError as exc:
            app.logger.error("Power off: %s", exc)
            return jsonify(error=str(exc)), 503
        return jsonify(ok=True, power=power.state()), 202

    @app.get("/api/voice")
    def voice_state():
        return jsonify(voice.state() if voice else {"enabled": False, "busy": False, "state": "disabled"})

    @app.post("/api/voice")
    def voice_command():
        if not hmac.compare_digest(request.headers.get("X-Oculix-Token", ""), token):
            return jsonify(error="Odśwież panel przed wysłaniem polecenia."), 403
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Wymagane polecenie JSON"), 400
        if voice is None:
            return jsonify(error="Moduł rozmowy jest niedostępny."), 503
        if stop_event.is_set() or (power is not None and power.state()["pending"]):
            return jsonify(error="Raspberry Pi jest wyłączane."), 409
        try:
            voice.command(data.get("action"), data.get("text"), data.get("speak", True),
                          data.get('enabled'), data.get('provider'), data.get('location'), data.get('volume'))
        except BlockingIOError as exc:
            return jsonify(error=str(exc)), 409
        except (ValueError, TypeError) as exc:
            return jsonify(error=str(exc)), 400
        except OSError as exc:
            app.logger.error("Voice command: %s", exc)
            return jsonify(error='Nie udało się zapisać ustawień głosu.'), 503
        return jsonify(ok=True, state=voice.state()), 202

    @app.get("/api/advanced")
    def advanced_state():
        if advanced is None:
            return jsonify(error="Kalibracja niedostępna"), 503
        return jsonify(advanced.state(request.headers.get("X-Oculix-Operator")))

    @app.post("/api/advanced")
    def advanced_command():
        if advanced is None:
            return jsonify(error="Kalibracja niedostępna"), 503
        if not hmac.compare_digest(request.headers.get("X-Oculix-Token", ""), token):
            return jsonify(error="Odśwież panel przed wysłaniem polecenia."), 403
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Wymagane polecenie JSON"), 400
        operator = request.headers.get("X-Oculix-Operator", "")
        try:
            action = data.get("action")
            result = {}
            if action == "arm":
                result["operator"] = advanced.arm(data.get("channel"), data.get("present"), data.get("live", False))
                operator = result["operator"]
                controller.command("mode", {"mode": "preview"})
            elif action == "stop":
                advanced.stop()
            elif action == "release":
                advanced.release(operator)
            elif action == "heartbeat":
                advanced.heartbeat(operator)
            elif action == "initialize":
                advanced.move(operator, initialize=True, linkage_free=data.get("linkage_free"))
            elif action == "resume":
                advanced.resume(operator, data.get("confirmed"))
            elif action == "move":
                advanced.move(operator, angle=data.get("angle"), delta=data.get("delta"))
            elif action == "live_move":
                advanced.live_move(operator, data.get("angle"), data.get("min"), data.get("max"), data.get("speed"))
            elif action == "sweep":
                advanced.live_sweep(operator, data.get("angle"), data.get("min"), data.get("max"), data.get("speed"))
            elif action == "speed":
                advanced.live_speed(operator, data.get("speed"))
            elif action == "save":
                profile = advanced.save(data.get("profile"), operator)
                controller.apply_calibration(profile)
            else:
                raise ValueError("Nieznane polecenie kalibracji")
            return jsonify(ok=True, **result, state=advanced.state(operator))
        except PermissionError as exc:
            return jsonify(error=str(exc)), 403
        except (ValueError, TypeError) as exc:
            return jsonify(error=str(exc)), 400
        except OSError as exc:
            app.logger.error("Kalibracja: %s", exc)
            return jsonify(error=str(exc)), 503

    @app.get("/healthz")
    def health():
        online = vision.status()["online"]
        return jsonify(ok=online and not stop_event.is_set(), backend="lu9685" if robot else "simulation"), 200 if online else 503

    @app.post("/api/command")
    def command():
        if not hmac.compare_digest(request.headers.get("X-Oculix-Token", ""), token):
            return jsonify(error="Odśwież panel przed wysłaniem polecenia."), 403
        if not request.is_json:
            return jsonify(error="Wymagany format JSON"), 415
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Niepoprawne polecenie"), 400
        if power is not None and power.state()["pending"]:
            return jsonify(error="Raspberry Pi jest wyłączane."), 409
        try:
            action = data.get("action")
            operator = request.headers.get("X-Oculix-Robot", "")
            if action == "orientation":
                if robot is not None:
                    robot.stop()
                vision.orientation(data.get("rotation"), data.get("mirror"))
            elif robot is not None:
                if action == "arm":
                    operator = robot.arm()
                    return jsonify(ok=True, operator=operator, robot=robot.state(operator))
                elif action == "heartbeat":
                    robot.heartbeat(operator)
                elif action == "release":
                    robot.release(operator)
                elif action == "speed":
                    robot.set_speed(operator, data.get("group"), data.get("speed"))
                elif action == "mode" and data.get("mode") == "preview":
                    robot.stop()
                elif action in ("gaze", "center", "blink", "mode"):
                    robot.command(operator, action, data)
                else:
                    raise ValueError("Nieznane polecenie")
            else:
                controller.command(action, data)
        except PermissionError as exc:
            return jsonify(error=str(exc)), 403
        except (ValueError, TypeError) as exc:
            return jsonify(error=str(exc)), 400
        except OSError as exc:
            app.logger.error("Sterowanie robotem: %s", exc)
            return jsonify(error=str(exc)), 503
        return jsonify(ok=True)

    @app.get("/video")
    def video():
        if not streams.acquire(blocking=False):
            return jsonify(error="Otwartych jest już 3 podglądów kamery."), 429
        response = Response(vision.stream(), mimetype="multipart/x-mixed-replace; boundary=frame")
        response.call_on_close(streams.release)
        return response

    return app
