# 60-second demo

```bash
pip install -e ".[dev]"
python -m alertdesk.cli ask "Is the escalator at Alewife working?"
```

1. **Ask a rider question (15 s).** The answer lists the matching alerts with their ids, such as Alewife Escalator 353 (main concourse to busway) out for maintenance. Each answer cites alert ids so a support person can check it.
2. **Why structured lookups (20 s).** The agent turns the question into filters (station, accessibility only) instead of searching alert text. On 40 questions written by someone else: 95% exactly right, vs 18% for plain text search (the usual RAG approach) and 60% for a hand-written rules parser.
3. **The human gate (15 s).** `draft_rider_post` only queues a draft with status `awaiting_human_approval`. Nothing is published by the agent.
4. **The caveat (10 s).** The Claude run is a preview on one day's alert snapshot. Add `--live` to ask against the live MBTA API.
