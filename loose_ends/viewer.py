"""Write one self-contained HTML page to browse the findings and click through to the mail.

    python -m loose_ends.viewer --build build/full
"""
from __future__ import annotations

import argparse
import json
import os
import re

from .check import verify

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Loose Ends</title>
<style>
:root{--ink:#16181d;--mute:#6b7280;--line:#e5e7eb;--bg:#fafaf7;--card:#fff;--kept:#1a7f4b;--broken:#b42318;--open:#b54708}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;color:var(--ink);background:var(--bg)}
header{padding:28px 32px 18px;border-bottom:1px solid var(--line);background:var(--card)}
h1{margin:0 0 4px;font-size:26px;letter-spacing:-.02em}.sub{color:var(--mute);margin:0}
.stats{display:flex;gap:28px;margin-top:18px;flex-wrap:wrap}.stat b{display:block;font-size:26px;line-height:1.1}.stat span{color:var(--mute);font-size:13px}
.bar{display:flex;gap:8px;padding:14px 32px;align-items:center;flex-wrap:wrap;border-bottom:1px solid var(--line);background:var(--card);position:sticky;top:0;z-index:2}
.bar button{border:1px solid var(--line);background:var(--card);padding:6px 12px;border-radius:999px;font:inherit;cursor:pointer}
.bar button.on{background:var(--ink);color:#fff;border-color:var(--ink)}
.bar input[type=search]{flex:1;min-width:180px;padding:7px 12px;border:1px solid var(--line);border-radius:8px;font:inherit}
.bar label{color:var(--mute);font-size:13px;display:flex;gap:6px;align-items:center}
main{display:grid;grid-template-columns:minmax(320px,44%) 1fr;min-height:70vh}
#list{border-right:1px solid var(--line);overflow:auto;max-height:calc(100vh - 60px)}
.row{padding:14px 20px 14px 32px;border-bottom:1px solid var(--line);cursor:pointer}.row:hover{background:#f3f4f1}.row.sel{background:#eef0ea}
.who{font-size:13px;color:var(--mute)}.what{margin:2px 0 6px}
.tag{display:inline-block;font-size:12px;font-weight:600;padding:1px 8px;border-radius:999px;color:#fff;margin-right:6px}
.kept{background:var(--kept)}.broken{background:var(--broken)}.unclear{background:var(--open)}
.chip{display:inline-block;font-size:12px;padding:1px 8px;border-radius:999px;border:1px solid var(--line);color:var(--mute);margin-right:6px}
#detail{padding:24px 32px;overflow:auto;max-height:calc(100vh - 60px)}#detail h2{margin:0 0 6px;font-size:19px}
.mail{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:12px 0}
.mail .meta{font-size:13px;color:var(--mute);margin-bottom:8px}.mail pre{margin:0;white-space:pre-wrap;font:14px/1.5 ui-monospace,Menlo,Consolas,monospace}
mark{background:#fde68a;padding:0 2px}.h{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--mute);margin:20px 0 0}
.empty{color:var(--mute);padding:40px 32px}footer{padding:16px 32px;color:var(--mute);font-size:13px;border-top:1px solid var(--line)}
@media(max-width:800px){main{grid-template-columns:1fr}#list{max-height:none;border-right:0}#detail{max-height:none}}
</style></head><body>
<header><h1>Loose Ends</h1><p class="sub" id="sub"></p><div class="stats" id="stats"></div></header>
<div class="bar"><button data-f="all" class="on">All</button><button data-f="broken">Broken</button><button data-f="unclear">No trace of follow-up</button><button data-f="kept">Kept</button>
<input type="search" id="q" placeholder="Search people and promises"><label><input type="checkbox" id="plants"> show planted test cases</label></div>
<main><div id="list"></div><div id="detail"><p class="empty">Pick a promise on the left to read the mail behind it.</p></div></main>
<footer>Model output is a lead, never a finding. Check the cited mail before you rely on it. Source: the public Enron mail corpus.</footer>
<script>
const D = __DATA__;
const LABEL = {kept:"Kept", broken:"Broken", unclear:"No trace of follow-up"};
let filter = "all", query = "", showPlants = false, sel = null;
const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
function visible(){ return D.items.filter(i => (showPlants || !i.planted) && (filter === "all" || i.status === filter) &&
  (!query || (i.who + " " + i.to_whom + " " + i.what).toLowerCase().includes(query))); }
function stats(){ const s = document.getElementById("stats"); s.replaceChildren(); const v = D.items.filter(i => showPlants || !i.planted);
  const n = k => v.filter(i => i.status === k).length;
  [[v.length,"promises found"],[n("broken"),"broken, with evidence"],[n("unclear"),"no trace of follow-up"],[n("kept"),"kept"]].forEach(([a,b]) => {
    const d = el("div","stat"); d.append(el("b",null,a.toLocaleString()), el("span",null,b)); s.append(d); }); }
function list(){ const L = document.getElementById("list"); L.replaceChildren(); const v = visible();
  if (!v.length) L.append(el("p","empty","Nothing matches."));
  v.forEach(i => { const r = el("div","row" + (sel === i ? " sel" : ""));
    r.append(el("div","who", i.date + "  ·  " + i.who + " to " + i.to_whom), el("div","what", i.what));
    r.append(el("span","tag " + i.status, LABEL[i.status]));
    if (i.planted) r.append(el("span","chip","planted test case"));
    if (!i.quote_ok) r.append(el("span","chip","quote not verified"));
    r.onclick = () => { sel = i; list(); detail(i); }; L.append(r); }); }
function mail(id, quote){ const m = D.mail[id]; const box = el("div","mail"); if (!m){ box.append(el("div","meta", id + " is not in the archive")); return box; }
  box.append(el("div","meta", id + "  ·  " + m.date + "  ·  " + m.from + " to " + m.to + "  ·  " + m.subject));
  const pre = el("pre"); const body = m.body, at = quote ? body.toLowerCase().indexOf(quote.toLowerCase()) : -1;
  if (at >= 0){ pre.append(body.slice(0, at)); pre.append(el("mark", null, body.slice(at, at + quote.length))); pre.append(body.slice(at + quote.length)); }
  else pre.textContent = body; box.append(pre); return box; }
function detail(i){ const d = document.getElementById("detail"); d.replaceChildren();
  d.append(el("h2", null, i.what)); const t = el("div"); t.append(el("span","tag " + i.status, LABEL[i.status])); if (i.due) t.append(el("span","chip","due: " + i.due)); d.append(t);
  if (i.reason) d.append(el("p", null, i.reason));
  d.append(el("div","h","The promise"), mail(i.promise_msg, i.quote));
  d.append(el("div","h", i.evidence_msgs.length ? "What happened next" : "What happened next: nothing in the archive"));
  i.evidence_msgs.forEach(id => d.append(mail(id, i.evidence_quote))); }
document.querySelectorAll(".bar button").forEach(b => b.onclick = () => { filter = b.dataset.f;
  document.querySelectorAll(".bar button").forEach(x => x.classList.toggle("on", x === b)); list(); });
document.getElementById("q").oninput = e => { query = e.target.value.toLowerCase(); list(); };
document.getElementById("plants").onchange = e => { showPlants = e.target.checked; stats(); list(); };
document.getElementById("sub").textContent = D.messages.toLocaleString() + " messages, " + D.first + " to " + D.last + ", read in one request.";
stats(); list();
</script></body></html>"""


_PHONE = re.compile(r"(?<![\w-])(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?![\w-])")


def _words(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", (s or "").lower()))


def dedupe(items: list[dict]) -> list[dict]:
    """The same promise can arrive twice, once from each detector. Keep the better copy."""
    kept: list[dict] = []
    rank = lambda it: (bool(it.get("evidence_msgs")), len(it.get("what") or ""))
    for it in sorted(items, key=rank, reverse=True):
        a = _words(it.get("quote")) or _words(it.get("what"))
        twin = False
        for k in kept:
            if k.get("promise_msg") != it.get("promise_msg"):
                continue
            b = _words(k.get("quote")) or _words(k.get("what"))
            if a and b and len(a & b) / min(len(a), len(b)) >= 0.6:
                twin = True
                break
        if not twin:
            kept.append(it)
    return kept


def main(argv: list[str] | None = None) -> str:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", required=True)
    ap.add_argument("--result", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)
    b = args.build
    with open(os.path.join(b, "index.json"), encoding="utf-8") as fh:
        index = json.load(fh)
    result = args.result or os.path.join(b, "commitments_hybrid.json")
    with open(result, encoding="utf-8") as fh:
        items = json.load(fh)
    planted: set[str] = set()
    tp = os.path.join(b, "ground_truth.json")
    if os.path.exists(tp):
        with open(tp, encoding="utf-8") as fh:
            for t in json.load(fh).values():
                planted.update(x for x in [t["promise"], t["fulfilment"], *t["other"]] if x)
    items = dedupe(items)
    verify(items, index)
    by_id = {m["id"]: m for m in index}
    out_items, need = [], set()
    for it in items:
        pm = by_id.get(it.get("promise_msg", ""))
        if pm is None or it.get("status") not in ("kept", "broken", "unclear"):
            continue
        ev = [e for e in (it.get("evidence_msgs") or []) if isinstance(e, str)]
        need.update([pm["id"], *ev])
        out_items.append({"promise_msg": pm["id"], "date": pm["date"][:10], "who": it.get("who") or pm["from"],
                          "to_whom": it.get("to_whom") or ", ".join(pm["to"][:2]), "what": it.get("what") or "",
                          "quote": it.get("quote") or "", "due": it.get("due"), "status": it["status"],
                          "evidence_msgs": ev, "evidence_quote": it.get("evidence_quote") or "",
                          "reason": it.get("reason") or "", "planted": pm["id"] in planted,
                          "quote_ok": bool(it.get("_promise_ok"))})
    order = {"broken": 0, "unclear": 1, "kept": 2}
    out_items.sort(key=lambda i: (order[i["status"]], i["date"]))
    mail = {i: {"date": by_id[i]["date"], "from": by_id[i]["from"], "to": ", ".join(by_id[i]["to"][:6]),
                "subject": by_id[i]["subject"], "body": _PHONE.sub("[phone]", by_id[i]["body"])}
            for i in need if i in by_id}
    data = {"messages": len(index), "first": index[0]["date"][:10], "last": index[-1]["date"][:10],
            "items": out_items, "mail": mail}
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out = args.out or os.path.join(b, "loose_ends.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(PAGE.replace("__DATA__", blob))
    print(f"wrote {out} ({len(out_items)} promises, {len(mail)} messages)")
    return out


if __name__ == "__main__":
    main()
