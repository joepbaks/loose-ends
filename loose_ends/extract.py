"""Run Loose Ends on the whole archive in one context.

    python -m loose_ends.extract commitments --build build/full
    python -m loose_ends.extract timeline --build build/full --topic "the Raptor vehicles"

The archive is sent once as a fixed prefix. Each period is a separate question after that
prefix, so only the first request pays full price for the input.
"""
from __future__ import annotations

import argparse
import calendar
import json
import os
from datetime import date

from . import prompts
from .savant import parse_json


def prefix(corpus: str) -> list[dict]:
    return [{"role": "system", "content": prompts.SYSTEM},
            {"role": "user", "content": prompts.CORPUS_OPEN + corpus + prompts.CORPUS_CLOSE}]


def windows(index: list[dict], size: str) -> list[tuple[str, str]]:
    first, last = index[0]["date"][:10], index[-1]["date"][:10]
    if size == "all":
        return [(first, last)]
    step = {"month": 1, "quarter": 3, "half": 6}[size]
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while f"{y:04d}-{m:02d}" <= last[:7]:
        ey, em = y + (m + step - 2) // 12, (m + step - 2) % 12 + 1
        out.append((date(y, m, 1).isoformat(),
                    date(ey, em, calendar.monthrange(ey, em)[1]).isoformat()))
        y, m = y + (m + step - 1) // 12, (m + step - 1) % 12 + 1
    return out


def run_commitments(llm, corpus: str, index: list[dict], size: str = "quarter",
                    max_tokens: int = 64000) -> list[dict]:
    base = prefix(corpus)
    found: dict[str, dict] = {}
    for start, end in windows(index, size):
        task = prompts.EXTRACT.format(start=start, end=end, scope="archive")
        res = llm.call(base + [{"role": "user", "content": task}], max_tokens=max_tokens,
                       label=f"extract {start}..{end}")
        for item in parse_json(res["text"], "["):
            if isinstance(item, dict) and item.get("promise_msg"):
                found.setdefault(f'{item["promise_msg"]}|{item.get("what", "")[:40]}', item)
    return list(found.values())


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["commitments", "timeline"])
    ap.add_argument("--build", required=True)
    ap.add_argument("--window", default="quarter", choices=["month", "quarter", "half", "all"])
    ap.add_argument("--topic", default="")
    ap.add_argument("--max-tokens", type=int, default=64000)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)

    from .savant import LLM
    with open(os.path.join(args.build, "corpus.txt"), encoding="utf-8") as fh:
        corpus = fh.read()
    with open(os.path.join(args.build, "index.json"), encoding="utf-8") as fh:
        index = json.load(fh)
    llm = LLM(log_path=os.path.join(args.build, "runs_savant.jsonl"))

    if args.mode == "commitments":
        result = run_commitments(llm, corpus, index, args.window, args.max_tokens)
        out = args.out or os.path.join(args.build, "commitments_savant.json")
    else:
        if not args.topic:
            ap.error("timeline needs --topic")
        res = llm.call(prefix(corpus) + [{"role": "user", "content": prompts.TIMELINE.format(topic=args.topic)}],
                       max_tokens=args.max_tokens, label=f"timeline {args.topic[:40]}")
        result = parse_json(res["text"], "{")
        out = args.out or os.path.join(args.build, "timeline.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
