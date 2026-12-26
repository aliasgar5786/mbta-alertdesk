"""Turn a rider or staff question into tool calls, then answer with the alert ids it relied on.

Backends:
  rules   - deterministic parser (route, station, effect, mode, date words) -> search_alerts. No API key, runs in CI.
  claude  - Claude with the same tools as function definitions (anthropic SDK). Needs ANTHROPIC_API_KEY.
Both return {"answer": str, "alert_ids": [...], "tool_calls": [...]} so the eval scores them the same way.
"""
from __future__ import annotations

import datetime as dt
import json
import re

from . import tools as T
from .store import MODES, SNAPSHOT_DATE, AlertStore

EFFECT_WORDS = [("detour", "DETOUR"), ("delay", "DELAY"), ("shuttle", "SHUTTLE"), ("suspend", "SUSPENSION"),
                ("stop clos", "STOP_CLOSURE"), ("stop move", "STOP_MOVE"), ("stop moving", "STOP_MOVE"), ("moved", "STOP_MOVE"),
                ("elevator", "ELEVATOR_CLOSURE"), ("escalator", "ESCALATOR_CLOSURE"), ("parking", "PARKING_ISSUE"),
                ("bike", "BIKE_ISSUE"), ("track change", "TRACK_CHANGE"), ("extra service", "EXTRA_SERVICE")]
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                         "september", "october", "november", "december"], 1)}


def parse(store: AlertStore, q: str, today: str = SNAPSHOT_DATE) -> dict:
    ql = q.lower()
    args: dict = {}
    m = re.search(r"\b(?:route|bus)\s+#?([a-z]{0,2}\d+[a-z]?)\b", ql)
    if m and store.resolve_route(m.group(1)):
        args["route"] = m.group(1)
    else:
        # named lines: "Red Line", "Green Line D", "Providence/Stoughton Line", "Mattapan Trolley"
        named = sorted(((rid, ln) for rid, (sn, ln, _t) in store.routes.items() if ln and rid in _NAMED_TYPES(store)),
                       key=lambda x: -len(x[1]))
        for rid, ln in named:
            full = ln.lower()
            base = full.removesuffix(" line")
            if full in ql or re.search(r"\b" + re.escape(base) + r" line\b", ql) or (rid.lower() in ("red", "orange", "blue") and re.search(r"\b" + rid.lower() + r"\b", ql)):
                args["route"] = rid
                break
    best = None
    for n in store.station_names():
        if n.lower() in ql and (best is None or len(n) > len(best)):
            best = n
    route_name = (store.routes.get(args.get("route"), ["", ""])[1] or "").lower()
    if best and not (args.get("route") and best.lower() in route_name):
        args["station"] = best
    if any(w in ql for w in ["accessib", "wheelchair", "elevator", "escalator"]):
        if "elevator" in ql and "escalator" not in ql:
            args["effect"] = "ELEVATOR_CLOSURE"
        elif "escalator" in ql and "elevator" not in ql:
            args["effect"] = "ESCALATOR_CLOSURE"
        else:
            args["accessibility_only"] = True
    else:
        for w, eff in EFFECT_WORDS:
            if w in ql:
                args["effect"] = eff
                break
    for t, name in MODES.items():
        if re.search(r"\b" + name + r"(?:es)?\b", ql) and "route" not in args:
            args["mode"] = name
    if "buses" in ql and "route" not in args:
        args["mode"] = "bus"
    d = re.search(r"(\d{4}-\d{2}-\d{2})", q)
    if d:
        args["active_on"] = d.group(1)
    else:
        m2 = re.search(r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})\b", ql)
        if m2:
            args["active_on"] = f"{today[:4]}-{MONTHS[m2.group(1)]:02d}-{int(m2.group(2)):02d}"
        elif re.search(r"\b(today|right now|now)\b", ql):
            args["active_on"] = today
    return args


def _NAMED_TYPES(store: AlertStore) -> set[str]:
    return {rid for rid, (sn, ln, t) in store.routes.items() if t in (0, 1, 2, 4)}


