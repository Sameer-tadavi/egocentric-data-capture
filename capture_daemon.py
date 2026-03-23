#!/usr/bin/env python3
"""
Capture Daemon V2 — entry point, runs on Pi boot as systemd service.

Starts the FastAPI web server and the hardware GPIO controller.

Wiring (BCM numbering):
  START Button  : GPIO17 (Pin 11) → GND (Pin 6)   — starts recording
  STOP  Button  : GPIO27 (Pin 13) → GND (Pin 6)   — stops  recording
  Green LED     : GPIO22 (Pin 15) → 220Ω → GND    — recording + hands OK
  Red   LED     : GPIO23 (Pin 16) → 220Ω → GND    — idle or hands missing
  Active Buzzer : GPIO24 (Pin 18) → GND            — continuous alert
"""
import sys, os, signal, threading, logging

sys.path.insert(0, os.path.dirname(__file__))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("daemon")

from capture.config import UI_PORT
from capture.hardware.gpio_controller import GPIOController

# ── Instantiate hardware controller ───────────────────────────────
_ctrl = GPIOController()

# ── Register controller with server BEFORE server is imported ─────
# server.py reads _gpio_controller at import-time via set_gpio_controller()
from capture.ui import server as ui_server
ui_server.set_gpio_controller(_ctrl)

_daemon_stop = threading.Event()


def shutdown(signum, frame):
    log.info("Daemon: shutdown signal received")
    _daemon_stop.set()
    _ctrl.shutdown()
    sys.exit(0)


def main():
    signal.signal(signal.SIGINT,  shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    log.info("=" * 56)
    log.info("  Egocentric Capture V2 Daemon")
    log.info(f"  Web UI : http://localhost:{UI_PORT}")
    log.info("  Session: sequential 1-min segments")
    log.info("=" * 56)

    # Start GPIO button polling loop in background
    t = threading.Thread(target=_ctrl.run, daemon=True, name="gpio-loop")
    t.start()

    # Start FastAPI (blocks)
    ui_server.run()


if __name__ == "__main__":
    main()
