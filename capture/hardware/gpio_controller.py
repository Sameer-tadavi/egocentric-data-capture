"""
GPIO Controller — waist-mounted hardware control unit.

Manages:
  • START button  (GPIO17) — debounced, calls /gpio/start
  • STOP  button  (GPIO27) — debounced, calls /gpio/stop
  • Green LED     (GPIO22) — recording AND hands in frame
  • Red   LED     (GPIO23) — idle OR recording without hands
  • Active buzzer (GPIO24) — continuous ON while recording + hands missing

State machine
─────────────
  idle             → Red ON,  Green OFF, Buzzer OFF
  recording+hands  → Green ON, Red OFF,  Buzzer OFF
  recording+no-hands → Red ON, Green OFF, Buzzer ON  (continuous)

Buzzer contract (strict):
  • Remains continuously ON as long as: recording=True AND hands_in_frame=False
  • Turns OFF immediately when: hands detected again  OR  recording stops
  • No beeps, no patterns, no timers — raw continuous signal only.

Integration:
  • on_fov_update(vis, detected)  — called per frame from FOVChecker.frame_cb
  • on_frame_check(seg_idx, res)  — called between segments from SessionV2
  • on_recording_started()        — called by server when session begins
  • on_recording_stopped()        — called by server when session ends/stops

Usage:
  ctrl = GPIOController()
  t = threading.Thread(target=ctrl.run, daemon=True)
  t.start()
  # later…
  ctrl.shutdown()
"""
import threading
import time
import logging
import requests

from capture.config import (
    PIN_START_BTN, PIN_STOP_BTN,
    PIN_LED_GREEN, PIN_LED_RED, PIN_BUZZER,
    DEBOUNCE_S, UI_PORT,
)

log = logging.getLogger(__name__)
BASE_URL = f"http://127.0.0.1:{UI_PORT}"


