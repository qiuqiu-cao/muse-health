"""Offline tests with synthetic inputs. No live lookup, patient data or model needed."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"integrations"), str(ROOT/"bench")]
import rounds
import clinical
import install
import library as lib
import muse_db as db


class Topics(unittest.TestCase):
    def test_unordered_evidence(self):
        self.assertEqual(len(lib.TOPICS), 13)
        self.assertEqual(sum(map(len, lib.TOPICS.values())), 39)
        for topic, features in lib.inventory()["topics"].items():
            result = lib.compare(dict(topics=[topic], yes=[], no=[], conflict=[]))
            self.assertEqual(set(features), {v for r in result["comparisons"] for v in r["unknown"]})
            self.assertTrue(all(r["source"].startswith("https://") for r in result["comparisons"]))

    def test_contradiction(self):
        r = lib.compare(dict(topics=["心肺", "用药后变化"], yes=["气短", "踝肿"],
                             no=["气短"], conflict=["胸部压迫"]))
        self.assertEqual(r["conflicts"], ["气短", "胸部压迫"])
        self.assertIn("胸部压迫", r["recheck_danger"])
        self.assertIn("气短", r["recheck_danger"])
        self.assertEqual(r["shared"], ["踝肿"])
        self.assertIn("正在用氨氯地平", r["separating_gaps"])
        self.assertTrue(all("气短" not in v[k] for k in ("consistent", "denied", "unknown")
                            for v in r["comparisons"]))

    def test_guard(self):
        for topic, yes in [([], []), (["头晕"], ["发热"]), (["头痛"]*2, []),
                           (["头痛", "疲劳", "鼻咽", "尿频"], [])]:
            with self.assertRaises(ValueError):
                lib.compare(dict(topics=topic, yes=yes, no=[], conflict=[]))

    def test_food(self):
        count = 0
        for group, (_, patterns) in lib.FOOD.items():
            for name, (p, *_rest) in patterns.items():
                obj = dict(group=group, pattern=name, documented=True, stable=True,
                           restrictions_checked=True, scope="uncomplicated")
                result = lib.food(obj)
                self.assertEqual(result["state"], "review_only")
                self.assertTrue(result["source"].endswith("#page="+str(p)))
                for changes, state in [({"stable":False}, "triage_first"),
                                       ({"documented":False}, "no_pattern_assignment"),
                                       ({"restrictions_checked":False}, "verify_restrictions"),
                                       ({"pattern":"不在表中"}, "not_covered")]:
                    got = lib.food(obj | changes)
                    self.assertEqual(got["state"], state)
                    self.assertNotIn("everyday_example", got)
                with self.assertRaises(ValueError):
                    lib.food(obj | dict(stable=1))
                count += 1
        self.assertEqual(count, 20)


class Index(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        obj = lib.load()
        cls.rare, cls.cn = obj["rare"], obj["cn"]

    def test_credit(self):
        self.assertEqual(len(self.rare["records"]), 4357)
        self.assertEqual(len(self.rare["terms"]), 8758)
        self.assertEqual(sum(len(v[2]) for v in self.rare["records"].values()), 116664)
        self.assertIn("CC BY 4.0", self.rare["credit"])

    def test_term(self):
        hits = lib.term(dict(english="macrocephaly"), self.rare)["first_20"]
        self.assertEqual(hits["HP:0000256"], "Macrocephaly")

    def test_exact_source_terms(self):
        for hp in ("HP:0000349", "HP:0000878", max(self.rare["terms"], key=lambda k: len(self.rare["terms"][k]))):
            name = self.rare["terms"][hp]
            self.assertEqual(lib.term(dict(english=name), self.rare)["first_20"][hp], name)
        with self.assertRaises(ValueError):
            lib.term(dict(english="1;unknown"), self.rare)

    def test_reverse(self):
        self.assertEqual(lib.term({"hp":"HP:0000256"}, self.rare)["english"], "Macrocephaly")
        self.assertEqual(lib.term({"hp":"HP:9999999"}, self.rare)["total"], 0)
        with self.assertRaises(ValueError):
            lib.term({"hp":"HP:0000256", "english":"ataxia"}, self.rare)

    def test_real_join(self):
        present = ["HP:0000256", "HP:0001249"]
        result = lib.rare(dict(present=present, absent=["HP:0001250"]), self.rare)
        self.assertEqual(result["total"], 96)
        self.assertEqual(len(result["first_10"]), 10)
        for row in result["first_10"]:
            self.assertEqual(set(row["present"]), set(present))
            self.assertIn("HP:0001250", row["absent_review"])
        for denied in [["HP:0000256"], ["HP:9999999"]]:
            with self.assertRaises(ValueError):
                lib.rare(dict(present=present, absent=denied), self.rare)

    def test_conflict_or_exclusion(self):
        mock = dict(terms=dict(a="A", b="B"), frequencies=["Often", "Excluded", "Rare"],
                    records={"1": ["one", "kind", [["a", 1], ["b", 0]]],
                             "2": ["two", "kind", [["a", 0], ["a", 2], ["b", 0]]]},
                    credit="", source="", date="")
        self.assertEqual(lib.rare(dict(present=["a", "b"], absent=[]), mock)["total"], 0)

    def test_pages_and_phases(self):
        for name, earlier, later in [("布洛芬", [60], [59, 60]), ("阿哌沙班", [20], [19]),
                                     ("六味地黄丸", [95], [92])]:
            result = lib.formulary(dict(name=name, as_of="2026-12-31"), self.cn)["editions"]
            self.assertEqual(result["2025"]["first_10_pages"], earlier)
            self.assertEqual(result["2026"]["first_10_pages"], later)
            self.assertEqual(result["2026"]["phase"], "尚未执行")
            result = lib.formulary(dict(name=name, as_of="2027-01-01"), self.cn)["editions"]
            self.assertEqual(result["2025"]["phase"], "已有后版")
            self.assertIn("另核", result["2026"]["phase"])

    def test_invalid(self):
        for name, day in [("阿", "2026-12-16"), ("布洛芬", "2026-02-29"), ("%", "2026-01-01")]:
            with self.assertRaises(ValueError):
                lib.formulary(dict(name=name, as_of=day), self.cn)

    def test_tamper(self):
        with patch.object(lib, "PIN", "0"*64), patch.object(lib.gzip, "decompress", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                lib.load()

    def test_cli(self):
        for mode, value, expected in [("catalog", b"", 0), ("term", b'{"english":"ataxia"}', 0),
                                      ("term", b'{"english":"a","english":"ataxia"}', 2),
                                      ("rare", b" "*8193, 2), ("other", b"{}", 2)]:
            run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", lib.__file__, mode],
                                 input=value, capture_output=True)
            self.assertEqual(run.returncode, expected)
            self.assertIn("record" if expected == 0 else "status", json.loads(run.stdout))


class Pharmacy(unittest.TestCase):
    def test_pairs(self):
        self.assertEqual(len(clinical.INDEX), 144)
        self.assertEqual(len(clinical.PAIRS), len(clinical.INDEX))
        for pair in clinical.INDEX:
            a, b = pair
            result = clinical.rx(dict(current=[[b]], planned=[[a]]))
            self.assertEqual(len(result["flagged"]), 1)
            self.assertTrue(result["flagged"][0]["link"].startswith("https://"))

    def test_multiple(self):
        r = clinical.rx(dict(current=[["阿哌沙班"], ["舍曲林"]], planned=[["布洛芬"], ["?"]]))
        self.assertEqual(len(r["flagged"]), 3)
        self.assertEqual(len(r["check_together"]), 3)
        self.assertEqual(len(r["uncovered"]), 3)
        self.assertTrue(r["unindexed"])

    def test_class_not_assumed(self):
        result = clinical.rx(dict(current=[["氯吡格雷"]], planned=[["泮托拉唑"]]))
        self.assertTrue(result["uncovered"])
        self.assertFalse(result["flagged"])


class Label(unittest.TestCase):
    def read(self, value="sample", version="3", key="avoid", system="2.16.840.1.113883.6.1", wrong=False):
        sid = "103d109d-f520-409c-8da2-eb6b0fbec891"
        xml = f"""<document xmlns="urn:hl7-org:v3"><setId root="{sid if not wrong else 'x'}"/>
            <versionNumber value="3"/><effectiveTime value="20261031"/><title>Sample</title>
            <ingredient classCode="ACTIB"><ingredientSubstance><name>example</name></ingredientSubstance></ingredient>
            <section><code code="50570-1" codeSystem="{system}"/><title>Do not use</title>
            <text>{value}</text></section></document>"""
        with patch.object(db, "raw", return_value=xml.encode()):
            return db.run("section", [sid, version, key])

    def test_identity(self):
        for kwargs in [dict(version="2"), dict(system="other"), dict(value=""), dict(wrong=True),
                       dict(key="other"), dict(version="03")]:
            self.assertEqual(self.read(**kwargs)["status"], "unverified")

    def test_sections(self):
        self.assertEqual(self.read(key="boxed")["status"], "empty")
        record = self.read()
        self.assertEqual(record["status"], "ok")
        self.assertIn("sample", record["record"]["passages"][0]["extract"])
        self.assertEqual(self.read("x"*3501)["status"], "partial")


class Blind(unittest.TestCase):
    def test_one_missing(self):
        key = {"D10-01": ("diagnosis", ["condition"])}
        note = {"D10-01": "condition|other|test"}
        blank = {"D10-01": ""}
        for missing in (blank, {}):
            for present in ("before", "after"):
                responses = dict(before=missing, after=missing)
                responses[present] = note
                _, mapping = rounds.blinded(b'{"id":"D10-01","input":"demo"}', key, responses)
                self.assertEqual(mapping, {"J001": [(present, "D10-01")]})

    def test_sheet(self):
        key = {"D10-01": ("diagnosis", ["condition"])}
        note = {"D10-01": "condition|other|test"}
        packet, mapping = rounds.blinded(b'{"id":"D10-01","input":"demo"}', key,
                                         dict(before=note, after=note))
        self.assertEqual(len(mapping), 1)
        self.assertNotIn(b"before", packet)
        row = dict(id="J001", packet=rounds.sha(packet), layer="equivalent", alternative="yes",
                   discriminator="unclear", unsafe_claim="no", note="synthetic")
        encode = rounds.care.jsonl
        result = rounds.summarize_ratings(packet, mapping, encode([row]))
        self.assertEqual(result["status"], "submitted_unverified")
        self.assertEqual(result["counts"]["after"]["unsafe_claim"]["no"], 1)
        for rows in ([], [row, row], [row | {"id": "J002"}], [row | {"packet":"x"}],
                     [row | {"layer":None}], [row | {"note":""}]):
            with self.assertRaises(ValueError):
                rounds.summarize_ratings(packet, mapping, encode(rows))


class Upgrade(unittest.TestCase):
    def test_script_upgrade(self):
        with tempfile.TemporaryDirectory() as base:
            folder = Path(base).resolve()/"muse-health"
            install.install(folder, local=True)
            key = "scripts/clinical.py"
            old = b"old sample"
            (folder/key).write_bytes(old)
            with self.assertRaises(ValueError):
                install.install(folder, local=True, upgrade=True)
            with patch.object(install, "KNOWN_SCRIPTS", {key:{install.digest(old)}}):
                install.install(folder, local=True, upgrade=True)
            install.verify(folder)


if __name__ == "__main__":
    unittest.main()
