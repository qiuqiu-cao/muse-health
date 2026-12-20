"""Tests for the optional public benchmark. No source downloads."""
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import public_corpus as pc
except ModuleNotFoundError as exc:
    if exc.name != "numpy":
        raise
    pc = None


@unittest.skipUnless(pc, "optional public benchmark needs NumPy")
class CorpusChecks(unittest.TestCase):
    def test_download_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "foo"
            path.write_bytes(b"123")
            with self.assertRaises(ValueError):
                pc.verify(path, dict(bytes=3, sha256="a"*64))
        with self.assertRaises(ValueError):
            pc.prepare(pc.HERE, False)

    def test_features_and_seal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with ZipFile(root / "release_train_patients.zip", "w") as z:
                z.writestr("release_train_patients",
                           "AGE,DIFFERENTIAL_DIAGNOSIS,SEX,PATHOLOGY,EVIDENCES,INITIAL_EVIDENCE\n"
                           "44,SECRET,F,label,\"['E_2', 'E_1', 'E_1']\",E_2\n")
            self.assertEqual(list(pc.patients(root, "train")), [("label", ["E_1", "E_2"])])
            self.assertEqual(list(pc.patients(root, "train", True)), [("label", ["E_2"])])
            with self.assertRaises(ValueError):
                list(pc.patients(root, "test"))

    def test_overlap_is_counted(self):
        model, seen = pc.fit([("a", ["x"]), ("b", ["y"]), ("a", ["x"])])
        scored = pc.evaluate([("a", ["x"]), ("b", ["y", "z"]), ("a", ["y", "z"])],
                             model, seen)
        self.assertEqual(scored["validation"]["rows"], 3)
        self.assertEqual(scored["validation"]["top1"], 2)
        self.assertEqual(scored["first_unseen_vectors"]["rows"], 1)
        self.assertEqual(scored["matching_train_rows"], 1)
        self.assertEqual(scored["rows_with_unseen_tokens"], 2)

    def test_doctor_ids_and_stems(self):
        rows = [(i, q, {}, "") for i, q in enumerate(
            ["１、甲？", "甲", "乙", "丙", "丙。", "??"])]
        groups = pc.partition(rows, [(0, "不同题干"), (None, "乙")])
        self.assertEqual([r[0] for r in groups["reserve_doctor"]], [0, 1, 2])
        self.assertEqual([r[0] for r in groups["quarantine"]], [5])
        self.assertEqual(sorted(len(groups[k]) for k in ("train", "validation")), [0, 2])
        self.assertNotEqual(pc.stem("0.5 克"), pc.stem("5 克"))

    def test_hints_never_resolve_combinations_or_conflicts(self):
        aliases = {"a": "one", "b": "two"}
        self.assertEqual(pc.hint("BRAND (A)", aliases), "one")
        for text in ("brand", "brand (a / b)", "b (a)", "a+b (a)", "brand (a) (b)"):
            self.assertIsNone(pc.hint(text, aliases))

    def test_preserve_medically_significant_symbols(self):
        for a, b in [("<5%", ">5%"), ("1.5 mg", "15 mg"), ("mM", "mm"), ("−5", "5")]:
            self.assertNotEqual(pc.option_key(a), pc.option_key(b))
            self.assertNotEqual(pc.grams(a, option=True), pc.grams(b, option=True))

    def test_optional_retrieval_counts_abstentions_and_multi(self):
        try:
            import scipy.sparse  # noqa: F401
        except ImportError:
            self.skipTest("optional retrieval needs SciPy")
        opts = {"A": "甲", "B": "乙"}
        rows = [(1, "示例题", opts, "A"), (2, "示例题目", opts, "A")]
        result = pc.tcm_knn(rows, [(3, "示例", opts, "AB"), (4, "陌生", opts, "B")])
        self.assertEqual((result["rows"], result["multi"], result["abstained"]), (2, 1, 1))
        self.assertEqual(result["exact"], 0)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            pc.tcm_knn(rows + [(5, "示例", {"A": "甲", "B": "甲 "}, "A")], rows)


if __name__ == "__main__":
    unittest.main()
