"""Build the templated question set with gold answers computed straight from the raw API JSON.

Gold does not use alertdesk/tools.py: it reads informed_entity, effect and active_period from
data/raw/mbta_alerts_*.json directly, so a bug in the tool layer shows up as an error instead of agreeing with itself.
Question types (seeded, fixed):
  route_status   "Any service alerts on Route 211?"                  gold = alerts naming that route
  route_none     same, for routes with no alerts                     gold = empty
  station_access "Are the elevators/escalators at X working?"        gold = elevator/escalator closures at X
  mode_effect    "Which bus routes have detours right now?"          gold = effect + mode + active today
  route_date     "Will the Red Line be affected on December 14?"     gold = route + active that day
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import random

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
TODAY = dt.date(2026, 12, 11)
MODES = {0: "light rail", 1: "subway", 2: "commuter rail", 3: "bus", 4: "ferry"}


def active(a, day):
    for p in a["attributes"]["active_period"]:
        s = dt.date.fromisoformat(p["start"][:10])
        e = dt.date.fromisoformat(p["end"][:10]) if p.get("end") else None
        if s <= day and (e is None or e >= day):
            return True
    return False


def main():
    rnd = random.Random(11)
    al = json.loads((RAW / "mbta_alerts_2026-12-11.json").read_text())["data"]
    stops = json.loads((RAW / "mbta_stops_2026-12-11.json").read_text())
    routes = json.loads((RAW / "mbta_routes_2026-12-11.json").read_text())
    by_route = {}
    for a in al:
        for e in a["attributes"]["informed_entity"]:
            if e.get("route"):
                by_route.setdefault(e["route"], set()).add(a["id"])

    def rname(rid):
        sn, ln, t = routes[rid]
        if t == 3:
            return f"Route {sn}"
        if t == 2:
            return ln
        return ln if ln else rid

    qs = []
    bus = [r for r in by_route if routes.get(r, [0, 0, -1])[2] == 3]
    other = [r for r in by_route if r in routes and routes[r][2] in (0, 1, 2, 4)]
    phr = ["Any service alerts on {r}?", "Is {r} running normally?", "What's going on with {r}?", "Are there problems on {r}?"]
    for rid in rnd.sample(sorted(bus), min(18, len(bus))) + rnd.sample(sorted(other), min(10, len(other))):
        qs.append({"type": "route_status", "q": rnd.choice(phr).format(r=rname(rid)), "gold": sorted(by_route[rid])})
    quiet = sorted(r for r, v in routes.items() if r not in by_route and v[2] in (1, 2, 3))
    for rid in rnd.sample(quiet, 8):
        qs.append({"type": "route_none", "q": rnd.choice(phr).format(r=rname(rid)), "gold": []})
    # station accessibility (parent station names; skip entrance nodes)
    acc = {}
    for a in al:
        eff = a["attributes"]["effect"]
        if eff not in ("ELEVATOR_CLOSURE", "ESCALATOR_CLOSURE"):
            continue
        for e in a["attributes"]["informed_entity"]:
            if e.get("stop") in stops:
                n, _p, pn = stops[e["stop"]]
                st = pn or n
                if "|" in st or "," in st or st.lower() in ("buses", "busway"):
                    continue
                acc.setdefault((st, eff), set()).add(a["id"])
    for (st, eff), ids in sorted(acc.items()):
        word = "elevator" if eff == "ELEVATOR_CLOSURE" else "escalator"
        qs.append({"type": "station_access", "q": rnd.choice([f"Is the {word} at {st} working?", f"Any {word} outages at {st}?"]), "gold": sorted(ids)})
    for t, eff, words in [(3, "DETOUR", "detours"), (3, "DELAY", "delays"), (2, "DELAY", "delays"), (3, "STOP_MOVE", "stop moves"),
                          (3, "STOP_CLOSURE", "stop closures"), (1, "ESCALATOR_CLOSURE", "escalator closures")]:
        gold = sorted(a["id"] for a in al if a["attributes"]["effect"] == eff and active(a, TODAY)
                      and any(e.get("route_type") == t for e in a["attributes"]["informed_entity"]))
        mode = MODES[t]
        qs.append({"type": "mode_effect", "q": f"Which {mode} services have {words} right now?", "gold": gold})
    for rid, day in [("Red", 14), ("Orange", 13), ("Green-B", 12), ("Blue", 15), ("CR-Worcester", 13)] + [(r, d) for r, d in zip(rnd.sample(sorted(bus), 6), [12, 13, 14, 15, 16, 18])]:
        if rid not in routes:
            continue
        d = dt.date(2026, 12, day)
        gold = sorted(a["id"] for a in al if a["id"] in by_route.get(rid, set()) and active(a, d))
        qs.append({"type": "route_date", "q": f"Will {rname(rid)} be affected on December {day}?", "gold": gold})
    for i, q in enumerate(qs):
        q["id"] = f"t{i:03d}"
    (ROOT / "evals/questions_templated.jsonl").write_text("\n".join(json.dumps(q) for q in qs) + "\n")
    import collections
    print(len(qs), collections.Counter(q["type"] for q in qs))


if __name__ == "__main__":
    main()
