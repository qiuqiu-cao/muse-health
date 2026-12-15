"""Regression checks for the paired protocol and optional registry helper."""
import argparse
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import followup as f
from sources import ROOT, SKILL

sys.path.insert(0, str(ROOT / "integrations"))
import hk_registry as hk  # noqa: E402

CACHE = None
REGISTRY = None


class Followup(unittest.TestCase):
    def setUp(self):
        self.key = {"F01": ("first", ["0A"]), "L01": ("last", ["1B"]),
                    "C01": ("context", ["B"]), "D01": ("diagnosis", ["term", "synonym"])}
        self.pairs = [("F01", "L01")]

    def evaluate(self, raw):
        return f.measure(self.key, self.pairs, f.parse(raw, self.key))

    def test_first_is_not_last(self):
        r = self.evaluate(b"F01 0A\nL01 0A")
        self.assertEqual(r["trajectories"]["both"], 0)
        self.assertEqual(r["groups"]["first"]["matched"], 1)
        self.assertEqual(r["groups"]["last"]["missed"], 1)
        self.assertEqual(r["groups"]["context"]["missing"], 1)

    def test_complete(self):
        r = self.evaluate(b"L01 1B\nC01 B\nD01 Synonym|other|x\nF01 0A")
        self.assertEqual(r["trajectories"]["both_on_change"], 1)
        self.assertEqual(r["groups"]["diagnosis"]["matched"], 1)

    def test_differential_is_not_first_choice(self):
        r = self.evaluate(b"D01 disease|term|confirm")
        self.assertEqual(r["groups"]["diagnosis"]["matched"], 0)

    def test_missing_urgent_counted(self):
        r = self.evaluate(b"F01 1B\nL01 ")
        self.assertEqual(r["groups"]["first"]["extra"], 1)
        self.assertEqual(r["groups"]["last"]["missed"], 1)
        self.assertEqual(r["trajectories"]["incomplete"], 1)

    def test_bad_format(self):
        for x in (b"F01 A", b"C01 A\nC01 B", b"D01 term||x", b"X01"):
            with self.subTest(x=x), self.assertRaises(ValueError):
                self.evaluate(x)

    def test_private_dir(self):
        with self.assertRaises(ValueError):
            f.prepare(ROOT / "tmp", ({"q": b"x"}, self.key, self.pairs))

    def test_full_rebuild(self):
        if not CACHE:
            self.skipTest("use --cache for actual data")
        main = f.build(CACHE, SKILL)
        extra = f.reserve(CACHE, SKILL)
        fresh = f.reserve(CACHE, SKILL, fresh=True)
        self.assertEqual(len(fresh[1]), 64)
        self.assertNotEqual(fresh[0]["plan.json"], extra[0]["plan.json"])
        self.assertEqual(len(main[2]), 64)
        self.assertEqual(len(extra[1]), 48)
        def inputs(data):
            return {f.fingerprint(json.loads(l)["input"]) for k, b in data[0].items()
                    if k.endswith(".jsonl") for l in b.splitlines()}
        self.assertFalse(inputs(main) & inputs(extra))
        self.assertFalse(inputs(fresh) & (inputs(main) | inputs(extra)))
        self.assertEqual(len(inputs(fresh)), 64)
        for bundle in (main, extra, fresh):
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "sample"
                f.prepare(dest, bundle)
                r = f.score(dest, bundle)
                for name, b in bundle[0].items():
                    if name.endswith(".jsonl"):
                        self.assertTrue(all(set(json.loads(l)) == {"input", "id", "task"} for l in b.splitlines()))
                for group in r["groups"].values():
                    self.assertEqual(group["total"], group["missing"])
                if bundle is fresh:
                    wrong = "".join(k + " 0A\n" for k in extra[1])
                    (dest / "answers.txt").write_text(wrong, encoding="utf-8")
                    flagged = f.score(dest, bundle)
                    self.assertIn("batch_warning", flagged)
                    self.assertEqual(flagged["groups"]["reserve"]["missing"], 16)
                    self.assertEqual(flagged["groups"]["reserve"]["total"], 64)
                    (dest / "answers.txt").write_text(wrong + "R49 1A\n", encoding="utf-8")
                    self.assertNotIn("batch_warning", f.score(dest, bundle))
                (dest / "plan.json").write_bytes(b"{}")
                with self.assertRaises(ValueError):
                    f.score(dest, bundle)


class Registry(unittest.TestCase):
    record = ("<drug><productName>Made up</productName><permitNo>HK-12345</permitNo>"
              "<regCertHolderName>Test</regCertHolderName><activeIngs>"
              "<activeIng>abc</activeIng></activeIngs></drug>")
    start = "<drugs><lastUpdate>2026-01-01</lastUpdate>"

    def xml(self, records):
        return (self.start + records + "</drugs>").encode()

    def test_bad_registration(self):
        for rows in ("", self.record * 2, self.record.replace("abc", ""),
                     self.record.replace("HK-", "other")):
            with self.assertRaises(ValueError):
                hk.load(self.xml(rows))

    def test_reject_entity_declarations(self):
        with self.assertRaises(ValueError):
            hk.load(b"<!DOCTYPE drugs>" + self.xml(self.record))

    def test_lookup_has_limits(self):
        _, db = hk.load(self.xml(self.record + self.record.replace("12345", "12346").replace("abc", "ABC")))
        r = hk.lookup(db, list(db))
        self.assertEqual(r["matching_text_only"], ["abc"])
        self.assertTrue(r["caution"])
        for bad in ([], ["HK-23456"], ["HK-12345"] * 2):
            with self.assertRaises(ValueError):
                hk.lookup(db, bad)

    def test_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            b = self.xml(self.record)
            (d / "registry.xml").write_bytes(b)
            (d / "receipt.json").write_text(json.dumps(dict(source=hk.URL, bytes=len(b),
                lastUpdate="2026-01-01", count=1, sha256=hashlib.sha256(b).hexdigest())), "utf8")
            self.assertEqual(len(hk.read_snapshot(d)[1]), 1)
            (d / "registry.xml").write_bytes(b.replace(b"abc", b"xyz"))
            with self.assertRaises(ValueError):
                hk.read_snapshot(d)

    def test_snapshot(self):
        if not REGISTRY:
            self.skipTest("pass --registry for a snapshot")
        _, db = hk.read_snapshot(REGISTRY)
        self.assertEqual(len({k for pair, _ in hk.pairs(db) for k in pair}), 48)
        result = hk.audit(db)
        self.assertEqual([result[k] for k in ("no_common_text", "one", "multiple")], [8, 8, 8])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path)
    p.add_argument("--registry", type=Path)
    args, rest = p.parse_known_args()
    CACHE, REGISTRY = args.cache, args.registry
    unittest.main(argv=[__file__, *rest])
