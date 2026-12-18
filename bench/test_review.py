"""Offline, synthetic tests, including wrong units, missing data and cross-module drift."""
import copy
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent/"integrations")]
import manual
import clinical as cl
import library
import muse_db as db
import review as r


class Diagnosis(unittest.TestCase):
    def case(self, facts, alt="nyn--"):
        return r.process("case", dict(safety="clear", facts=facts, hypotheses=[
            dict(role="leading", needs="yny--"), dict(role="alternative", needs=alt),
            dict(role="danger", needs="---yy")]))

    def test_override(self):
        for mode in r.MODES:
            for code in ("urgent","unknown","changed"):
                self.assertEqual(r.process(mode, dict(safety=code))["state"], "triage_first")

    def test_retraction(self):
        out = self.case("yn?x!")
        self.assertEqual(out["state"], "rebuild")
        self.assertEqual(out["matrix"][0]["supports"], [1,2])
        self.assertEqual(out["matrix"][1]["against"], [1,2])
        self.assertEqual(out["matrix"][2]["retired"], [4])
        self.assertEqual(out["matrix"][2]["conflict"], [5])
        self.assertEqual(out["contrast"][0]["clarify"], [3])
        self.assertEqual(out["must_review"], [3])

    def test_challenge(self):
        self.assertEqual(self.case("yny??")["state"], "compare_only")
        self.assertEqual(self.case("yny??", "y----")["state"], "need_discriminator")
        for facts in ("yn???", "nnn??", "?????"):
            self.assertEqual(self.case(facts)["state"], "review_leading")

    def test_two_alternatives(self):
        out = r.differential(dict(safety="clear",facts="yn",hypotheses=[
            dict(role="leading",needs="yn"),dict(role="alternative",needs="ny"),
            dict(role="alternative",needs="y-")]))
        self.assertEqual(out["state"],"need_discriminator")

    def test_bad_input(self):
        for facts in ("ynyn", "yn???y", "Ynx?!"):
            with self.assertRaises(ValueError):
                self.case(facts)

    def test_alert_conflict(self):
        for topic, cue in [("感染后恶化","难唤醒"),("神经与视力突变","突发视力丧失"),
                           ("暴露后突变","喉舌肿胀"),("暴露后突变","喘鸣"),("腰背与神经","会阴麻木")]:
            x = library.compare(dict(topics=[topic],yes=[cue],no=[cue],conflict=[]))
            self.assertIn(cue, x["recheck_danger"])
            self.assertFalse(any(v["denied"] for v in x["comparisons"]))

    def test_labs(self):
        fields = "person test order specimen method units range conditions critical_checked"
        checks = dict.fromkeys(fields.split(), True)
        data = dict(safety="clear", before="0.1", now="0.3", checks=checks)
        self.assertEqual(r.process("lab", data)["difference"],"1/5")
        for key in checks:
            out = r.lab(dict(data, checks={**checks,key:False}))
            self.assertNotIn("difference", out)
            self.assertEqual(out["missing"], [key])
        for val in ("NaN", "<5", "1e2", "140 mg", 5):
            self.assertNotIn("difference",r.lab(dict(data, now=val)))


class Medicines(unittest.TestCase):
    def setUp(self):
        self.a = dict(market="CN",code="国药准字H00000000",title="甲",holder="乙",form="混悬液",
                      route="口服",release="普通",ingredients=[["甲盐","160","mg","5","mL"],["丙","4","mg","5","mL"]])
        self.b = copy.deepcopy(self.a)
        self.p = dict(safety="clear", source="local_label", complete=True, observed=self.a, reference=self.b)

    def state(self, **opts):
        return r.process("product", {**self.p,**opts})["state"]

    def test_identity(self):
        self.b["ingredients"].reverse()
        self.assertEqual(self.state(),"fields_agree")
        for key, val in dict(holder="甲", title="乙", route="外用",form="片",release="缓释",code="国药准字H00000001").items():
            self.assertEqual(self.state(reference={**self.b,key:val}),"mismatch")
        self.assertEqual(self.state(complete=False),"unverified")
        for source in ("other_market","old","unknown"):
            self.assertEqual(self.state(source=source),"unverified")

    def test_unit_mismatch(self):
        x = self.b["ingredients"][0]
        for val, unit, per in (("32","mg","1"),("0.16","g","5"),("160000","μg","5")):
            x[1:4] = [val,unit,per]
            self.assertEqual(self.state(),"verify_units")
        for val, unit, per in (("160","mg","1"),("160","mcg","5"),("16","mg","5")):
            x[1:4] = [val,unit,per]
            self.assertEqual(self.state(),"mismatch")

    def test_missing_and_extra(self):
        self.b["ingredients"][0][0] = "甲"
        self.assertEqual(self.state(),"mismatch")
        self.b["ingredients"].pop()
        self.assertEqual(r.product(self.p)["observed_only"],[1,2])

    def test_fail_closed(self):
        for index, value in enumerate(("?","0","MG","0","ml")):
            a = copy.deepcopy(self.a)
            a["ingredients"][0][index] = value
            with self.assertRaises(ValueError):
                self.state(reference=a)
        self.b["ingredients"] *= 2
        with self.assertRaises(ValueError):
            self.state()

    def test_decision(self):
        checks = dict.fromkeys("evidence need person exposure interactions work".split(), "reviewed")
        data = dict(**checks, safety="clear", identity="fields_agree")
        self.assertEqual(r.decision(data)["state"],"discuss_only")
        for k in checks:
            for v in ("conflict","risk","unknown"):
                self.assertEqual(r.decision({**data,k:v})["unresolved"],[k])
        for v in ("verify_units","unverified","mismatch"):
            self.assertEqual(r.decision(dict(data,identity=v))["state"],"hold")

    def test_catalog(self):
        for name in db.MEDS:
            self.assertIn(cl.ingredient(name), cl.NAMES)
        for x,y in [("舍曲林","氢溴酸右美沙芬"),("地氯雷他定","琥珀酸多西拉敏"),
                    ("黄芪","环孢素"),("灵芝","华法林"),("双氯芬酸钾","布洛芬"),
                    ("fluoxetine","圣约翰草"),("右美沙芬","氢溴酸右美沙芬")]:
            self.assertEqual(len(cl.rx(dict(current=[[x]],planned=[[y]]))["flagged"]),1)
        out = cl.rx(dict(current=[["盐酸伪麻黄碱"]],planned=[["?","愈创甘油醚"]]))
        self.assertTrue(out["alerts"])
        self.assertEqual(len(out["uncovered"]),3)

    def test_all_pairs_and_decisions(self):
        for a,b in itertools.combinations(cl.NAMES,2):
            out = cl.rx(dict(current=[[a]],planned=[[b]]))
            self.assertEqual(len(out['flagged'])+len(out['uncovered']),1)
        for flags in itertools.product(["reviewed","unknown","conflict","risk"],repeat=6):
            checks = dict(zip("evidence need person exposure interactions work".split(),flags))
            for identity in ("fields_agree","mismatch","verify_units","unverified"):
                out = r.process("decision",dict(checks,safety="clear",identity=identity))
                self.assertEqual(out["state"]=="discuss_only",identity=="fields_agree" and set(flags)=={"reviewed"})

    def test_cli(self):
        for raw in [b'{"safety":"clear","safety":"urgent"}', b'{}', b'{"safety":"unknown"}'+b' '*16500]:
            z = subprocess.run([sys.executable,"-I","-B",r.__file__,"lab"],input=raw,capture_output=True)
            self.assertEqual(z.returncode,2)
            self.assertEqual(json.loads(z.stdout)["status"],"unverified")


