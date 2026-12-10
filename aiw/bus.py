"""Live updates from the engine to the window (sent as server events)."""
import json
import queue
import threading


class Bus:
    def __init__(self):
        self._subs = []
        self._lock = threading.Lock()

    def subscribe(self):
        q = queue.Queue(maxsize=5000)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q):
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def count(self):
        with self._lock:
            return len(self._subs)

    def publish(self, event_type, **data):
        data["type"] = event_type
        line = json.dumps(data, ensure_ascii=False)
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(line)
            except queue.Full:
                pass


BUS = Bus()
