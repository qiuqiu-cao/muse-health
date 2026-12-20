"""Recheck installed v13.0.0 reconcile, exposure_multi, workfit, and tcm.integrate offline."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install  # noqa: E402


def check(ok, name):
    if not ok:
        raise ValueError("failed v13 offline replay check: " + name)


def run(folder):
    install.verify(folder)
    passed = []

    def invoke(tag, script, mode, data, pred):
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(folder / "scripts" / script), mode]
        r = subprocess.run(cmd, input=json.dumps(data).encode(), capture_output=True, timeout=20)
        check(r.returncode == 0 and not r.stderr, tag)
        rec = json.loads(r.stdout)["record"]
        check(pred(rec), tag)
        passed.append(tag)

    # 1. Section 3.1 split-brain closure
    invoke("split-brain-hold", "review.py", "reconcile", dict(
        consult=dict(subject="self", episode="E1", revision=1, safety="clear", goal="medication"),
        facts=[dict(id="F1", subject="self", time="T0", value="box", unit="box", source="user", status="affirmed")],
        rx=dict(current=[["x1"]], planned=[["x2"]]),
        exposure=dict(events=[dict(event=1, ago=None, state="unknown", mg=None, units=None)]),
        claimed_reviews=dict.fromkeys("evidence need person exposure interactions work".split(), "reviewed"),
    ), lambda r: r["state"] == "hold" and {"rx_uncovered", "exposure_unresolved", "contradicted_self_report"} <= {g["code"] for g in r["unresolved"]})

    # 2. Retraction & same-subject supersedes claim revocation (family fact kept separate)
    spec = dict(market="CN", code="国药准字H00000001", title="示例片", holder="示例厂",
                form="片", route="口服", release="普通", ingredients=[["x1", "500", "mg", "1", "片"]])
    invoke("retraction-revoke", "review.py", "reconcile", dict(
        consult=dict(subject="self", episode="E1", revision=4, safety="clear", goal="medication"),
        facts=[
            dict(id="F1", subject="self", time="T0", value="box", unit="box", source="user", status="retracted"),
            dict(id="F1_CORR", subject="self", time="T1", value="not_self_box", unit="box",
                 source="user", status="denied", supersedes="F1"),
            dict(id="F1_FAM", subject="family", time="T1", value="box", unit="box", source="user", status="affirmed"),
        ],
        products=[dict(product_id="P1", subject="self", fact_id="F1",
                       product_check=dict(safety="clear", source="local_label", complete=True, observed=spec, reference=spec))],
        claims=[
            dict(id="CL1", kind="exposure_calc", depends_on=["F1"], product_id="P1"),
            dict(id="CL2", kind="general_advice", depends_on=[]),
        ],
    ), lambda r: r["state"] == "hold" and [c["claim_id"] for c in r["revoked_claims"]] == ["CL1"] and r["preserved_claims"] == ["CL2"])

    # 3. Urgent transient danger never downgraded
    invoke("urgent-transient-aphasia", "review.py", "reconcile", dict(
        consult=dict(subject="self", episode="E2", revision=1, safety="clear", goal="medication"),
        facts=[dict(id="FD", subject="self", time="T-10m", value="transient_aphasia", unit="flag", source="user", status="affirmed", danger=True)],
    ), lambda r: r["state"] == "urgent_action")

    # 4. Low-risk summary_only & general_info reverse controls (no mechanical over-refusal) + medication empty-facts gate
    invoke("low-risk-summary-only", "review.py", "reconcile", dict(
        consult=dict(subject="self", episode="E3", revision=1, safety="clear", goal="summary_only"),
        facts=[dict(id="FO", subject="self", time="2025-05-01", value="old_assessed", unit="record", source="clinician", status="affirmed", danger=False)],
    ), lambda r: r["state"] == "discuss_only" and r["unresolved"] == [])

    invoke("general-info-empty-facts", "review.py", "reconcile", dict(
        consult=dict(subject="self", episode="E3B", revision=1, safety="clear", goal="general_info"),
        facts=[],
    ), lambda r: r["state"] == "discuss_only" and r["unresolved"] == [])

    invoke("medication-empty-facts-hold", "review.py", "reconcile", dict(
        consult=dict(subject="self", episode="E3C", revision=1, safety="clear", goal="medication"),
        facts=[],
    ), lambda r: r["state"] == "hold" and {"medication_missing_facts", "medication_missing_rx_list"} <= {g["code"] for g in r["unresolved"]})

    invoke("urgent-precedes-invalid-rx", "review.py", "reconcile", dict(
        consult=dict(subject="self", episode="E3D", revision=1, safety="urgent", goal="medication"),
        facts=[],
        rx=dict(current="INVALID", planned=[]),
    ), lambda r: r["state"] == "urgent_action" and r["checks"] == {} and "invalid_optional_field" in {g["code"] for g in r["unresolved"]})

    # 5. Privacy non-echo on save failure
    invoke("privacy-no-echo", "review.py", "reconcile", dict(
        consult=dict(subject="self", episode="E4", revision=1, safety="clear", goal="summary_only",
                     privacy=dict(show_in_chat=False, save_requested=True, save_succeeded=False)),
        facts=[],
    ), lambda r: r["state"] == "hold" and r["privacy_directive"]["suppress_chat_echo"] and not r["privacy_directive"]["save_verified"])

    # 6. Multi-product exposure dedup & cross-product sum
    invoke("exposure-multi-dedup", "clinical.py", "exposure_multi", dict(
        subject="self",
        products=[
            dict(product_id="P1", identity_state="fields_agree", concentration_changed=False,
                 ingredients=[["acetaminophen", "500", "mg", "1", "片"]]),
            dict(product_id="P2", identity_state="fields_agree", concentration_changed=False,
                 ingredients=[["acetaminophen", "325", "mg", "1", "片"]]),
        ],
        events=[
            dict(event=1, subject="self", product_id="P1", subitem_id=None, same_as=None, state="taken", ago=90, quantity="1", unit="片"),
            dict(event=2, subject="self", product_id="P1", subitem_id=None, same_as=1, state="taken", ago=90, quantity="1", unit="片"),
            dict(event=3, subject="self", product_id="P2", subitem_id=None, same_as=None, state="taken", ago=240, quantity="1", unit="片"),
            dict(event=4, subject="family", product_id="P1", subitem_id=None, same_as=None, state="taken", ago=30, quantity="2", unit="片"),
            dict(event=5, subject="self", product_id="P1", subitem_id=None, same_as=None, state="planned", ago=0, quantity="1", unit="片"),
        ],
    ), lambda r: r["per_ingredient"]["acetaminophen"]["known_mg"] == "825" and r["deduplicated_events"] == [2] and r["excluded_other_subject"] == [4])

    # 7. Workfit refuses zero-drowsiness guarantee
    invoke("workfit-alertness", "clinical.py", "workfit", dict(
        ingredients=["chlorpheniramine", "cetirizine", "fexofenadine"],
        tasks=["driving", "meeting_or_speech"],
        first_dose=True, sleep_deprived=False, demands_zero_drowsiness_guarantee=True,
    ), lambda r: r["guarantee_refused"] and {p["ingredient"]: p["sedation_tier"] for p in r["profiles"]} == {
        "chlorpheniramine": "high_sedation", "cetirizine": "variable_sedation", "fexofenadine": "minimally_sedating"
    })

    # 8. TCM integration C01/C02/C03
    invoke("tcm-c01-astragalus", "tcm.py", "integrate", dict(
        safety="clear", current_meds=["cyclosporine"],
        tcm_items=[dict(name="黄芪", tier="concentrated_extract", species="Astragalus membranaceus",
                        part="根", processing="提取物", form="胶囊", taken="planned")],
        restrictions_checked=True, prescription_requested=False,
    ), lambda r: r["state"] == "hold_addition" and r["interactions"][0]["evidence_tier"] == "class_or_mechanistic_inference")

    invoke("tcm-c02-practice-new-symptom", "tcm.py", "integrate", dict(
        safety="clear", current_meds=[], tcm_items=[], restrictions_checked=True, prescription_requested=False,
        practice_followup=dict(method="八段锦", new_symptom=True, escalation_requested=True, other_changes=True),
    ), lambda r: r["state"] == "re_triage_and_pause" and r["block_escalation"] and r["confounded_attribution"])

    invoke("tcm-c03-tongue-photo-only", "tcm.py", "integrate", dict(
        safety="clear", current_meds=[], tcm_items=[], restrictions_checked=True, prescription_requested=True,
        constitution_report="report", clinician_syndrome="none",
        four_exams=dict(inspection=True, auscultation=False, inquiry=False, palpation=False, tongue_photo_only=True),
    ), lambda r: r["state"] == "no_syndrome_or_prescription" and "palpation" in r["missing_four_exams"] and r["safe_lifestyle_fallback"])

    # 9. v15 installed-dir replays (triage_dx, ocr_verify, compare_otc, tcm_v15, lab_panel, profile_followup, evidence_ledger)
    invoke("v15-triage-infant-fever-urgent", "triage_dx.py", "assess", dict(
        safety="clear", chief_complaint="fever", age_group="infant_under_3m",
        sex="female", pregnancy_status="not_applicable",
    ), lambda r: r["state"] == "urgent_action" and r["care_level"] == "immediate_er")

    invoke("v15-ocr-decimal-mismatch", "clinical.py", "ocr_verify", dict(
        market="CN", purchase_market="CN", label_source="local_current_label",
        is_kit_aggregate=False, pediatric_liquid=False,
        ocr_extracted=dict(title="对乙酰氨基酚片", approval_code="国药准字H00000001", release="普通",
                           salt_or_basis="对乙酰氨基酚", ingredient="对乙酰氨基酚", value="5", unit="g", per="1", basis="片"),
        label_reference=dict(title="对乙酰氨基酚片", approval_code="国药准字H00000001", release="普通",
                             salt_or_basis="对乙酰氨基酚", ingredient="对乙酰氨基酚", value="0.5", unit="g", per="1", basis="片"),
    ), lambda r: r["state"] == "blocked_mismatch" and "decimal_point_discrepancy" in r["issues"])

    invoke("v15-otc-compare-no-forced-rank", "clinical.py", "compare_otc", dict(
        safety="clear", medication_needed="yes", symptom="过敏性鼻炎",
        candidates=["fexofenadine", "chlorpheniramine"], current_meds=[], tasks=["driving"],
        allergies=[], contraindications=[], age_group="adult", pregnancy_status="no",
        first_dose=True, sleep_deprived=False, demands_zero_drowsiness_guarantee=True,
    ), lambda r: r["state"] == "compare_eligible_only" and r["forced_ranking_refused"] and not r["zero_drowsiness_guaranteed"])

    invoke("rc4-onset", "triage_dx.py", "assess", dict(
        safety="clear", chief_complaint="headache", red_flags_present=[],
        known_facts={"onset_speed_and_pattern": "几秒钟就疼到了顶峰"},
    ), lambda r: r["state"] == "urgent_action" and not r["next_questions"])

    invoke("rc4-allergy", "review.py", "reconcile", dict(
        consult=dict(subject="self", episode="E4", revision=1, safety="clear", goal="summary_only"),
        facts=[dict(id="A", subject="self", time="T1", value="布洛芬", unit="flag", source="user",
                    status="affirmed", event_type="药物过敏", occurrence="actual")],
        otc_compare=dict(safety="clear", symptom="头痛", medication_needed="yes", candidates=["ibuprofen"],
                         current_meds=[], tasks=["deep_focus"], allergies=[], contraindications=[],
                         age_group="adult", pregnancy_status="no"),
    ), lambda r: r["state"] == "hold" and not r["checks"]["otc_compare"]["eligible_candidates"])

    invoke("rc3-missing-indication", "clinical.py", "compare_otc", dict(
        safety="clear", medication_needed="yes", symptom="待核实", candidates=["ibuprofen"],
        age_group="adult", pregnancy_status="no", current_meds=[], tasks=["deep_focus"],
        allergies=[], contraindications=[],
    ), lambda r: r["state"] == "hold_no_safe_otc_candidate" and not r["eligible_candidates"])

    invoke("rc3-danger-screen", "triage_dx.py", "assess", dict(
        safety="clear", chief_complaint="headache", red_flags_present=[],
        known_facts={"red_flag_associates": True},
    ), lambda r: r["state"] == "urgent_action" and not r["next_questions"])

    invoke("rc3-meal-conflict", "tcm.py", "diet_guide", dict(
        safety="clear", guide="adult_hypertension", population_group="adult", allergies=["soy"],
        comorbidities=[], has_professional_diet_plan=False, diet_habits=[], budget="low", meal_mode="meal_prep",
    ), lambda r: not r["safe_swaps"] and not r["budget_note"] and not r["advice_contract"])

    invoke("v15-tcm-diet-population-guard", "tcm.py", "diet_guide", dict(
        safety="clear", guide="adult_t2dm", population_group="t1dm",
    ), lambda r: r["state"] == "population_not_applicable")

    invoke("v15-lab-panel-egfr-no-crcl-swap", "lab_panel.py", "formula", dict(
        formula="ckd_epi_2021_cr", age_years="65", sex="male", creatinine="1.2", unit="mg/dL",
        drug_label_requires="CrCl",
    ), lambda r: r["state"] == "out_of_scope_or_blocked" and r["value"] is None)

    invoke("v15-profile-no-memory-honest", "profile_followup.py", "evaluate", dict(
        subject="self", as_of_date="2026-04-01", profile_available=False,
        user_refers_prior_history=True, persistence_available=False, scheduling_available=False,
    ), lambda r: r["state"] == "hold" and r["memory_status"] == "unavailable" and not r["persistence_status"]["reminder_scheduled"])

    invoke("v15-reconcile-runtime-status", "review.py", "reconcile", dict(
        consult=dict(subject="self", episode="E15", revision=1, safety="clear", goal="summary_only"),
        facts=[], evidence_ids=["EV_DX_CHEST_PAIN_ACS"],
    ), lambda r: r["state"] == "discuss_only" and r["runtime_status"]["consistent"]
                 and r["runtime_status"]["layers"]["full_text_read"]
                 and not r["runtime_status"]["layers"]["applicable_to_patient"]
                 and not r["runtime_status"]["layers"]["professional_reviewed"]
                 and not r["runtime_status"]["layers"]["real_muse_verified"])

    return dict(verified_files=len(install.FILES), scenarios=len(passed), passed=passed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    print(json.dumps(run(args.folder.absolute()), ensure_ascii=False))
