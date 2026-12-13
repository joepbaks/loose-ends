"""Build one chronological, append-only corpus that fits the token budget.

    python -m loose_ends.pack --maildir data/maildir --out build/full \
        --custodians kean-s,dasovich-j --start 2000-06-01 --end 2001-12-31

Writes corpus.txt (the prompt prefix), index.json (for verification) and
ground_truth.json (planted test cases, never sent to a model).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
from collections import Counter
from datetime import datetime, timedelta

from .mail import Message, load_clean


def est_tokens(text: str, chars_per_token: float) -> int:
    return int(len(text) / chars_per_token) + 1


def schedule_plants(path: str, start: datetime, end: datetime, seed: int) -> list[Message]:
    with open(path, encoding="utf-8") as fh:
        spec = json.load(fh)
    rng = random.Random(seed)
    span = (end - start).days
    longest = max(m["day"] for p in spec["plants"] for m in p["messages"])
    room = max(1, span - longest - 5)
    out: list[Message] = []
    for plant in spec["plants"]:
        t0 = start + timedelta(days=rng.randint(3, room))
        for m in plant["messages"]:
            when = t0 + timedelta(days=m["day"], hours=rng.randint(8, 17), minutes=rng.randint(0, 59))
            while when.weekday() > 4:
                when += timedelta(days=1)
            out.append(Message(date=when, sender=m["from"], to=list(m["to"]), subject=m["subject"],
                               body=m["body"], custodian="planted", folder="planted",
                               plant=f'{plant["id"]}:{m["role"]}'))
    return out


def fit_budget(real: list[Message], plants: list[Message], budget: int,
               cpt: float) -> tuple[list[Message], dict]:
    """Plants always stay. Sent mail is kept before received mail. Whatever does not
    fit is thinned by a stable hash, so the timeline keeps its spread."""
    cost = lambda m: est_tokens(m.render(), cpt) + 12
    used = sum(cost(m) for m in plants)
    sent = [m for m in real if "sent" in m.folder.lower()]
    rest = [m for m in real if "sent" not in m.folder.lower()]
    info = {"sent_available": len(sent), "received_available": len(rest), "thinned": False}
    chosen: list[Message] = []
    for tier in (sent, rest):
        need = sum(cost(m) for m in tier)
        left = budget - used
        if need <= left:
            chosen += tier
            used += need
            continue
        info["thinned"] = True
        rate = max(0.0, left / need) if need else 0.0
        for m in tier:
            h = int(hashlib.sha1(m.key().encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
            c = cost(m)
            if h <= rate and used + c <= budget:
                chosen.append(m)
                used += c
    info["estimated_tokens"] = used
    return chosen, info


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--maildir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--custodians", default="all", help="comma separated folder names, or 'all'")
    ap.add_argument("--start", default="2000-01-01")
    ap.add_argument("--end", default="2001-12-31")
    ap.add_argument("--budget-tokens", type=int, default=3_500_000)
    ap.add_argument("--chars-per-token", type=float, default=3.3,
                    help="conservative estimate; calibrate with the prompt_tokens of your first run")
    ap.add_argument("--plants", default="data/plants.json", help="path, or 'none'")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--internal-only", action="store_true")
    ap.add_argument("--max-body-chars", type=int, default=6000)
    args = ap.parse_args(argv)

    start = datetime.fromisoformat(args.start)
    end = datetime.fromisoformat(args.end) + timedelta(hours=23, minutes=59)
    custodians = None if args.custodians == "all" else set(args.custodians.split(","))
    if custodians:
        missing = sorted(c for c in custodians if not os.path.isdir(os.path.join(args.maildir, c)))
        if missing:
            print(f"WARNING: no such mailbox: {', '.join(missing)}")

    real, stats = load_clean(args.maildir, custodians, start, end,
                             internal_only=args.internal_only, max_chars=args.max_body_chars)
    plants = [] if args.plants == "none" else schedule_plants(args.plants, start, end, args.seed)
    chosen, info = fit_budget(real, plants, args.budget_tokens, args.chars_per_token)

    msgs = sorted(chosen + plants, key=lambda m: (m.date, m.sender, m.subject))
    for i, m in enumerate(msgs, 1):
        m.id = f"M{i:06d}"

    os.makedirs(args.out, exist_ok=True)
    corpus = "\n".join(m.render() for m in msgs)
    with open(os.path.join(args.out, "corpus.txt"), "w", encoding="utf-8") as fh:
        fh.write(corpus)
    with open(os.path.join(args.out, "index.json"), "w", encoding="utf-8") as fh:
        json.dump([{"id": m.id, "date": f"{m.date:%Y-%m-%d %H:%M}", "from": m.sender, "to": m.to,
                    "subject": m.subject, "body": m.body, "custodian": m.custodian,
                    "source_id": m.source_id} for m in msgs], fh)

    truth: dict[str, dict] = {}
    if plants:
        with open(args.plants, encoding="utf-8") as fh:
            spec = {p["id"]: p for p in json.load(fh)["plants"]}
        for m in msgs:
            if not m.plant:
                continue
            pid, role = m.plant.split(":")
            t = truth.setdefault(pid, {"kind": spec[pid]["kind"], "what": spec[pid]["what"],
                                       "promise": None, "fulfilment": None, "other": []})
            if role in ("promise", "fulfilment"):
                t[role] = m.id
            else:
                t["other"].append(m.id)
        with open(os.path.join(args.out, "ground_truth.json"), "w", encoding="utf-8") as fh:
            json.dump(truth, fh, indent=1)

    months = Counter(f"{m.date:%Y-%m}" for m in msgs)
    summary = {"messages": len(msgs), "planted_cases": len(truth), "chars": len(corpus),
               "estimated_tokens": est_tokens(corpus, args.chars_per_token),
               "first": f"{msgs[0].date:%Y-%m-%d}" if msgs else None,
               "last": f"{msgs[-1].date:%Y-%m-%d}" if msgs else None,
               "per_month": dict(sorted(months.items())), **stats, **info}
    with open(os.path.join(args.out, "pack_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1)
    print(json.dumps({k: v for k, v in summary.items() if k != "per_month"}, indent=1))
    if info["thinned"]:
        print("NOTE: the selection did not fit the budget and was thinned. For the demo, prefer "
              "fewer mailboxes or a shorter period, so threads stay complete.")
    return summary


if __name__ == "__main__":
    main()
