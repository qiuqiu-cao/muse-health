"""Independent invariants and offline edge cases for the v9 tools and scoring."""
import itertools
import json
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"integrations"), str(ROOT/"bench")]
import clinical as local  # noqa: E402
import three  # noqa: E402


class Decision(unittest.TestCase):
    def test_truth_table(self):
        for symbols in itertools.product("yn?!", repeat=4):
            branches = ["".join(symbols[:2]), "".join(symbols[2:])]
            result = local.criteria(dict(scope="yes", branches=branches))
            if "!" in symbols:
                expected = "conflict"
            elif "yy" in branches:
                expected = "met"
            elif all("n" in group for group in branches):
                expected = "not_met"
            else:
                expected = "incomplete"
            self.assertEqual(result["state"], expected, branches)

    def test_scope_and_positions(self):
        for scope, code in [("no", "outside_scope"), ("unknown", "unknown_scope")]:
            self.assertEqual(local.criteria(dict(scope=scope, branches=["y"]))["state"], code)
        row = local.criteria(dict(scope="yes", branches=["yn?!?"]))["branches"][0]
        self.assertEqual((row["missing"], row["failed"], row["conflict"]), ([3, 5], [2], [4]))

    def test_missing_rule_rejected(self):
        for value in ([""], [], ["n", "yes"], [None], ["y "], ["y"]*16):
            with self.assertRaises(ValueError):
                local.criteria(dict(scope="yes", branches=value))

    def test_odds_and_direction(self):
        for n in range(1, 100):
            for ratio in ("0.1", "1", "4"):
                p = f"0.{n:02}"
                result = local.lr(dict(pre=[p, p], ratio=[ratio, ratio]))
                odds = Fraction(n, 100-n)*Fraction(ratio)
                self.assertEqual(Fraction(result["low"]), odds/(1+odds))
                self.assertEqual(result["low"], result["high"])

    def test_intervals(self):
        r = local.lr(dict(pre=["0.1", "0.2"], ratio=["2", "3"]))
        self.assertEqual((r["low"], r["high"]), ("2/11", "3/7"))
        r = local.lr(dict(pre=["0.00000001", "0.99999999"], ratio=["1", "2"]))
        self.assertTrue(r["low_pct"].startswith("<"))
        self.assertTrue(r["high_pct"].startswith(">"))

    def test_unsafe_quantification(self):
        for prior, ratio in [("10", "1"), ("0", "1"), ("1", "1"), ("0.9", "0"),
                             ("0.5", "-2"), (False, 2), ("NaN", "1"), ("0.1", "1e9")]:
            with self.assertRaises(ValueError):
                local.lr(dict(pre=[prior]*2, ratio=[ratio]*2))
        with self.assertRaises(ValueError):
            local.lr(dict(pre=["0.5", "0.4"], ratio=["1", "3"]))


class Pharmacy(unittest.TestCase):
    def test_all_pairs_including_same_box(self):
        r = local.rx(dict(current=[["APAP", "扑尔敏"], ["x1"]], planned=[
            ["对乙酰氨基酚", "loratadine"], ["?", "x1"]]))
        ids = [x["ref"] for x in r["items"]]
        hits = {tuple(v["refs"]) for v in r["flagged"]}
        self.assertEqual(hits, {("C1.1", "P1.1"), ("C1.2", "P1.2"), ("C2.1", "P2.2")})
        self.assertEqual(r["pairs"], 21)
        self.assertEqual(hits | set(map(tuple, r["uncovered"])), set(itertools.combinations(ids, 2)))
        self.assertIn("P2.1", r["unindexed"])
        self.assertEqual(len(r["alerts"]), 2)

    def test_evidence_classes_and_direction(self):
        for a, b, kind in [("ginkgo", "华法林", "人体关联"), ("华法林", "当归", "风险提示"),
                           ("人参", "warfarin", "结果不一致"), ("环孢素", "贯叶连翘", "风险提示"),
                           ("甲氨蝶呤", "布洛芬", "需核对"), ("甘草", "糖皮质激素", "报告信号")]:
            for current, planned in ((a, b), (b, a)):
                r = local.rx(dict(current=[[current]], planned=[[planned]]))
                self.assertEqual(r["flagged"][0]["kind"], kind)
                self.assertTrue(r["flagged"][0]["link"].startswith("https://"))

    def test_unknowns_not_duplicates(self):
        r = local.rx(dict(current=[["?", "x1"]], planned=[["?", "x2"]]))
        self.assertEqual((r["flagged"], len(r["uncovered"])), ([], 6))
        for term in ("西洋参", "白果", "人参果", "aspirin 100mg", "APAP?", "x0", "x100", None):
            with self.assertRaises(ValueError):
                local.rx(dict(current=[[term]], planned=[]))

    def test_limits_and_missing_fields(self):
        for obj in (dict(current=[], planned=[]), dict(current=[[]], planned=[]),
                    dict(current=[["?"]*33], planned=[]), dict(current=["ibuprofen"], planned=[]),
                    dict(planned=[["x1"]]), dict(current=[], planned=[["x1"]], history="")):
            with self.assertRaises(ValueError):
                local.rx(obj)

    def test_rule_set(self):
        self.assertEqual(len(local.INDEX), len(local.PAIRS))
        for key, value in local.INDEX.items():
            self.assertEqual(len(key), 2)
            self.assertTrue(key <= set(local.NAMES))
            self.assertTrue(local.lead(value)["link"].startswith("https://"))
        self.assertEqual(len(local.ALIASES), sum(1+len(v.split()) for v in local.NAMES.values()))

    @staticmethod
    def event(i, age, state="taken", mg="2.5", units="0.25"):
        return dict(event=i, ago=age, state=state, mg=mg, units=units)

    def test_trailing_window(self):
        e = self.event
        r = local.exposure(dict(events=[
            e(1, 0), e(2, 1439), e(3, 1440), e(4, 1441), e(5, 80, "planned"),
            e(6, 15, "skipped"), e(7, 40, "unknown"), e(8, None), e(9, 4, mg=None)]))
        self.assertEqual(r["known_mg"], "5/4")
        self.assertEqual(r["unresolved"], [3, 7, 8, 9])
        self.assertEqual(r["outside_or_not_taken"], [4, 5, 6])
        self.assertIsNone(local.exposure(dict(events=[e(3, None)]))["known_mg"])

    def test_malformed_excluded_events(self):
        e = self.event
        for state in ("taken", "planned", "skipped", "unknown"):
            with self.assertRaises(ValueError):
                local.exposure(dict(events=[e(1, 1500, state, mg="1 g")]))
        for state in ("planned", "skipped", "unknown"):
            with self.assertRaises(ValueError):
                local.exposure(dict(events=[e(1, None, state, units="0")]))
        self.assertEqual(local.exposure(dict(events=[e(2, None, "skipped", None, None)]))
                         ["outside_or_not_taken"], [2])

    def test_no_silent_conversion(self):
        e = self.event
        for events in ([e(1, 60), e(1, 60)], [e(1, -1)], [e(2, 90, mg="1 g")],
                       [e(1, False)], [e(1, 5, mg="0")], [e(1, 5, units=".1")]):
            with self.assertRaises(ValueError):
                local.exposure(dict(events=events))


