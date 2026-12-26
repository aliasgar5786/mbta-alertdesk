# AlertDesk: an MCP agent for MBTA service disruptions

## Results in plain English

- **Headline:** on 40 rider questions written by someone else, the agent gave exactly the right answer **95%** of the time.
- **What it means:** giving an AI structured lookups (route, date, type of disruption) answers "is my bus running?" far better than searching alert text.
- **Compared with:** plain text search (the usual RAG approach) got **18%** right, and a hand-written rules parser using the same lookups got **60%**.
- **Caveat:** the Claude run is a preview inside Claude Code on one day's alert snapshot.

**An MCP server and agent that answers "is my bus running?" questions from the live MBTA V3 alerts API, drafts
rider posts that a person must approve, and is evaluated on 124 questions, including a 40-question blind set
written by a separate model.**

```
$ python -m alertdesk.cli ask "Which bus services have detours right now?"
10 alert(s) match:
- [1001875] SL2 is detoured weekdays from 6 PM until end of service, skipping Northern Ave @ Tide St. ...
- [1022195] Route 220 detoured due to construction. The closest stops with inbound service are ...
- [1035250] Route 121 is detoured on weekdays from 6:00 AM to 3:00 PM due to construction. ...
```

## Result

Snapshot: all 119 MBTA alerts live on Friday 2026-12-11 (bus, subway, light rail, commuter rail, ferry). A system
is scored on whether it returns exactly the right set of alert ids.

| System | Templated set, 84 questions (dev) | **Blind set, 40 questions** | Blind precision | Blind recall |
|---|---|---|---|---|
| Keyword search over alert text (BM25, plain RAG) | 13% | **18%** | 41% | 61% |
| Rules parser + the same tools (no LLM) | 100% | **60%** | 68% | 66% |
| Claude + the same tools (preview run*) | 100% | **95%** | 100% | 97% |

**What I learned**

1. **Text search is the wrong tool for operational questions.** "Is the 1 bus OK?" needs a filter on route = 1
   and today's date, not documents that mention "1". Plain retrieval got 18% of blind questions exactly right.
2. **Structured tools are the fix, and the planner is the bottleneck.** With identical tools, a rules parser that
   was perfect on the questions I wrote dropped to 60% on questions written by someone else ("the D branch",
   "the Worcester line", "this Sunday"). Claude with the same tools reached 95%. The LLM earns its cost in turning
   language into the right lookup, not in knowing transit.
3. **The two Claude misses are judgment calls, not errors in the data.** Asked whether the Blue Line runs
   normally this weekend, it listed the suspension but not the escalator outages; asked about route 96 "on
   Sunday mornings", it skipped an open-ended escalator closure at Davis. A product decision (do accessibility
   alerts count as "running normally"?) belongs in the prompt and the eval, not left to chance.

\* *Preview run: a fresh Claude Opus 5.5 session played the agent, with the system prompt in `alertdesk/agent.py`,
and was allowed to get information only by calling the tools through `alertdesk.cli`. The build environment had no
API key. `answer_claude()` runs the same loop through the Anthropic API. Predictions: `evals/preds/`.*

**Read with care.** The templated set was used while building the rules parser, so its 100% is a dev number.
The blind set's gold answers were written by a separate Claude session from the raw JSON only (its filter code is
in `evals/blind_gold_helper.py`); I did not edit them. 40 questions is small: one question moves the score 2.5 points.

## How it works

```mermaid
flowchart LR
    Q[Rider or staff question] --> P{Planner<br/>rules or Claude}
    P -->|MCP / function calls| T[Tools]
    T --> S[(MBTA V3 API<br/>alerts, stops, routes<br/>live or snapshot)]
    T --> A[Answer citing alert ids]
    P -.->|draft_rider_post| QQ[(Approval queue)]
    QQ -->|person runs approve| W[Slack webhook]
```

| Tool | What it does | Writes? |
|---|---|---|
| `search_alerts` | Filters by route, station, effect code, mode, date, accessibility | No |
| `get_alert` | Full text of one alert | No |
| `service_digest` | Counts by mode and effect, five most severe: the control-room morning view | No |
| `draft_rider_post` | Queues a rider-facing post | Only to a local queue; `alertdesk.cli approve` posts it |

The same four tools back the MCP server (`python -m alertdesk.mcp_server`, for Claude Desktop or Claude Code),
the rules agent and the Claude agent. Configuration (`config.yaml`) names the data source, the webhook environment
variable and the post channels; secrets stay in environment variables.

## Tool definitions

Dec 2026: every tool parameter now has a description with an example, and `get_alert` says what it returns. A tool-spec linter I wrote later (agent-tool-lint) had flagged 12 error-level gaps in the MCP server and 5 in the Claude tool specs; both are now at 0. Tool behavior is unchanged and the eval was not rerun.

## Run it

```bash
pip install -e ".[dev]"
pytest -q
python -m alertdesk.cli ask "Is the escalator at Alewife working?"
python -m alertdesk.cli ask --live "Any delays on the Red Line?"     # live API
python -m evals.run_eval evals/questions_blind.jsonl --preds "claude (preview)=evals/preds/claude_blind.jsonl"
python -m alertdesk.mcp_server                                       # add to Claude Desktop as a stdio server

pip install -e ".[claude]"; export ANTHROPIC_API_KEY=...
python -c "from alertdesk.store import AlertStore; from alertdesk.agent import answer_claude; print(answer_claude(AlertStore.snapshot(), 'Is the D branch OK?')['answer'])"
```

## Data

MBTA V3 API (`api-v3.mbta.com`), public. The snapshot in `data/raw/` holds the 119 alerts, the 519 stops they name
(with parent stations) and 179 routes, captured 2026-12-11. Use of MBTA data follows the MBTA's developer terms
(see mbta.com/developers); this project is not affiliated with or endorsed by the MBTA.

## What I would do next

- Run the Claude backend through the API and record latency and cost per question.
- Settle the "do accessibility alerts count?" policy and add it to the system prompt and the blind gold.
- Add a stop-level resolver (nearby stops by name) so "Porter" means the station, not "Elm St @ Porter St".
