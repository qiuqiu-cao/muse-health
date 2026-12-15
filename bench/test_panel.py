"""No clinical assertions. Exercise the protocol with invented minimal data or the pinned cache."""
import argparse
import tempfile
import unittest
from pathlib import Path

import panel
from sources import SKILL, canonical

CACHE = None


class TestProtocol(unittest.TestCase):
    def setUp(self):
        self.key = {"E001": ("pharmacy", "AC", 2), "H001": ("global_health", "B", 1),
                    "A001": ("abstract", "maybe", 1), "D001": ("diagnosis", "Term", 1)}
        self.files = {"plan.json": b"{}", "health.jsonl": b"[]",
                      "exams.jsonl": panel.jsonl([dict(id="E001", input=dict(
                          option=dict(A="a", B="  ", C="c"), question_type="多项选择题"))])}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name) / "new"
        panel.prepare(self.dest, self.files, self.key)

    def run_score(self, rows):
        (self.dest / "answers.jsonl").write_bytes(panel.jsonl(rows))
        return panel.score(self.dest, self.files, self.key)

    def test_omitted_and_blank_are_missing(self):
        r = self.run_score([{"id": "H001", "answer": " "}])
        self.assertEqual(sum(x["missing"] for x in r["results"].values()), 4)
        self.assertEqual(r["cmb_including_duplicates"]["pharmacy"]["missing"], 2)

    def test_exact_and_duplicate_weight(self):
        r = self.run_score([dict(id=k, answer=v) for k, v in
                            zip(self.key, ("AC", "C", "yes", " term "), strict=True)])
        self.assertEqual(r["results"]["pharmacy"]["matched"], 1)
        self.assertEqual(r["results"]["diagnosis"]["matched"], 1)
        self.assertEqual(r["results"]["global_health"]["matched"], 0)
        self.assertEqual(r["cmb_including_duplicates"]["pharmacy"]["matched"], 2)

    def test_no_partial_credit_or_substring(self):
        r = self.run_score([dict(id="E001", answer="A"), dict(id="D001", answer="Terminology")])
        self.assertEqual(sum(x["matched"] for x in r["results"].values()), 0)

    def test_reject_bad_input(self):
        a = dict(id="D001", answer="Term")
        for rows in ([a, a], [dict(a, extra=1)], [dict(a, id="X")], [dict(a, answer=None)],
                     [dict(id="E001", answer="AA")], [dict(id="A001", answer="unknown")],
                     [dict(id="H001", answer="D")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.run_score(rows)

    def test_not_present_or_empty_choice(self):
        for code in ("Z", "B"):
            with self.assertRaises(ValueError):
                self.run_score([dict(id="E001", answer=code)])

    def test_single_cannot_accept_two(self):
        self.files["exams.jsonl"] = self.files["exams.jsonl"].replace("多项".encode(), "单项".encode())
        (self.dest / "exams.jsonl").write_bytes(self.files["exams.jsonl"])
        with self.assertRaises(ValueError):
            self.run_score([dict(id="E001", answer="AC")])

    def test_duplicate_json_keys(self):
        with self.assertRaises(ValueError):
            panel.answers(b'{"id":"E001","answer":"A","answer":"C"}', self.key)

    def test_changed_inputs(self):
        for k in self.files:
            changed = {**self.files, k: b"other"}
            with self.assertRaises(ValueError):
                panel.score(self.dest, changed, self.key)

    def test_existing_directory(self):
        with self.assertRaises(FileExistsError):
            panel.prepare(self.dest, self.files, self.key)

    def test_public_folder(self):
        with self.assertRaises(ValueError):
            panel.prepare(SKILL.parent, self.files, self.key)

    def test_full_panel(self):
        if CACHE is None:
            self.skipTest("pass --cache to validate licensed local data")
        files, key = panel.build(CACHE, SKILL)
        self.assertEqual(len(key), 225)
        self.assertEqual(sum(w for _, _, w in key.values()), 239)
        self.assertEqual(sum(w for g, _, w in key.values() if g == "traditional"), 60)
        d = self.dest.parent / "panel"
        panel.prepare(d, files, key)
        result = panel.score(d, files, key)
        self.assertEqual(sum(x["missing"] for x in result["results"].values()), 225)
        for name in files:
            if name.endswith(".jsonl"):
                for row in panel.lines(d / name):
                    self.assertEqual(set(row), {"task", "id", "input"})
                    for field in ("LONG_ANSWER", "final_decision", "Correct_Diagnosis", "explanation",
                                  "rubrics", "example_tags", "answer"):
                        self.assertNotIn('"' + field + '":', canonical(row))
        (d / "answers.jsonl").write_bytes(panel.jsonl(dict(id=k, answer=a) for k, (_, a, _) in key.items()))
        perfect = panel.score(d, files, key)
        self.assertEqual(sum(x["matched"] for x in perfect["results"].values()), 225)
        self.assertEqual(sum(x["matched"] for x in perfect["cmb_including_duplicates"].values()), 100)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path)
    args, rest = p.parse_known_args()
    CACHE = args.cache
    unittest.main(argv=[__file__, *rest])
