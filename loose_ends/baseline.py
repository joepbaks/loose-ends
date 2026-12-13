"""The opponent: the pipeline you would build with a short context window.

    python -m loose_ends.baseline --build build/full --window-tokens 100000

Map:    cut the archive into windows, extract commitments per window.
Reduce: for every commitment not shown as kept inside its own window, search the later
        messages (BM25, top k) and ask the model again with only those results.

Same model, same prompts, same scoring. The only difference is how much it can see at once.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
from collections import Counter

from . import prompts
from .mail import parse_corpus
from .savant import parse_json

_TOK = re.compile(r"[a-z0-9]{2,}")


class BM25:
    def __init__(self, docs: list[dict], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.tf = [Counter(_TOK.findall((d["subject"] + " " + d["body"]).lower())) for d in docs]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = (sum(self.len) / len(docs)) if docs else 1.0
        df: Counter = Counter()
        for t in self.tf:
            df.update(t.keys())
        n = len(docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def search(self, query: str, k: int, after: str = "") -> list[dict]:
        q = _TOK.findall(query.lower())
        scored = []
        for i, d in enumerate(self.docs):
            if d["date"] <= after:
                continue
            s = 0.0
            for w in q:
                f = self.tf[i].get(w, 0)
                if f:
                    s += self.idf[w] * f * (self.k1 + 1) / (
                        f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            if s > 0:
                scored.append((s, i))
        scored.sort(reverse=True)
        return [self.docs[i] for _, i in scored[:k]]


def render(m: dict) -> str:
    return (f'<msg id="{m["id"]}" date="{m["date"]}" from="{m["from"]}" to="{m["to"]}" '
            f'subject="{m["subject"]}">\n{m["body"]}\n</msg>')


def chunks(msgs: list[dict], window_tokens: int, cpt: float) -> list[list[dict]]:
    out, cur, size = [], [], 0
    for m in msgs:
        t = int(len(render(m)) / cpt) + 1
        if cur and size + t > window_tokens:
            out.append(cur)
            cur, size = [], 0
        cur.append(m)
        size += t
    if cur:
        out.append(cur)
    return out


def run(llm, corpus: str, window_tokens: int = 100_000, cpt: float = 3.3, top_k: int = 20,
        max_tokens: int = 32000) -> tuple[list[dict], dict]:
    msgs = parse_corpus(corpus)
    by_id = {m["id"]: m for m in msgs}
    stats = {"map_requests": 0, "reduce_requests": 0}
    found: dict[str, dict] = {}
    for part in chunks(msgs, window_tokens, cpt):
        text = "\n".join(render(m) for m in part)
        task = prompts.EXTRACT.format(start=part[0]["date"][:10], end=part[-1]["date"][:10],
                                      scope="excerpt")
        res = llm.call([{"role": "system", "content": prompts.SYSTEM},
                        {"role": "user", "content": prompts.CORPUS_OPEN + text + prompts.CORPUS_CLOSE},
                        {"role": "user", "content": task}], max_tokens=max_tokens,
                       label=f"map {part[0]['id']}..{part[-1]['id']}")
        stats["map_requests"] += 1
        for item in parse_json(res["text"], "["):
            if isinstance(item, dict) and item.get("promise_msg") in by_id:
                found.setdefault(f'{item["promise_msg"]}|{item.get("what", "")[:40]}', item)

    bm25 = BM25(msgs)
    for item in found.values():
        if item.get("status") == "kept":
            continue
        promise = by_id[item["promise_msg"]]
        hits = bm25.search(f'{item.get("what", "")} {item.get("quote", "")}', top_k,
                           after=promise["date"])
        if not hits:
            continue
        task = prompts.RECHECK.format(promise_msg=promise["id"], date=promise["date"],
                                      who=item.get("who", ""), what=item.get("what", ""),
                                      quote=item.get("quote", ""),
                                      results="\n".join(render(h) for h in hits))
        res = llm.call([{"role": "system", "content": prompts.SYSTEM},
                        {"role": "user", "content": task}], max_tokens=8000,
                       label=f"reduce {promise['id']}")
        stats["reduce_requests"] += 1
        verdict = parse_json(res["text"], "{")
        if verdict.get("status") in ("kept", "broken", "unclear"):
            item.update({k: verdict.get(k) for k in ("status", "evidence_msgs", "evidence_quote", "reason")})
    return list(found.values()), stats


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", required=True)
    ap.add_argument("--window-tokens", type=int, default=100_000)
    ap.add_argument("--chars-per-token", type=float, default=3.3)
    ap.add_argument("--top-k", type=int, default=20)
    ap.add_argument("--model", default=None, help="defaults to Savant; set BASELINE_BASE_URL and "
                    "BASELINE_API_KEY to point at another OpenAI-compatible model")
    args = ap.parse_args(argv)
    from .savant import LLM
    with open(os.path.join(args.build, "corpus.txt"), encoding="utf-8") as fh:
        corpus = fh.read()
    llm = LLM(model=args.model, base_url=os.environ.get("BASELINE_BASE_URL"),
              api_key=os.environ.get("BASELINE_API_KEY"),
              log_path=os.path.join(args.build, "runs_baseline.jsonl"))
    items, stats = run(llm, corpus, args.window_tokens, args.chars_per_token, args.top_k)
    out = os.path.join(args.build, "commitments_baseline.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(items, fh, indent=1)
    print(json.dumps(stats), f"\nwrote {out}")


if __name__ == "__main__":
    main()
