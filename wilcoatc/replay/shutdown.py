"""Ways to stop a recording cleanly (HI-29).

A recording is complete only when the recorder writes its footer. Before this
module that happened on ``/quit`` and on Ctrl+C in the launching terminal and
nowhere else. Here every way a person or the system can say "stop" ends in the
same place, the stop the legacy code already handles (a ``KeyboardInterrupt``
in the main thread), and the footer records which one it was (``closed_by``).

* signals: SIGINT, SIGTERM and, on Windows, SIGBREAK each note their reason
  and raise ``KeyboardInterrupt``, exactly what Ctrl+C always did. Nothing is
  swallowed: the only moment a repeated signal is ignored is while the footer
  itself is being written.
* Windows console events (close the window, log off, shut down), through
  ``SetConsoleCtrlHandler``. UNVERIFIED on a real Windows machine.
* a stop file: ``<recording>.stop`` appearing next to the recording (made by
  ``python -m wilcoatc.replay stop <recording>``) stops it with no keyboard.
* a watchdog: when a stop was asked for and the main thread has not closed the
  recording within ``grace`` seconds (it is blocked, for example in a prompt
  that the interrupt cannot reach), the watchdog writes the footer itself and
  ends the process. A stop request that is ignored is a bug, not a feature.
"""

from __future__ import annotations

import os
import signal
import sys
import threading
import time
import _thread
from typing import Callable

STOP_FILE_POLL_S = 0.5
WATCHDOG_GRACE_S = 8.0          # a stop request: time the main thread gets
CONSOLE_WAIT_S = 4.0            # Windows gives about 5 s after "close window"


class StopState:
    """Why the recording is being stopped; the first reason wins."""

    def __init__(self):
        self.reason = ""
        self.closing = False        # the footer is being written
        self._lock = threading.Lock()

    def note(self, reason: str) -> bool:
        with self._lock:
            if self.reason:
                return False
            self.reason = reason
            return True

    def reset(self) -> None:
        with self._lock:
            self.reason = ""
            self.closing = False


state = StopState()


def stop_path(recording) -> str:
    return str(recording) + ".stop"


def _interrupt_main() -> None:
    """Make the main thread raise KeyboardInterrupt, even from a blocking
    call where the platform allows it."""
    if hasattr(signal, "pthread_kill"):
        signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)
    else:
        _thread.interrupt_main()


class Handle:
    def __init__(self, undo: Callable[[], None]):
        self._undo = undo

    @property
    def reason(self) -> str:
        return state.reason

    def uninstall(self) -> None:
        self._undo()


def install(out, *, close: Callable[[str], None],
            is_closed: Callable[[], bool],
            exit_fn: Callable[[int], None] = os._exit,
            interrupt: Callable[[], None] = _interrupt_main,
            grace: float = WATCHDOG_GRACE_S,
            poll: float = STOP_FILE_POLL_S,
            console_wait: float = CONSOLE_WAIT_S,
            install_signals: bool = True,
            platform: str = sys.platform) -> Handle:
    """Wire every stop path to the recording written to ``out``.

    ``close(reason)`` writes the footer; ``is_closed()`` says whether it has
    been written; ``exit_fn`` ends the process when the watchdog has to."""
    state.reset()
    undo: list[Callable[[], None]] = []
    stopped = threading.Event()
    watchdog_started = threading.Event()

    def watchdog(reason: str) -> None:
        time.sleep(grace)
        if stopped.is_set() or is_closed():
            return
        try:
            close(reason)
        finally:
            print(f"the program did not stop within {grace:.0f} s of a "
                  f"{reason} request: the recording was closed and the "
                  "process is ending", file=sys.stderr, flush=True)
            exit_fn(0)

    def request_stop(reason: str, *, wait: float = 0.0) -> None:
        state.note(reason)
        interrupt()
        if not watchdog_started.is_set():
            watchdog_started.set()
            threading.Thread(target=watchdog, args=(state.reason,),
                             name="replay-stop-watchdog", daemon=True).start()
        end = time.monotonic() + wait
        while wait and not is_closed() and time.monotonic() < end:
            time.sleep(0.05)

    # -- signals (main thread only) --------------------------------------
    if install_signals and threading.current_thread() is threading.main_thread():
        names = {"SIGINT": "sigint", "SIGTERM": "sigterm",
                 "SIGBREAK": "sigbreak"}
        for sname, reason in names.items():
            signum = getattr(signal, sname, None)
            if signum is None:
                continue

            def handler(_n, _f, reason=reason):
                if state.closing:
                    return          # the footer is being written; let it
                state.note(reason)
                raise KeyboardInterrupt

            try:
                old = signal.signal(signum, handler)
            except (ValueError, OSError):
                continue
            undo.append(lambda s=signum, o=old: signal.signal(s, o))

    # -- Windows console events -------------------------------------------
    if platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            routine = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
            reasons = {2: "console_close", 5: "logoff", 6: "shutdown"}

            def on_event(event):
                if event in reasons:
                    request_stop(reasons[event], wait=console_wait)
                    return True
                return False            # Ctrl+C / Ctrl+Break: signals above

            callback = routine(on_event)
            k32 = ctypes.windll.kernel32
            if k32.SetConsoleCtrlHandler(callback, True):
                undo.append(lambda: k32.SetConsoleCtrlHandler(callback, False))
        except (ImportError, AttributeError, OSError):
            pass

    # -- the stop file ------------------------------------------------------
    path = stop_path(out)
    try:
        os.remove(path)             # a stale one would stop a new recording
    except OSError:
        pass

    def watch_file() -> None:
        while not stopped.is_set():
            if os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass
                request_stop("stop_file")
                return
            stopped.wait(poll)

    threading.Thread(target=watch_file, name="replay-stop-file",
                     daemon=True).start()

    def uninstall() -> None:
        stopped.set()
        for fn in reversed(undo):
            try:
                fn()
            except Exception:
                pass
        state.reset()

    handle = Handle(uninstall)
    handle.request_stop = request_stop
    return handle
