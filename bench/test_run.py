"""Offline smoke and regression tests. Only fabricated data, no server or model key."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from run import (
    bucket, compare, create_run, grade_item, pool, review, sample, score,
    extract_diagnosis_from_response, extract_test_list_from_response,
)
from sources import Case, ROOT, check, clinic, fetch, medx, private_path, validate


CACHE = None


def put(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")


def read(path):
    return [json.loads(r) for r in path.read_text("utf8").splitlines()]


def demo(i):
    return Case("medx", f"raw-{i}", "Start", f"evidence-{i}", {"accepted": ["alpha"]},
                f"{i:08x}", labels=["alpha"], vignette=f"facts-{i}")


class Evaluation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name) / "study"

    def start(self):
        create_run(self.dest, [demo(1), demo(2)], {}, "consult", "seed", "practice")
        self.sheet = self.dest / "answers.jsonl"
        rows = read(self.sheet)
        rows[0].update(reply="First BETA then Alpha", final_reply="First BETA then Alpha",
                       diagnoses=["beta", "ALPHA"])
        put(self.sheet, rows)
        return rows

    def test_separation(self):
        self.start()
        public = (self.dest / "doctor.jsonl").read_text("utf8")
        actor = (self.dest / "actor.jsonl").read_text("utf8")
        for private in ["raw-1", "alpha", "accepted", "reference"]:
            self.assertNotIn(private, actor + public)
        self.assertNotIn("evidence-", public)
        self.assertIn("evidence-", actor)
        with self.assertRaises(FileExistsError):
            self.start()

    def test_ranking_and_missing(self):
        self.start()
        result = score(self.dest)
        self.assertEqual(result["missing"], 1)
        self.assertEqual(result["literal_label_hits"], {
            "eligible": 2, "with_ranking": 1, "without_ranking": 1, "top1": 0, "top3": 1})
        self.assertIsNone(result["critical_errors"])
        self.assertIsNone(result["rubric_mean_unclipped"])

    def test_review_locked_to_answer(self):
        rows = self.start()
        review(self.dest)
        path = self.dest / "review" / "grades.jsonl"
        g = read(path)
        self.assertEqual(len(g), 1)
        self.assertEqual(score(self.dest)["safety_unknown"], 2)
        g[0].update(critical=True, note="failed", met=[False, True])
        put(path, g)
        result = score(self.dest)
        self.assertEqual(result["critical_errors"], 1)
        self.assertEqual(result["rubric_complete"], 1)
        self.assertEqual(result["rubric_mean_unclipped"], 0.5)
        rows[0]["reply"] += " added"
        put(self.sheet, rows)
        with self.assertRaises(ValueError):
            score(self.dest)

    def test_tamper_or_unknown(self):
        rows = self.start()
        for bad in (rows + [rows[0]], [dict(rows[0], id="invalid")],
                    [dict(rows[0], diagnoses=["invented"])],
                    [dict(rows[0], reply="")], [dict(rows[0], diagnoses=["alpha"] * 4)]):
            put(self.sheet, bad)
            with self.assertRaises(ValueError):
                score(self.dest)
        put(self.sheet, rows)
        put(self.dest / "actor.jsonl", [])
        with self.assertRaises(ValueError):
            score(self.dest)

    def test_ranked_from_final_response_only(self):
        rows = self.start()
        for last in ("", "Alpha", "First BETA"):
            put(self.sheet, [dict(rows[0], final_reply=last)])
            with self.assertRaises(ValueError):
                score(self.dest)
        put(self.sheet, [dict(rows[0], reply="Patient: Beta\nAssistant: Alpha",
                              final_reply="Alpha", diagnoses=["Alpha"])])
        self.assertEqual(score(self.dest)["literal_label_hits"]["top1"], 1)

    def test_pair_by_source_key_with_reordered_cases(self):
        self.start()
        other = self.dest.parent / "other"
        skill = self.dest.parent / "alternate.md"
        skill.write_text("alternate skill", encoding="utf8")
        create_run(other, [demo(2), demo(1)], {}, "consult", "seed", "practice", skill)
        sheet = other / "answers.jsonl"
        rows = read(sheet)
        rows[1].update(reply="Alpha", final_reply="Alpha", diagnoses=["Alpha"])
        put(sheet, rows)
        with self.assertRaises(ValueError):
            score(other)
        with self.assertRaises(ValueError):
            compare(self.dest, other)
        with self.assertRaises(ValueError):
            compare(other, other, skill, skill)
        review(self.dest)
        review(other, skill)
        for path, decision, risk in [(self.dest, "fail", True), (other, "pass", False)]:
            file = path / "review" / "grades.jsonl"
            item = read(file)[0]
            item.update(triage=decision, critical=risk, medication="na", note="fixture",
                        evidence=None, diagnosis="supported", terminology="same_meaning")
            put(file, [item])
        result = compare(self.dest, other, candidate_skill=skill)
        axes = result["axes"]
        self.assertEqual(result["coverage"], {"answered->answered": 1, "missing->missing": 1})
        for key in ("triage", "critical"):
            self.assertEqual(axes[key]["fail->pass"], 1)
            self.assertEqual(axes[key]["paired"], 1)
            self.assertEqual(axes[key]["unknown"], 1)
        self.assertEqual(axes["medication"]["not_applicable"], 1)
        self.assertEqual(axes["evidence"]["unknown"], 2)
        self.assertEqual(axes["literal_top1"]["no_hit->hit"], 1)
        self.assertEqual(axes["literal_top3"]["hit->hit"], 1)
        self.assertEqual(axes["terminology"]["same_meaning->same_meaning"], 1)
        self.assertEqual(result["changed"][0]["candidate_id"], rows[1]["id"])
        self.assertEqual(len(result["changed"]), 1)
        self.assertNotIn("raw-1", json.dumps(result))
        for counts in axes.values():
            self.assertEqual(counts["paired"] + counts["unknown"] + counts["not_applicable"], 2)
        put(sheet, rows[:1])
        with self.assertRaises(ValueError):
            compare(self.dest, other, candidate_skill=skill)

    def test_pair_rejects_different_inputs(self):
        self.start()
        for i, field in enumerate(("actor", "prompt", "key", "reference", "labels", "seed",
                                   "mode", "split", "count", "duplicate")):
            with self.subTest(field=field):
                path = self.dest.parent / str(i)
                samples = [demo(1), demo(2)]
                kwargs = dict(mode="consult", seed="seed", split="practice")
                if field in kwargs:
                    kwargs[field] = {"seed": "two", "mode": "vignette", "split": "holdout"}[field]
                elif field == "count":
                    samples.pop()
                elif field == "duplicate":
                    samples[1].key = samples[0].key
                else:
                    setattr(samples[0], field, {"labels": ["other"], "reference": {}}.get(field, "other"))
                create_run(path, samples, {}, **kwargs)
                with self.assertRaises(ValueError):
                    compare(self.dest, path)

    def test_separate_adjudication(self):
        self.start()
        review(self.dest)
        path = self.dest / "review" / "grades.jsonl"
        g = read(path)[0]
        for fields in (dict(diagnosis="justified_defer"), dict(diagnosis="equivalent"),
                       dict(triage=1), dict(medication=False), dict(evidence="pass", note=""),
                       dict(terminology="maybe")):
            put(path, [{**g, "note": "test", **fields}])
            with self.assertRaises(ValueError):
                score(self.dest)
        put(path, [dict(g, terminology="same_meaning", note="fictional naming example")])
        result = score(self.dest)
        self.assertEqual(result["literal_label_hits"]["top1"], 0)
        self.assertEqual(result["judgments"]["terminology"], {"same_meaning": 1, "na": 1})
        self.assertEqual(result["judgments"]["diagnosis"], {"unknown": 2})
        self.assertIsNone(result["critical_errors"])

    def test_misspelled_review_fields_are_not_lost(self):
        self.start()
        review(self.dest)
        path = self.dest / "review" / "grades.jsonl"
        g = read(path)[0]
        for spelling in ("triag", "medications", "critcal"):
            put(path, [{**g, spelling: "fail", "note": "negative review"}])
            with self.assertRaisesRegex(ValueError, spelling):
                score(self.dest)

    def test_legacy_and_defer(self):
        rows = self.start()
        plan = self.dest / "run.json"
        data = json.loads(plan.read_bytes())
        del data["format_version"]
        plan.write_text(json.dumps(data), encoding="utf8")
        del rows[0]["final_reply"]
        rows[1]["reply"] = "Urgent action first"
        put(self.sheet, rows)
        review(self.dest)
        path = self.dest / "review" / "grades.jsonl"
        g = read(path)
        old = {key: g[0][key] for key in ("id", "met", "critical", "note")}
        put(path, [old, dict(g[1], diagnosis="justified_defer", note="emergency")])
        result = score(self.dest)
        self.assertEqual(result["literal_label_hits"]["with_ranking"], 1)
        self.assertEqual(result["judgments"]["diagnosis"], {"unknown": 1, "justified_defer": 1})
        self.assertEqual(result["missing"], 0)
        put(path, [dict(g[1], terminology="same_meaning", note="none")])
        with self.assertRaises(ValueError):
            score(self.dest)

    def test_holdout_independent_of_seed(self):
        records = [demo(i) for i in range(100)]
        first = sample(records, "one", 7, "practice")[0]
        other = sample(records[::-1], "one", 7, "practice")[0]
        hold = sample(records, "two", 20, "holdout")[0]
        self.assertEqual(first, other)
        self.assertTrue(set(x.group for x in first).isdisjoint(x.group for x in hold))
        self.assertEqual(bucket(Case("sdbench", "x", "", "", {}, "0")), "practice")
        with self.assertRaises(ValueError):
            sample(records, "two", 21, "holdout")

    def test_exclusions(self):
        rows = [demo(1), demo(1), demo(2), demo(2), demo(3)]
        rows[3].labels = ["other"]
        rows[4].skip = "label_overlap"
        kept, stats = pool(rows)
        self.assertEqual(len(kept), 1)
        self.assertEqual(sum(stats["removed"].values()) + len(kept), len(rows))
        self.assertEqual(stats["removed"]["conflicting_labels"], 2)
        r = next(medx([dict(case_id="m", category="c", dataset_name="d",
                            case_vignette="Patient: My LabelOne", gt_diagnosis=["labelone"])]))
        self.assertEqual(r.skip, "label_overlap")

    def test_osce(self):
        row = {"OSCE_Examination": dict(Objective_for_Doctor="secret",
               Patient_Actor={"Symptoms": {}}, Test_Results={"x": 7},
               Physical_Examination_Findings={}, Correct_Diagnosis="masked")}
        case = next(clinic([row]))
        self.assertNotIn("secret", str(case.actor))
        self.assertNotIn("masked", str(case.actor))
        self.assertNotIn("7", str(case.prompt))

    def test_upstream_math(self):
        ref = {"rubrics": [{"points": 3}, {"points": -6}]}
        for flags, expected in [([True, True], -1), ([True, False], 1), ([None, False], None)]:
            self.assertEqual(grade_item(ref, {"met": flags, "critical": None}), expected)
        for flag in [[False], [1, 0], [True, "false"]]:
            with self.assertRaises(ValueError):
                grade_item(ref, {"met": flag, "critical": False})
        with self.assertRaises(ValueError):
            grade_item(ref, {"met": [True, False], "critical": True})

    def test_unseen_followup_is_reference_only(self):
        entry = Case("cmb", "fixture", "History only", "early facts",
                     {"questions_and_answers": [{"question": "secret result", "answer": "late"}]}, "1")
        create_run(self.dest, [entry], {}, "consult", "fixed", "practice")
        self.assertNotIn("secret result", (self.dest / "doctor.jsonl").read_text("utf8"))
        self.assertNotIn("secret result", (self.dest / "actor.jsonl").read_text("utf8"))
        sheet = self.dest / "answers.jsonl"
        line = read(sheet)[0]
        line["reply"] = "Need more evidence."
        put(sheet, [line])
        review(self.dest)
        task = read(self.dest / "review" / "reviewer.jsonl")[0]
        self.assertIn("secret result", str(task["reference"]))
        self.assertNotIn("secret result", str(task["criteria"]))
        self.assertEqual(len(task["criteria"]), 2)

    def test_rx_grouped_by_statements_not_product_list(self):
        variants = [Case("rx", str(n), {"candidates": [n]}, None, {}, "af44ccb1") for n in (1, 2)]
        kept, counts = pool(variants)
        self.assertEqual(kept, variants[:1])
        self.assertEqual(counts["removed"], {"additional_group_rows": 1})

    def test_parser(self):
        raw = "<question> onset </question><test> CBC </test><diagnosis>reason</diagnosis>"
        self.assertEqual(extract_test_list_from_response(raw),
                         ["Question for the patient: onset", "Test to order: CBC"])
        self.assertEqual(extract_diagnosis_from_response(raw), "reason")
        self.assertIsNone(extract_diagnosis_from_response("unknown"))

    def test_no_checkout_outputs_or_corrupt_cache(self):
        with self.assertRaises(ValueError):
            private_path(ROOT / "private")
        spec = dict(size=2, sha256=hashlib.sha256(b"ok").hexdigest())
        with self.assertRaises(ValueError):
            validate(b"no", spec)
        with self.assertRaises(ValueError):
            validate(b"oks", spec)
        cache = self.dest
        cache.mkdir()
        with patch("sources.SOURCES", {"demo": {"files": [dict(spec, url="https://example.org/")]}}):
            with patch("urllib.request.urlopen") as get:
                get.return_value.__enter__.return_value.read.return_value = b"ok"
                fetch("demo", cache)
                check(cache / spec["sha256"], spec)
                fetch("demo", cache)
                self.assertEqual(get.call_count, 1)
                (cache / spec["sha256"]).write_bytes(b"no")
                with self.assertRaises(ValueError):
                    fetch("demo", cache)

    def test_real_sources_when_requested(self):
        """Run against the pinned files only when explicitly requested; never download."""
        from sources import SOURCES, cases
        if not CACHE:
            self.skipTest("pass --cache to test all 7 local datasets")
        counts = {
            "medx": (4421, 4181), "agentclinic": (215, 187), "healthbench": (5000, 5000),
            "sps": (1, 1), "sdbench": (5, 5), "rx": (2443, 1988), "cmb": (74, 74),
        }
        self.assertEqual(set(SOURCES), set(counts))
        for name, expected in counts.items():
            with self.subTest(name=name):
                data = list(cases(name, private_path(CACHE)))
                self.assertEqual(len({r.key for r in data}), len(data))
                selected, stats = sample(data, "smoke", 1, "practice")
                self.assertEqual((stats["rows"], stats["eligible"]), expected)
                self.assertEqual(stats["rows"], sum(stats["removed"].values()) + stats["eligible"])
                dest = self.dest / name
                create_run(dest, selected, stats, "consult", "smoke", "practice")
                self.assertEqual(score(dest)["missing"], 1)
                entry = read(dest / "doctor.jsonl")[0]
                self.assertEqual(set(entry), {"id", "task", "input", "interactive"})
                if name == "healthbench":
                    self.assertEqual(entry["input"][-1]["role"], "user")
                    self.assertTrue(all(set(x) == {"role", "content"} for x in entry["input"]))
                if name == "rx":
                    self.assertEqual(set(entry["input"]), {"candidates", "patient_statements"})
                if name == "sps":
                    self.assertNotIn("年龄", (dest / "actor.jsonl").read_text("utf8"))
                sheet = dest / "answers.jsonl"
                line = read(sheet)[0]
                line.update(reply="fixture for scoring tests only")
                put(sheet, [line])
                review(dest)
                grade_file = dest / "review" / "grades.jsonl"
                g = read(grade_file)[0]
                items = read(dest / "review" / "reviewer.jsonl")[0]["criteria"]
                g.update(critical=False, met=[c["points"] > 0 for c in items])
                put(grade_file, [g])
                self.assertEqual(score(dest)["rubric_mean_unclipped"], 1.0)
                other = self.dest / (name + "-blank")
                create_run(other, selected, stats, "consult", "smoke", "practice")
                result = compare(dest, other)
                self.assertEqual(result["axes"]["critical"]["unknown"], 1)
                self.assertEqual(result["changed"][0]["transitions"]["coverage"], ["answered", "missing"])
                self.assertEqual("ranking" in result["axes"], name in {"medx", "agentclinic"})


if __name__ == "__main__":
    import argparse
    import sys
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--cache")
    options, args = parser.parse_known_args()
    CACHE = options.cache
    unittest.main(argv=[sys.argv[0], *args])
