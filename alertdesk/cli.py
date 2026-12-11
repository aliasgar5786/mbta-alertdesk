"""Command line: ask a question, call a tool directly, or approve a queued rider post.

  python -m alertdesk.cli ask "Is Route 211 detoured?"            rules agent on the snapshot
  python -m alertdesk.cli tool search_alerts '{"route": "211"}'   any tool, JSON args
  python -m alertdesk.cli queue                                   list drafts awaiting approval
  python -m alertdesk.cli approve <draft_id>                      a person approves; posts to the webhook in config.yaml
Add --live to use the live MBTA API instead of the 2026-12-11 snapshot.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request

import yaml

from . import agent, tools as T
from .store import ROOT, AlertStore


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    live = "--live" in argv
    argv = [a for a in argv if a != "--live"]
    cmd = argv[0] if argv else "help"
    if cmd in ("ask", "tool", "digest"):
        store = AlertStore.live() if live else AlertStore.snapshot()
    if cmd == "ask":
        r = agent.answer_rules(store, " ".join(argv[1:]))
        print(r["answer"])
    elif cmd == "tool":
        fn = {"search_alerts": T.search_alerts, "get_alert": T.get_alert, "service_digest": T.service_digest}[argv[1]]
        print(json.dumps(fn(store, **json.loads(argv[2] if len(argv) > 2 else "{}")), indent=1))
    elif cmd == "digest":
        print(json.dumps(T.service_digest(store), indent=1))
    elif cmd == "queue":
        if T.QUEUE.exists():
            print(T.QUEUE.read_text())
    elif cmd == "approve":
        return approve(argv[1])
    else:
        print(__doc__)
    return 0


def approve(draft_id: str) -> int:
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    rows = [json.loads(l) for l in T.QUEUE.read_text().splitlines()] if T.QUEUE.exists() else []
    hit = next((r for r in rows if r["draft_id"] == draft_id), None)
    if hit is None:
        print(f"no draft {draft_id}")
        return 1
    hit["status"] = "approved"
    url = os.environ.get(cfg["approval"]["webhook_env"])
    if url:
        body = json.dumps({"text": f"[{hit['channel']}] {hit['text']} (alert {hit['alert_id']})"}).encode()
        urllib.request.urlopen(urllib.request.Request(url, body, {"content-type": "application/json"}), timeout=10)
        hit["status"] = "posted"
    T.QUEUE.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(json.dumps(hit, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
