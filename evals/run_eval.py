"""Score each system on a question set by the alert ids it returns.

Per question: precision, recall, exact set match. "No-alert" questions (empty gold) count as correct only if the
system returns nothing. Systems: bm25 (retrieval only), rules (tool-using agent, no LLM), and any saved
predictions file (e.g. the Claude preview run) passed with --preds name=path.
Usage: python -m evals.run_eval evals/questions_templated.jsonl [--preds claude=evals/preds/claude_templated.jsonl]
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib

from alertdesk import agent
from alertdesk.baseline import BM25
from alertdesk.store import AlertStore

ROOT = pathlib.Path(__file__).resolve().parents[1]


def score(gold: list[str], pred: list[str]):
    g, p = set(gold), set(pred)
    if not g:
        ok = not p
        return {"precision": float(ok), "recall": float(ok), "exact": ok}
    tp = len(g & p)
    return {"precision": tp / len(p) if p else 0.0, "recall": tp / len(g), "exact": g == p}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("questions")
    ap.add_argument("--preds", action="append", default=[])
    a = ap.parse_args(argv)
    qs = [json.loads(l) for l in pathlib.Path(a.questions).read_text().splitlines() if l.strip()]
    store = AlertStore.snapshot()
    bm = BM25(store)
    systems = {"bm25 (retrieval only)": {q["id"]: bm.answer(q["q"])["alert_ids"] for q in qs},
               "rules agent + tools": {q["id"]: agent.answer_rules(store, q["q"])["alert_ids"] for q in qs}}
    for spec in a.preds:
        name, path = spec.split("=", 1)
        systems[name] = {r["id"]: r["alert_ids"] for r in map(json.loads, pathlib.Path(path).read_text().splitlines()) if r}
    res = {}
    for name, preds in systems.items():
        per = [dict(type=q["type"], **score(q["gold"], preds.get(q["id"], []))) for q in qs]
        bytype = collections.defaultdict(list)
        for r in per:
            bytype[r["type"]].append(r)
        agg = lambda rs: {"n": len(rs), "exact": round(sum(r["exact"] for r in rs) / len(rs), 3),
                          "precision": round(sum(r["precision"] for r in rs) / len(rs), 3), "recall": round(sum(r["recall"] for r in rs) / len(rs), 3)}
        res[name] = {"all": agg(per), "by_type": {t: agg(v) for t, v in sorted(bytype.items())},
                     "misses": [q["id"] for q, r in zip(qs, per) if not r["exact"]]}
    stem = pathlib.Path(a.questions).stem
    out = ROOT / "evals/results"
    out.mkdir(exist_ok=True)
    (out / f"{stem}.json").write_text(json.dumps(res, indent=1))
    types = sorted({q["type"] for q in qs})
    L = [f"### {stem} ({len(qs)} questions)", "", "| System | Exact answer set | Precision | Recall | " + " | ".join(f"{t} (exact)" for t in types) + " |",
         "|---|---|---|---|" + "---|" * len(types)]
    for name, r in res.items():
        L.append(f"| {name} | {r['all']['exact']:.0%} | {r['all']['precision']:.0%} | {r['all']['recall']:.0%} | "
                 + " | ".join(f"{r['by_type'][t]['exact']:.0%}" if t in r["by_type"] else "" for t in types) + " |")
    print("\n".join(L))
    (out / f"{stem}.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
