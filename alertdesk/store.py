"""Load MBTA alerts (live API or a saved snapshot) into plain Python records the tools can filter.

Live:     AlertStore.live()      needs network to api-v3.mbta.com (optional MBTA_API_KEY for higher rate limits)
Snapshot: AlertStore.snapshot()  the 2026-12-11 capture in data/raw, used by tests and evals so results are fixed
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import json
import os
import pathlib
import re
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
SNAPSHOT_DATE = "2026-12-11"
API = "https://api-v3.mbta.com"
MODES = {0: "light rail", 1: "subway", 2: "commuter rail", 3: "bus", 4: "ferry"}
FIELDS = "header,description,effect,cause,severity,active_period,informed_entity,service_effect,lifecycle,timeframe,created_at"


@dataclasses.dataclass
class Alert:
    id: str
    header: str
    description: str
    effect: str
    cause: str
    severity: int
    lifecycle: str
    service_effect: str
    periods: list[tuple[dt.datetime, dt.datetime | None]]
    routes: set[str]
    route_types: set[int]
    stops: set[str]
    stations: set[str]          # human names: parent station if any, else the stop name
    facilities: set[str]

    def active_on(self, day: dt.date) -> bool:
        for s, e in self.periods:
            if s.date() <= day and (e is None or e.date() >= day):
                return True
        return False

    def to_dict(self) -> dict:
        return {"id": self.id, "header": self.header, "effect": self.effect, "cause": self.cause, "severity": self.severity,
                "lifecycle": self.lifecycle, "routes": sorted(self.routes), "modes": sorted(MODES.get(t, str(t)) for t in self.route_types),
                "stations": sorted(self.stations)[:12],
                "active_periods": [[s.isoformat(), e.isoformat() if e else None] for s, e in self.periods[:6]]}


def _ts(s):
    return dt.datetime.fromisoformat(s) if s else None


class AlertStore:
    def __init__(self, alerts_json: dict, stops: dict, routes: dict):
        self.routes = routes        # id -> [short_name, long_name, type]
        self.stop_names = stops     # id -> [name, parent_id, parent_name]
        self.alerts: dict[str, Alert] = {}
        for a in alerts_json["data"]:
            at = a["attributes"]
            ents = at.get("informed_entity") or []
            stations = set()
            for e in ents:
                if e.get("stop") and e["stop"] in stops:
                    name, _pid, pname = stops[e["stop"]]
                    label = pname or name
                    # entrance and exit nodes ("1 | State St", "Buses", "College Ave, Tufts University, Buses") are not stations
                    if "|" not in label and "," not in label and label.lower() not in {"buses", "busway"}:
                        stations.add(label)
            self.alerts[a["id"]] = Alert(
                id=a["id"], header=at.get("header") or "", description=at.get("description") or "", effect=at.get("effect") or "",
                cause=at.get("cause") or "", severity=at.get("severity") or 0, lifecycle=at.get("lifecycle") or "",
                service_effect=at.get("service_effect") or "",
                periods=[(_ts(p["start"]), _ts(p.get("end"))) for p in at.get("active_period") or []],
                routes={e["route"] for e in ents if e.get("route")},
                route_types={e["route_type"] for e in ents if e.get("route_type") is not None},
                stops={e["stop"] for e in ents if e.get("stop")}, stations=stations,
                facilities={e["facility"] for e in ents if e.get("facility")})

    # ---- loading ----
    @classmethod
    def snapshot(cls, date: str = SNAPSHOT_DATE) -> "AlertStore":
        return cls(json.loads((RAW / f"mbta_alerts_{date}.json").read_text()),
                   json.loads((RAW / f"mbta_stops_{date}.json").read_text()),
                   json.loads((RAW / f"mbta_routes_{date}.json").read_text()))

    @classmethod
    def live(cls) -> "AlertStore":  # pragma: no cover - needs network
        def get(path):
            req = urllib.request.Request(API + path, headers={"accept": "application/vnd.api+json",
                                                              **({"x-api-key": os.environ["MBTA_API_KEY"]} if os.environ.get("MBTA_API_KEY") else {})})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        alerts = get(f"/alerts?fields[alert]={FIELDS}&page[limit]=500")
        ids = sorted({e["stop"] for a in alerts["data"] for e in a["attributes"]["informed_entity"] if e.get("stop")})
        stops = {}
        for i in range(0, len(ids), 100):
            r = get("/stops?fields[stop]=name&include=parent_station&filter[id]=" + ",".join(ids[i:i + 100]))
            par = {p["id"]: p["attributes"]["name"] for p in r.get("included", [])}
            for s in r["data"]:
                pid = ((s.get("relationships") or {}).get("parent_station") or {}).get("data")
                pid = pid["id"] if pid else None
                stops[s["id"]] = [s["attributes"]["name"], pid, par.get(pid)]
        routes = {r["id"]: [r["attributes"]["short_name"], r["attributes"]["long_name"], r["attributes"]["type"]]
                  for r in get("/routes?fields[route]=short_name,long_name,type")["data"]}
        return cls(alerts, stops, routes)

    # ---- lookups used by tools and the agent ----
    def route_label(self, rid: str) -> str:
        sn, ln, _ = self.routes.get(rid, [rid, "", None])
        return f"Route {sn}" if sn else (ln or rid)

    def resolve_route(self, text: str) -> str | None:
        t = text.strip().lower().removeprefix("route ").removeprefix("bus ").strip()
        for rid, (sn, ln, _) in self.routes.items():
            if t in {rid.lower(), (sn or "").lower(), (ln or "").lower(), (ln or "").lower().removesuffix(" line")}:
                return rid
        return None

    def station_names(self) -> set[str]:
        return {n for a in self.alerts.values() for n in a.stations}

    def resolve_station(self, text: str) -> str | None:
        t = re.sub(r"\s+", " ", text.strip().lower())
        names = self.station_names()
        exact = [n for n in names if n.lower() == t]
        if exact:
            return exact[0]
        part = sorted((n for n in names if t in n.lower()), key=len)
        return part[0] if part else None
