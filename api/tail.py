"""Tail a live day events.jsonl and fan out to many WebSocket clients.

The engine process only writes the log. This module never imports the matching
engine — it only reads files.
"""

from __future__ import annotations

import json
import queue
import threading
import time
from pathlib import Path
from typing import Optional


class EventTailer:
    def __init__(self, events_path: Path, poll_sec: float = 0.05):
        self.events_path = Path(events_path)
        self.poll_sec = poll_sec
        self._offset = 0
        self._subscribers: list[queue.Queue] = []
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_event = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.running:
            return
        self._stop.clear()
        if self.events_path.is_file():
            # Start at EOF so new clients get meta/snapshot separately; live WS
            # receives only new events unless they request catch-up.
            self._offset = self.events_path.stat().st_size

        def _loop():
            while not self._stop.is_set():
                try:
                    self._poll_once()
                except Exception as exc:  # noqa: BLE001
                    print(f"[live-tail] {exc}", flush=True)
                self._stop.wait(self.poll_sec)

        self._thread = threading.Thread(target=_loop, name="ase-event-tail", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def set_path(self, events_path: Path, from_start: bool = False):
        with self._lock:
            self.events_path = Path(events_path)
            if from_start or not self.events_path.is_file():
                self._offset = 0
            else:
                self._offset = self.events_path.stat().st_size

    def _poll_once(self):
        path = self.events_path
        if not path.is_file():
            return
        size = path.stat().st_size
        if size < self._offset:
            # Truncated / rotated
            self._offset = 0
        if size == self._offset:
            return
        with open(path, "rb") as f:
            f.seek(self._offset)
            chunk = f.read()
            self._offset = f.tell()
        text = chunk.decode("utf-8", errors="replace")
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            self._last_event = event
            self._broadcast({"type": "event", "event": event})

    def _broadcast(self, msg: dict):
        with self._lock:
            dead = []
            for q in self._subscribers:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        q.put_nowait(msg)
                    except queue.Full:
                        dead.append(q)
            for q in dead:
                if q in self._subscribers:
                    self._subscribers.remove(q)

    def subscribe(self, maxsize: int = 256) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=maxsize)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue):
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)


# Process-wide tailer (path updated when current day changes)
TAILER = EventTailer(Path("/dev/null"))
