"""Offline contract tests. No access to patient records, external APIs or credentials."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "integrations")]
import install as package  # noqa: E402
import muse_db as db  # noqa: E402


class Package(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.path = self.home / "muse-health"

    def test_fresh_and_repeated(self):
        package.install(self.path, local=True)
        with patch.object(package, "download", side_effect=AssertionError):
            package.install(self.path)
            package.verify(self.path)
        self.assertEqual(len([f for f in self.path.rglob("*") if f.is_file()]), len(package.FILES))
        self.assertEqual({f.relative_to(self.path).as_posix() for f in self.path.rglob("*") if f.is_file()},
                         set(package.FILES))

    def test_upgrade(self):
        self.path.mkdir()
        (self.path / "other.txt").write_bytes(b"untouched")
        skill = self.path / "SKILL.md"
        skill.write_bytes(b"previous example")
        with patch.object(package, "PREVIOUS", {package.digest(skill.read_bytes())}):
            with self.assertRaises(ValueError):
                package.install(self.path, local=True)
            package.install(self.path, local=True, upgrade=True)
        package.verify(self.path)
        self.assertEqual((self.path / "other.txt").read_bytes(), b"untouched")

    def test_refuse_unknown(self):
        for name in package.FILES:
            path = self.path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"custom")
            with self.assertRaises(ValueError):
                package.install(self.path, local=True, upgrade=True)
            self.assertEqual(path.read_bytes(), b"custom")
            path.unlink()

    def test_partial_download_and_mismatch(self):
        files = list(package.payload(True, "main").values())
        for last, error in ((OSError(), OSError), (b"modified", ValueError)):
            with patch.object(package, "download", side_effect=files[:-1]+[last]):
                with self.assertRaises(error):
                    package.install(self.path)
                self.assertFalse(self.path.exists())

    def test_backup_after_failure(self):
        self.path.mkdir()
        skill = self.path / "SKILL.md"
        skill.write_bytes(b"old")
        with patch.object(package, "PREVIOUS", {package.digest(b"old")}), \
                patch.object(package, "verify", side_effect=ValueError):
            with self.assertRaises(ValueError):
                package.install(self.path, local=True, upgrade=True)
        self.assertEqual(skill.read_bytes(), b"old")
        self.assertFalse(list((self.path / "scripts").iterdir()))

    def test_path_and_ref_limits(self):
        with self.assertRaises(ValueError):
            package.payload(False, "main/../fake")
        for target in (self.home, Path("muse-health"), self.path / ".." / "muse-health"):
            with self.assertRaises(ValueError):
                package.install(target, local=True)
        self.path.mkdir()
        other = self.home / "other"
        other.write_bytes(b"untouched")
        os.link(other, self.path / "SKILL.md")
        with self.assertRaises(ValueError):
            package.verify(self.path)
        with self.assertRaises(ValueError):
            package.install(self.path, local=True, upgrade=True)
        self.assertEqual(other.read_bytes(), b"untouched")

    def test_installed_isolated_tool_and_tampering(self):
        package.install(self.path, local=True)
        args = [sys.executable, "-I", "-B", "-X", "utf8", str(self.path / "scripts/muse_db.py"), "terms"]
        run = subprocess.run(args, capture_output=True, check=True, cwd=self.home)
        self.assertIn("driving", json.loads(run.stdout)["pubmed"])
        (self.path / "scripts/hk_registry.py").write_bytes(b"raise AssertionError")
        run = subprocess.run(args, capture_output=True, cwd=self.home)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(json.loads(run.stdout)["reason"], "missing_or_modified_component")
        with self.assertRaises(ValueError):
            package.verify(self.path)

    def test_pack(self):
        path = self.home / "package.zip"
        with contextlib.redirect_stdout(io.StringIO()):
            package.pack(path)
            package.pack(self.home / "again.zip")
        self.assertEqual(path.read_bytes(), (self.home / "again.zip").read_bytes())
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(archive.namelist(), ["muse-health/" + k for k in package.FILES])
            for key, (_, digest) in package.FILES.items():
                self.assertEqual(package.digest(archive.read("muse-health/" + key)), digest)


class Queries(unittest.TestCase):
    def test_no_free_text_or_arbitrary_url(self):
        with patch.object(db.urllib.request, "build_opener", side_effect=AssertionError):
            for cmd in ("pubmed private#123", "drug ibuprofen private", "pubmed asthma&host=x",
                        "pmid 100?x", "spl url", "hk HK-10000 HK-10000", "cn-history 1234567",
                        "hk HK-１２３４５", "drug acetaminophen;cmd", "hk ../../secret", "probe private",
                        "pubmed" + " pain"*9):
                data, rc = db.execute(cmd.split())
                self.assertTrue(rc, cmd)
                self.assertNotIn("private", json.dumps(data))
            self.assertEqual(db.execute(["terms"])[0]["status"], "offline")

    def test_empty_and_invalid(self):
        for kind, query, response in (
                ("drug", "ibuprofen", {"metadata": {"total_elements": 0}, "data": []}),
                ("pubmed", "driving", {"esearchresult": {"count": "0", "idlist": [],
                                                       "warninglist": {"outputmessages": ["No items found."]}}})):
            with patch.object(db, "raw", return_value=json.dumps(response).encode()):
                self.assertEqual(db.execute([kind, query])[0]["status"], "empty")
            for bad in (b"{}", b"[]", b"not json", b'{"error":"x"}', b"null"):
                with patch.object(db, "raw", return_value=bad):
                    self.assertEqual(db.execute([kind, query])[0]["status"], "unverified")

    def test_search_ids(self):
        self.assertIn("term=cetirizine+AND+driving", db.search_url("pubmed", ["cetirizine", "driving"]))
        self.assertIn("name_type=generic", db.search_url("drug", ["metformin"]))
        for ids in (["1", "1"], ["1"], ["1", "foo"]):
            with self.assertRaises(ValueError):
                db.results("pubmed", json.dumps(dict(esearchresult=dict(count=2, idlist=ids))))
        record = db.results("pubmed", '{"esearchresult":{"count":"1","idlist":["101"]}}')
        self.assertEqual(record["candidates"][0]["pmid"], "101")
        item = dict(title="Example", spl_version="4", setid=db.CHECKS[1][1].upper())
        obj = dict(metadata=dict(total_elements="1"), data=[item])
        self.assertEqual(db.results("drug", json.dumps(obj))["candidates"][0]["setid"], db.CHECKS[1][1])
        item["setid"] = "fake"
        with self.assertRaises(ValueError):
            db.results("drug", json.dumps(obj))

    def test_probe_partial_and_offline(self):
        first = dict(record=dict(pmid="123", doi=[], linked_records=[]))
        with patch.object(db, "lookup", side_effect=[first, OSError(), ValueError()]):
            data, rc = db.execute(["probe"])
            self.assertEqual((rc, data["status"]), (1, "partial"))
            self.assertEqual(data["probes"]["spl"]["reason"], "network")
            self.assertEqual(data["probes"]["pmid"]["pmid"], "123")
        with patch.object(db, "lookup", side_effect=TimeoutError):
            data, rc = db.execute(["probe"])
            self.assertEqual((rc, data["status"], len(data["probes"])), (1, "unverified", 3))

    def test_hk_no_identifier_transmission(self):
        with patch.object(db, "raw", return_value=b"<bad>") as fetch:
            self.assertEqual(db.execute(["hk", "HK-46805"])[0]["status"], "unverified")
            fetch.assert_called_once_with(db.hk.URL, db.hk.LIMIT)

    def test_short_read(self):
        response = MagicMock(status=200, headers={"Content-Length": "50"})
        response.read.return_value = b"abc"
        response.geturl.return_value = "fixed"
        with patch.object(db.urllib.request, "build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value = response
            with self.assertRaises(ValueError):
                db.raw("fixed", 100)

    @patch.dict(db.ROWS, {"2025-03-19": 1})
    def test_historical_exact_match_and_failure(self):
        def row(cells):
            return "<tr>" + "".join("<td>" + x + "</td>" for x in cells) + "</tr>"
        def fixture(code):
            _, _, cols, headers = list(db.NOTICES.values())[1]
            labels, data = ["-"] * 6, ["-"] * 6
            for i, key, value in zip(cols, headers, ["样例", "规格", code, "厂家"]):
                labels[i], data[i] = key, value
            return ("<table>" + row(labels) + row(data) + "</table>").encode()
        for code, n in (("H42020607", 1), ("国药准字H42020607", 1), ("H420206071", 0)):
            with patch.object(db, "raw", side_effect=[TimeoutError, fixture(code)]) as fetch:
                data, rc = db.execute(["cn-history", "H42020607"])
                self.assertEqual((rc, data["status"], data["record"]["total"]), (1, "partial", n))
                self.assertTrue(all("42020607" not in v.args[0] for v in fetch.call_args_list))
        good = fixture("H42020607")
        malformed = b"<table><tr><td>x</tr></td></table>"
        with patch.object(db, "raw", side_effect=[malformed, good]):
            data, rc = db.execute(["cn-history", "H42020607"])
            self.assertEqual((rc, data["status"], len(data["sources"]), data["record"]["total"]),
                             (1, "partial", 1, 1))
        for bad in (b"<table></table>", good[:-8], good[:-8]+b"<tr><td>cut",
                    good[:-8]+b"<tr><td>cut</table>", good+good):
            with patch.object(db, "raw", return_value=bad):
                self.assertEqual(db.execute(["cn-history", "H42020607"])[0]["status"], "unverified")
        with patch.dict(db.ROWS, {"2025-03-19": 2}), patch.object(db, "raw", return_value=good):
            self.assertEqual(db.execute(["cn-history", "H42020607"])[0]["status"], "unverified")


if __name__ == "__main__":
    unittest.main()
