import json
import pathlib

from alertdesk import agent, tools as T
from alertdesk.store import AlertStore

ROOT = pathlib.Path(__file__).resolve().parents[1]
S = AlertStore.snapshot()


def test_snapshot_loads():
    assert len(S.alerts) == 119
    assert S.resolve_route("Red") == "Red" and S.resolve_route("route 211") == "211"


def test_entrance_nodes_are_not_stations():
    assert not any("|" in n or n == "Buses" for n in S.station_names())


def test_search_filters_combine():
    r = T.search_alerts(S, effect="DETOUR", mode="bus", active_on="2026-12-11")
    assert r["count"] > 0 and all(a["effect"] == "DETOUR" and "bus" in a["modes"] for a in r["alerts"])


def test_unknown_route_is_flagged_not_guessed():
    r = T.search_alerts(S, route="9999")
    assert r["count"] == 0 and r["notes"]


def test_date_only_question_is_refused():
    assert agent.answer_rules(S, "anything on December 12?")["alert_ids"] == []


def test_draft_post_needs_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "QUEUE", tmp_path / "q.jsonl")
    item = T.draft_rider_post("1050378", "Route 211 inbound is detoured.")
    assert item["status"] == "awaiting_human_approval"
    assert json.loads((tmp_path / "q.jsonl").read_text())["status"] == "awaiting_human_approval"


def test_mcp_server_exposes_tools():
    import asyncio
    from alertdesk import mcp_server
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"search_alerts", "get_alert", "service_digest", "draft_rider_post"}


def test_ids_from_text():
    assert agent.ids_from_text("...\nALERT_IDS: 1050378, 1049036") == ["1050378", "1049036"]
    assert agent.ids_from_text("ALERT_IDS: none") == []
