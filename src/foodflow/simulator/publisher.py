import json
from datetime import datetime
from pathlib import Path

import pika

from foodflow.events import EXCHANGE, declare, to_json
from foodflow.simulator.schedule import due_events, write_atomic

CURSOR_EVERY = 500


class Publisher:
    def __init__(self, url: str, sim_dir: Path) -> None:
        self.sim_dir = sim_dir
        self.cursor_path = sim_dir / "cursor.json"
        self.cursor: dict[str, int] = (
            json.loads(self.cursor_path.read_text()) if self.cursor_path.exists() else {})
        self.connection = pika.BlockingConnection(pika.URLParameters(url))
        self.channel = self.connection.channel()
        declare(self.channel)
        self.channel.confirm_delivery()

    def publish_due(self, now: datetime) -> int:
        sent = 0
        try:
            for name, n, event in due_events(self.sim_dir, dict(self.cursor), now):
                self.channel.basic_publish(
                    EXCHANGE, f"order.{event.event_type}", to_json(event),
                    pika.BasicProperties(delivery_mode=2, content_type="application/json",
                                         message_id=event.event_id),
                    mandatory=True)
                self.cursor[name] = n
                sent += 1
                if sent % CURSOR_EVERY == 0:
                    self.save_cursor()
        finally:
            self.save_cursor()
        return sent

    def save_cursor(self) -> None:
        write_atomic(self.cursor_path, json.dumps(self.cursor, sort_keys=True).encode())

    def close(self) -> None:
        self.connection.close()
