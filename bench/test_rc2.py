"""RC2: synthetic regression tests, including fail-closed negative controls."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "integrations"), str(ROOT / "bench"), str(ROOT)]
import clinical
import lab_panel
import review
import triage_dx
from test_cross_module_v15 import _consult, _fact, _ocr_side
from test_lab_panel import _rep


def join(**data):
    return review.reconcile({"consult": _consult(), "facts": [], **data})


def pair(**fields):
    a = _rep("A", sample_date="2026-01-01")
    b = _rep("B", sample_date="2026-03-01")
    b["items"][0]["raw_value"] = "8"
    for item in (a, b):
        item["items"][0].update(fields)
    return dict(consult=_consult(), reports=[a, b])


def otc(**kw):
    return dict(dict(safety="clear", medication_needed="yes", symptom="头痛",
                     candidates=["ibuprofen"], current_meds=[], tasks=["deep_focus"],
                     allergies=[], contraindications=[], age_group="adult", pregnancy_status="no"), **kw)


class TestRC2(unittest.TestCase):
    def test_missing_answers_do_not_clear_triage(self):
        keys = [q["fact_key"] for q in triage_dx.CHIEF_COMPLAINTS["cough"]["discriminating_questions"]]
        for answer in ("不知道", "不清楚", "未知", "?", "不确定。", "未询问", "不明", "待核实", " N/A ", "unknown"):
            with self.subTest(answer=answer):
                data = dict(safety="clear", chief_complaint="cough", age_group="adult",
                            known_facts=dict.fromkeys(keys, answer))
                out = triage_dx.assess(data)
                self.assertEqual(out["state"], "hold")
                self.assertTrue(out["next_questions"])
                self.assertEqual(join(triage_dx=data)["state"], "hold")
        data["known_facts"] = {keys[0]: False}
        self.assertNotIn(keys[0], [q["fact_key"] for q in triage_dx.assess(data)["next_questions"]])

    def test_urgent_before_invalid_optional_fields(self):
        tri = dict(safety="urgent", chief_complaint="cough", known_facts=["invalid"])
        self.assertEqual(triage_dx.assess(tri)["state"], "urgent_action")
        self.assertEqual(join(triage_dx=tri)["state"], "urgent_action")
        for key, value in (("lab_panel", dict(consult=dict(safety="urgent"))),
                           ("otc_compare", dict(safety="urgent"))):
            with self.subTest(key=key):
                direct = lab_panel.compare_reports if key == "lab_panel" else clinical.compare_otc
                self.assertEqual(direct(value)["state"], "urgent_action")
                self.assertEqual(join(**{key: value})["state"], "urgent_action")

    def test_unverified_units_or_ranges_not_comparable(self):
        for fields in (dict(unit="kg"), dict(unit="　"), dict(unit="unknown"),
                       dict(ref_range="   "), dict(ref_range="未提供"), dict(ref_range="?")):
            with self.subTest(fields=fields):
                data = pair(**fields)
                for out in (lab_panel.compare_reports(data), join(lab_panel=data)["checks"]["lab_panel"]):
                    self.assertEqual(out["state"], "hold")
                    self.assertIsNone(out["comparisons"][0]["diff"])
                self.assertEqual(join(lab_panel=data)["state"], "hold")
        self.assertEqual(lab_panel.compare_reports(pair())["comparisons"][0]["diff"], "1.8")

    def test_same_analyte_with_intervening_unrelated_report(self):
        data = pair()
        data["reports"].insert(1, _rep("other", sample_date="2026-02-01", items=[
            dict(analyte="hb", unit="g/L", abnormal_flag="normal", ref_range="110-150", raw_value="120")]))
        out = lab_panel.compare_reports(data)
        self.assertEqual([(x["analyte"], x["diff"]) for x in out["comparisons"]], [("fpg", "1.8")])
        data["reports"][1] = _rep("other", sample_date="2026-02-01", method="unknown")
        self.assertEqual([v["diff"] for v in lab_panel.compare_reports(data)["comparisons"]], [None, None])

    def test_ambiguous_same_day_no_order_by_id(self):
        data = pair()
        data["reports"].insert(1, _rep("extra", sample_date="2026-01-01"))
        self.assertTrue(all(x["diff"] is None for x in lab_panel.compare_reports(data)["comparisons"]))

    def test_unknown_allergy_excludes_and_blocks(self):
        for x in ("?", "x1", "ibuprofen"):
            with self.subTest(x=x):
                data = otc(allergies=[x])
                self.assertFalse(clinical.compare_otc(data)["eligible_candidates"])
                self.assertEqual(join(otc_compare=data)["state"], "hold")
        self.assertTrue(clinical.compare_otc(otc())["eligible_candidates"])

    def test_asymmetric_ocr_and_unverified_placeholders(self):
        base = dict(market="CN", purchase_market="CN", label_source="local_current_label",
                    is_kit_aggregate=False, ocr_extracted=_ocr_side(), label_reference=_ocr_side())
        self.assertEqual(clinical.ocr_verify(base)["state"], "verified_match")
        for key in ("route", "form", "holder", "approval_code", "title", "ingredient", "salt_or_basis"):
            with self.subTest(key=key):
                if key in ("route", "form", "holder"):
                    case = dict(base, label_reference=dict(_ocr_side(), **{key: "reference_only"}))
                else:
                    missing = dict(_ocr_side(), **{key: "未知"})
                    case = dict(base, ocr_extracted=missing, label_reference=missing)
                self.assertTrue(clinical.ocr_verify(case)["dose_extrapolation_blocked"])
                self.assertEqual(join(ocr_verify=case)["state"], "hold")

    def test_private_identifiers_and_medication(self):
        for state in ("urgent", "clear"):
            c = _consult(safety=state, subject="PRIVATE_USER", episode="PRIVATE_VISIT",
                         privacy=dict(show_in_chat=False, save_requested=False, save_succeeded=True))
            out = join(consult=c, facts=[_fact("PRIVATE_FACT",subject="PRIVATE_USER")],
                       claims=[dict(id="PRIVATE_CLAIM", kind="diagnosis", depends_on=["PRIVATE_FACT"]),
                               dict(id="PRIVATE_OLD", kind="diagnosis", depends_on=["PRIVATE_ABSENT"])],
                       otc_compare=otc())
            blob = json.dumps(out)
            self.assertNotIn("PRIVATE_", blob)
            self.assertNotIn("ibuprofen", blob)
            if state == "urgent":
                self.assertEqual(out["state"], "urgent_action")
                self.assertEqual(out["checks"], {})


    def test_unverified_history_not_accepted_as_current(self):
        import profile_followup
        for tag, date, ok in (("pending_verification", "2026-04-01", False),
                              ("user_confirmed", "2026-04-03", False),
                              ("user_confirmed", "2026-04-01", True)):
            with self.subTest(tag=tag, date=date):
                data = dict(subject="self", as_of_date="2026-04-02", chronic_meds=[
                    dict(id="M1", label="sample", source="user", validity="current",
                         recorded_date=date, verification_tag=tag)])
                rec = profile_followup.evaluate_profile(data)
                self.assertEqual(bool(rec["portable_summary_card"]["chronic_meds"]), ok)
                self.assertEqual(rec["state"], "discuss_only" if ok else "hold")
                if not ok:
                    self.assertTrue(rec["portable_summary_card"]["needs_confirmation"])
                out = join(profile=data, claims=[dict(id="RX1", kind="diagnosis", depends_on=["PROF_M1"])])
                self.assertEqual(out["preserved_claims"], ["RX1"] if ok else [])
                self.assertEqual(out["state"], "discuss_only" if ok else "hold")
                private = join(profile=dict(data, suppress_chat_echo=True),
                               claims=[dict(id="RX1", kind="diagnosis", depends_on=["PROF_M1"])])
                self.assertEqual(private["state"], out["state"])
                self.assertNotIn("sample", json.dumps(private))

    def test_incomplete_screening_never_promotes_purchase(self):
        case = otc()
        for key in ("allergies", "contraindications"):
            incomplete = dict(case)
            del incomplete[key]
            out = join(otc_compare=incomplete)
            self.assertEqual(out["state"], "hold")
            self.assertFalse(out["checks"]["otc_compare"]["eligible_candidates"])
        data = dict(subject="self", as_of_date="2026-04-02", allergies=[
            dict(id="A1", label="ibuprofen", source="user", validity="current",
                 recorded_date="2026-04-01", verification_tag="user_confirmed")])
        out = join(otc_compare=case, profile=data)
        self.assertFalse(out["checks"]["otc_compare"]["eligible_candidates"])
        self.assertEqual(out["state"], "hold")
        self.assertTrue(join(otc_compare=case)["checks"]["otc_compare"]["eligible_candidates"])

    def test_urgent_marker_survives_invalid_metadata(self):
        import profile_followup
        cv = dict(chief_complaint="sample", onset_relation="brand_new", course_change="new_onset",
                  new_red_flags=True)
        data = dict(subject="self", as_of_date="2026-04-02", chronic_meds=["oops"], current_visit=cv)
        self.assertEqual(profile_followup.evaluate_profile(data)["state"], "urgent_action")
        for case in (dict(consult=dict(safety="urgent")),
                     dict(consult=_consult(safety="urgent", revision="bad")),
                     dict(consult={}, profile=data),
                     dict(consult={}, facts=[_fact("HIDE_URG", danger=True)])):
            out = join(**case)
            self.assertEqual(out["state"], "urgent_action")
            self.assertFalse(out["checks"])
            self.assertNotIn("HIDE_", json.dumps(out))
        with self.assertRaises(ValueError):
            join(consult={"safety": "clear"})

    def test_unknown_markers_consistent(self):
        for marker in ("?", "未提供", "不清楚", "未核实", "待核实", "不明", "不确定", "不知道", "x1", "未确认", "未提供。", "  未核实！ ", " UNKNOWN."):
            with self.subTest(marker=marker):
                import profile_followup
                for module in (triage_dx, profile_followup, lab_panel, clinical):
                    self.assertTrue(module._unknown_text(marker))
                    self.assertFalse(module._unknown_text("否"))
                data = pair()
                for report in data["reports"]:
                    report["method"] = marker
                self.assertEqual(join(lab_panel=data)["state"], "hold")
                self.assertEqual(join(lab_panel=pair(ref_range=marker))["state"], "hold")
                profile = dict(subject="self", as_of_date="2026-04-02", chronic_meds=[
                    dict(id="M1", label=marker, source="user", validity="current",
                         recorded_date="2026-04-01", verification_tag="user_confirmed")])
                self.assertEqual(join(profile=profile)["state"], "hold")
                side = _ocr_side(ing=marker)
                ocr = dict(market="CN", purchase_market="CN", label_source="local_current_label",
                           is_kit_aggregate=False, ocr_extracted=side, label_reference=side)
                result = join(otc_compare=otc(), ocr_verify=ocr)
                self.assertEqual(result["state"], "hold")
                self.assertEqual(result["checks"]["otc_compare"]["eligible_candidates"], [])

    def test_live_argument_wiring_no_network(self):
        from unittest.mock import patch
        import run_v15_suite as suite
        commands = []
        def fake(name, cmd, **options):
            commands.append(cmd)
            return dict(name=name, status="fail" if name == "verify_labels_live" else "pass")
        with patch.object(suite, "_run_cmd", side_effect=fake), patch.object(sys, "argv", ["runner", "--live"]), patch("builtins.print"):
            self.assertEqual(suite.main(), 1)
        for filename in ("verify_products_v13.py", "verify_labels.py"):
            invocation, = [cmd for cmd in commands if "bench/" + filename in cmd and "--offline-only" not in cmd]
            self.assertIn("--live", invocation)

    def test_lab_privacy_matches_consult(self):
        for safety in ("clear", "urgent"):
            p = pair()
            p["consult"]["privacy"] = dict(show_in_chat=False, save_requested=False, save_succeeded=False)
            p["consult"]["safety"] = safety
            p["reports"][0]["id"] = "PRIVATE_LAB"
            out = join(lab_panel=p)
            self.assertTrue(out["privacy_directive"]["suppress_chat_echo"])
            self.assertNotIn("PRIVATE_LAB", str(out))
            self.assertNotIn("PRIVATE_LAB", str(lab_panel.compare_reports(p)))

    def test_invalid_lab_cannot_support_later_calculation(self):
        for fields in (dict(raw_value="?"), dict(unit="kg"), dict(ocr_uncertain=True), {}):
            with self.subTest(fields=fields):
                p = pair(**fields)
                p["reports"] = p["reports"][:1]
                out = join(lab_panel=p, claims=[dict(id="C", kind="exposure_calc", depends_on=["LAB_A"])],
                           exposure=dict(events=[dict(event=1, ago=120, state="taken", mg="500", units="1")]))
                self.assertEqual(bool(out["preserved_claims"]), not fields)
                if fields:
                    self.assertEqual(out["state"], "hold")
                    self.assertIsNone(out["checks"]["exposure"]["known_mg"])
                else:
                    self.assertEqual(out["checks"]["exposure"]["known_mg"], "500")

    def test_urgent_scan_before_count_checks(self):
        for key in ("reports", "items"):
            data = pair()
            if key == "reports":
                data["reports"] = [{}] * 16 + [dict(critical_notification="active")]
            else:
                data["reports"][0]["items"] = [{}] * 40 + [dict(abnormal_flag="critical_low")]
            self.assertEqual(lab_panel.compare_reports(data)["state"], "urgent_action")
            self.assertEqual(join(lab_panel=data)["state"], "urgent_action")

    def test_candidate_archive_and_return_status(self):
        import install
        import run_v15_suite as suite
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            archive = base / "candidate.zip"
            target = base / "muse-health"
            install.pack(archive)
            self.assertEqual(suite._install_candidate(archive, target), install.digest(archive.read_bytes()))
            install.verify(target)
            damaged = base / "damaged.zip"
            with zipfile.ZipFile(archive) as source, zipfile.ZipFile(damaged, "x") as out:
                for name in source.namelist():
                    data = source.read(name)
                    out.writestr(name, data + b"#" if name.endswith("clinical.py") else data)
            with self.assertRaises(ValueError):
                suite._install_candidate(damaged, base / "reject")
            self.assertFalse((base / "reject").exists())
            with zipfile.ZipFile(damaged, "a") as out:
                out.writestr("../outside", b"unexpected")
            with self.assertRaises(ValueError):
                suite._install_candidate(damaged, base / "reject")
            self.assertFalse((base / "outside").exists())
        self.assertFalse(suite._requested_checks_passed([[dict(status="pass")], [dict(status="fail")]]))


if __name__ == "__main__":
    unittest.main()
