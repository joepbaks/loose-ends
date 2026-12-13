"""Check a result without trusting the model.

    python -m loose_ends.check --build build/full --result build/full/commitments_savant.json

verify: does every cited message exist, and does every quote really stand in it?
score:  against the planted cases, how many were found and how many were judged right?
"""
from __future__ import annotations

import argparse
import json
import os
import re


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", (s or "").lower())).strip()


def quote_in(quote: str, body: str) -> bool:
    q, b = _norm(quote), _norm(body)
    if not q:
        return False
    if q in b:
        return True
    words = q.split()
    hits = sum(1 for w in words if w in b.split())
    return len(words) >= 4 and hits / len(words) >= 0.85


def verify(items: list[dict], index: list[dict]) -> dict:
    by_id = {m["id"]: m for m in index}
    r = {"items": len(items), "promise_msg_exists": 0, "promise_quote_verbatim": 0,
         "evidence_cited": 0, "evidence_msg_exists": 0, "evidence_quote_verbatim": 0}
    for it in items:
        msg = by_id.get(it.get("promise_msg", ""))
        it["_promise_ok"] = bool(msg) and quote_in(it.get("quote", ""), msg["body"])
        r["promise_msg_exists"] += bool(msg)
        r["promise_quote_verbatim"] += it["_promise_ok"]
        ev = [e for e in (it.get("evidence_msgs") or []) if isinstance(e, str)]
        if ev:
            r["evidence_cited"] += 1
            bodies = [by_id[e]["body"] for e in ev if e in by_id]
            r["evidence_msg_exists"] += len(bodies) == len(ev)
            ok = any(quote_in(it.get("evidence_quote") or "", b) for b in bodies)
            it["_evidence_ok"] = ok
            r["evidence_quote_verbatim"] += ok
    return r


def score(items: list[dict], truth: dict) -> dict:
    by_promise: dict[str, dict] = {}
    for it in items:
        by_promise.setdefault(it.get("promise_msg", ""), it)
    r = {"planted": len(truth), "found": 0, "status_correct": 0,
         "kept_total": 0, "kept_found": 0, "kept_called_kept": 0, "kept_called_broken": 0,
         "kept_right_evidence": 0, "broken_total": 0, "broken_found": 0, "broken_called_broken": 0,
         "missed": [], "wrong": []}
    for pid, t in sorted(truth.items()):
        kind = t["kind"]
        r[f"{kind}_total"] += 1
        it = by_promise.get(t["promise"])
        if it is None:
            r["missed"].append(pid)
            continue
        r["found"] += 1
        r[f"{kind}_found"] += 1
        status = it.get("status")
        if status == kind:
            r["status_correct"] += 1
            r[f"{kind}_called_{kind}"] += 1
            if kind == "kept" and t["fulfilment"] in (it.get("evidence_msgs") or []):
                r["kept_right_evidence"] += 1
        else:
            r["wrong"].append(f"{pid}: {kind} judged {status}")
            if kind == "kept" and status == "broken":
                r["kept_called_broken"] += 1
    n = max(1, r["planted"])
    r["recall"] = round(r["found"] / n, 3)
    r["end_to_end_accuracy"] = round(r["status_correct"] / n, 3)
    return r


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", required=True)
    ap.add_argument("--result", required=True)
    args = ap.parse_args(argv)
    with open(args.result, encoding="utf-8") as fh:
        items = json.load(fh)
    with open(os.path.join(args.build, "index.json"), encoding="utf-8") as fh:
        index = json.load(fh)
    report = {"verify": verify(items, index)}
    tp = os.path.join(args.build, "ground_truth.json")
    if os.path.exists(tp):
        with open(tp, encoding="utf-8") as fh:
            report["score"] = score(items, json.load(fh))
    out = os.path.splitext(args.result)[0] + "_report.json"
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print(json.dumps(report, indent=1))
    return report


if __name__ == "__main__":
    main()
