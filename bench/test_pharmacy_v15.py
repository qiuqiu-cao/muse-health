"""Comprehensive 15.2 pharmacy, OCR-vs-label verification, workfit & OTC selection tests."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "integrations")]
import clinical as cl  # noqa: E402


def _side(title="布洛芬混悬液", code="国药准字H00000001", release="普通",
          salt="布洛芬", ing="布洛芬", value="100", unit="mg", per="5", basis="mL"):
    return dict(
        title=title, approval_code=code, release=release,
        salt_or_basis=salt, ingredient=ing, value=value, unit=unit, per=per, basis=basis,
    )


class TestPharmacyV15(unittest.TestCase):
    def test_expanded_ingredients_pairs_and_workfit_integrity(self):
        self.assertGreaterEqual(len(cl.NAMES), 115)
        self.assertGreaterEqual(len(cl.INDEX), 220)
        self.assertGreaterEqual(len(cl.WORK_PROFILES), 45)
        self.assertEqual(len(cl.INDEX), len(cl.PAIRS))
        # High-risk newly added interactions MUST be detected symmetrically
        for a, b in (
            ("硝酸甘油", "西地那非"),
            ("秋水仙碱", "克拉霉素"),
            ("别嘌醇", "硫唑嘌呤"),
            ("螺内酯", "赖诺普利"),
            ("碳酸锂", "布洛芬"),
            ("地高辛", "地尔硫䓬"),
            ("多潘立酮", "左氧氟沙星"),
            ("蒙脱石散", "左甲状腺素"),
            ("氨氯地平", "辛伐他汀"),
        ):
            r = cl.rx(dict(current=[[a]], planned=[[b]]))
            self.assertEqual(len(r["flagged"]), 1, (a, b))
            self.assertTrue(r["flagged"][0]["link"].startswith("https://"))

    def test_ocr_verify_all_eight_positive_and_negative_error_classes(self):
        # Positive exact match
        ok = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=False, pediatric_liquid=False,
            ocr_extracted=_side("对乙酰氨基酚片", "国药准字H00000002", "普通", "对乙酰氨基酚", "对乙酰氨基酚", "500", "mg", "1", "片"),
            label_reference=_side("对乙酰氨基酚片", "国药准字H00000002", "普通", "对乙酰氨基酚", "对乙酰氨基酚", "500", "mg", "1", "片"),
        ))
        self.assertEqual(ok["state"], "verified_match")
        self.assertFalse(ok["dose_extrapolation_blocked"])

        # 1. Missing decimal point (0.5 g misread as 5 g -> 10x error!)
        dec_err = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=False,
            ocr_extracted=_side("对乙酰氨基酚片", "国药准字H00000002", "普通", "对乙酰氨基酚", "对乙酰氨基酚", "5", "g", "1", "片"),
            label_reference=_side("对乙酰氨基酚片", "国药准字H00000002", "普通", "对乙酰氨基酚", "对乙酰氨基酚", "0.5", "g", "1", "片"),
        ))
        self.assertEqual(dec_err["state"], "blocked_mismatch")
        self.assertIn("decimal_point_discrepancy", dec_err["issues"])
        self.assertTrue(dec_err["dose_extrapolation_blocked"])

        # 2. Same name, different concentration (100 mg/5 mL vs 200 mg/5 mL)
        conc_err = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=False, pediatric_liquid=True,
            ocr_extracted=_side(value="100", per="5"),
            label_reference=_side(value="200", per="5"),
        ))
        self.assertEqual(conc_err["state"], "blocked_mismatch")
        self.assertIn("concentration_mismatch", conc_err["issues"])

        # 3. Salt / basis mismatch (双氯芬酸钠 vs 双氯芬酸钾)
        salt_err = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=False,
            ocr_extracted=_side("双氯芬酸片", "国药准字H00000003", "普通", "双氯芬酸钠", "双氯芬酸", "50", "mg", "1", "片"),
            label_reference=_side("双氯芬酸片", "国药准字H00000003", "普通", "双氯芬酸钾", "双氯芬酸", "50", "mg", "1", "片"),
        ))
        self.assertIn("salt_or_basis_mismatch", salt_err["issues"])

        # 4. Per-tablet vs per-sachet
        basis_err = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=False,
            ocr_extracted=_side("感冒灵", "国药准字Z00000001", "普通", "对乙酰氨基酚", "对乙酰氨基酚", "200", "mg", "1", "片"),
            label_reference=_side("感冒灵", "国药准字Z00000001", "普通", "对乙酰氨基酚", "对乙酰氨基酚", "200", "mg", "1", "袋"),
        ))
        self.assertIn("unit_basis_mismatch", basis_err["issues"])

        # 5. Per-mL vs per-5mL equal ratio pediatric liquid -> verify_units (blocks silent auto-dose!)
        liq_denom = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=False, pediatric_liquid=True,
            ocr_extracted=_side(value="20", unit="mg", per="1", basis="mL"),
            label_reference=_side(value="100", unit="mg", per="5", basis="mL"),
        ))
        self.assertEqual(liq_denom["state"], "verify_units")
        self.assertTrue(liq_denom["dose_extrapolation_blocked"])

        # 6. Extended release vs immediate release
        rel_err = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=False,
            ocr_extracted=_side("布洛芬", "国药准字H00000004", "缓释", "布洛芬", "布洛芬", "300", "mg", "1", "粒"),
            label_reference=_side("布洛芬", "国药准字H00000004", "普通", "布洛芬", "布洛芬", "300", "mg", "1", "粒"),
        ))
        self.assertIn("release_form_mismatch", rel_err["issues"])

        # 7. Unsplit day/night kit
        kit_err = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=True,
            ocr_extracted=_side("日夜感冒片", "国药准字H00000005", "普通", "对乙酰氨基酚", "对乙酰氨基酚", "500", "mg", "1", "片"),
            label_reference=_side("日夜感冒片", "国药准字H00000005", "普通", "对乙酰氨基酚", "对乙酰氨基酚", "500", "mg", "1", "片"),
        ))
        self.assertIn("kit_subitem_must_be_split", kit_err["issues"])

        # 8. Foreign market / formulary / historical notice / search snippet substitution rejected
        for bad_src in ("other_market_label", "historical_notice", "formulary_index", "search_snippet"):
            sub_err = cl.ocr_verify(dict(
                market="US" if bad_src == "other_market_label" else "CN",
                purchase_market="CN", label_source=bad_src, is_kit_aggregate=False,
                ocr_extracted=_side(), label_reference=_side(),
            ))
            self.assertEqual(sub_err["state"], "blocked_mismatch", bad_src)
            self.assertIn("non_local_or_non_label_source_rejected", sub_err["issues"], bad_src)

    def test_compare_otc_necessity_safety_filter_and_no_forced_ranking(self):
        # 1. Necessity gate: medication_needed="no" refuses buying advice
        no_med = cl.compare_otc(dict(
            safety="clear", medication_needed="no", symptom="轻微疲倦",
            candidates=["fexofenadine"], current_meds=[], tasks=["deep_focus"],
        ))
        self.assertEqual(no_med["state"], "no_medication_needed")
        self.assertEqual(no_med["eligible_candidates"], [])

        # 2. High-intensity worker with driving + meeting + first_dose:
        #    chlorpheniramine (high_sedation) & cetirizine (variable_sedation on driving+first_dose) excluded;
        #    fexofenadine & loratadine eligible with all 9 axes, NO forced ranking, NO zero-drowsiness guarantee!
        cmp_ok = cl.compare_otc(dict(
            safety="clear", medication_needed="yes", symptom="过敏性鼻炎",
            allergies=[], contraindications=[], age_group="adult", pregnancy_status="no",
            candidates=["chlorpheniramine", "cetirizine", "fexofenadine", "loratadine"],
            current_meds=[], tasks=["meeting_or_speech", "driving"],
            first_dose=True, sleep_deprived=False, demands_zero_drowsiness_guarantee=True,
        ))
        self.assertEqual(cmp_ok["state"], "compare_eligible_only")
        elig_names = [x["ingredient"] for x in cmp_ok["eligible_candidates"]]
        excl_map = {x["ingredient"]: x["reasons"] for x in cmp_ok["excluded_candidates"]}
        self.assertEqual(elig_names, ["fexofenadine", "loratadine"])
        self.assertIn("high_sedation_task_conflict", excl_map["chlorpheniramine"])
        self.assertIn("variable_sedation_high_risk_task", excl_map["cetirizine"])
        self.assertTrue(cmp_ok["forced_ranking_refused"])
        self.assertFalse(cmp_ok["zero_drowsiness_guaranteed"])
        self.assertTrue(cmp_ok["brand_bias_avoided"])
        for row in cmp_ok["eligible_candidates"]:
            for axis in ("symptom_efficacy", "comparable_population", "onset", "duration",
                         "alertness", "driving", "next_day", "adherence", "cost_note"):
                self.assertIn(axis, row["axes"])

        # 3. Uncovered interaction pair MUST NOT be misclassified as safe, and chronic_rx_stop_requested=True MUST hold!
        unc_pair = cl.compare_otc(dict(
            safety="clear", medication_needed="yes", symptom="发热",
            candidates=["acetaminophen"], current_meds=["x1"],
            tasks=["deep_focus"],
        ))
        self.assertEqual(unc_pair["state"], "hold_no_safe_otc_candidate")
        self.assertEqual(unc_pair["eligible_candidates"], [])
        self.assertIn("interaction_uncovered_requires_label_check", unc_pair["excluded_candidates"][0]["reasons"])

        rx_stop = cl.compare_otc(dict(
            safety="clear", medication_needed="yes", symptom="发热",
            candidates=["acetaminophen"], current_meds=[],
            tasks=["deep_focus"], chronic_rx_stop_requested=True,
        ))
        self.assertEqual(rx_stop["state"], "hold_chronic_rx_stop_refused")
        self.assertEqual(rx_stop["eligible_candidates"], [])
        self.assertTrue(any("严禁自行停用" in w for w in rx_stop["warnings"]))

    def test_round1_audit_otc_safety_exclusions_and_ocr_completeness(self):
        # P0-4a: ephedra & Rx drugs (colchicine/amoxicillin/metformin) MUST NEVER pass compare_otc
        rx_out = cl.compare_otc(dict(
            safety="clear", medication_needed="yes", symptom="鼻塞",
            allergies=[], contraindications=[], age_group="adult", pregnancy_status="no",
            candidates=["ephedra", "colchicine", "amoxicillin", "fexofenadine"],
            current_meds=[], tasks=["deep_focus"],
        ))
        self.assertEqual(rx_out["eligible_candidates"], [])  # isolated congestion gives no allergy indication
        ex_map = {x["ingredient"]: x["reasons"] for x in rx_out["excluded_candidates"]}
        self.assertIn("indication_unverified", ex_map["fexofenadine"])
        self.assertIn("banned_or_prescription_only_not_otc", ex_map["ephedra"])
        self.assertIn("banned_or_prescription_only_not_otc", ex_map["colchicine"])
        self.assertIn("banned_or_prescription_only_not_otc", ex_map["amoxicillin"])

        # P0-4b: ALL oral NSAIDs (naproxen, diclofenac, celecoxib) excluded on renal/gi_ulcer/pregnancy/asthma,
        # AND unmapped free-text contraindication fails closed!
        nsaid_out = cl.compare_otc(dict(
            safety="clear", medication_needed="yes", symptom="头痛",
            allergies=[], age_group="adult", pregnancy_status="no",
            candidates=["naproxen", "diclofenac", "acetaminophen"],
            current_meds=[], tasks=["deep_focus"], contraindications=["gi_ulcer"],
        ))
        self.assertEqual([x["ingredient"] for x in nsaid_out["eligible_candidates"]], ["acetaminophen"])
        ex_ns = {x["ingredient"]: x["reasons"] for x in nsaid_out["excluded_candidates"]}
        self.assertIn("contraindication_match", ex_ns["naproxen"])
        self.assertIn("contraindication_match", ex_ns["diclofenac"])

        unmapped_out = cl.compare_otc(dict(
            safety="clear", medication_needed="yes", symptom="头痛",
            candidates=["acetaminophen"], current_meds=[], tasks=["deep_focus"],
            contraindications=["rare_metabolic_contraindication"],
        ))
        self.assertEqual(unmapped_out["state"], "hold_no_safe_otc_candidate")
        self.assertIn("unmapped_contraindication_requires_label_check", unmapped_out["excluded_candidates"][0]["reasons"])

        # P0-4c & Round-2 P2-3: stimulant excluded on sleep flags; phenylephrine excluded on uncontrolled_hypertension
        stim_out = cl.compare_otc(dict(
            safety="clear", medication_needed="yes", symptom="鼻塞",
            candidates=["pseudoephedrine", "caffeine"],
            current_meds=[], tasks=["sleep_protection"], sleep_deprived=True,
        ))
        self.assertEqual(stim_out["state"], "hold_no_safe_otc_candidate")
        for row in stim_out["excluded_candidates"]:
            self.assertIn("stimulant_sleep_protection_conflict", row["reasons"])

        htn_out = cl.compare_otc(dict(
            safety="clear", medication_needed="yes", symptom="鼻塞",
            candidates=["phenylephrine", "pseudoephedrine"],
            current_meds=[], tasks=["deep_focus"], contraindications=["uncontrolled_hypertension"],
        ))
        self.assertEqual(htn_out["state"], "hold_no_safe_otc_candidate")
        for row in htn_out["excluded_candidates"]:
            self.assertIn("contraindication_match", row["reasons"])

        # Round-2 Nit-2: ocr_verify missing strength fields format cleanly as '?' (not 'NoneNone/NoneNone')
        o_none = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=False, pediatric_liquid=False,
            ocr_extracted=dict(title="测试药", approval_code="国药准字H0001", release="普通",
                               salt_or_basis="布洛芬", ingredient="布洛芬",
                               value=None, unit=None, per=None, basis=None),
            label_reference=dict(title="测试药", approval_code="国药准字H0001", release="普通",
                                 salt_or_basis="布洛芬", ingredient="布洛芬",
                                 value="200", unit="mg", per="1", basis="片"),
        ))
        self.assertEqual(o_none["side_by_side"]["ocr"]["strength"], "?")

        # P0-4d: string passed for contraindications / allergies MUST raise ValueError (never char-iterate)
        with self.assertRaises(ValueError):
            cl.compare_otc(dict(
                safety="clear", medication_needed="yes", symptom="发热",
                candidates=["ibuprofen"], current_meds=[], tasks=["deep_focus"],
                contraindications="renal_impairment",
            ))

        # P2-1: ocr_verify checks route/form/holder/title, runs pairwise checks even when title=None, and emits minimal_questions
        o_miss_title = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=False, pediatric_liquid=False,
            ocr_extracted=dict(title=None, approval_code="国药准字H0001", release="缓释",
                               salt_or_basis="对乙酰氨基酚", ingredient="对乙酰氨基酚",
                               value="5", unit="g", per="1", basis="片"),
            label_reference=dict(title="对乙酰氨基酚片", approval_code="国药准字H0001", release="普通",
                                 salt_or_basis="对乙酰氨基酚", ingredient="对乙酰氨基酚",
                                 value="0.5", unit="g", per="1", basis="片"),
        ))
        self.assertEqual(o_miss_title["state"], "blocked_mismatch")
        self.assertIn("decimal_point_discrepancy", o_miss_title["issues"])
        self.assertIn("release_form_mismatch", o_miss_title["issues"])
        self.assertTrue(len(o_miss_title["minimal_questions"]) >= 2)

        o_route = cl.ocr_verify(dict(
            market="CN", purchase_market="CN", label_source="local_current_label",
            is_kit_aggregate=False, pediatric_liquid=False,
            ocr_extracted=dict(title="测试药A", holder="甲厂", form="凝胶", route="外用",
                               approval_code="国药准字H0002", release="普通",
                               salt_or_basis="布洛芬", ingredient="ibuprofen",
                               value="200", unit="mg", per="1", basis="片"),
            label_reference=dict(title="测试药B", holder="乙厂", form="片剂", route="口服",
                                 approval_code="国药准字H0002", release="普通",
                                 salt_or_basis="布洛芬", ingredient="ibuprofen",
                                 value="200", unit="mg", per="1", basis="片"),
        ))
        self.assertEqual(o_route["state"], "blocked_mismatch")
        for issue in ("route_mismatch", "form_mismatch", "title_mismatch", "holder_mismatch"):
            self.assertIn(issue, o_route["issues"])
        self.assertTrue(len(o_route["minimal_questions"]) >= 2)

    def test_cli_ocr_verify_and_compare_otc_and_reject_nan(self):
        cat = json.loads(subprocess.check_output(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "integrations" / "clinical.py"), "catalog"]
        ))["record"]
        for mode in ("ocr_verify", "compare_otc"):
            p = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "integrations" / "clinical.py"), mode],
                input=json.dumps(cat["schemas"][mode]).encode(), capture_output=True, check=True,
            )
            self.assertEqual(json.loads(p.stdout)["mode"], mode)
        p_nan = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "integrations" / "clinical.py"), "lr"],
            input=b'{"pre":[NaN,0.5],"ratio":["1","2"]}', capture_output=True,
        )
        self.assertEqual(p_nan.returncode, 2)


if __name__ == "__main__":
    unittest.main()
