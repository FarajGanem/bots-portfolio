"""Start and stop bot processes, together with anything they start themselves."""

from __future__ import annotations

import contextlib
import logging
import os
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

import httpx
import psutil

log = logging.getLogger(__name__)

STEADY_SECONDS = 60
MAX_FAILURES = 5
HEALTH_EVERY = 5
LOG_LINES = 500


def spawn(command: list[str], folder: Path, env: dict[str, str]) -> subprocess.Popen:
    group = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    return subprocess.Popen(
        command,
        cwd=folder,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        **group,
    )


def stop_tree(process: subprocess.Popen | psutil.Process, grace: float = 8) -> None:
    """Ask a process and its children to stop, and end those that do not."""
    try:
        children = psutil.Process(process.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        return
    for one in [process, *children]:
        with contextlib.suppress(psutil.Error, OSError):
            one.terminate()
    # Waiting through the object that started it keeps the exit code for everyone else.
    with contextlib.suppress(subprocess.TimeoutExpired, psutil.TimeoutExpired):
        process.wait(timeout=grace)
    _, alive = psutil.wait_procs(children, timeout=1)
    for one in [process, *alive]:
        with contextlib.suppress(psutil.Error, OSError):
            one.kill()


class ServiceProcess:
    """Keeps one bot's long-running program alive.

    States: stopped, starting, running, not responding, restarting, failed.
    """

    def __init__(
        self,
        name: str,
        launch: Callable[[], subprocess.Popen],
        health_url: str = "",
        clean: Callable[[str], str] = str,
        on_event: Callable[[str], None] = lambda text: None,
        first_delay: float = 1,
    ):
        self.name = name
        self.state = "stopped"
        self.since = time.time()
        self.problem = ""
        self.lines: deque[str] = deque(maxlen=LOG_LINES)
        self.pid: int | None = None
        self._launch = launch
        self._health_url = health_url
        self._clean = clean
        self._on_event = on_event
        self._first_delay = first_delay
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def is_on(self) -> bool:
        return self.state not in {"stopped", "failed"}

    def _set(self, state: str) -> None:
        if state != self.state:
            self.state, self.since = state, time.time()

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self.problem = ""
            self._set("starting")
            self._thread = threading.Thread(target=self._supervise, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._stop.set()
            if self._thread:
                self._thread.join(timeout=20)
            self._set("stopped")

    def _supervise(self) -> None:
        failures = 0
        while not self._stop.is_set():
            started = time.monotonic()
            self._set("starting")
            try:
                process = self._launch()
            except OSError as error:
                self._fail(f"could not start: {error.strerror or error}")
                return
            self.pid = process.pid
            reader = threading.Thread(target=self._read, args=(process,), daemon=True)
            reader.start()
            self._watch(process)
            if self._stop.is_set():
                stop_tree(process)
            process.wait()
            # Children that outlive the program would keep its port busy.
            reader.join(timeout=2)
            self.pid = None
            if self._stop.is_set():
                return

            if time.monotonic() - started > STEADY_SECONDS:
                failures = 0
            failures += 1
            last = next((line for line in reversed(self.lines) if line.strip()), "")
            self.problem = last or f"exit code {process.returncode}"
            if failures >= MAX_FAILURES:
                self._fail(f"stopped {failures} times in a row. Last message: {self.problem}")
                return
            self._on_event(f"Stopped unexpectedly (exit code {process.returncode}), restarting")
            self._set("restarting")
            self._stop.wait(self._first_delay * 2 ** (failures - 1))

    def _fail(self, problem: str) -> None:
        self.problem = problem
        self._set("failed")
        self._on_event(f"Failed: {problem}")

    def _watch(self, process: subprocess.Popen) -> None:
        """Return when the process ends or when it should be stopped."""
        misses, next_check = 0, time.monotonic()
        if not self._health_url:
            self._stop.wait(1)
            if process.poll() is None and not self._stop.is_set():
                self._set("running")
        while not self._stop.is_set() and process.poll() is None:
            if self._health_url and time.monotonic() >= next_check:
                if self._is_healthy():
                    misses = 0
                    self.problem = ""
                    self._set("running")
                else:
                    misses += 1
                    if misses >= 3 and self.state == "running":
                        self._set("not responding")
                        self._on_event("Does not respond")
                fast = self.state == "starting"
                next_check = time.monotonic() + (0.5 if fast else HEALTH_EVERY)
            self._stop.wait(0.2)

    def _is_healthy(self) -> bool:
        try:
            return httpx.get(self._health_url, timeout=3, trust_env=False).is_success
        except httpx.HTTPError:
            return False

    def _read(self, process: subprocess.Popen) -> None:
        for line in process.stdout:
            self.lines.append(self._clean(line.rstrip("\n")))
