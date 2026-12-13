"""Thin client for SubQ Savant (OpenAI-compatible). Logs tokens, cache hits, latency and cost."""
from __future__ import annotations

import json
import os
import re
import time

PRICE_IN, PRICE_CACHED, PRICE_OUT = 0.10, 0.01, 0.50  # USD per 1M tokens, list price Dec 2026


class LLM:
    def __init__(self, model: str | None = None, base_url: str | None = None,
                 api_key: str | None = None, log_path: str | None = None):
        from openai import OpenAI
        self.model = model or os.environ.get("SUBQ_MODEL", "subq-savant-1.4")
        self.client = OpenAI(
            base_url=base_url or os.environ.get("SUBQ_BASE_URL", "https://api.subq.ai/v1"),
            api_key=api_key or os.environ["SUBQ_API_KEY"], timeout=3600, max_retries=1)
        self.effort = os.environ.get("SUBQ_REASONING_EFFORT", "high")
        self.log_path = log_path

    def call(self, messages: list[dict], max_tokens: int = 64000, label: str = "") -> dict:
        extra = {"reasoning_effort": self.effort} if self.effort else {}
        t0 = time.time()
        first = None
        parts: list[str] = []
        usage = None
        stream = self.client.chat.completions.create(
            model=self.model, messages=messages, max_tokens=max_tokens, stream=True,
            stream_options={"include_usage": True}, extra_body=extra)
        for chunk in stream:
            if first is None:
                first = time.time() - t0
            if getattr(chunk, "usage", None):
                usage = chunk.usage
            if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                parts.append(chunk.choices[0].delta.content)
        rec = {"label": label, "model": self.model, "seconds_to_first_chunk": round(first or 0, 2),
               "seconds_total": round(time.time() - t0, 2)}
        if usage is not None:
            details = getattr(usage, "prompt_tokens_details", None)
            cached = getattr(details, "cached_tokens", 0) or 0
            rec.update(prompt_tokens=usage.prompt_tokens, cached_tokens=cached,
                       completion_tokens=usage.completion_tokens,
                       cost_usd=round(((usage.prompt_tokens - cached) * PRICE_IN + cached * PRICE_CACHED
                                       + usage.completion_tokens * PRICE_OUT) / 1e6, 4))
        log(self.log_path, rec)
        return {"text": "".join(parts), **rec}


def log(path: str | None, rec: dict) -> None:
    print("  " + json.dumps(rec))
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")


def parse_json(text: str, want: str = "["):
    """Pull the outermost JSON array or object out of a model answer."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    close = "]" if want == "[" else "}"
    a, b = text.find(want), text.rfind(close)
    if a == -1 or b <= a:
        return [] if want == "[" else {}
    try:
        return json.loads(text[a:b + 1])
    except json.JSONDecodeError:
        return [] if want == "[" else {}
