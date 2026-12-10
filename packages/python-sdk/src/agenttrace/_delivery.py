import json
import logging
import random
import time
from collections import deque
from dataclasses import dataclass
from threading import Condition, Thread

import httpx

_LOG = logging.getLogger(__name__)
_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
_MAX_EVENT_BYTES = 32 * 1024
_MAX_BATCH_BYTES = 900 * 1024
_HEADER = b'{"events":['
_TRAILER = b"]}"


@dataclass(frozen=True, slots=True)
class DeliveryStats:
    """Counters for accepted-by-server, server/network failure, and local dropping."""

    sent: int
    failed: int
    dropped: int


class Delivery:
    def __init__(
        self,
        http: httpx.Client,
        endpoint: str,
        *,
        queue_size: int,
        batch_size: int,
        batch_interval: float,
        max_retries: int,
        retry_base: float,
    ) -> None:
        self._http = http
        self._endpoint = endpoint
        self._batch_size = batch_size
        self._batch_interval = batch_interval
        self._queue_size = queue_size
        self._max_retries = max_retries
        self._retry_base = retry_base
        self._cv = Condition()
        self._pending: deque[bytes] = deque()
        self._enqueued = 0
        self._sent = 0
        self._failed = 0
        self._dropped = 0
        self._flush_until = 0
        self._closing = False
        self._worker: Thread | None = None

    @property
    def stats(self) -> DeliveryStats:
        with self._cv:
            return DeliveryStats(self._sent, self._failed, self._dropped)

    @staticmethod
    def _encode(event: dict) -> bytes:
        return json.dumps(event, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode(
            "utf-8"
        )

    def submit(self, event: dict) -> bool:
        try:
            encoded = self._encode(event)
            if len(encoded) > _MAX_EVENT_BYTES:
                encoded = self._encode(
                    {
                        **event,
                        "input": None,
                        "output": None,
                        "metadata": {"capture_truncated": True},
                    }
                )
        except (ValueError, TypeError, UnicodeError):
            encoded = b""

        with self._cv:
            if (
                not encoded
                or len(encoded) > _MAX_EVENT_BYTES
                or self._closing
                or len(self._pending) >= self._queue_size
            ):
                self._dropped += 1
                return False
            if self._worker is None:
                self._worker = Thread(target=self._run, name="agenttrace-delivery", daemon=True)
                try:
                    self._worker.start()
                except RuntimeError:
                    self._worker = None
                    self._dropped += 1
                    return False
            self._pending.append(encoded)
            self._enqueued += 1
            self._cv.notify_all()
            return True

    def flush(self, timeout: float) -> bool:
        with self._cv:
            goal = self._enqueued
            self._flush_until = max(self._flush_until, goal)
            self._cv.notify_all()
            return self._cv.wait_for(lambda: self._sent + self._failed >= goal, timeout)

    def close(self, timeout: float) -> bool:
        with self._cv:
            already_closing = self._closing
            self._closing = True
            self._cv.notify_all()
            worker = self._worker
        if worker is None:
            if not already_closing:
                self._http.close()
            return True
        worker.join(timeout)
        return not worker.is_alive()

    def _take_batch(self) -> list[bytes]:
        with self._cv:
            self._cv.wait_for(lambda: bool(self._pending) or self._closing)
            if not self._pending:
                return []
            self._cv.wait_for(
                lambda: (
                    self._closing
                    or len(self._pending) >= self._batch_size
                    or self._sent + self._failed < self._flush_until
                ),
                self._batch_interval,
            )
            batch: list[bytes] = []
            byte_count = len(_HEADER) + len(_TRAILER)
            while self._pending and len(batch) < self._batch_size:
                next_size = len(self._pending[0]) + bool(batch)
                if byte_count + next_size > _MAX_BATCH_BYTES:
                    break
                byte_count += next_size
                batch.append(self._pending.popleft())
            return batch

    def _send(self, body: bytes) -> bool:
        for attempt in range(self._max_retries + 1):
            retry_after = 0.0
            try:
                response = self._http.post(self._endpoint, content=body)
                if response.is_success:
                    return True
                if response.status_code not in _RETRYABLE_STATUS:
                    _LOG.warning(
                        "AgentTrace ingest rejected a batch (HTTP %s).", response.status_code
                    )
                    return False
                retry_after = self._retry_delay(response.headers.get("Retry-After", ""))
            except httpx.TransportError:
                pass

            if attempt < self._max_retries:
                delay = self._retry_base * (2**attempt) * random.uniform(0.5, 1.5)
                time.sleep(min(5.0, max(delay, retry_after)))
        _LOG.warning("AgentTrace ingest did not accept a batch within the retry budget.")
        return False

    @staticmethod
    def _retry_delay(value: str) -> float:
        return float(value) if value.isascii() and value.isdecimal() and len(value) <= 9 else 0.0

    def _run(self) -> None:
        try:
            while batch := self._take_batch():
                try:
                    sent = self._send(_HEADER + b",".join(batch) + _TRAILER)
                except Exception:
                    _LOG.warning("AgentTrace could not deliver a batch due to a transport error.")
                    sent = False
                with self._cv:
                    if sent:
                        self._sent += len(batch)
                    else:
                        self._failed += len(batch)
                    self._cv.notify_all()
        finally:
            self._http.close()
