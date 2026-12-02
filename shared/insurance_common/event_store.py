"""SQLite-backed event bus for running the whole platform locally without RabbitMQ (ADR-011).

Publishers append to one shared SQLite file; each consumer polls it, remembers its own offset,
and applies the same at-least-once, retry-then-dead-letter semantics as the RabbitMQ consumer
(`process_message`). Development only: one machine, modest volume.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from insurance_common.events import MAX_ATTEMPTS, Event, Outcome, process_message

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    body BLOB NOT NULL,
    published_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_type ON events(event_type, seq);
CREATE TABLE IF NOT EXISTS consumer_offsets (consumer TEXT PRIMARY KEY, last_seq INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dead_letters (
    consumer TEXT NOT NULL,
    seq INTEGER NOT NULL,
    event_id TEXT,
    event_type TEXT,
    body BLOB NOT NULL,
    failed_at TEXT NOT NULL,
    PRIMARY KEY (consumer, seq)
);
"""


def _connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")  # concurrent readers while one process writes
    conn.execute("PRAGMA busy_timeout=10000")
    conn.executescript(_SCHEMA)
    return conn


class SqliteEventPublisher:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)

    def publish(self, event: Event) -> None:
        with closing(_connect(self.path)) as conn:
            conn.execute(
                "INSERT INTO events (event_id, event_type, body, published_at) VALUES (?, ?, ?, ?)",
                (
                    event.event_id,
                    event.event_type,
                    event.model_dump_json().encode(),
                    datetime.now(UTC).isoformat(),
                ),
            )


class SqliteEventConsumer:
    """Polls for events bound to `routing_keys`. `poll_once` is the unit of work (testable);
    `run` loops forever."""

    def __init__(
        self,
        path: str | Path,
        consumer: str,
        routing_keys: list[str],
        handle: Callable[[Event], None],
        batch_size: int = 50,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.path = str(path)
        self.consumer = consumer
        self.routing_keys = list(routing_keys)
        self.handle = handle
        self.batch_size = batch_size
        self.sleep = sleep

    def poll_once(self) -> int:
        """Processes up to one batch; returns how many bound events were handled."""
        with closing(_connect(self.path)) as conn:
            row = conn.execute(
                "SELECT last_seq FROM consumer_offsets WHERE consumer = ?", (self.consumer,)
            ).fetchone()
            last = row[0] if row else 0
            # Routing keys travel as one JSON parameter: the SQL text is constant.
            rows = conn.execute(
                "SELECT seq, event_id, event_type, body FROM events "
                "WHERE seq > ? AND event_type IN (SELECT value FROM json_each(?)) "
                "ORDER BY seq LIMIT ?",
                (last, json.dumps(self.routing_keys), self.batch_size),
            ).fetchall()
            for seq, event_id, event_type, body in rows:
                self._deliver(conn, seq, event_id, event_type, body)
                conn.execute(
                    "INSERT INTO consumer_offsets (consumer, last_seq) VALUES (?, ?) "
                    "ON CONFLICT(consumer) DO UPDATE SET last_seq = excluded.last_seq",
                    (self.consumer, seq),
                )
            return len(rows)

    def _deliver(self, conn, seq: int, event_id: str, event_type: str, body: bytes) -> None:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            outcome = process_message(self.handle, bytes(body), attempt)
            if outcome == Outcome.ACK:
                return
            if outcome == Outcome.DEAD_LETTER:
                break
            self.sleep(0.2 * attempt)  # simple backoff between retries
        conn.execute(
            "INSERT OR REPLACE INTO dead_letters VALUES (?, ?, ?, ?, ?, ?)",
            (self.consumer, seq, event_id, event_type, body, datetime.now(UTC).isoformat()),
        )
        logger.error("event dead-lettered", extra={"event": event_type, "event_id": event_id})

    def run(self, poll_interval: float = 0.5) -> None:  # pragma: no cover - endless loop
        logger.info("sqlite consumer started", extra={"queue": self.consumer, "path": self.path})
        while True:
            if self.poll_once() == 0:
                self.sleep(poll_interval)


def dead_letters(path: str | Path, consumer: str) -> list[tuple]:
    with closing(_connect(path)) as conn:
        return conn.execute(
            "SELECT seq, event_type FROM dead_letters WHERE consumer = ? ORDER BY seq", (consumer,)
        ).fetchall()
