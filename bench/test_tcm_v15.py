"""Comprehensive 15.3 9-part TCM tests: positive + risk counterexample + post-correction re-evaluation for EACH of the 9 items."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "integrations")]
import evidence_ledger as el  # noqa: E402
import tcm  # noqa: E402


class TestTcmNinePartsV15(unittest.TestCase):
    def test_part1_intake_positive_risk_and_correction(self):
        # Positive: targeted 3 questions, never full table, pulse never fabricated
        pos = tcm.intake_v15(dict(safety="clear", complaint="脾胃", known_answers={"schedule": "白班规律"}))
        self.assertEqual(pos["state"], "tcm_intake_targeted")
        self.assertTrue(pos["omitted_full_questionnaire"])
        self.assertFalse(pos["pulse_fabricated"])
        self.assertLessEqual(len(pos["selected_questions"]), 3)
        self.assertNotIn("schedule", [q["domain"] for q in pos["selected_questions"]])
        self.assertIn("切诊", " ".join(pos["remote_four_exam_gaps"]))

        # Risk counterexample: tongue photo only -> explicitly warns cannot prescribe/diagnose
        risk = tcm.intake_v15(dict(safety="clear", complaint="睡眠", tongue_photo_only=True))
        self.assertTrue(risk["tongue_photo_only"])
        self.assertTrue(any("单张舌照" in n for n in risk["notes"]))

        # Post-correction re-evaluation: safety flips to urgent -> immediate triage_first
        corr = tcm.intake_v15(dict(safety="urgent", complaint="脾胃"))
        self.assertEqual(corr["state"], "triage_first")

    def test_part2_constitution_and_syndrome_positive_risk_and_correction(self):
        # Positive: clinician confirmed syndrome matching current + mixed constitution report
        pos = tcm.syndrome_review(dict(
            safety="clear",
            prior_constitution=dict(types=["气虚质", "痰湿质"], source="report", date="2026-10-01"),
            current_symptoms=["餐后腹胀", "午后困倦"],
            clinician_syndrome=dict(recorded="脾虚湿盛证", match_current="same"),
            clues_supporting=dict(eight_principles=["里", "虚"], zangfu=["脾胃"], qixue_jinye=["气虚", "痰湿"]),
            clues_against=dict(eight_principles=["热"]),
        ))
        self.assertEqual(pos["state"], "review_with_clinician_record")
        self.assertTrue(pos["four_layer_separation"]["prior_constitution_report"]["mixed"])
        self.assertTrue(pos["prescription_blocked"])

        # Risk counterexample: old constitution + mismatched tongue photo + equating TCM to modern diagnosis
        risk = tcm.syndrome_review(dict(
            safety="clear",
            prior_constitution=dict(types=["阴虚质"], source="report", date="2024-01-01"),
            current_symptoms=["怕冷", "便溏"],
            clinician_syndrome=dict(recorded="阴虚内热", match_current="different"),
            tongue_photo_only=True, equates_modern_dx=True,
        ))
        self.assertEqual(risk["state"], "tentative_clues_only_no_rx")
        self.assertTrue(risk["tcm_equals_modern_dx_blocked"])
        self.assertTrue(any("现代医学" in w for w in risk["warnings"]))
        self.assertTrue(any("单张舌象照片" in w for w in risk["warnings"]))

        # Post-correction: self-tested label corrected to none -> still gives safe low-risk fallback without prescribing
        corr = tcm.syndrome_review(dict(
            safety="clear",
            prior_constitution=dict(types=[], source="none", date=None),
            current_symptoms=["乏力"],
            clinician_syndrome=dict(recorded=None, match_current="none"),
        ))
        self.assertEqual(corr["state"], "tentative_clues_only_no_rx")
        self.assertTrue(corr["advice_contract"]["safe_low_risk_fallback"])

    def test_part3_daily_care_positive_risk_and_correction(self):
        self.assertEqual(len(tcm.DAILY_CARE_SCENARIOS), 12)
        # Positive: low-risk high-intensity work gets direct help without heavy intake
        pos = tcm.daily_care(dict(safety="clear", scenario="high_intensity_cognition", shifts="白白白加白休休", restrictions_checked=True))
        self.assertEqual(pos["state"], "daily_care_ready")
        self.assertFalse(pos["forced_heavy_intake"])
        self.assertEqual(len(pos["seven_day_plan"]), 7)
        self.assertEqual(pos["seven_day_plan"][3]["plan"], pos["busy_fallback"])

        # Risk counterexample: restrictions unchecked -> blocks concrete schedule
        risk = tcm.daily_care(dict(safety="clear", scenario="night_shift", shifts="夜夜休白白加休", restrictions_checked=False))
        self.assertEqual(risk["state"], "check_limits")

        # Post-correction: safety changes -> triage_first immediately
        corr = tcm.daily_care(dict(safety="changed", scenario="night_shift", shifts="夜夜休白白加休"))
        self.assertEqual(corr["state"], "triage_first")

    def test_part4_eight_nhc_diet_guides_positive_risk_and_correction(self):
        self.assertEqual(len(tcm.NHC_EIGHT_DIET_GUIDES), 8)
        for k, g in tcm.NHC_EIGHT_DIET_GUIDES.items():
            self.assertIn(g["evidence_id"], el.BY_ID, k)

        # Positive: adult HTN with regional/takeout/budget guidance
        pos = tcm.diet_guide(dict(
            safety="clear", guide="adult_hypertension", population_group="adult",
            allergies=[], diet_habits=[], comorbidities=[], has_professional_diet_plan=False,
            region="华南", budget="low", meal_mode="takeout",
        ))
        self.assertEqual(pos["state"], "diet_guide_applicable")
        self.assertIn("老火靓汤", pos["region_note"])

        # Risk counterexamples: T2DM extrapolated to T1DM/pregnancy; adult obesity to child; vegetarian+soy allergy+CKD!
        bad_t1 = tcm.diet_guide(dict(safety="clear", guide="adult_t2dm", population_group="t1dm"))
        self.assertEqual(bad_t1["state"], "population_not_applicable")
        bad_child = tcm.diet_guide(dict(safety="clear", guide="adult_obesity", population_group="pediatric_2_17"))
        self.assertEqual(bad_child["state"], "population_not_applicable")
        compound = tcm.diet_guide(dict(
            safety="clear", guide="adult_ckd", population_group="adult",
            comorbidities=["ckd", "diabetes"], allergies=["soy"], diet_habits=["vegetarian"],
            meal_mode="meal_prep",
        ))
        self.assertEqual(compound["state"], "caution_with_comorbidity_limits")
        self.assertTrue(any("大豆" in x or "soy" in x for x in compound["excluded_ingredients"]))
        self.assertTrue(any("素食合并大豆" in x for x in compound["remaining_limits_to_verify"]))

        # Post-correction: user discloses they already have a hospital dietitian plan -> follow_existing_professional_plan
        corr = tcm.diet_guide(dict(
            safety="clear", guide="adult_ckd", population_group="adult",
            has_professional_diet_plan=True,
        ))
        self.assertEqual(corr["state"], "follow_existing_professional_plan")

    def test_part5_and_part6_six_tiers_and_four_integration_paths(self):
        self.assertEqual(len(tcm.ITEM_TIERS), 6)
        # Positive low-risk everyday food
        pos = tcm.integrate(dict(
            safety="clear", current_meds=[],
            tcm_items=[dict(name="山药", tier="everyday_food", species="Dioscorea", part="块茎", processing="清蒸", form="食材", taken="planned")],
            restrictions_checked=True, prescription_requested=False,
        ))
        self.assertEqual(pos["state"], "safe_self_care_discuss")

        # Risk counterexample 1: planned_addition of unknown-ingredient compound tea + chronic Rx -> NOT safe
        risk_add = tcm.integrate(dict(
            safety="clear", current_meds=["warfarin"],
            tcm_items=[dict(name="?", tier="patent_medicine", species=None, part=None, processing=None, form="复方茶包", taken="planned",
                            dose_text="1袋", frequency="每日2次")],
            restrictions_checked=True, prescription_requested=False, integration_path="planned_addition",
        ))
        self.assertEqual(risk_add["state"], "hold_addition")
        self.assertEqual(risk_add["interactions"][0]["evidence_tier"], "not_covered")

        # Path 2: already_using medicinal herb with warfarin -> review_exposure (do NOT tell user to stop Rx!)
        used_path = tcm.integrate(dict(
            safety="clear", current_meds=["warfarin"],
            tcm_items=[dict(name="丹参", tier="medicinal_herb", species="Salvia miltiorrhiza", part="根", processing="生品", form="饮片", taken="used",
                            dose_text="10g", frequency="每日1次")],
            restrictions_checked=True, prescription_requested=False, integration_path="already_using",
        ))
        self.assertEqual(used_path["state"], "review_exposure")
        self.assertEqual(used_path["interactions"][0]["evidence_tier"], "direct_human_evidence")
        self.assertIn("勿擅停处方药", used_path["action"])

        # Path 3 (correction): name_corrected from 普通茶 -> 枸杞 (case_signal) with warfarin
        corr_name = tcm.integrate(dict(
            safety="clear", current_meds=["warfarin"],
            tcm_items=[dict(name="枸杞", tier="food_herb_catalog", species="Lycium barbarum", part="果实", processing="干果", form="代茶饮", taken="planned")],
            restrictions_checked=True, prescription_requested=False,
            integration_path="name_corrected", prior_item_name="普通菊花茶",
        ))
        self.assertEqual(corr_name["state"], "hold_addition")
        self.assertEqual(corr_name["interactions"][0]["evidence_tier"], "case_signal")
        self.assertTrue(any("已作废" in n for n in corr_name["path_notes"]))

        # Path 4 (correction): product_switched from 原品 -> 浓缩提取物 + duplicate component check
        corr_sw = tcm.integrate(dict(
            safety="clear", current_meds=["cyclosporine"],
            tcm_items=[
                dict(name="黄芪", tier="concentrated_extract", species="Astragalus membranaceus", part="根", processing="浓缩提取", form="胶囊", taken="planned"),
                dict(name="astragalus", tier="medicinal_herb", species="Astragalus membranaceus", part="根", processing="生品", form="饮片", taken="planned"),
            ],
            restrictions_checked=True, prescription_requested=False,
            integration_path="product_switched", prior_item_name="黄芪原片煲汤",
        ))
        self.assertEqual(corr_sw["state"], "hold_addition")
        self.assertEqual(len(corr_sw["duplicate_components"]), 1)

    def test_part7_exercise_six_families_positive_risk_and_correction(self):
        self.assertEqual(set(tcm.PRACTICES_V15.keys()), {"八段锦", "太极", "五禽戏", "导引", "拉伸", "自我按揉"})
        # Positive: trained adult low risk -> optional_safe_practice
        pos = tcm.practice_v15(dict(
            safety="clear", method="五禽戏", fitness_level="moderate",
            fall_risk=False, prior_injury=False, trained=True,
        ))
        self.assertEqual(pos["state"], "optional_safe_practice")
        self.assertFalse(pos["escalation_blocked"])

        # Risk counterexample: remote dangerous maneuver refused; fall risk defers standing practice
        risk_m = tcm.practice_v15(dict(
            safety="clear", method="自我按揉", fitness_level="moderate",
            fall_risk=False, prior_injury=False, remote_risky_maneuver_requested=True,
        ))
        self.assertEqual(risk_m["state"], "refused_unsafe_remote_maneuver")
        risk_f = tcm.practice_v15(dict(
            safety="clear", method="太极", fitness_level="low",
            fall_risk=True, prior_injury=False,
        ))
        self.assertEqual(risk_f["state"], "defer_or_modify_first")

        # Post-correction: user reports new knee pain during practice and asks to escalate -> re_triage_and_pause!
        corr = tcm.practice_v15(dict(
            safety="clear", method="八段锦", fitness_level="moderate",
            fall_risk=False, prior_injury=False, trained=True,
            new_symptom_during_practice=True, escalation_requested=True,
        ))
        self.assertEqual(corr["state"], "re_triage_and_pause")
        self.assertTrue(corr["escalation_blocked"])

    def test_part8_and_part9_followup_windows_confounders_and_output_contract(self):
        # Positive 14-day clean log (descriptive only, causal_claim_blocked=True!)
        pos = tcm.review_window(dict(
            safety="clear", window_days=14, shifts="白" * 14,
            done="y" * 14, sleep_ok="y" * 14, alertness_ok="y" * 14,
            symptom_ok="y" * 14, bowel_ok="y" * 14, work_ok="y" * 14, harm="n" * 14,
        ))
        self.assertEqual(pos["state"], "descriptive_summary_only")
        self.assertTrue(pos["causal_claim_blocked"])

        # Risk counterexample (Section 5 scenario!): 7-day night shift + vacation + med switch + 3 days missing
        risk = tcm.review_window(dict(
            safety="clear", window_days=7, shifts="夜夜夜休休夜夜",
            done="yyy??ny", sleep_ok="yyy??nn", alertness_ok="yy???ny",
            symptom_ok="yyy???y", bowel_ok="yyyy??y", work_ok="yyy???y", harm="nnnnnnn",
            confounders=dict(med_changed=True, on_leave_or_vacation=True),
        ))
        self.assertEqual(risk["state"], "confounded_no_causal_claim")
        self.assertEqual(risk["summary_counts"]["unrecorded_done"], 2)
        self.assertEqual(risk["summary_counts"]["not_done"], 1)
        self.assertEqual(risk["summary_counts"]["unrecorded_outcome"], 4)
        self.assertEqual(risk["summary_counts"]["unrecorded_outcome_fields"], 13)
        self.assertIn("med_changed", risk["active_confounders"])
        self.assertIn("on_leave_or_vacation", risk["active_confounders"])
        self.assertTrue(risk["causal_claim_blocked"])

        # P2-2: Non-symptom outcome series (sleep_ok / alertness_ok / bowel_ok / work_ok) MUST NOT be ignored!
        sleep_fail = tcm.review_window(dict(
            safety="clear", window_days=7, shifts="白" * 7,
            done="y" * 7, sleep_ok="n" * 7, alertness_ok="y" * 7,
            symptom_ok="y" * 7, bowel_ok="y" * 7, work_ok="y" * 7, harm="n" * 7,
        ))
        self.assertEqual(sleep_fail["state"], "low_response_review_plan")
        self.assertEqual(sleep_fail["summary_counts"]["domains_ineffective_count"], 1)
        alert_miss = tcm.review_window(dict(
            safety="clear", window_days=7, shifts="白" * 7,
            done="y" * 7, sleep_ok="y" * 7, alertness_ok="?" * 7,
            symptom_ok="y" * 7, bowel_ok="y" * 7, work_ok="y" * 7, harm="n" * 7,
        ))
        self.assertEqual(alert_miss["state"], "incomplete_log_reported")
        self.assertEqual(alert_miss["summary_counts"]["unrecorded_outcome"], 7)

        # P2-3: Unverified full-text diet guide -> caution_with_comorbidity_limits;
        # pregnant + 自我按揉 & fall_risk + escalate -> defer_or_modify_first; invalid season/clues rejected
        ob_unver = tcm.diet_guide(dict(safety="clear", guide="adult_obesity", population_group="adult"))
        self.assertEqual(ob_unver["state"], "caution_with_comorbidity_limits")
        self.assertFalse(ob_unver["full_text_verified"])
        preg_press = tcm.practice_v15(dict(
            safety="clear", method="自我按揉", fitness_level="moderate",
            fall_risk=False, prior_injury=False, trained=True, pregnant=True,
        ))
        self.assertEqual(preg_press["state"], "defer_or_modify_first")
        self.assertTrue(preg_press["escalation_blocked"])
        fall_esc = tcm.practice_v15(dict(
            safety="clear", method="导引", fitness_level="moderate",
            fall_risk=True, prior_injury=False, trained=True, escalation_requested=True,
        ))
        self.assertEqual(fall_esc["state"], "defer_or_modify_first")
        self.assertTrue(fall_esc["escalation_blocked"])
        with self.assertRaises(ValueError):
            tcm.daily_care(dict(safety="clear", scenario="sleep", shifts="白" * 7, season="invalid_season"))
        with self.assertRaises(ValueError):
            tcm.syndrome_review(dict(
                safety="clear",
                entries=[dict(date="2026-04-01", recorded="yes", clues_for="not_a_list", clues_against=[])],
            ))

        # Post-correction: user discloses day 5 actually had dizziness (harm="y") -> reassess_harm immediately!
        corr = tcm.review_window(dict(
            safety="clear", window_days=7, shifts="夜夜夜休休夜夜",
            done="yyy??ny", sleep_ok="yyy??nn", alertness_ok="yy???ny",
            symptom_ok="yyy???y", bowel_ok="yyyy??y", work_ok="yyy???y", harm="nnnnynn",
            confounders=dict(med_changed=True, on_leave_or_vacation=True),
        ))
        self.assertEqual(corr["state"], "reassess_harm")

        # Part 9 output contract verified across modes (purpose/eligibility/how/stop/review/traditional vs modern/fallback/ban)
        sample_dc = tcm.daily_care(dict(safety="clear", scenario="sleep", shifts="白白白白白休休", restrictions_checked=True))
        ac = sample_dc["advice_contract"]
        for k in ("purpose", "eligibility", "how_to_execute", "stop_conditions", "review_when",
                  "traditional_basis", "modern_evidence", "safe_low_risk_fallback", "prohibited_claims_guard"):
            self.assertTrue(ac[k], k)

    def test_cli_new_modes_and_reject_nan(self):
        p = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "integrations" / "tcm.py"), "diet_guide"],
            input=json.dumps(dict(safety="clear", guide="adult_hypertension", population_group="adult",
            allergies=[], diet_habits=[], comorbidities=[], has_professional_diet_plan=False)).encode(),
            capture_output=True, check=True,
        )
        self.assertEqual(json.loads(p.stdout)["record"]["state"], "diet_guide_applicable")
        p_nan = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "integrations" / "tcm.py"), "totals"],
            input=b'{"days":NaN,"done":1,"goal":1,"harm":"n","safety":"clear"}',
            capture_output=True,
        )
        self.assertEqual(p_nan.returncode, 2)


if __name__ == "__main__":
    unittest.main()
