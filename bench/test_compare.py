"""Offline checks for evidence retrieval and the v8 evaluation."""
import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import compare
import followup
from sources import ROOT, SKILL, fingerprint

sys.path.insert(0, str(ROOT / "integrations"))
import source_check as sc  # noqa: E402

CACHE = None
CODE = "103d109d-f520-409c-8da2-eb6b0fbec891"
PAPER = b"""<PubmedArticleSet><PubmedArticle>
<MedlineCitation><PMID>1234</PMID><Article><ArticleTitle>Effect of <i>example</i></ArticleTitle>
<ELocationID EIdType="doi">10.1/mock</ELocationID></Article>
<CommentsCorrectionsList><CommentsCorrections RefType="ErratumIn"><PMID>1235</PMID>
</CommentsCorrections></CommentsCorrectionsList></MedlineCitation>
</PubmedArticle></PubmedArticleSet>"""
SPL = f"""<document xmlns="urn:hl7-org:v3">
<setId root="{CODE}"/><title>Example</title><versionNumber value="3"/>
<effectiveTime value="20260101"/><ingredient classCode="IACT"><ingredientSubstance>
<name>Inactive</name></ingredientSubstance></ingredient>
<ingredient classCode="ACTIB"><ingredientSubstance><name>Example A</name>
</ingredientSubstance></ingredient><section><code displayName="WARNINGS"/></section>
</document>""".encode()


class Source(unittest.TestCase):
    def test_reject_before_network(self):
        with patch.object(sc.urllib.request, "build_opener") as opener:
            for kind, bad in [("pmid", "01"), ("pmid", "123\n"), ("pmid", "123&other"),
                              ("pmid", "９"), ("spl", CODE + "/foo"), ("url", "http://example.org")]:
                with self.assertRaises(ValueError):
                    sc.retrieve(kind, bad)
            opener.assert_not_called()

    def test_origin(self):
        with self.assertRaises(ValueError):
            sc.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.org")

    def test_mismatch(self):
        with self.assertRaises(ValueError):
            sc.parse("pmid", "123", PAPER)
        with self.assertRaises(ValueError):
            sc.parse("spl", "0" + CODE[1:], SPL)

    def test_primary_identifier_integrity(self):
        def linked(identifier):
            metadata = (b'<PubmedData><ArticleIdList><ArticleId IdType="pubmed">' + identifier
                        + b'</ArticleId></ArticleIdList></PubmedData></PubmedArticle>')
            return PAPER.replace(b"</PubmedArticle>", metadata)
        for bad in (linked(b"99999"), PAPER.replace(b"<PMID>1234", b"<PMID>1234</PMID><PMID>1234"),
                    PAPER.replace(b"<MedlineCitation>", b"<MedlineCitation/><MedlineCitation>")):
            with self.assertRaises(ValueError):
                sc.parse("pmid", "1234", bad)
        result = sc.parse("pmid", "1234", linked(b"1234"))["record"]
        self.assertEqual(result["pmid"], "1234")
        self.assertEqual(result["linked_records"][0]["pmid"], "1235")

    def test_wrong_content(self):
        for data in (b"<html/>", b'<!DOCTYPE a [<!ENTITY x "abc">]><a/>', b"x" * (sc.MAX + 1),
                     b"<PubmedArticleSet/>", PAPER.replace(b"<PubmedArticle>", b"<e/><PubmedArticle>")):
            with self.assertRaises(ValueError):
                sc.parse("pmid", "1234", data)

    def test_corrections(self):
        out = sc.parse("pmid", "1234", PAPER)["record"]
        self.assertEqual(out["title"], "Effect of example")
        self.assertEqual(out["doi"], ["10.1/mock"])
        self.assertEqual(out["linked_records"], [{"type": "ErratumIn", "pmid": "1235"}])
        self.assertNotIn("检测到撤稿", out["status"])
        self.assertIn("撤稿标记", sc.parse("pmid", "1234",
                      PAPER.replace(b"ErratumIn", b"RetractionIn"))["record"]["status"])

    def test_active(self):
        info = sc.parse("spl", CODE, SPL)["record"]
        self.assertEqual(info["observed_active_names"], ["Example A"])
        self.assertEqual(info["section_names"], ["WARNINGS"])
        self.assertEqual(info["effective"], "20260101")

    def test_incomplete_label(self):
        for invalid in (SPL.replace(b"ACTIB", b"IACT"), SPL.replace(b"20260101", b"20261422"),
                        SPL.replace(b"Example A", b""), SPL.replace(b'root=', b'noroot=')):
            with self.assertRaises(ValueError):
                sc.parse("spl", CODE, invalid)


class Public(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if CACHE is None:
            raise unittest.SkipTest("provide --cache to test pinned sources")
        cls.bundle = compare.build(CACHE, SKILL)

    def test_disjoint(self):
        prev = followup.build(CACHE, SKILL)[0]
        old = {fingerprint(json.loads(line)["input"]) for n, data in prev.items()
               if n.endswith(".jsonl") for line in data.splitlines()}
        current = set()
        for name, data in self.bundle[0].items():
            if name.endswith(".jsonl"):
                for line in data.splitlines():
                    r = json.loads(line)
                    self.assertEqual(set(r), {"id", "task", "input"})
                    current.add(fingerprint(r["input"]))
        self.assertEqual(len(current), 136)
        self.assertFalse(current & old)

    def test_split(self):
        used, chosen = compare.population(compare.care.load(CACHE))
        self.assertEqual(len(used), 358)
        self.assertEqual(len({r["case_id"] for r in chosen} - used), 64)

    def test_ids(self):
        key = self.bundle[1]
        with self.assertRaises(ValueError):
            followup.parse(b"R01 1A", key)
        with self.assertRaises(ValueError):
            followup.parse(b"T8-01 1A\nT8-01 1B", key)

    def test_empty_and_version(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            doc = root / "other.md"
            doc.write_bytes(b"stand-in")
            a, b = root / "a", root / "b"
            followup.prepare(a, compare.build(CACHE, doc))
            followup.prepare(b, self.bundle)
            with self.assertRaises(ValueError):
                followup.score(a, self.bundle)
            with self.assertRaises(ValueError):
                compare.paired(a, b, CACHE, SKILL, SKILL)
            combined = compare.paired(a, b, CACHE, doc, SKILL)
            for name, count in (("triage", 64), ("diagnosis", 40), ("context", 32)):
                self.assertEqual(combined["transitions"][name]["miss_to_miss"], count)
                self.assertEqual(combined["scores"]["after"]["groups"][name]["missing"], count)
            triage = combined["scores"]["after"]["groups"]["triage"]
            self.assertEqual(triage["urgent"], triage["missed"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--cache", type=Path)
    args, extra = cli.parse_known_args()
    CACHE = args.cache
    unittest.main(argv=[__file__, *extra])
