"""The network's message board.

Every agent posts what it did and what it needs here, and reads the topics it cares about.
Messages are append-only JSON lines in data/bus/<topic>.jsonl, committed to the repo,
so the board is shared across agents, runs and (later) the Charlin's HQ app.

Topic naming: <agent>.<event>, e.g.
  studio.request        someone asks Studio for a product
  studio.pitch          Studio pitched a product
  studio.order_drafted  a print order is waiting for payment  (Finance agent will listen)
"""
import json
import time
import uuid
from datetime import datetime, timezone
from .config import DATA

BUS = DATA / "bus"
BUS.mkdir(parents=True, exist_ok=True)


def post(topic, sender, payload):
    msg = {
        "id": uuid.uuid4().hex[:10],
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "topic": topic,
        "from": sender,
        "payload": payload,
    }
    with open(BUS / f"{topic}.jsonl", "a") as f:
        f.write(json.dumps(msg) + "\n")
    return msg


def read(topic, unhandled_by=None):
    """All messages on a topic. If unhandled_by is given, skip ones that agent already handled."""
    path = BUS / f"{topic}.jsonl"
    if not path.exists():
        return []
    msgs = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    if unhandled_by:
        done = _handled(unhandled_by)
        msgs = [m for m in msgs if m["id"] not in done]
    return msgs


def mark_handled(agent, msg_id):
    with open(BUS / f"_handled.{agent}.txt", "a") as f:
        f.write(msg_id + "\n")


def _handled(agent):
    p = BUS / f"_handled.{agent}.txt"
    return set(p.read_text().split()) if p.exists() else set()
