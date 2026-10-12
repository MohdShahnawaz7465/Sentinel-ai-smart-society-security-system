"""Non-blocking Windows security alarm manager for Sentinel AI."""

import threading
import time

try:
    import winsound
except ImportError:
    winsound = None


# ==========================================================
# ALARM SETTINGS
# ==========================================================

DEFAULT_FREQUENCY = 2000
DEFAULT_DURATION_MS = 700
DEFAULT_REPEAT = 1
MIN_FREQUENCY = 37
MAX_FREQUENCY = 32767


# ==========================================================
# ALARM STATE
# ==========================================================

_alarm_lock = threading.RLock()
_alarm_thread = None
_stop_event = threading.Event()
_alarm_active = False
_last_alarm_started = 0.0
_last_alarm_error = None


# ==========================================================
# VALUE VALIDATION
# ==========================================================

def _normalize_frequency(frequency):
    try:
        value = int(frequency)
    except (TypeError, ValueError):
        value = DEFAULT_FREQUENCY

    return max(MIN_FREQUENCY, min(value, MAX_FREQUENCY))


def _normalize_duration(duration_ms):
    try:
        value = int(duration_ms)
    except (TypeError, ValueError):
        value = DEFAULT_DURATION_MS

    return max(1, value)


def _normalize_repeat(repeat):
    try:
        value = int(repeat)
    except (TypeError, ValueError):
        value = DEFAULT_REPEAT

    return max(1, min(value, 10))


# ==========================================================
# ALARM WORKER
# ==========================================================

def _alarm_worker(frequency, duration_ms, repeat, pause_ms):
    global _alarm_active
    global _last_alarm_error

    try:
        if winsound is None:
            raise RuntimeError(
                "winsound is unavailable; the security alarm requires Windows"
            )

        for index in range(repeat):
            if _stop_event.is_set():
                break

            winsound.Beep(frequency, duration_ms)

            if index < repeat - 1 and not _stop_event.is_set():
                _stop_event.wait(max(0, pause_ms) / 1000.0)

        _last_alarm_error = None

    except Exception as error:
        _last_alarm_error = str(error)
        print("Security alarm playback error:", error)

    finally:
        with _alarm_lock:
            _alarm_active = False
            _stop_event.clear()


# ==========================================================
# PLAY ALARM
# ==========================================================

def play_alarm(
    frequency=DEFAULT_FREQUENCY,
    duration_ms=DEFAULT_DURATION_MS,
    repeat=DEFAULT_REPEAT,
    pause_ms=150,
    blocking=False,
    restart=False
):
    """
    Play the security alarm and return whether playback was started.

    Compatibility:
        play_alarm()

    By default the alarm runs in a daemon thread, so the camera and interface
    remain responsive. Set blocking=True only for a deliberate synchronous
    diagnostic.
    """

    global _alarm_thread
    global _alarm_active
    global _last_alarm_started
    global _last_alarm_error

    normalized_frequency = _normalize_frequency(frequency)
    normalized_duration = _normalize_duration(duration_ms)
    normalized_repeat = _normalize_repeat(repeat)

    try:
        normalized_pause = max(0, int(pause_ms))
    except (TypeError, ValueError):
        normalized_pause = 150

    if winsound is None:
        _last_alarm_error = (
            "winsound is unavailable; the security alarm requires Windows"
        )
        print(_last_alarm_error)
        return False

    with _alarm_lock:
        if _alarm_active:
            if not restart:
                return False

            _stop_event.set()

        _stop_event.clear()
        _alarm_active = True
        _last_alarm_started = time.time()
        _last_alarm_error = None

        arguments = (
            normalized_frequency,
            normalized_duration,
            normalized_repeat,
            normalized_pause,
        )

        if blocking:
            # Release the state lock before invoking the worker.
            pass
        else:
            _alarm_thread = threading.Thread(
                target=_alarm_worker,
                args=arguments,
                daemon=True,
                name="SentinelSecurityAlarm"
            )
            _alarm_thread.start()
            return True

    _alarm_worker(*arguments)
    return _last_alarm_error is None


# ==========================================================
# STOP ALARM
# ==========================================================

def stop_alarm(wait=False, timeout=2.0):
    """
    Request alarm cancellation.

    A Beep already in progress completes before the worker observes the stop
    request. Additional repeats are cancelled.
    """

    with _alarm_lock:
        thread = _alarm_thread
        was_active = _alarm_active
        _stop_event.set()

    if (
        wait
        and thread is not None
        and thread.is_alive()
        and thread is not threading.current_thread()
    ):
        thread.join(timeout=max(0.0, float(timeout)))

    return was_active


# ==========================================================
# ALARM STATUS
# ==========================================================

def alarm_is_active():
    with _alarm_lock:
        return bool(_alarm_active)


def get_alarm_status():
    """Return a safe alarm status dictionary for diagnostics."""

    with _alarm_lock:
        return {
            "active": bool(_alarm_active),
            "last_started": _last_alarm_started,
            "last_error": _last_alarm_error,
            "winsound_available": winsound is not None,
            "thread_alive": bool(
                _alarm_thread is not None
                and _alarm_thread.is_alive()
            ),
        }


# ==========================================================
# ALARM PATTERNS
# ==========================================================

def play_urgent_alarm():
    """Play a stronger pattern for a Blacklisted-person incident."""

    return play_alarm(
        frequency=2400,
        duration_ms=450,
        repeat=3,
        pause_ms=100
    )


def play_warning_alarm():
    """Play the standard Unknown-person warning."""

    return play_alarm(
        frequency=DEFAULT_FREQUENCY,
        duration_ms=DEFAULT_DURATION_MS,
        repeat=1
    )

