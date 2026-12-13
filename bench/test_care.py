"""Offline contract tests. No subprocess, live API, model or downloaded content required."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

import care
import herbs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integrations"))
from check_mcp import PMID, TERM, check_payload


def record(case, turns, action="1B", split="validation"):
    return dict(case_id=case, prefix_id=f"{case}-{len(turns)}", input_patient_turns=turns,
                source_dataset="source", source_case_id=case, split=split, round_id=len(turns),
                gold_label=next(k for k, v in care.LABELS.items() if v == action))


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.old = self.root / "old"
        self.new = self.root / "new"
        self.skill = self.root / "old.md"
        self.skill.write_text("baseline", encoding="utf8")
        self.records = [record("x", ["now"], "0A"), record("x", ["now", "later"]),
                        record("y", ["other"], "1A"), record("z", ["held"], split="public_test_1")]
        self.groups = care.validate_cases(self.records)
        self.opts = dict(count=2, seed="test", split="validation", all_rounds=True)
        care.prepare(self.groups, self.old, self.skill, self.opts)
        care.prepare(self.groups, self.new, care.SKILL, self.opts)

    def test_visibility(self):
        docs = list(care.lines(self.old / "doctor.jsonl"))
        self.assertEqual(len(docs), 3)
        self.assertTrue(all(set(r) == {"id", "messages", "task"} for r in docs))
        self.assertCountEqual([r["messages"] for r in docs], [["now"], ["now", "later"], ["other"]])
        self.assertEqual((self.old / "doctor.jsonl").read_bytes(), (self.new / "doctor.jsonl").read_bytes())
        self.assertEqual(set(x.name for x in self.old.iterdir()), {"plan.json", "doctor.jsonl", "answers.jsonl"})
        with self.assertRaises(FileExistsError):
            care.prepare(self.groups, self.old, self.skill, self.opts)

    def test_single_per_case(self):
        opts = dict(self.opts, all_rounds=False)
        a = care.select(self.groups, **opts)
        b = care.select(care.validate_cases(self.records[::-1]), **opts)
        self.assertEqual(a, b)
        self.assertEqual(sorted(r["case_id"] for _, r in a), ["x", "y"])
        with self.assertRaises(ValueError):
            care.select(self.groups, **dict(opts, count=3))

    def test_split_and_temporal_isolation(self):
        for edits in (dict(split="public_test_1"), dict(input_patient_turns=["wrong", "later"]),
                      dict(round_id=3), dict(gold_label="invented"), dict(source_dataset="different")):
            with self.assertRaises(ValueError):
                care.validate_cases([self.records[0], dict(self.records[1], **edits)])
        with self.assertRaises(ValueError):
            care.validate_cases([self.records[0], record("new", ["now"])])

    def test_missing_and_pairing(self):
        summary, _, truth = care.evaluate(self.groups, self.old, self.skill)
        self.assertEqual((summary["missing"], summary["urgent_missing"], summary["urgent_under"]), (3, 1, 0))
        for folder, mapping in [(self.old, {"1B": "1A", "1A": "1B"}), (self.new, {"1B": "1B", "1A": "1B"})]:
            (folder / "answers.jsonl").write_bytes(care.jsonl({"id": k, "action": mapping[y]}
                                                   for k, y in reversed(list(truth.items())) if y in mapping))
        result = care.compare(self.groups, self.old, self.new, self.skill, care.SKILL)
        self.assertEqual(result["before"]["urgent_under"], 1)
        self.assertEqual(result["after"]["urgent_over"], 1)
        self.assertEqual(result["transitions"], {"incomplete": 1, "both_wrong": 1, "new_match": 1})
        self.assertEqual(len(result["changed"]), 1)
        with self.assertRaises(ValueError):
            care.compare(self.groups, self.old, self.old, self.skill, self.skill)

    def test_corrupt_answers(self):
        _, _, truth = care.evaluate(self.groups, self.new, care.SKILL)
        row = dict(id=next(iter(truth)), action="1B")
        for rows in ([row, row], [dict(row, id="alien")], [dict(row, action="0C")], [dict(row, extra=1)]):
            with self.assertRaises(ValueError):
                care.read_answers(rows, truth)
        with self.assertRaises(ValueError):
            json.loads('{"action":"0A","action":"1B"}', object_pairs_hook=care.unique_fields)

    def test_plan_hash_includes_final_newline(self):
        plan = self.new / "plan.json"
        raw = plan.read_bytes()
        self.assertEqual(care.evaluate(self.groups, self.new, care.SKILL)[0]["plan_sha256"], care.sha(raw))
        plan.write_bytes(raw.rstrip())
        with self.assertRaises(ValueError):
            care.evaluate(self.groups, self.new, care.SKILL)

    def test_wrong_file_or_changed_prompts(self):
        with self.assertRaises(ValueError):
            care.evaluate(self.groups, self.old, care.SKILL)
        different = self.root / "different"
        care.prepare(self.groups, different, self.skill, dict(self.opts, seed="new"))
        with self.assertRaises(ValueError):
            care.compare(self.groups, self.old, different, self.skill, self.skill)
        (self.old / "doctor.jsonl").write_bytes(b"")
        with self.assertRaises(ValueError):
            care.evaluate(self.groups, self.old, self.skill)


class Search(unittest.TestCase):
    def test_names_are_not_species_or_proof(self):
        data = dict(herbs=[dict(id=k, scientific="Name") for k in ("a", "b")],
                    drug_classes=[dict(id="c", name="Class")],
                    interactions=[dict(herb=k, drugClass="c", source="Unverified", effect="private")
                                  for k in ("a", "b", "a")])
        self.assertFalse(herbs.lookup(data, "Nam")["unverified"])
        r = herbs.lookup(data, "NAME")
        self.assertEqual((r["entries"], r["distinct_name_strings"], r["records"], r["distinct_pairs"]),
                         (2, 1, 3, 2))
        self.assertEqual(r["unverified"][0]["rows"], 3)
        self.assertNotIn("private", json.dumps(r))

    def test_pharmacy_partial(self):
        packet = dict(schema_version="1.0", status="partial", warnings=[], errors=["test"],
                      meta={}, sources=[dict(provider="rxnorm")], data=dict(query=TERM, provider_results={
                          "rxnorm": [dict(name="compound", rxcui="1")]}))
        result = check_payload("query_pharmacy", packet)
        self.assertTrue(result["partial"])
        self.assertFalse(result["product_verified"])
        for bad in (dict(status="error"), dict(schema_version="0.9"), dict(sources=[]),
                    dict(data={}), dict(sources=[dict(provider="private")])):
            with self.assertRaises(ValueError):
                check_payload("query_pharmacy", dict(packet, **bad))

    def test_unexpected_source_in_payload(self):
        data = dict(query=TERM, providers_queried=["rxnorm", "dailymed"], provider_results={
            "rxnorm": [dict(name="compound", rxcui="1")],
            "dailymed": {"results": [dict(setid="1", title="example")]}})
        packet = dict(schema_version="1.0", status="ok", warnings=[], errors=[], meta={},
                      sources=[dict(provider=x) for x in data["providers_queried"]], data=data)
        self.assertFalse(check_payload("query_pharmacy", packet)["partial"])
        for altered in (dict(data, providers_queried=["other"]),
                        dict(data, provider_results=dict(data["provider_results"], other=[]))):
            with self.assertRaises(ValueError):
                check_payload("query_pharmacy", dict(packet, data=altered))

    def test_bibliography_limits(self):
        data = dict(pmid=PMID, title="test")
        self.assertFalse(check_payload("get", data)["full_text_verified"])
        with self.assertRaises(ValueError):
            check_payload("get", dict(data, pmid="wrong"))
        self.assertFalse(check_payload("search", dict(results=[data]))["complete"])
        with self.assertRaises(ValueError):
            check_payload("search", dict(results=[]))


if __name__ == "__main__":
    unittest.main()
