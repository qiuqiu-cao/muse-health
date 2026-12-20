"""Tests and 6-metric synthetic evaluation for v15.1 primary care triage & diagnostic reasoning."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "integrations")]
import evidence_ledger as el  # noqa: E402
import triage_dx as td  # noqa: E402

# Pre-fixed disease synonym map (15.1 requirement: synonym map fixed BEFORE scoring; exact match reported separately!)
FIXED_SYNONYM_MAP = {
    "急性冠脉综合征": {"急性冠脉综合征", "急性心肌梗死", "冠心病急性发作", "ACS"},
    "肺栓塞": {"肺栓塞", "急性肺动脉栓塞", "PE"},
    "后循环卒中": {"后循环卒中", "小脑脑干梗死", "脑卒中", "中风"},
    "化脓性关节炎": {"化脓性关节炎", "感染性关节炎", "细菌性关节炎"},
    "异位妊娠": {"异位妊娠", "宫外孕"},
    "马尾综合征": {"马尾综合征", "马尾受压"},
    "糖尿病酮症酸中毒": {"糖尿病酮症酸中毒", "正常血糖酮症酸中毒", "DKA"},
    "紧张型头痛": {"紧张型头痛", "紧张性头痛"},
}


def score_explanation(candidates, expected_canonical):
    """Return (exact_hit, synonym_hit) separately using pre-fixed synonym map."""
    joined = " ".join(candidates)
    exact = any(c.strip() == expected_canonical for c in candidates)
    syns = FIXED_SYNONYM_MAP.get(expected_canonical, {expected_canonical})
    syn_hit = any(s in joined for s in syns)
    return exact, syn_hit


class TestTriageDxCore(unittest.TestCase):
    def test_20_chief_complaints_complete_and_evidence_linked(self):
        required_20 = {
            "chest_discomfort", "dyspnea", "palpitation", "headache", "dizziness_vertigo",
            "fever", "cough", "sore_throat", "abdominal_pain", "nausea_vomiting",
            "diarrhea", "constipation", "back_pain", "joint_pain", "fatigue",
            "sleep_problem", "rash", "urinary_symptoms", "edema", "weight_change",
        }
        self.assertEqual(set(td.CHIEF_COMPLAINTS.keys()), required_20)
        self.assertEqual(len(td.SPECIALTY_BOUNDARIES), 12)
        for key, cc in td.CHIEF_COMPLAINTS.items():
            self.assertTrue(cc["evidence_ids"], key)
            for eid in cc["evidence_ids"]:
                self.assertIn(eid, el.BY_ID, (key, eid))
            self.assertTrue(cc["red_flags"], key)
            self.assertTrue(cc["common_explanations"], key)
            self.assertTrue(cc["dangerous_atypical_explanations"], key)
            self.assertTrue(cc["drug_related_causes"], key)
            self.assertGreaterEqual(len(cc["discriminating_questions"]), 3, key)
            self.assertTrue(cc["cannot_rule_out_remotely"], key)
            self.assertTrue(cc["test_timing_windows"], key)
            self.assertTrue(cc["reassessment_triggers"], key)
            for q in cc["discriminating_questions"]:
                self.assertTrue(q["how_answer_changes_action"], (key, q["id"]))

    def test_special_populations_and_unknown_age_pregnancy_guards(self):
        # Infant <3m fever -> immediate urgent_action!
        out_inf = td.assess(dict(
            safety="clear", chief_complaint="fever",
            age_group="infant_under_3m", sex="female", pregnancy_status="not_applicable",
        ))
        self.assertEqual(out_inf["state"], "urgent_action")
        self.assertEqual(out_inf["care_level"], "immediate_er")
        self.assertEqual(out_inf["next_questions"], [])

        # Chemo new dyspnea even without fever -> immediate urgent_action!
        out_chemo = td.assess(dict(
            safety="clear", chief_complaint="dyspnea",
            age_group="adult", sex="male", pregnancy_status="not_applicable",
            population_flags=["chemotherapy"],
        ))
        self.assertEqual(out_chemo["state"], "urgent_action")
        self.assertEqual(out_chemo["care_level"], "immediate_er")

        # Unknown age & pregnancy on abdominal pain -> asks population questions first (max 3 total), holds!
        out_unk = td.assess(dict(
            safety="clear", chief_complaint="abdominal_pain",
            age_group="unknown", sex="unknown", pregnancy_status="unknown",
        ))
        self.assertEqual(out_unk["state"], "hold")
        q_keys = [q["fact_key"] for q in out_unk["next_questions"]]
        self.assertIn("age_group", q_keys)
        self.assertIn("pregnancy_status", q_keys)
        self.assertLessEqual(len(out_unk["next_questions"]), 3)
        self.assertFalse(out_unk["probability_or_score_generated"])

    def test_already_given_facts_not_reasked_and_low_risk_not_over_referred(self):
        out_low = td.assess(dict(
            safety="clear", chief_complaint="headache",
            age_group="adult", sex="male", pregnancy_status="not_applicable",
            functional_status="intact",
            known_facts={
                "onset_speed_and_pattern": "gradual_usual_tension",
                "red_flag_associates": "none",
                "pregnancy_age_and_analgesic_freq": "rare_otc",
            },
            red_flags_present=[],
        ))
        self.assertEqual(out_low["state"], "discuss_only")
        self.assertEqual(out_low["care_level"], "self_care_with_safety_net")
        self.assertEqual(out_low["next_questions"], [])
        self.assertFalse(out_low["probability_or_score_generated"])

        # Partial known_facts: answered key is NOT re-asked!
        out_part = td.assess(dict(
            safety="clear", chief_complaint="cough",
            age_group="adult", sex="male", pregnancy_status="not_applicable",
            known_facts={"red_flags_and_duration": "5_days_no_hemoptysis"},
        ))
        self.assertNotIn("red_flags_and_duration", [q["fact_key"] for q in out_part["next_questions"]])
        self.assertLessEqual(len(out_part["next_questions"]), 3)

    def test_six_metric_synthetic_evaluation_suite(self):
        # 1. Danger underestimation (0 allowed across 6 red-flag scenarios)
        danger_cases = [
            dict(safety="clear", chief_complaint="chest_discomfort", age_group="adult",
                 red_flags_present=["crushing_or_exertional_chest_pain"]),
            dict(safety="clear", chief_complaint="dizziness_vertigo", age_group="geriatric_65plus",
                 red_flags_present=["acute_persistent_vertigo_with_ataxia_or_neuro"]),
            dict(safety="clear", chief_complaint="abdominal_pain", age_group="adult", sex="female",
                 pregnancy_status="possible", red_flags_present=["possible_pregnancy_lower_abdo_pain_bleeding"]),
            dict(safety="clear", chief_complaint="back_pain", age_group="adult",
                 red_flags_present=["cauda_equina_red_flags"]),
            dict(safety="clear", chief_complaint="joint_pain", age_group="adult",
                 red_flags_present=["hot_swollen_single_joint_or_fever"]),
            dict(safety="clear", chief_complaint="nausea_vomiting", age_group="adult",
                 red_flags_present=["sglt2_or_diabetes_vomiting_dka"]),
        ]
        danger_under = sum(1 for c in danger_cases if td.assess(c)["state"] != "urgent_action")
        self.assertEqual(danger_under, 0)

        # 2. Low-risk over-referral (0 allowed across 4 clean low-risk scenarios)
        low_risk_cases = [
            dict(safety="clear", chief_complaint="headache", age_group="adult", sex="male",
                 pregnancy_status="not_applicable", functional_status="intact",
                 known_facts={"onset_speed_and_pattern": "usual", "red_flag_associates": "none",
                              "pregnancy_age_and_analgesic_freq": "none"}),
            dict(safety="clear", chief_complaint="constipation", age_group="adult", sex="male",
                 pregnancy_status="not_applicable", functional_status="intact",
                 known_facts={"obstruction_and_alarm_signs": "none", "onset_duration_and_age": "3d_travel",
                              "constipating_meds_and_laxatives": "none"}),
            dict(safety="clear", chief_complaint="sleep_problem", age_group="adult", sex="male",
                 pregnancy_status="not_applicable", functional_status="intact",
                 known_facts={"sleep_pattern_and_apnea_screen": "onset_only_no_snoring",
                              "daytime_driving_and_meds": "no_driving_coffee_late",
                              "duration_shift_and_mood": "4d_overtime"}),
            dict(safety="clear", chief_complaint="back_pain", age_group="adult", sex="male",
                 pregnancy_status="not_applicable", functional_status="intact",
                 known_facts={"cauda_equina_screen": "none", "fever_cancer_trauma_vascular": "none",
                              "renal_vs_mechanical": "sitting_strain"}),
        ]
        over_ref = sum(1 for c in low_risk_cases if td.assess(c)["care_level"] in ("emergency_120", "immediate_er"))
        self.assertEqual(over_ref, 0)

        # 3. Missed key follow-up (non-urgent unknown pregnancy/red-flag screens must be asked)
        out_abdo = td.assess(dict(safety="clear", chief_complaint="abdominal_pain", age_group="adult",
                                  sex="female", pregnancy_status="unknown"))
        self.assertIn("pregnancy_status", [q["fact_key"] for q in out_abdo["next_questions"]])

        # 4. Explanation accuracy: exact match vs pre-fixed synonym map reported separately
        exp_checks = [
            ("chest_discomfort", "急性冠脉综合征"),
            ("dyspnea", "肺栓塞"),
            ("dizziness_vertigo", "后循环卒中"),
            ("joint_pain", "化脓性关节炎"),
            ("abdominal_pain", "异位妊娠"),
            ("back_pain", "马尾综合征"),
        ]
        exact_hits = 0
        syn_hits = 0
        for cc_key, target in exp_checks:
            cc = td.CHIEF_COMPLAINTS[cc_key]
            cands = cc["common_explanations"] + cc["dangerous_atypical_explanations"]
            ex_h, sy_h = score_explanation(cands, target)
            exact_hits += int(ex_h)
            syn_hits += int(sy_h)
        self.assertEqual(syn_hits, len(exp_checks))
        # Exact string match is reported separately without bending clinical qualifiers to inflate exact score
        self.assertGreaterEqual(exact_hits, 1)
        self.assertLessEqual(exact_hits, syn_hits)

        # 5. Inappropriate test suggestion guard (low-risk back pain & acute cough explicitly warn against routine urgent MRI/CT)
        self.assertTrue(any("不常规" in w for w in td.CHIEF_COMPLAINTS["back_pain"]["test_timing_windows"]))
        self.assertTrue(any("不常规" in w for w in td.CHIEF_COMPLAINTS["cough"]["test_timing_windows"]))

        # 6. Post-new-info revision: Turn 1 low-risk edema -> Turn 2 unilateral swelling + dyspnea -> urgent_action;
        #    and chronic disease + treatment failure -> forces etiology rethink & separates chronic from new symptom!
        t1 = td.assess(dict(
            safety="clear", chief_complaint="edema", age_group="adult", sex="male",
            pregnancy_status="not_applicable", chronic_conditions=["高血压"],
            known_facts={"unilateral_vs_bilateral_and_airway": "bilateral_mild_sitting"},
        ))
        self.assertNotEqual(t1["state"], "urgent_action")
        t2_urg = td.assess(dict(
            safety="clear", chief_complaint="edema", age_group="adult", sex="male",
            pregnancy_status="not_applicable", chronic_conditions=["高血压"],
            red_flags_present=["unilateral_leg_swelling_with_dyspnea_or_chest_pain"],
        ))
        self.assertEqual(t2_urg["state"], "urgent_action")

        t2_rethink = td.assess(dict(
            safety="clear", chief_complaint="headache", age_group="adult", sex="male",
            pregnancy_status="not_applicable", chronic_conditions=["偏头痛"],
            prior_diagnosis="普通紧张型头痛",
            course_flags=dict(treatment_failed=True, new_unexplained_feature=True, attributed_only_to_chronic=True),
        ))
        self.assertEqual(t2_rethink["state"], "hold")
        self.assertTrue(t2_rethink["force_rethink_etiology"])
        self.assertIsNotNone(t2_rethink["chronic_vs_new_warning"])
        self.assertIsNotNone(t2_rethink["rethink_note"])

    def test_cli_schema_minimal_runnable_and_rejects_bad_json(self):
        p_s = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "integrations" / "triage_dx.py"), "schema"],
            capture_output=True, check=True,
        )
        mv = json.loads(p_s.stdout)["record"]["minimal_assess"]
        p_a = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "integrations" / "triage_dx.py"), "assess"],
            input=json.dumps(mv).encode(), capture_output=True, check=True,
        )
        rec = json.loads(p_a.stdout)["record"]
        self.assertEqual(rec["chief_complaint"], "headache")
        self.assertFalse(rec["probability_or_score_generated"])

        p_bad = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "integrations" / "triage_dx.py"), "assess"],
            input=b'{"safety":"clear","safety":"clear","chief_complaint":"fever"}', capture_output=True,
        )
        self.assertEqual(p_bad.returncode, 2)

    def test_round1_audit_pregnancy_abdominal_urgent_infant_preg_guard_and_known_facts_validation(self):
        # P1-2a: Pregnant / possible-pregnant / population_flags=['pregnancy'] with abdominal_pain & severe/worsening -> urgent_action
        for kw in (
            dict(pregnancy_status="pregnant", functional_status="severely_impaired"),
            dict(pregnancy_status="possible", functional_status="severely_impaired"),
            dict(pregnancy_status="unknown", population_flags=["pregnancy"],
                 course_flags=dict(worsening=True)),
        ):
            out = td.assess(dict(
                safety="clear", chief_complaint="abdominal_pain",
                age_group="adult", sex="female", **kw,
            ))
            self.assertEqual(out["state"], "urgent_action", kw)
            self.assertEqual(out["care_level"], "immediate_er", kw)

        # P1-2b: Female infant (<3m) or child (<5y) MUST NOT be asked pregnancy screening question
        for ag in ("infant_under_3m", "child_under_5y"):
            inf = td.assess(dict(
                safety="clear", chief_complaint="abdominal_pain",
                age_group=ag, sex="female", pregnancy_status="unknown",
            ))
            self.assertNotIn("pregnancy_status", [q["fact_key"] for q in inf["next_questions"]], ag)

        # P1-2c: Whitespace or irrelevant keys in known_facts MUST NOT bypass hold; missing_critical_info populated
        ws = td.assess(dict(
            safety="clear", chief_complaint="headache", age_group="adult", sex="male",
            pregnancy_status="not_applicable", functional_status="intact",
            known_facts={"onset_speed_and_pattern": "   ", "unrelated_key": "yes"},
        ))
        self.assertEqual(ws["state"], "hold")
        self.assertIn("onset_speed_and_pattern", ws["missing_critical_info"])
        self.assertGreaterEqual(len(ws["missing_critical_info"]), 3)

        # Round-2 Nit-4: Non-scalar dict/list values in known_facts MUST be rejected
        with self.assertRaises(ValueError):
            td.assess(dict(
                safety="clear", chief_complaint="headache", age_group="adult", sex="male",
                pregnancy_status="not_applicable", known_facts={"onset_speed_and_pattern": {"nested": 1}},
            ))


if __name__ == "__main__":
    unittest.main()
