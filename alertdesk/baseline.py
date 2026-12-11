"""Retrieval-only baseline: BM25 over alert header + description, the way a plain RAG chatbot would answer.

Returns the top-k alerts whose score clears a threshold. No structured filters: it only sees text.
"""
from __future__ import annotations

import math
import re

from .store import AlertStore

TOK = re.compile(r"[a-z0-9]+")
STOP = set("the a an is are on at of to in for any there and or what which my will be it this that do does with right now today".split())


def toks(s: str) -> list[str]:
    return [t for t in TOK.findall(s.lower()) if t not in STOP]


class BM25:
    def __init__(self, store: AlertStore, k1: float = 1.2, b: float = 0.75):
        self.ids = list(store.alerts)
        self.docs = [toks(a.header + " " + a.description + " " + a.service_effect) for a in store.alerts.values()]
        self.avg = sum(map(len, self.docs)) / len(self.docs)
        self.df = {}
        for d in self.docs:
            for t in set(d):
                self.df[t] = self.df.get(t, 0) + 1
        self.k1, self.b, self.n = k1, b, len(self.docs)

    def scores(self, q: str):
        qt = toks(q)
        out = []
        for i, d in enumerate(self.docs):
            s = 0.0
            for t in qt:
                f = d.count(t)
                if f:
                    idf = math.log(1 + (self.n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                    s += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avg))
            out.append((s, self.ids[i]))
        return sorted(out, reverse=True)

    def answer(self, q: str, k: int = 5, min_score: float = 4.0) -> dict:
        hits = [(s, i) for s, i in self.scores(q)[:k] if s >= min_score]
        return {"answer": "\n".join(f"[{i}]" for _, i in hits) or "No matching alerts.", "alert_ids": [i for _, i in hits], "tool_calls": []}