class Labels(unittest.TestCase):
    sid = "103d109d-f520-409c-8da2-eb6b0fbec891"
    xml = f"""<document xmlns="urn:hl7-org:v3"><setId root="{sid}"/>
    <versionNumber value="3"/><effectiveTime value="20261031"/><title>Sample</title>
    <subject><manufacturedProduct><manufacturedProduct><code codeSystem="2.16.840.1.113883.6.69" code="11111-222"/>
    <name>Example</name><formCode displayName="TABLET" code="C42998" codeSystem="2.16.840.1.113883.3.26.1.1"/><ingredient classCode="ACTIB">
    <quantity><numerator unit="mg" value="5"/><denominator unit="1" value="1"/></quantity>
    <ingredientSubstance><code codeSystem="2.16.840.1.113883.4.9" code="0123456789"/><name>A</name>
    </ingredientSubstance></ingredient></manufacturedProduct>
    <consumedIn><substanceAdministration><routeCode displayName="ORAL" code="C38288" codeSystem="2.16.840.1.113883.3.26.1.1"/></substanceAdministration></consumedIn>
    </manufacturedProduct></subject></document>"""

    def read(self, content, version="3"):
        with patch.object(db, "raw", return_value=content.encode()):
            return db.run("product", [self.sid,version])

    def test_ok(self):
        item = self.read(self.xml)["record"]["products"][0]
        self.assertEqual(item["active"][0]["numerator"],dict(unit="mg",value="5"))

    def test_ambiguous_identity(self):
        start = self.xml.index("<ingredient ")
        end = self.xml.index("</ingredient>")+len("</ingredient>")
        clone = self.xml[start:end].replace("0123456789","1234567890").replace('value="5"','value="9"')
        self.assertEqual(self.read(self.xml[:end]+clone+self.xml[end:])["status"],"unverified")

    def test_partial(self):
        self.assertEqual(self.read(self.xml,"2")["status"],"unverified")
        for a,b in [("ACTIB","UNK"),("ACTIB","ACTIM"),("ACTIB","ACTIR"),('value="5"','value="0"'),('unit="mg"','unit="MG"'),
                    ("routeCode","unknown"),("ORAL","  "),("C38288","C12345"),("C42998","C47916"),
                    ('unit="mg"','unit="mg" nullFlavor="UNK"'),("TABLET","KIT"),("11111-222","?"),
                    ("</quantity>",'<numerator value="5" unit="mg"/></quantity>'),
                    ("</document>",'<ingredient classCode="ACTIB"/></document>')]:
            self.assertEqual(self.read(self.xml.replace(a,b))["status"],"unverified")


class Distribution(unittest.TestCase):
    def test_manual(self):
        body = manual.build()
        for file, data in manual.install.payload(True,"main").items():
            if file.startswith("references/"):
                self.assertEqual(body.count(data.strip()),1)
        self.assertEqual(body.count("文件末行 ·".encode()),1)
        self.assertNotIn(b"](references/", body)
        self.assertIn(manual.install.digest(body), manual.install.PREVIOUS)

    def test_protect(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp).resolve()/"muse-health"
            page = target/"references/diagnosis.md"
            page.parent.mkdir(parents=True)
            page.write_bytes(b"personal")
            with self.assertRaises(ValueError):
                manual.install.install(target,local=True,upgrade=True)
            self.assertEqual(page.read_bytes(),b"personal")
            self.assertFalse((target/"SKILL.md").exists())


if __name__ == "__main__":
    unittest.main()
