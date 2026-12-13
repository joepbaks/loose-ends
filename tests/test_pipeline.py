"""End-to-end test without any API: a stand-in model that reads perfectly but can only
see what is in its prompt. It proves the plumbing, not the model."""
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import make_fixture  # noqa: E402
from loose_ends import baseline, check, extract, judge, pack, report, viewer  # noqa: E402
from loose_ends.mail import clean_body, parse_corpus  # noqa: E402


class PerfectReader:
    """Knows the answers, but only for messages present in the prompt it is given."""

    def __init__(self, truth, index):
        self.truth, self.body, self.calls, self.truncate = truth, {m["id"]: m["body"] for m in index}, 0, False

    def _item(self, pid, visible):
        t = self.truth[pid]
        kept = t["fulfilment"] in visible if t["fulfilment"] else False
        words = self.body[t["promise"]].split("\n\n")[1].split()
        ev = t["fulfilment"] if kept else None
        return {"promise_msg": t["promise"], "who": "x", "to_whom": "y", "what": t["what"],
                "quote": " ".join(words[:12]), "due": None, "status": "kept" if kept else "broken",
                "evidence_msgs": [ev] if ev else [],
                "evidence_quote": " ".join(self.body[ev].split()[:10]) if ev else None, "reason": "test"}

    def call(self, messages, max_tokens=0, label=""):
        self.calls += 1
        text = "\n".join(m["content"] for m in messages)
        task = messages[-1]["content"]
        if "[JUDGE]" in task:
            visible = set(re.findall(r'<msg id="(M\d+)"', text))
            out = []
            for line in task.split("<commitments>")[1].split("</commitments>")[0].strip().splitlines():
                row = json.loads(line)
                pid = next((p for p, t in self.truth.items() if t["promise"] == row["promise_msg"]), None)
                if pid is None:
                    out.append({"n": row["n"], "status": "unclear", "evidence_msgs": [], "evidence_quote": None})
                else:
                    it = self._item(pid, visible)
                    out.append({"n": row["n"], **{k: it[k] for k in ("status", "evidence_msgs", "evidence_quote", "reason")}})
            cut = json.dumps(out)
            return {"text": cut[: len(cut) - 40] if self.truncate else cut}
        if "<search_results>" in task:
            pm = re.search(r"made in message (M\d+)", task).group(1)
            pid = next(p for p, t in self.truth.items() if t["promise"] == pm)
            visible = set(re.findall(r'<msg id="(M\d+)"', task))
            it = self._item(pid, visible)
            return {"text": json.dumps({k: it[k] for k in ("status", "evidence_msgs", "evidence_quote", "reason")})}
        a, b = re.search(r"\[WINDOW (\S+)\.\.(\S+)\]", task).groups()
        seen = {m["id"]: m["date"][:10] for m in parse_corpus(text)}
        out = [self._item(p, set(seen)) for p, t in self.truth.items()
               if t["promise"] in seen and a <= seen[t["promise"]] <= b]
        return {"text": "Here you go:\n```json\n" + json.dumps(out) + "\n```"}


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.maildir = os.path.join(cls.tmp, "maildir")
        cls.written = make_fixture.main(cls.maildir)
        cls.build = os.path.join(cls.tmp, "build")
        cls.summary = pack.main(["--maildir", cls.maildir, "--out", cls.build, "--start", "2000-06-01",
                                 "--end", "2001-12-31", "--plants", os.path.join(ROOT, "data", "plants.json")])
        with open(os.path.join(cls.build, "corpus.txt")) as fh:
            cls.corpus = fh.read()
        with open(os.path.join(cls.build, "index.json")) as fh:
            cls.index = json.load(fh)
        with open(os.path.join(cls.build, "ground_truth.json")) as fh:
            cls.truth = json.load(fh)

    def test_cleaning(self):
        self.assertNotIn("QUOTED-PROMISE", self.corpus)
        self.assertNotIn("Announcement", self.corpus)
        self.assertNotIn("broken date", self.corpus)
        self.assertEqual(clean_body("hi\n> old\n> older\nbye"), "hi\nbye")

    def test_dedupe_and_order(self):
        self.assertGreaterEqual(self.summary["duplicates"], 80)
        dates = [m["date"] for m in self.index]
        self.assertEqual(dates, sorted(dates))
        self.assertEqual(len(parse_corpus(self.corpus)), len(self.index))

    def test_plants_hidden_and_complete(self):
        self.assertEqual(len(self.truth), 60)
        self.assertNotIn("planted", self.corpus)
        self.assertNotIn('"plant"', json.dumps(self.index))
        for t in self.truth.values():
            self.assertTrue(t["promise"])
            self.assertEqual(bool(t["fulfilment"]), t["kind"] == "kept")
            if t["fulfilment"]:
                self.assertLess(t["promise"], t["fulfilment"])

    def test_budget_thinning_keeps_plants(self):
        out = os.path.join(self.tmp, "small")
        s = pack.main(["--maildir", self.maildir, "--out", out, "--start", "2000-06-01", "--end", "2001-12-31",
                       "--budget-tokens", "16000", "--plants", os.path.join(ROOT, "data", "plants.json")])
        self.assertTrue(s["thinned"])
        self.assertLessEqual(s["estimated_tokens"], 16000)
        self.assertEqual(s["planted_cases"], 60)

    def test_full_context_end_to_end(self):
        llm = PerfectReader(self.truth, self.index)
        items = extract.run_commitments(llm, self.corpus, self.index, "quarter")
        self.assertEqual(check.verify(items, self.index)["promise_quote_verbatim"], len(items))
        s = check.score(items, self.truth)
        self.assertEqual((s["found"], s["status_correct"], s["kept_right_evidence"]), (60, 60, 30))
        self.assertEqual(llm.calls, len(extract.windows(self.index, "quarter")))

    def test_baseline_end_to_end(self):
        llm = PerfectReader(self.truth, self.index)
        items, stats = baseline.run(llm, self.corpus, window_tokens=3000, top_k=5)
        s = check.score(items, self.truth)
        self.assertEqual(s["found"], 60)
        self.assertEqual(s["broken_called_broken"], 30)
        self.assertGreater(stats["map_requests"], 5)
        print("\n  stand-in baseline:", {k: s[k] for k in ("kept_called_kept", "kept_called_broken")}, stats)

    def test_hybrid_judges_baseline_candidates_and_resumes(self):
        llm = PerfectReader(self.truth, self.index)
        cands, _ = baseline.run(llm, self.corpus, window_tokens=3000, top_k=5)
        src = os.path.join(self.tmp, "cands.json")
        json.dump(cands + [{"promise_msg": "M000001", "what": "not a plant", "quote": "x"}], open(src, "w"))
        by_id = {m["id"]: m for m in self.index}
        todo = judge.load_candidates([src, src], by_id)
        self.assertEqual(len(todo), 61)
        out = os.path.join(self.tmp, "hybrid.json")
        llm.truncate = True
        first = judge.run(llm, self.corpus, self.index, todo, out, batch=10)
        self.assertLess(len(first), 61)
        llm.truncate = False
        items = judge.run(llm, self.corpus, self.index, todo, out, batch=10)
        self.assertEqual(len(items), 61)
        s = check.score(items, self.truth)
        self.assertEqual((s["found"], s["status_correct"], s["kept_right_evidence"]), (60, 60, 30))

    def test_report_and_viewer(self):
        llm = PerfectReader(self.truth, self.index)
        b = os.path.join(self.tmp, "rep")
        pack.main(["--maildir", self.maildir, "--out", b, "--start", "2000-06-01", "--end", "2001-12-31",
                   "--plants", os.path.join(ROOT, "data", "plants.json")])
        base, _ = baseline.run(llm, self.corpus, window_tokens=3000, top_k=5)
        hyb = judge.run(llm, self.corpus, self.index, judge.load_candidates_from(base, self.index), os.path.join(b, "commitments_hybrid.json"))
        with open(os.path.join(b, "commitments_baseline.json"), "w") as fh:
            json.dump(base, fh)
        text = report.main(["--build", b, "--plants", os.path.join(ROOT, "data", "plants.json")])
        self.assertIn("54 of 60 (90%)", text)
        self.assertIn("Silent: left as unclear", text)
        html = open(viewer.main(["--build", b])).read()
        self.assertIn("No trace of follow-up", html)
        self.assertNotIn("__DATA__", html)
        self.assertEqual(len(hyb), 60)

    def test_verify_catches_invented_quotes(self):
        pid = self.truth["P01"]["promise"]
        v = check.verify([{"promise_msg": pid, "quote": "I will wire you ten million dollars on Tuesday"},
                          {"promise_msg": "M999999", "quote": "anything"}], self.index)
        self.assertEqual((v["promise_msg_exists"], v["promise_quote_verbatim"]), (1, 0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