def answer_rules(store: AlertStore, q: str) -> dict:
    args = parse(store, q)
    if not (set(args) - {"active_on"}):
        return {"answer": "I could not tell which route, station or kind of disruption you mean.", "alert_ids": [], "tool_calls": []}
    res = T.search_alerts(store, **args)
    ids = [a["id"] for a in res["alerts"]]
    if res["notes"] and not ids:
        text = " ".join(res["notes"])
    elif not ids:
        text = "There are no MBTA alerts matching that right now."
    else:
        lines = [f"- [{a['id']}] {a['header']}" for a in res["alerts"][:5]]
        text = f"{len(ids)} alert(s) match:\n" + "\n".join(lines) + ("\n(more not shown)" if len(ids) > 5 else "")
    return {"answer": text, "alert_ids": ids, "tool_calls": [{"tool": "search_alerts", "args": args}]}


TOOL_SPECS = [
    {"name": "search_alerts", "description": "Filter current MBTA alerts. All arguments optional; combine them.",
     "input_schema": {"type": "object", "properties": {
         "route": {"type": "string", "description": "Route id or name, e.g. '211', 'Red', 'CR-Fitchburg'"},
         "station": {"type": "string", "description": "Station or stop name, e.g. 'Alewife'"},
         "effect": {"type": "string", "description": "MBTA effect code, e.g. DETOUR, DELAY, ELEVATOR_CLOSURE"},
         "mode": {"type": "string", "enum": list(MODES.values()), "description": "Transit mode to limit to"},
         "active_on": {"type": "string", "description": "YYYY-MM-DD; only alerts active that day"},
         "accessibility_only": {"type": "boolean", "description": "True for only elevator, escalator and accessibility alerts"}}}},
    {"name": "get_alert", "description": "Full text of one alert: header, description, effect, cause, active periods and affected routes and stops. Returns an error if the id is unknown.",
     "input_schema": {"type": "object", "properties": {"alert_id": {"type": "string", "description": "Alert id from search_alerts, e.g. '1001814'"}}, "required": ["alert_id"]}},
    {"name": "service_digest", "description": "Counts by mode and effect plus the 5 most severe alerts.",
     "input_schema": {"type": "object", "properties": {"mode": {"type": "string", "enum": list(MODES.values()), "description": "Limit to one transit mode"}}}},
]
SYSTEM = (f"You answer questions about MBTA service disruptions for customer-support staff. Today is Friday {SNAPSHOT_DATE} (Boston time). "
          "Use the tools; never answer from memory. Cite every alert you rely on as [alert_id]. If no alert matches, "
          "say so plainly. End with a line 'ALERT_IDS: id1, id2' listing every matching alert id, or 'ALERT_IDS: none'.")


def answer_claude(store: AlertStore, q: str, model: str = "claude-opus-5-5") -> dict:  # pragma: no cover - needs API key
    import anthropic
    client = anthropic.Anthropic()
    msgs, calls = [{"role": "user", "content": q}], []
    for _ in range(6):
        r = client.messages.create(model=model, max_tokens=1500, system=SYSTEM, tools=TOOL_SPECS, messages=msgs)
        msgs.append({"role": "assistant", "content": r.content})
        uses = [b for b in r.content if b.type == "tool_use"]
        if not uses:
            text = "".join(b.text for b in r.content if b.type == "text")
            return {"answer": text, "alert_ids": ids_from_text(text), "tool_calls": calls}
        results = []
        for u in uses:
            fn = {"search_alerts": T.search_alerts, "get_alert": T.get_alert, "service_digest": T.service_digest}[u.name]
            out = fn(store, **u.input)
            calls.append({"tool": u.name, "args": u.input})
            results.append({"type": "tool_result", "tool_use_id": u.id, "content": json.dumps(out)[:20000]})
        msgs.append({"role": "user", "content": results})
    return {"answer": "(stopped after 6 tool rounds)", "alert_ids": [], "tool_calls": calls}


def ids_from_text(text: str) -> list[str]:
    m = re.search(r"ALERT_IDS:\s*(.*)", text)
    if not m or m.group(1).strip().lower().startswith("none"):
        return []
    return re.findall(r"\d{5,8}", m.group(1))