class GPIOController:
    """Hardware control unit — thread-safe state machine with GPIO I/O."""

    def __init__(self):
        self._lock = threading.Lock()

        # Internal state
        self.recording      = False
        self.hands_in_frame = False

        self._stop_event = threading.Event()
        self._gpio_ok    = False
        self._lgpio      = None
        self._h          = None

        self._setup_gpio()

    # ── GPIO init ─────────────────────────────────────────────────

    def _setup_gpio(self):
        try:
            import lgpio
            self._lgpio = lgpio
            self._h = lgpio.gpiochip_open(0)

            # Inputs — internal pull-up, press → LOW (falling edge)
            lgpio.gpio_claim_input(self._h, PIN_START_BTN, lgpio.SET_PULL_UP)
            lgpio.gpio_claim_input(self._h, PIN_STOP_BTN,  lgpio.SET_PULL_UP)

            # Outputs — start LOW (off)
            lgpio.gpio_claim_output(self._h, PIN_LED_GREEN, 0)
            lgpio.gpio_claim_output(self._h, PIN_LED_RED,   0)
            lgpio.gpio_claim_output(self._h, PIN_BUZZER,    0)

            self._gpio_ok = True
            log.info(
                "GPIO ready — "
                f"START=GPIO{PIN_START_BTN}  STOP=GPIO{PIN_STOP_BTN}  "
                f"GreenLED=GPIO{PIN_LED_GREEN}  RedLED=GPIO{PIN_LED_RED}  "
                f"Buzzer=GPIO{PIN_BUZZER}"
            )
        except Exception as exc:
            log.warning(
                f"GPIO unavailable ({exc}) — hardware outputs disabled, "
                "use web UI only"
            )
            self._gpio_ok = False

    # ── Output helpers ────────────────────────────────────────────

    def _apply_outputs(self):
        """Write LED/buzzer state to GPIO based on current recording+hands state.
        Must NOT be called while holding self._lock (lgpio calls can block)."""
        if not self._gpio_ok:
            return

        with self._lock:
            recording = self.recording
            hands     = self.hands_in_frame

        if recording and hands:
            green, red, buzzer = 1, 0, 0          # all good
        elif recording and not hands:
            green, red, buzzer = 0, 1, 1          # alert: no hands
        else:
            green, red, buzzer = 0, 1, 0          # idle

        try:
            self._lgpio.gpio_write(self._h, PIN_LED_GREEN, green)
            self._lgpio.gpio_write(self._h, PIN_LED_RED,   red)
            self._lgpio.gpio_write(self._h, PIN_BUZZER,    buzzer)
            log.debug(
                f"Outputs → green={green} red={red} buzzer={buzzer} "
                f"(recording={recording} hands={hands})"
            )
        except Exception as exc:
            log.error(f"GPIO write error: {exc}")

    def _all_off(self):
        """Force all outputs LOW (used on clean shutdown)."""
        if not self._gpio_ok:
            return
        try:
            for pin in (PIN_LED_GREEN, PIN_LED_RED, PIN_BUZZER):
                self._lgpio.gpio_write(self._h, pin, 0)
        except Exception as exc:
            log.warning(f"GPIO all-off error: {exc}")

    # ── Public state-change callbacks (called from server.py) ─────

    def on_recording_started(self):
        """Call when a session begins (POST /session/start succeeds)."""
        with self._lock:
            self.recording      = True
            self.hands_in_frame = False   # unknown until first check
        log.info("GPIOController: recording started")
        self._apply_outputs()

    def on_recording_stopped(self):
        """Call when a session ends or is stopped early."""
        with self._lock:
            self.recording      = False
            self.hands_in_frame = False
        log.info("GPIOController: recording stopped")
        self._apply_outputs()

    def on_fov_update(self, vis_frame, detected: bool):
        """Per-frame callback from FOVChecker (pre-session FOV check phase).

        Also drives LEDs/buzzer if called during recording (e.g. if caller
        hooks this in to live session frames in the future).
        """
        with self._lock:
            self.hands_in_frame = detected
        self._apply_outputs()

    def on_frame_check(self, seg_idx: int, result) -> None:
        """Between-segment wrist check result from SessionV2.

        result: FrameCheckResult with .passed (bool) attribute.
        """
        with self._lock:
            self.hands_in_frame = result.passed
        log.info(
            f"GPIOController: segment {seg_idx} frame check — "
            f"hands={'OK' if result.passed else 'MISSING'}"
        )
        self._apply_outputs()

    # ── API bridge ────────────────────────────────────────────────

    def _post(self, path: str):
        """Non-blocking HTTP POST to the local FastAPI server."""
        try:
            r = requests.post(f"{BASE_URL}{path}", timeout=3)
            log.info(f"GPIO button → {path}: HTTP {r.status_code}")
        except Exception as exc:
            log.warning(f"GPIO button → {path} failed: {exc}")

    # ── Button polling loop ───────────────────────────────────────

    def run(self):
        """Main loop — poll buttons, debounce, fire API calls.
        Run this in a daemon thread from capture_daemon.py."""
        if not self._gpio_ok:
            log.warning("GPIO not available — button loop not started")
            return

        prev_start = prev_stop = 1          # pulled HIGH at rest
        last_start = last_stop = 0.0

        # Apply initial idle state
        self._apply_outputs()

        log.info("GPIO button loop running")

        while not self._stop_event.is_set():
            now = time.monotonic()

            try:
                cur_start = self._lgpio.gpio_read(self._h, PIN_START_BTN)
                cur_stop  = self._lgpio.gpio_read(self._h, PIN_STOP_BTN)
            except Exception as exc:
                log.error(f"GPIO read error: {exc}")
                time.sleep(0.5)
                continue

            # ── START button — falling edge ─────────────────────
            if prev_start == 1 and cur_start == 0:
                if (now - last_start) >= DEBOUNCE_S:
                    last_start = now
                    with self._lock:
                        already = self.recording
                    if not already:
                        log.info("START button pressed → /gpio/start")
                        threading.Thread(
                            target=self._post, args=("/gpio/start",), daemon=True
                        ).start()
                    else:
                        log.info("START button pressed — already recording, ignored")

            # ── STOP button — falling edge ──────────────────────
            if prev_stop == 1 and cur_stop == 0:
                if (now - last_stop) >= DEBOUNCE_S:
                    last_stop = now
                    with self._lock:
                        active = self.recording
                    if active:
                        log.info("STOP button pressed → /gpio/stop")
                        threading.Thread(
                            target=self._post, args=("/gpio/stop",), daemon=True
                        ).start()
                    else:
                        log.info("STOP button pressed — not recording, ignored")

            prev_start = cur_start
            prev_stop  = cur_stop
            time.sleep(0.01)   # 10 ms poll — responsive yet cheap

    # ── Shutdown ──────────────────────────────────────────────────

    def shutdown(self):
        """Stop the button loop, silence all outputs, release GPIO chip."""
        log.info("GPIOController: shutting down")
        self._stop_event.set()
        self._all_off()
        if self._gpio_ok and self._h is not None:
            try:
                self._lgpio.gpiochip_close(self._h)
            except Exception as exc:
                log.warning(f"GPIO chip close error: {exc}")
            self._gpio_ok = False