class Habits(unittest.TestCase):
    def test_missing_days(self):
        r = local.habit(dict(done="yn?yy", goal="ny?yn", harm="nnnnn", changed=True))
        self.assertEqual(r["counts"]["done"], dict(yes=3, no=1, missing=1))
        self.assertEqual(r["counts"]["goal"], dict(yes=2, no=2, missing=1))
        self.assertEqual(r["priority"], "other_changes")

    def test_safety_before_adherence(self):
        for harm, expected in (("yn?", "reassess"), ("nn?", "clarify_harm"), ("nnn", "review")):
            self.assertEqual(local.habit(dict(done="yyy", goal="yyy", harm=harm, changed=False))
                             ["priority"], expected)

    def test_noncomparable(self):
        for done in ("y", "yyy", "y ", "y1", "否是"):
            with self.assertRaises(ValueError):
                local.habit(dict(done=done, goal="yy", harm="nn", changed=False))


class Interface(unittest.TestCase):
    def test_no_echo_and_reject_duplicate_fields(self):
        for data in (b'{"scope":"no","scope":"yes","branches":["y"]}',
                     b'{"private":"private"}', b'{"x":"' + b"z"*16500 + b'"}', b"\xff"):
            out = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                                  local.__file__, "criteria"], input=data, capture_output=True)
            self.assertEqual((out.returncode, out.stderr), (2, b""))
            self.assertNotIn(b"private", out.stdout)
            self.assertEqual(json.loads(out.stdout)["status"], "unverified")

    def test_scoring(self):
        key = {"D01": ("diagnosis", ["Example"]), "E01": ("traditional", ["AD"]),
               "E02": ("pharmacy", ["B"])}
        paper = three.care.jsonl([
            dict(id="E01", input=dict(question_type="多项选择题", option={"A": "a", "D": "d"})),
            dict(id="E02", input=dict(question_type="单项选择题", option={"A": "a", "B": "b", "C": ""}))])
        self.assertEqual(three.grade(b"D01 example|other|missing", key, "D", b""), {"D01": "hit"})
        self.assertEqual(three.grade(b"E01 A", key, "E", paper), {"E01": "miss", "E02": "blank"})
        for bad in (b"E01 AD\nE01 AD", b"E01 DA", b"E01 Z", b"E03 A", b"E01 H", b"E02 AB", b"E02 C"):
            with self.assertRaises(ValueError):
                three.grade(bad, key, "E", paper)

    def test_answer_binding(self):
        record = dict(prompt=three.sha(b"questions"), skill="skill", answer=three.sha(b"answers"))
        three.verify_binding(record, b"answers", b"questions", "skill")
        for answer, prompt, skill in [(b"old", b"questions", "skill"), (b"answers", b"old", "skill"),
                                      (b"answers", b"questions", "old")]:
            with self.assertRaises(ValueError):
                three.verify_binding(record, answer, prompt, skill)


if __name__ == "__main__":
    unittest.main()
