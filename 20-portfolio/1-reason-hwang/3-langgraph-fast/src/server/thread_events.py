"""Bounded, connection-scoped subscriptions for the single-process runtime."""

import asyncio
import json
from collections import deque
from datetime import UTC, datetime


class ThreadEvents:
    def __init__(self):
        self.entries = deque()
        self.size = 0
        self.cursor = 0
        self.closed = False
        self.changed = asyncio.Event()

    def emit(self, method, data, *, groups, namespace, size_limit):
        event = self.envelope(self.cursor + 1, method, data, namespace)
        self.append(event, groups, size_limit)
        self.changed.set()
        self.changed = asyncio.Event()
        return event

    def append(self, event, groups, size_limit):
        self.cursor = event["seq"]
        size = len(json.dumps(event, ensure_ascii=False).encode())
        self.entries.append((event, groups, size))
        self.size += size
        while self.entries and (len(self.entries) > 256 or self.size > size_limit):
            self.size -= self.entries.popleft()[2]

    @staticmethod
    def envelope(cursor, method, data, namespace=()):
        return {
            "type": "event", "event_id": str(cursor), "seq": cursor,
            "method": method,
            "params": {
                "namespace": list(namespace),
                "timestamp": int(datetime.now(UTC).timestamp() * 1000),
                "data": data,
            },
        }

    def close(self):
        self.closed = True
        self.changed.set()

    async def stream(self, cursor, matches, *, protocol=False, once=False):
        while not self.closed:
            signal = self.changed
            entries = tuple(self.entries)
            oldest = entries[0][0]["seq"] if entries else self.cursor + 1
            if cursor < oldest - 1:
                cursor = oldest - 1
                gap = self.envelope(cursor, "error", {
                    "error": "stream_buffer_gap",
                    "message": "Fetch thread state to recover latest values",
                })
                yield self.frame(gap, protocol)
            for event, groups, _size in entries:
                if event["seq"] <= cursor:
                    continue
                cursor = event["seq"]
                if matches(event, groups):
                    yield self.frame(event, protocol)
            if once:
                return
            try:
                await asyncio.wait_for(signal.wait(), 15)
            except TimeoutError:
                yield ": heartbeat\n\n"

    @staticmethod
    def frame(event, protocol):
        name = event["method"]
        namespace = event["params"]["namespace"]
        if namespace and not protocol:
            name += "|" + "|".join(namespace)
        payload = event if protocol else event["params"]["data"]
        return f"id: {event['seq']}\nevent: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
