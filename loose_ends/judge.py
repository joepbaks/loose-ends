"""Detect locally, judge globally.

    python -m loose_ends.judge --build build/full \
        --candidates build/full/commitments_baseline.json build/full/commitments_savant.json

Takes commitments that were already found (by short windows, by Savant, or both) and asks
Savant to judge each one against the whole archive: one cached prefix, small batches of
questions after it. Safe to stop and restart: finished batches are kept.
"""
from __future__ import annotations

import argparse
import json
import os

from .extract import prefix

JUDGE = """[JUDGE]
Task: follow up on commitments.

Below are {n} commitments that people made in this archive. For each one, read everything in
the archive dated after it and decide what happened:
- "kept": a later message shows it was done. The later message may use completely different
  words, a different subject line, or come from another person acting on their behalf.
- "broken": a later message shows it was not done (a chaser, a complaint, someone doing it
  themselves).
- "unclear": the archive does not show either.

<commitments>
{rows}
</commitments>

Answer with a JSON array and nothing else, one object per commitment, same "n":
{{"n": 1, "status": "kept|broken|unclear", "evidence_msgs": ["M000456"],
  "evidence_quote": "exact words from the evidence, or null", "reason": "one sentence"}}"""


def salvage(text: str) -> list[dict]:
    """Read as many complete JSON objects as the answer holds, even if it was cut off."""
    dec, out, i = json.JSONDecoder(), [], text.find("[")
    if i == -1:
        return out
    i += 1
    while True:
        while i < len(text) and text[i] in " \r\n\t,":
            i += 1
        if i >= len(text) or text[i] != "{":
            return out
        try:
            obj, i = dec.raw_decode(text, i)
        except json.JSONDecodeError:
            return out
        if isinstance(obj, dict):
            out.append(obj)


def key(it: dict) -> str:
    return f'{it.get("promise_msg", "")}|{(it.get("what") or "")[:40]}'


def load_candidates(paths: list[str], by_id: dict) -> list[dict]:
    seen: dict[str, dict] = {}
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            for it in json.load(fh):
                if it.get("promise_msg") in by_id:
                    seen.setdefault(key(it), {k: it.get(k) for k in
                                              ("promise_msg", "who", "to_whom", "what", "quote", "due")})
    return sorted(seen.values(), key=lambda it: (it["promise_msg"], it.get("what") or ""))


def load_candidates_from(items: list[dict], index: list[dict]) -> list[dict]:
    ids = {m["id"] for m in index}
    seen = {key(it): {k: it.get(k) for k in ("promise_msg", "who", "to_whom", "what", "quote", "due")}
            for it in items if it.get("promise_msg") in ids}
    return sorted(seen.values(), key=lambda it: (it["promise_msg"], it.get("what") or ""))


def run(llm, corpus: str, index: list[dict], candidates: list[dict], out: str,
        batch: int = 10, max_tokens: int = 32000) -> list[dict]:
    by_id = {m["id"]: m for m in index}
    done: dict[str, dict] = {}
    if os.path.exists(out):
        with open(out, encoding="utf-8") as fh:
            done = {key(it): it for it in json.load(fh)}
    todo = [c for c in candidates if key(c) not in done]
    base = prefix(corpus)
    for start in range(0, len(todo), batch):
        part = todo[start:start + batch]
        rows = "\n".join(json.dumps({"n": i + 1, "promise_msg": c["promise_msg"],
                                     "date": by_id[c["promise_msg"]]["date"], "who": c.get("who"),
                                     "what": c.get("what"), "quote": c.get("quote")})
                         for i, c in enumerate(part))
        res = llm.call(base + [{"role": "user", "content": JUDGE.format(n=len(part), rows=rows)}],
                       max_tokens=max_tokens, label=f"judge {start + 1}..{start + len(part)} of {len(todo)}")
        verdicts = {v.get("n"): v for v in salvage(res["text"]) if isinstance(v.get("n"), int)}
        for i, c in enumerate(part):
            v = verdicts.get(i + 1)
            if v and v.get("status") in ("kept", "broken", "unclear"):
                done[key(c)] = {**c, "status": v["status"], "evidence_msgs": v.get("evidence_msgs") or [],
                                "evidence_quote": v.get("evidence_quote"), "reason": v.get("reason")}
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(list(done.values()), fh, indent=1)
    return list(done.values())


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", required=True)
    ap.add_argument("--candidates", nargs="+", required=True)
    ap.add_argument("--batch", type=int, default=10)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)
    from .savant import LLM
    with open(os.path.join(args.build, "corpus.txt"), encoding="utf-8") as fh:
        corpus = fh.read()
    with open(os.path.join(args.build, "index.json"), encoding="utf-8") as fh:
        index = json.load(fh)
    cands = load_candidates(args.candidates, {m["id"]: m for m in index})
    out = args.out or os.path.join(args.build, "commitments_hybrid.json")
    print(f"{len(cands)} candidates")
    items = run(LLM(log_path=os.path.join(args.build, "runs_judge.jsonl")), corpus, index, cands, out, args.batch)
    print(f"judged {len(items)} of {len(cands)}; wrote {out}")
    if len(items) < len(cands):
        print("Some were not judged. Run the same command again to pick up the rest.")


if __name__ == "__main__":
    main()
