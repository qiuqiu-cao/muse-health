"""Unit & independent mathematical reference tests for integrations/lab_panel.py (Muse Health 15.4)."""
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))
import lab_panel as lp  # noqa: E402


def _rep(rid, sample_date="2026-03-01", items=None, **kw):
    base = dict(
        id=rid, subject="self", sample_date=sample_date, revision=1,
        specimen="serum", fasting=True, method="same_lab_hexokinase",
        status="active", items=items or [dict(
            analyte="fpg", raw_value="6.2", unit="mmol/L", ref_range="3.9-6.1", abnormal_flag="high",
        )],
    )
    base.update(kw)
    return base


class TestLabPanelV15(unittest.TestCase):
    def test_ten_panels_and_analyte_specific_unit_conversions(self):
        cat = lp.catalog()
        self.assertEqual(cat["panel_count"], 10)
        for p in ("cbc", "liver", "renal", "electrolytes", "lipids", "glucose", "hba1c", "thyroid", "urinalysis", "coagulation"):
            self.assertIn(p, cat["panels"])

        # Glucose 126 mg/dL -> ~6.99 mmol/L
        g = lp.convert_analyte(dict(analyte="fpg", value="126", from_unit="mg/dL", to_unit="mmol/L"))
        self.assertAlmostEqual(float(g["converted_value"]), 6.99, places=2)

        # Creatinine 1.0 mg/dL -> 88.42 umol/L (MUST NOT use glucose factor 18.0182!)
        cr = lp.convert_analyte(dict(analyte="creatinine", value="1.0", from_unit="mg/dL", to_unit="umol/L"))
        self.assertEqual(cr["converted_value"], "88.42")

        # Cholesterol 200 mg/dL -> 5.17 mmol/L vs Triglyceride 200 mg/dL -> 2.26 mmol/L (different molecular weights!)
        tc = lp.convert_analyte(dict(analyte="tc", value="200", from_unit="mg/dL", to_unit="mmol/L"))
        tg = lp.convert_analyte(dict(analyte="tg", value="200", from_unit="mg/dL", to_unit="mmol/L"))
        self.assertAlmostEqual(float(tc["converted_value"]), 5.17, places=2)
        self.assertAlmostEqual(float(tg["converted_value"]), 2.26, places=2)
        self.assertNotEqual(tc["converted_value"], tg["converted_value"])

        # HbA1c NGSP 6.5% <-> IFCC 47.5 mmol/mol (Hoelzel 2004 PMID 14709644)
        a1c = lp.convert_analyte(dict(analyte="hba1c", value="6.5", from_unit="%", to_unit="mmol/mol"))
        self.assertEqual(a1c["converted_value"], "47.5")
        back = lp.convert_analyte(dict(analyte="hba1c", value="47.5", from_unit="mmol/mol", to_unit="%"))
        self.assertAlmostEqual(float(back["converted_value"]), 6.50, places=2)

        # Cross-analyte unit mismatch rejected (e.g. mmHg or g/dL on creatinine)
        with self.assertRaises(ValueError):
            lp.convert_analyte(dict(analyte="creatinine", value="1.0", from_unit="g/dL", to_unit="umol/L"))

    def test_independent_formula_reference_checks_and_boundaries(self):
        # CKD-EPI 2021 (Inker NEJM 2021, PMID 34554658):
        # 50yo male, SCr 1.0 mg/dL -> 142 * (1.0/0.9)^-1.200 * 0.9938^50 = 91.6 mL/min/1.73m2
        ref_male = round(142.0 * ((1.0 / 0.9) ** -1.200) * (0.9938 ** 50), 1)
        out_m = lp.run_formula(dict(formula="ckd_epi_2021_cr", age_years="50", sex="male", creatinine="1.0", unit="mg/dL"))
        self.assertEqual(out_m["state"], "calculated")
        self.assertEqual(out_m["value"], ref_male)

        # 50yo female, SCr 88.42 umol/L (1.0 mg/dL) -> 142 * (1.0/0.7)^-1.200 * 0.9938^50 * 1.012
        ref_fem = round(142.0 * ((1.0 / 0.7) ** -1.200) * (0.9938 ** 50) * 1.012, 1)
        out_f = lp.run_formula(dict(formula="ckd_epi_2021_cr", age_years="50", sex="female", creatinine="88.42", unit="umol/L"))
        self.assertEqual(out_f["value"], ref_fem)

        # Pediatric / AKI / Pregnancy / drug_label_requires=CrCl MUST be blocked (no silent eGFR <-> CrCl swap!)
        for bad in (
            dict(formula="ckd_epi_2021_cr", age_years="12", sex="male", creatinine="0.8", unit="mg/dL"),
            dict(formula="ckd_epi_2021_cr", age_years="45", sex="male", creatinine="1.5", unit="mg/dL", steady_state=False),
            dict(formula="ckd_epi_2021_cr", age_years="30", sex="female", creatinine="0.7", unit="mg/dL", pregnant=True),
            dict(formula="ckd_epi_2021_cr", age_years="65", sex="male", creatinine="1.3", unit="mg/dL", drug_label_requires="CrCl"),
        ):
            r = lp.run_formula(bad)
            self.assertEqual(r["state"], "out_of_scope_or_blocked")
            self.assertIsNone(r["value"])

        # Cockcroft-Gault (PMID 1244564): 60yo female, 60 kg, SCr 1.0 mg/dL -> (80*60/72)*0.85 = 56.7 mL/min
        cg = lp.run_formula(dict(formula="cockcroft_gault", age_years="60", sex="female", weight_kg="60", creatinine="1.0", unit="mg/dL"))
        self.assertEqual(cg["state"], "calculated")
        self.assertEqual(cg["value"], 56.7)
        cg_swap = lp.run_formula(dict(
            formula="cockcroft_gault", age_years="60", sex="female", weight_kg="60",
            creatinine="1.0", unit="mg/dL", drug_label_requires="eGFR",
        ))
        self.assertEqual(cg_swap["state"], "out_of_scope_or_blocked")

        # Friedewald LDL (PMID 4337382): TC 5.5, HDL 1.2, TG 2.2 mmol/L -> 5.5 - 1.2 - 1.0 = 3.30 mmol/L
        fr = lp.run_formula(dict(formula="friedewald_ldl", tc="5.5", hdl_c="1.2", tg="2.2", unit="mmol/L", fasting=True))
        self.assertEqual(fr["value"], "3.30")
        self.assertEqual(fr["non_hdl_c"], "4.30")
        # Non-fasting or TG >= 4.5 mmol/L blocked
        fr_nf = lp.run_formula(dict(formula="friedewald_ldl", tc="5.5", hdl_c="1.2", tg="2.2", unit="mmol/L", fasting=False))
        self.assertEqual(fr_nf["state"], "out_of_scope_or_blocked")
        fr_tg = lp.run_formula(dict(formula="friedewald_ldl", tc="6.5", hdl_c="1.0", tg="5.0", unit="mmol/L", fasting=True))
        self.assertEqual(fr_tg["state"], "out_of_scope_or_blocked")

    def test_missing_unit_then_different_unit_and_date_correction_resorts(self):
        consult = dict(subject="self", episode="E1", revision=1, safety="clear")
        # Turn 1: R2 missing unit and misdated later (2026-03-20) than R1 (2026-03-01)
        r1 = _rep("L1", sample_date="2026-03-01", items=[
            dict(analyte="fpg", raw_value="6.5", unit="mmol/L", ref_range="3.9-6.1", abnormal_flag="high")
        ])
        r2_missing = _rep("L2", sample_date="2026-03-20", items=[
            dict(analyte="fpg", raw_value="108", unit=None, ref_range="70-100", abnormal_flag="high")
        ])
        t1 = lp.compare_reports(dict(consult=consult, reports=[r1, r2_missing]))
        self.assertEqual(t1["state"], "hold")
        self.assertEqual(t1["comparisons"][0]["status"], "not_comparable")
        self.assertIsNone(t1["comparisons"][0]["diff"])
        self.assertIn("unit_missing", t1["comparisons"][0]["reasons"])

        # Turn 2: L2 retracted, L2_v2 supersedes L2 with unit mg/dL AND corrected date 2026-02-01 (earlier than L1!)
        r2_ret = _rep("L2", sample_date="2026-03-20", status="retracted", items=[
            dict(analyte="fpg", raw_value="108", unit=None, ref_range="70-100", abnormal_flag="high")
        ])
        r2_fix = _rep("L2_v2", sample_date="2026-02-01", revision=2, supersedes="L2", items=[
            dict(analyte="fpg", raw_value="108", unit="mg/dL", ref_range="70-100", abnormal_flag="high")
        ])
        t2 = lp.compare_reports(dict(consult=consult, reports=[r1, r2_ret, r2_fix]))
        self.assertEqual(t2["state"], "discuss_only")
        self.assertEqual(len(t2["comparisons"]), 1)
        cmp0 = t2["comparisons"][0]
        self.assertEqual(cmp0["prior_report_id"], "L2_v2")
        self.assertEqual(cmp0["current_report_id"], "L1")
        self.assertEqual(cmp0["status"], "comparable_numeric")
        # 108 mg/dL = 5.99 mmol/L -> 6.5 - 5.99 = +0.51 mmol/L (up)
        self.assertEqual(cmp0["direction"], "up")
        self.assertEqual(cmp0["diff"], "0.51")
        self.assertIn("L2", [x["report_id"] for x in t2["revoked_reports"]])

    def test_critical_value_urgent_shortcircuit_and_interferences_and_bounds(self):
        consult = dict(subject="self", episode="E1", revision=1, safety="clear")
        # Critical potassium immediately short-circuits to urgent_action
        crit_rep = _rep("L_CRIT", items=[
            dict(analyte="potassium", raw_value="6.8", unit="mmol/L", ref_range="3.5-5.3", abnormal_flag="critical_high")
        ], critical_notification="active")
        u = lp.compare_reports(dict(consult=consult, reports=[crit_rep]))
        self.assertEqual(u["state"], "urgent_action")
        self.assertGreaterEqual(len(u["urgent_triggers"]), 2)

        # Hemolysis + Biotin + Anticoagulant + ALT/TBIL + Cr/K clues
        clue_rep = _rep(
            "L_CLUE", hemolyzed=True, biotin_supplement=True, anticoagulant_meds=["warfarin"],
            items=[
                dict(analyte="potassium", raw_value="5.6", unit="mmol/L", ref_range="3.5-5.3", abnormal_flag="high"),
                dict(analyte="creatinine", raw_value="140", unit="umol/L", ref_range="57-97", abnormal_flag="high"),
                dict(analyte="tsh", raw_value="0.05", unit="mIU/L", ref_range="0.27-4.2", abnormal_flag="low"),
                dict(analyte="inr", raw_value="2.8", unit="INR", ref_range="0.8-1.2", abnormal_flag="high"),
                dict(analyte="alt", raw_value="180", unit="U/L", ref_range="9-50", abnormal_flag="high"),
                dict(analyte="tbil", raw_value="42", unit="umol/L", ref_range="3.4-20.5", abnormal_flag="high"),
            ],
        )
        c_out = lp.compare_reports(dict(consult=consult, reports=[clue_rep]))
        codes = {x["code"] for x in c_out["pattern_clues"]}
        self.assertEqual(codes, {
            "hemolysis_pseudohyperkalemia_risk",
            "biotin_thyroid_interference",
            "anticoagulant_coag_effect",
            "liver_alt_tbil_co_elevation",
            "renal_cr_k_co_elevation",
        })

        # Bound values (<0.05) never subtracted as point values
        b1 = _rep("B1", sample_date="2026-01-01", items=[
            dict(analyte="tsh", raw_value="<0.05", unit="mIU/L", ref_range="0.27-4.2", abnormal_flag="low")
        ])
        b2 = _rep("B2", sample_date="2026-02-01", items=[
            dict(analyte="tsh", raw_value="0.10", unit="mIU/L", ref_range="0.27-4.2", abnormal_flag="low")
        ])
        b_out = lp.compare_reports(dict(consult=consult, reports=[b1, b2]))
        self.assertEqual(b_out["state"], "hold")
        self.assertEqual(b_out["comparisons"][0]["status"], "not_comparable")
        self.assertIsNone(b_out["comparisons"][0]["diff"])
        self.assertIn("bound_or_non_numeric_not_subtractable", b_out["comparisons"][0]["reasons"])

    def test_supersedes_dag_rejects_cycles_and_cross_subject_and_cli_rejects_nan(self):
        consult = dict(subject="self", episode="E1", revision=1, safety="clear")
        # Cross-subject supersedes rejected
        r_self = _rep("L1", subject="self", revision=1)
        r_fam = _rep("L2", subject="family", revision=2, supersedes="L1")
        with self.assertRaises(ValueError):
            lp.compare_reports(dict(consult=consult, reports=[r_self, r_fam]))

        # CLI rejects NaN and duplicate keys
        script = str(ROOT / "integrations" / "lab_panel.py")
        p_nan = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", script, "convert"],
                               input=b'{"analyte":"fpg","value":NaN,"from_unit":"mmol/L","to_unit":"mg/dL"}',
                               capture_output=True, timeout=15)
        self.assertEqual(p_nan.returncode, 2)
        p_dup = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", script, "convert"],
                               input=b'{"analyte":"fpg","analyte":"tc","value":"5","from_unit":"mmol/L","to_unit":"mg/dL"}',
                               capture_output=True, timeout=15)
        self.assertEqual(p_dup.returncode, 2)
        p_cat = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", script, "catalog"],
                               capture_output=True, timeout=15, check=True)
        cat = json.loads(p_cat.stdout)["record"]
        self.assertEqual(cat["panel_count"], 10)
        self.assertEqual(cat["analyte_count"], 47)

    def test_round1_audit_bun_vs_urea_split_method_unknown_urgent_precheck_hold_redaction_and_formula_bounds(self):
        # P1-5a: BUN (2.801) vs Urea (6.006) MUST use distinct exact conversion factors!
        c_bun = lp.convert_analyte(dict(analyte="bun", value="28.01", from_unit="mg/dL", to_unit="mmol/L"))
        c_urea = lp.convert_analyte(dict(analyte="urea", value="60.06", from_unit="mg/dL", to_unit="mmol/L"))
        self.assertAlmostEqual(float(c_bun["converted_value"]), 10.0, places=2)
        self.assertAlmostEqual(float(c_urea["converted_value"]), 10.0, places=2)
        # Verify old merged 'bun_urea' key is gone
        with self.assertRaises(ValueError):
            lp.convert_analyte(dict(analyte="bun_urea", value="10", from_unit="mg/dL", to_unit="mmol/L"))

        # P1-5b & Round-2 P1-3: method="unknown" or "未写明方法" on BOTH reports MUST block longitudinal numeric comparison
        consult = dict(subject="self", episode="E1", revision=1, safety="clear")
        for bad_m in ("unknown", "未写明方法", "方法不详"):
            r1 = _rep("LM1", sample_date="2026-01-01", method=bad_m, items=[
                dict(analyte="tsh", raw_value="2.0", unit="mIU/L", ref_range="0.27-4.2", abnormal_flag="normal")
            ])
            r2 = _rep("LM2", sample_date="2026-02-01", method=bad_m, items=[
                dict(analyte="tsh", raw_value="4.0", unit="mIU/L", ref_range="0.27-4.2", abnormal_flag="normal")
            ])
            out_m = lp.compare_reports(dict(consult=consult, reports=[r1, r2]))
            self.assertEqual(out_m["state"], "hold", bad_m)
            self.assertEqual(out_m["comparisons"][0]["status"], "not_comparable", bad_m)
            self.assertIn("method_missing_or_mismatch", out_m["comparisons"][0]["reasons"], bad_m)

        # P1-5c: Urgent consult short-circuits BEFORE requiring 'reports'
        urg_no_rep = lp.compare_reports(dict(consult=dict(subject="self", episode="E1", revision=1, safety="urgent")))
        self.assertEqual(urg_no_rep["state"], "urgent_action")

        # P1-5d: Negative numeric lab value rejected; retracted-only and ALT+TBIL co-elevation return state='hold'
        with self.assertRaises(ValueError):
            lp.compare_reports(dict(consult=consult, reports=[_rep("NEG", items=[
                dict(analyte="potassium", raw_value="-4.0", unit="mmol/L", ref_range="3.5-5.3", abnormal_flag="low")
            ])]))
        ret_only = lp.compare_reports(dict(consult=consult, reports=[_rep("RET1", status="retracted")]))
        self.assertEqual(ret_only["state"], "hold")
        alt_tbil = lp.compare_reports(dict(consult=consult, reports=[_rep("LIV1", items=[
            dict(analyte="alt", raw_value="160", unit="U/L", ref_range="9-50", abnormal_flag="high"),
            dict(analyte="tbil", raw_value="38", unit="umol/L", ref_range="3.4-20.5", abnormal_flag="high"),
        ])]))
        self.assertEqual(alt_tbil["state"], "hold")

        # P0-1 & Round-2 P1-1: Direct Python compare_reports(..., suppress_echo=True) leaks ZERO raw IDs or values!
        sec = lp.compare_reports(dict(consult=consult, reports=[_rep(
            "PRIV1_RAW_ID", method="SECRET_METHOD_77",
            items=[dict(analyte="fpg", raw_value="6.8", unit="mmol/L", ref_range="3.9-6.1", abnormal_flag="high")],
        )]), suppress_echo=True)
        self.assertNotIn("_revoked_raw_ids", sec)
        self.assertNotIn("_active_raw_ids", sec)
        blob = json.dumps(sec, ensure_ascii=False)
        self.assertNotIn("PRIV1_RAW_ID", blob)
        self.assertNotIn("SECRET_METHOD_77", blob)
        self.assertNotIn("6.8", blob)
        self.assertEqual(sec["interpretable_reports"], ["redacted"])

        # Round-3 Nit-2: Non-bool suppress_chat_echo rejected on non-urgent path
        with self.assertRaises(ValueError):
            lp.compare_reports(dict(
                consult=dict(subject="self", episode="E1", revision=1, safety="clear", suppress_chat_echo="true"),
                reports=[_rep("BAD_SUP")],
            ))

        # Nit-5: cockcroft_gault blocks pregnancy; ckd_epi_2021_cr blocks age >= 130
        cg_preg = lp.run_formula(dict(
            formula="cockcroft_gault", age_years="30", sex="female", weight_kg="60",
            creatinine="0.9", unit="mg/dL", pregnant=True,
        ))
        self.assertEqual(cg_preg["state"], "out_of_scope_or_blocked")
        self.assertIsNone(cg_preg["value"])
        egfr_135 = lp.run_formula(dict(
            formula="ckd_epi_2021_cr", age_years="135", sex="male",
            creatinine="1.0", unit="mg/dL",
        ))
        self.assertEqual(egfr_135["state"], "out_of_scope_or_blocked")
        self.assertIsNone(egfr_135["value"])


if __name__ == "__main__":
    unittest.main()
