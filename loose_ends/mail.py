"""Read an Enron-style maildir, clean the messages and remove duplicates."""
from __future__ import annotations

import email
import hashlib
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import getaddresses, parsedate_to_datetime
from typing import Iterator

# Everything below one of these lines is quoted history, not new text.
_CUT = [
    re.compile(r"^\s*-{2,}\s*Original Message\s*-{2,}", re.I | re.M),
    re.compile(r"^\s*-{5,}\s*Forwarded by", re.I | re.M),
    re.compile(r"^\s*From:[^\n]*\n\s*Sent:", re.I | re.M),
    re.compile(r"^\s*To:[^\n]*\n\s*cc:[^\n]*\n\s*Subject:", re.I | re.M),
    re.compile(r"^[^\n]{3,80}\s+on\s+\d{2}/\d{2}/\d{2,4}\s+\d{2}:\d{2}(:\d{2})?\s*(AM|PM)\s*$", re.I | re.M),
]
_DISCLAIMER = re.compile(r"\*{5,}.*?This e-mail is the property of Enron.*", re.I | re.S)
_AUTO_FROM = re.compile(
    r"(no\.address|announcements|mailer-daemon|postmaster|newsletter|outlook\.team|"
    r"arsystem|enron\.general|feedback@|mailman|listserv|40enron@)", re.I)
_AUTO_SUBJECT = re.compile(
    r"(out of office|schedule crawler|delivery status|undeliverable|"
    r"^\s*(re:\s*)?(fw:\s*)*\s*$)", re.I)

MSG_RE = re.compile(
    r'<msg id="(M\d+)" date="([^"]*)" from="([^"]*)" to="([^"]*)" subject="([^"]*)">\n(.*?)\n</msg>',
    re.S)


@dataclass
class Message:
    date: datetime
    sender: str
    to: list[str]
    subject: str
    body: str
    custodian: str = ""
    folder: str = ""
    source_id: str = ""
    plant: str = ""          # never rendered into the corpus
    id: str = ""

    def key(self) -> str:
        norm = re.sub(r"\s+", " ", self.body.lower())[:2000]
        subj = re.sub(r"^\s*((re|fw|fwd):\s*)+", "", self.subject.lower()).strip()
        return hashlib.sha1(f"{self.sender}|{subj}|{norm}".encode()).hexdigest()

    def render(self) -> str:
        q = lambda s: s.replace('"', "'").replace("\n", " ").strip()
        body = self.body.replace("</msg>", "")
        return (f'<msg id="{self.id}" date="{self.date:%Y-%m-%d %H:%M}" from="{q(self.sender)}" '
                f'to="{q(", ".join(self.to[:8]))}" subject="{q(self.subject)}">\n{body}\n</msg>')


def clean_body(text: str, max_chars: int = 6000) -> str:
    text = text.replace("\r\n", "\n")
    text = _DISCLAIMER.sub("", text)
    cut = len(text)
    for pat in _CUT:
        m = pat.search(text)
        if m:
            cut = min(cut, m.start())
    text = text[:cut]
    lines = [ln.rstrip() for ln in text.split("\n") if not ln.lstrip().startswith(">")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    text = re.sub(r"[ \t]{2,}", " ", text)
    if len(text) > max_chars:
        text = text[:max_chars].rstrip() + "\n[truncated]"
    return text


def _addresses(value: str | None) -> list[str]:
    if not value:
        return []
    value = str(value)
    return [a.lower() for _, a in getaddresses([value.replace("\n", " ")]) if "@" in a]


def parse_file(path: str, root: str, max_chars: int = 6000) -> Message | None:
    try:
        with open(path, "rb") as fh:
            raw = email.message_from_binary_file(fh)
    except (OSError, ValueError):
        return None
    try:
        when = parsedate_to_datetime(str(raw.get("Date", "")))
    except Exception:
        return None
    if when is None:
        return None
    if when.tzinfo is not None:
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
    if raw.is_multipart():
        return None
    payload = raw.get_payload(decode=True) or b""
    body = clean_body(payload.decode("utf-8", errors="replace"), max_chars)
    sender = (_addresses(raw.get("From")) or [""])[0]
    rel = os.path.relpath(path, root).split(os.sep)
    return Message(
        date=when, sender=sender, to=_addresses(raw.get("To")) + _addresses(raw.get("Cc")),
        subject=str(raw.get("Subject") or "").strip(), body=body,
        custodian=rel[0] if rel else "", folder=rel[1] if len(rel) > 2 else "",
        source_id=str(raw.get("Message-ID") or "").strip())


def is_automated(msg: Message) -> bool:
    return bool(_AUTO_FROM.search(msg.sender)) or bool(_AUTO_SUBJECT.search(msg.subject))


def iter_maildir(root: str, custodians: set[str] | None = None,
                 max_chars: int = 6000) -> Iterator[Message]:
    for cust in sorted(os.listdir(root)):
        if custodians and cust not in custodians:
            continue
        base = os.path.join(root, cust)
        if not os.path.isdir(base):
            continue
        for dirpath, _dirs, files in os.walk(base):
            for name in sorted(files):
                msg = parse_file(os.path.join(dirpath, name), root, max_chars)
                if msg is not None:
                    yield msg


def load_clean(root: str, custodians: set[str] | None, start: datetime, end: datetime,
               internal_only: bool = False, min_chars: int = 25,
               max_chars: int = 6000) -> tuple[list[Message], dict]:
    stats = {"read": 0, "out_of_range": 0, "automated": 0, "too_short": 0,
             "external": 0, "duplicates": 0}
    seen: set[str] = set()
    kept: list[Message] = []
    for msg in iter_maildir(root, custodians, max_chars):
        stats["read"] += 1
        if not (start <= msg.date <= end):
            stats["out_of_range"] += 1
        elif is_automated(msg):
            stats["automated"] += 1
        elif len(msg.body) < min_chars:
            stats["too_short"] += 1
        elif internal_only and not msg.sender.endswith("@enron.com"):
            stats["external"] += 1
        else:
            k = msg.key()
            if k in seen:
                stats["duplicates"] += 1
                continue
            seen.add(k)
            kept.append(msg)
    stats["kept"] = len(kept)
    return kept, stats


def parse_corpus(text: str) -> list[dict]:
    return [{"id": m[0], "date": m[1], "from": m[2], "to": m[3], "subject": m[4], "body": m[5]}
            for m in MSG_RE.findall(text)]
