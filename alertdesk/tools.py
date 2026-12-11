"""The tool layer: the same functions back the MCP server, the rules agent and the Claude agent.

Read tools never change anything. The only write, draft_rider_post, puts a draft in a local approval queue;
publishing it needs a person to run `python -m alertdesk.cli approve <id>`.
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import uuid

from .store import MODES, AlertStore

QUEUE = pathlib.Path(__file__).resolve().parents[1] / "data" / "approval_queue.jsonl"
ACCESS_EFFECTS = {"ELEVATOR_CLOSURE", "ESCALATOR_CLOSURE", "ACCESS_ISSUE"}


def search_alerts(store: AlertStore, route: str | None = None, station: str | None = None, effect: str | None = None,
                  mode: str | None = None, active_on: str | None = None, accessibility_only: bool = False) -> dict:
    """Filter alerts by route, station, effect, mode and date. Returns ids + short records, most severe first."""
    out, notes = [], []
    rid = store.resolve_route(route) if route else None
    if route and rid is None:
        notes.append(f"Unknown route '{route}'.")
    st = store.resolve_station(station) if station else None
    if station and st is None:
        notes.append(f"No alert mentions a station matching '{station}'.")
    rtype = next((k for k, v in MODES.items() if mode and v == mode.lower()), None)
    day = dt.date.fromisoformat(active_on) if active_on else None
    for a in store.alerts.values():
        if route and (rid is None or rid not in a.routes):
            continue
        if station and (st is None or st not in a.stations):
            continue
        if effect and a.effect != effect.upper():
            continue
        if mode and (rtype is None or rtype not in a.route_types):
            continue
        if accessibility_only and a.effect not in ACCESS_EFFECTS:
            continue
        if day and not a.active_on(day):
            continue
        out.append(a)
    out.sort(key=lambda a: (-a.severity, a.id))
    return {"count": len(out), "resolved": {"route": rid, "station": st}, "notes": notes, "alerts": [a.to_dict() for a in out]}


def get_alert(store: AlertStore, alert_id: str) -> dict:
    a = store.alerts.get(alert_id)
    return {"error": f"no alert {alert_id}"} if a is None else {**a.to_dict(), "description": a.description}


def service_digest(store: AlertStore, mode: str | None = None) -> dict:
    """Counts by mode and effect, plus the five most severe alerts: the control-room morning view."""
    by = {}
    for a in store.alerts.values():
        for t in a.route_types:
            m = MODES.get(t, str(t))
            if mode and m != mode:
                continue
            by.setdefault(m, {}).setdefault(a.effect, 0)
            by[m][a.effect] += 1
    top = sorted((a for a in store.alerts.values()
                  if not mode or any(MODES.get(t) == mode for t in a.route_types)), key=lambda a: (-a.severity, a.id))[:5]
    return {"by_mode_and_effect": by, "most_severe": [a.to_dict() for a in top]}


def draft_rider_post(alert_id: str, text: str, channel: str = "social") -> dict:
    """Queue a rider-facing post for human approval. Never publishes."""
    item = {"draft_id": uuid.uuid4().hex[:8], "alert_id": alert_id, "channel": channel, "text": text,
            "status": "awaiting_human_approval", "created_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    QUEUE.parent.mkdir(exist_ok=True)
    with QUEUE.open("a") as f:
        f.write(json.dumps(item) + "\n")
    return item
