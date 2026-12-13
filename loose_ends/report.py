"""Turn the result files of a build into one comparison table (RESULTS.md).

    python -m loose_ends.report --build build/full

Planted cases are scored in three classes:
  kept     a later message shows it was done            -> right answer: kept
  broken   a later message shows it was not done        -> right answer: broken
  silent   nothing in the archive either way            -> right answer: unclear
"""
from __future__ import annotations

import argparse
import json
import os

from .check import verify

METHODS = [("savant", "Savant alone (one context, asked per month)"),
           ("baseline", "Short windows + BM25 search"),
           ("hybrid", "Short windows find, Savant judges on the whole archive")]


def classes(plants_path: str) -> dict[str, str]:
    with open(plants_path, encoding="utf-8") as fh:
        spec = json.load(fh)["plants"]
    out = {}
    for p in spec:
        proof = any(m["role"] in ("chaser", "evidence") for m in p["messages"])
        out[p["id"]] = "kept" if p["kind"] == "kept" else ("broken" if proof else "silent")
    return out


def score3(items: list[dict], truth: dict, cls: dict[str, str]) -> dict:
    by_promise: dict[str, dict] = {}
    for it in items:
        by_promise.setdefault(it.get("promise_msg", ""), it)
    want = {"kept": "kept", "broken": "broken", "silent": "unclear"}
    r = {c: {"total": 0, "found": 0, "right": 0} for c in want}
    r["accused"] = 0
    r["per_plant"] = {}
    for pid, t in truth.items():
        c = cls[pid]
        r[c]["total"] += 1
        it = by_promise.get(t["promise"])
        if it is None:
            r["per_plant"][pid] = None
            continue
        r[c]["found"] += 1
        ok = it.get("status") == want[c]
        r[c]["right"] += ok
        r["per_plant"][pid] = ok
        if c != "broken" and it.get("status") == "broken":
            r["accused"] += 1
    return r


def runs(path: str) -> dict[str, dict]:
    groups: dict[str, dict] = {}
    if not os.path.exists(path):
        return groups
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            g = groups.setdefault((rec.get("label") or "?").split(" ")[0],
                                  {"requests": 0, "prompt": 0, "cached": 0, "out": 0, "cost": 0.0, "sec": 0.0})
            g["requests"] += 1
            g["prompt"] += rec.get("prompt_tokens", 0)
            g["cached"] += rec.get("cached_tokens", 0)
            g["out"] += rec.get("completion_tokens", 0)
            g["cost"] += rec.get("cost_usd", 0.0)
            g["sec"] += rec.get("seconds_total", 0.0)
    return groups


def main(argv: list[str] | None = None) -> str:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", required=True)
    ap.add_argument("--plants", default="data/plants.json")
    args = ap.parse_args(argv)
    b = args.build
    with open(os.path.join(b, "index.json"), encoding="utf-8") as fh:
        index = json.load(fh)
    with open(os.path.join(b, "ground_truth.json"), encoding="utf-8") as fh:
        truth = json.load(fh)
    with open(os.path.join(b, "pack_summary.json"), encoding="utf-8") as fh:
        pack = json.load(fh)
    cls = classes(args.plants)
    res = {}
    for name, _ in METHODS:
        p = os.path.join(b, f"commitments_{name}.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                items = json.load(fh)
            res[name] = (items, score3(items, truth, cls), verify(items, index))

    frac = lambda a, n: f"{a} of {n}" + (f" ({100 * a / n:.0f}%)" if n else "")
    L = [f"# Results\n", f"Archive: {pack['messages']} messages, {len(truth)} planted cases "
         f"({sum(1 for c in cls.values() if c == 'kept')} kept, {sum(1 for c in cls.values() if c == 'broken')} "
         f"broken with evidence, {sum(1 for c in cls.values() if c == 'silent')} silent).\n",
         "| | " + " | ".join(lbl for n, lbl in METHODS if n in res) + " |",
         "| --- |" + " --- |" * len(res)]
    row = lambda title, f: L.append(f"| {title} | " + " | ".join(f(*res[n]) for n, _ in METHODS if n in res) + " |")
    total = len(truth)
    row("Commitments listed", lambda it, s, v: str(len(it)))
    row("Planted cases found", lambda it, s, v: frac(sum(s[c]["found"] for c in ("kept", "broken", "silent")), total))
    row("Kept: recognised as kept", lambda it, s, v: frac(s["kept"]["right"], s["kept"]["found"]))
    row("Broken with evidence: recognised", lambda it, s, v: frac(s["broken"]["right"], s["broken"]["found"]))
    row("Silent: left as unclear", lambda it, s, v: frac(s["silent"]["right"], s["silent"]["found"]))
    row("Wrongly called broken", lambda it, s, v: str(s["accused"]))
    row("Right from start to finish", lambda it, s, v: frac(sum(s[c]["right"] for c in ("kept", "broken", "silent")), total))
    row("Promise quotes found word for word", lambda it, s, v: frac(v["promise_quote_verbatim"], v["items"]))
    row("Evidence quotes found word for word", lambda it, s, v: frac(v["evidence_quote_verbatim"], v["evidence_cited"]))

    if "baseline" in res and "hybrid" in res:
        pb, ph = res["baseline"][1]["per_plant"], res["hybrid"][1]["per_plant"]
        both = [p for p in truth if pb[p] is not None and ph[p] is not None]
        L += ["", f"Same {len(both)} planted cases judged by both: search got "
              f"{sum(pb[p] for p in both)} right, the whole archive got {sum(ph[p] for p in both)} right."]

    L += ["", "## What it took\n", "| Run | Requests | Input tokens | From cache | Output tokens | Cost (USD) | Minutes |",
          "| --- | --- | --- | --- | --- | --- | --- |"]
    for fname, title in (("runs_savant.jsonl", "Savant alone"), ("runs_baseline.jsonl", "Short windows"),
                         ("runs_judge.jsonl", "Savant judge")):
        for label, g in runs(os.path.join(b, fname)).items():
            share = f"{100 * g['cached'] / g['prompt']:.0f}%" if g["prompt"] else "0%"
            L.append(f"| {title}: {label} | {g['requests']} | {g['prompt']:,} | {share} | {g['out']:,} | "
                     f"{g['cost']:.2f} | {g['sec'] / 60:.0f} |")
    text = "\n".join(L) + "\n"
    with open(os.path.join(b, "RESULTS.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)
    return text


if __name__ == "__main__":
    main()
