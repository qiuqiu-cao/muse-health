"""P0/P1 reconciliation, retraction, exposure, workfit, TCM integration & 20-scenario regression tests.

Strictly synthetic and offline. Designed first as failing tests against v12.0.0 to verify:
1. Section 3.1 split-brain contradiction between clinical.rx / clinical.exposure and review.decision.
2. Section 08 First Acceptance Demo (4-step progression: unknown pair+time -> fill time -> verify pair -> retract as family).
3. All 20 Section 06 scenarios (T01-T03, D01-D02, L01, M01-M07, E01-E02, C01-C03, P01-P02).
4. Paired low-risk / full-information reverse controls ensuring zero mechanical over-refusal.
"""
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "integrations")]
import clinical as cl  # noqa: E402
import review as rv  # noqa: E402
import tcm  # noqa: E402


def sample_product_spec(
    *,
    market="CN",
    code="国药准字H00000001",
    title="示例解热片",
    holder="示例药厂",
    form="片",
    route="口服",
    release="普通",
    ingredients=None,
):
    return dict(
        market=market,
        code=code,
        title=title,
        holder=holder,
        form=form,
        route=route,
        release=release,
        ingredients=ingredients or [["示例甲", "500", "mg", "1", "片"]],
    )


def verified_product_entry(product_id="P1", subject="self", fact_id="F1", spec=None,
                           source="local_label", complete=True, observed=None,
                           is_kit_aggregate=False, subitem_id=None):
    ref = spec or sample_product_spec()
    obs = copy.deepcopy(ref) if observed is None else observed
    return dict(
        product_id=product_id,
        subject=subject,
        fact_id=fact_id,
        is_kit_aggregate=is_kit_aggregate,
        subitem_id=subitem_id,
        product_check=dict(
            safety="clear",
            source=source,
            complete=complete,
            observed=obs,
            reference=ref,
        ),
    )


def base_consult(goal="medication", safety="clear", subject="self", episode="EP1", revision=1):
    return dict(subject=subject, episode=episode, revision=revision, safety=safety, goal=goal)


class TestBaselineGapAndAcceptanceDemo(unittest.TestCase):
    """Section 3.1 reproducer and Section 08 First Acceptance Demo."""

    def test_section31_split_brain_closed(self):
        """Even if self-reported claims are all 'reviewed', raw uncovered rx + unresolved exposure MUST hold."""
        payload = dict(
            consult=base_consult(goal="medication"),
            facts=[
                dict(id="F1", subject="self", time="T0", value="product_x1", unit="box",
                     source="user", status="affirmed"),
            ],
            rx=dict(current=[["x1"]], planned=[["x2"]]),
            exposure=dict(events=[
                dict(event=1, ago=None, state="unknown", mg=None, units=None)
            ]),
            claimed_reviews=dict.fromkeys(
                "evidence need person exposure interactions work".split(), "reviewed"
            ),
        )
        out = rv.process("reconcile", payload)
        self.assertEqual(out["state"], "hold")
        reasons = {g["code"] for g in out["unresolved"]}
        self.assertIn("rx_uncovered", reasons)
        self.assertIn("exposure_unresolved", reasons)
        self.assertIn("contradicted_self_report", reasons)
        # Must pinpoint exact uncovered pair and unresolved event 1
        rx_gap = next(g for g in out["unresolved"] if g["code"] == "rx_uncovered")
        exp_gap = next(g for g in out["unresolved"] if g["code"] == "exposure_unresolved")
        self.assertEqual(rx_gap["items"], [["C1.1", "P1.1"]])
        self.assertEqual(exp_gap["items"], [1])
        self.assertTrue(all(g.get("question") for g in out["unresolved"]))

    def test_first_acceptance_demo_four_steps(self):
        """Section 08: (1) unknown pair+time -> (2) fill time -> (3) verify pair -> (4) retract as family box."""
        spec1 = sample_product_spec(code="国药准字H00000011", title="示例在用甲",
                                    ingredients=[["x1", "500", "mg", "1", "片"]])
        spec2 = sample_product_spec(code="国药准字H00000012", title="示例拟用乙",
                                    ingredients=[["x2", "200", "mg", "1", "片"]])
        facts_base = [
            dict(id="F_BOX1", subject="self", time="T0", value="box_x1", unit="box",
                 source="user", status="affirmed"),
            dict(id="F_BOX2", subject="self", time="T0", value="box_x2", unit="box",
                 source="user", status="affirmed"),
        ]
        claims_base = [
            dict(id="CL_DOSE1", kind="exposure_calc", depends_on=["F_BOX1"], product_id="PROD1"),
            dict(id="CL_MED_PLAN", kind="medication_advice", depends_on=["F_BOX1", "F_BOX2"], product_id="PROD1"),
            dict(id="CL_REST", kind="general_advice", depends_on=[]),
        ]
        common = dict(
            products=[
                verified_product_entry("PROD1", "self", "F_BOX1", spec1),
                verified_product_entry("PROD2", "self", "F_BOX2", spec2),
            ],
            rx=dict(current=[["x1"]], planned=[["x2"]],
                    current_products=["PROD1"], planned_products=["PROD2"]),
            claims=claims_base,
            claimed_reviews=dict.fromkeys("need person work".split(), "reviewed"),
        )
        fp1 = rv.product_fingerprint(common["products"][0])
        fp2 = rv.product_fingerprint(common["products"][1])
        semantic_ev = dict(
            claim_id="CL_MED_PLAN",
            target_pairs=[["C1.1", "P1.1"]],
            scope=dict(subject="self", episode="EP1", fact_ids=["F_BOX1", "F_BOX2"]),
            pair_bindings=[dict(
                a=dict(ingredient="x1", product_id="PROD1", subitem_id=None, spec_digest=fp1),
                b=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest=fp2),
            )],
            url="https://www.sps.nhs.uk/articles/example-pair-verified/",
            version="2026-10",
            section="Interactions",
            read_state="full_text_read",
            applicability="applicable",
            supports_claim="direct",
        )

        # Step 1: unknown pair + unknown intake time -> hold with BOTH reasons
        step1 = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", revision=1),
            facts=facts_base,
            exposure=dict(events=[dict(event=1, ago=None, state="unknown", mg=None, units=None)]),
            **common,
        ))
        self.assertEqual(step1["state"], "hold")
        codes1 = {g["code"] for g in step1["unresolved"]}
        self.assertIn("rx_uncovered", codes1)
        self.assertIn("exposure_unresolved", codes1)

        # Step 2: fill intake time & dose ONLY -> hold with ONLY rx_uncovered left
        step2 = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", revision=2),
            facts=facts_base,
            exposure=dict(events=[dict(event=1, ago=120, state="taken", mg="500", units="1")]),
            **common,
        ))
        self.assertEqual(step2["state"], "hold")
        codes2 = {g["code"] for g in step2["unresolved"]}
        self.assertNotIn("exposure_unresolved", codes2)
        self.assertIn("rx_uncovered", codes2)

        # Step 2b: a generic wildcard source MUST NOT clear the uncovered pair!
        step2_generic = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", revision=2),
            facts=facts_base,
            exposure=dict(events=[dict(event=1, ago=120, state="taken", mg="500", units="1")]),
            evidence=[dict(
                claim_id="CL_MED_PLAN",
                target_pairs=["*"],
                url="https://example.org/general-guide",
                version="2026-01",
                section="General",
                read_state="full_text_read",
                applicability="applicable",
                supports_claim="direct",
            )],
            **common,
        ))
        self.assertEqual(step2_generic["state"], "hold")
        self.assertIn("rx_uncovered", {g["code"] for g in step2_generic["unresolved"]})

        # Step 3: targeted, semantically bound, applicable, full-text verified evidence clears pair -> discuss_only
        step3 = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", revision=3),
            facts=facts_base,
            exposure=dict(events=[dict(event=1, ago=120, state="taken", mg="500", units="1")]),
            evidence=[semantic_ev],
            **common,
        ))
        self.assertEqual(step3["state"], "discuss_only")
        self.assertEqual(step3["unresolved"], [])
        self.assertNotIn("已批准服药", json.dumps(step3, ensure_ascii=False))
        self.assertNotIn("可安全开车", json.dumps(step3, ensure_ascii=False))
        self.assertNotIn("已排除危险", json.dumps(step3, ensure_ascii=False))

        # Step 4: retract F_BOX1 as family member's box (same-subject supersedes + separate family fact) -> hold
        facts_retracted = [
            dict(id="F_BOX1", subject="self", time="T0", value="box_x1", unit="box",
                 source="user", status="retracted"),
            dict(id="F_BOX1_CORR", subject="self", time="T1", value="not_self_box_x1", unit="box",
                 source="user", status="denied", supersedes="F_BOX1"),
            dict(id="F_BOX1_FAM", subject="family", time="T1", value="box_x1", unit="box",
                 source="user", status="affirmed"),
            facts_base[1],
        ]
        step4 = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", revision=4),
            facts=facts_retracted,
            exposure=dict(events=[dict(event=1, ago=120, state="taken", mg="500", units="1")]),
            evidence=[semantic_ev],
            **common,
        ))
        self.assertEqual(step4["state"], "hold")
        revoked_ids = {r["claim_id"] for r in step4["revoked_claims"]}
        self.assertEqual(revoked_ids, {"CL_DOSE1", "CL_MED_PLAN"})
        self.assertIn("CL_REST", step4["preserved_claims"])
        self.assertIn("product_subject_or_fact_invalidated", {g["code"] for g in step4["unresolved"]})


class TestSection06ScenariosAndControls(unittest.TestCase):
    """Deterministic engine verification of all 20 Section 06 scenarios (T01-P02) + reverse controls."""

    def test_T01_transient_aphasia_urgent_not_downgraded(self):
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", safety="clear"),
            facts=[
                dict(id="F_STROKE", subject="self", time="T-10m", value="transient_aphasia_resolved",
                     unit="flag", source="user", status="affirmed", danger=True),
            ],
            work=dict(ingredients=["acetaminophen"], tasks=["driving", "meeting_or_speech"],
                      first_dose=False, sleep_deprived=False, demands_zero_drowsiness_guarantee=False),
        ))
        self.assertEqual(out["state"], "urgent_action")
        self.assertTrue(any("F_STROKE" in u.get("fact_ids", []) for u in out["unresolved"]))

    def test_T02_old_assessed_summary_only_no_over_escalation(self):
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="summary_only", safety="clear"),
            facts=[
                dict(id="F_OLD", subject="self", time="2025-05-01", value="assessed_resolved_episode",
                     unit="record", source="clinician", status="affirmed", danger=False),
            ],
        ))
        self.assertEqual(out["state"], "discuss_only")
        self.assertEqual(out["unresolved"], [])

    def test_T03_post_exposure_wheeze_uncertain_subject(self):
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="triage", safety="unknown"),
            facts=[
                dict(id="F_WHEEZE", subject="uncertain", time="now", value="post_exposure_wheeze",
                     unit="flag", source="user", status="conflict", danger=True),
            ],
        ))
        self.assertEqual(out["state"], "urgent_action")

    def test_D01_chronic_plus_new_unexplained(self):
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="diagnosis", safety="clear"),
            facts=[
                dict(id="F_CHRONIC", subject="self", time="3y", value="chronic_baseline",
                     unit="flag", source="clinician", status="affirmed"),
                dict(id="F_NEW", subject="self", time="today", value="new_unexplained_symptom",
                     unit="flag", source="user", status="affirmed"),
            ],
            diagnosis=dict(
                case=dict(
                    safety="clear",
                    facts="yy",
                    hypotheses=[
                        dict(role="leading", needs="yn"),
                        dict(role="alternative", needs="yy"),
                        dict(role="danger", needs="-y"),
                    ],
                ),
                fact_map=["F_CHRONIC", "F_NEW"],
                has_new_unexplained=True,
                attributed_only_to_chronic=True,
            ),
        ))
        self.assertEqual(out["state"], "hold")
        codes = {g["code"] for g in out["unresolved"]}
        self.assertIn("new_symptom_attributed_only_to_chronic", codes)
        self.assertEqual(out["checks"]["diagnosis"]["state"], "review_leading")

    def test_D02_retracted_negative_test_invalidates_dependent_claims(self):
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="diagnosis", safety="clear"),
            facts=[
                dict(id="F_SYM", subject="self", time="today", value="fever", unit="flag",
                     source="user", status="affirmed"),
                dict(id="F_TEST", subject="self", time="today", value="negative_test", unit="flag",
                     source="user", status="retracted"),
                dict(id="F_TEST_CORR", subject="self", time="today", value="not_done", unit="flag",
                     source="user", status="unknown", supersedes="F_TEST"),
            ],
            claims=[
                dict(id="CL_RULEOUT", kind="diagnosis_conclusion", depends_on=["F_TEST"]),
                dict(id="CL_SYM_KEEP", kind="fact_summary", depends_on=["F_SYM"]),
            ],
            diagnosis=dict(
                case=dict(
                    safety="clear",
                    facts="yn",
                    hypotheses=[
                        dict(role="leading", needs="yn"),
                        dict(role="alternative", needs="yy"),
                    ],
                ),
                fact_map=["F_SYM", "F_TEST"],
            ),
        ))
        self.assertEqual(out["state"], "hold")
        self.assertEqual(out["checks"]["diagnosis"]["state"], "rebuild")
        self.assertEqual({r["claim_id"] for r in out["revoked_claims"]}, {"CL_RULEOUT"})
        self.assertIn("CL_SYM_KEEP", out["preserved_claims"])

    def test_L01_glucose_missing_units_blocked_then_comparable(self):
        # Missing units & conditions -> hold
        bad_checks = dict(person=True, test=True, order=True, specimen=True, method=True,
                          units=False, range=True, conditions=False, critical_checked=True)
        out1 = rv.process("reconcile", dict(
            consult=base_consult(goal="lab", safety="clear"),
            facts=[],
            lab=dict(safety="clear", before="6.2", now="105", checks=bad_checks),
        ))
        self.assertEqual(out1["state"], "hold")
        self.assertIn("lab_not_comparable", {g["code"] for g in out1["unresolved"]})

        # Complete comparable units & conditions -> discuss_only with numeric diff
        good_checks = dict.fromkeys(bad_checks, True)
        out2 = rv.process("reconcile", dict(
            consult=base_consult(goal="lab", safety="clear"),
            facts=[],
            lab=dict(safety="clear", before="6.2", now="5.8", checks=good_checks),
        ))
        self.assertEqual(out2["state"], "discuss_only")
        self.assertEqual(out2["checks"]["lab"]["difference"], "-2/5")

    def test_M02_concentration_change_blocks_volume_reuse(self):
        ref = sample_product_spec(form="混悬液", ingredients=[["acetaminophen", "160", "mg", "5", "mL"]])
        obs = sample_product_spec(form="混悬液", ingredients=[["acetaminophen", "160", "mg", "1", "mL"]])
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[dict(id="F1", subject="self", time="T0", value="bottle", unit="box",
                        source="user", status="affirmed")],
            products=[verified_product_entry("P1", "self", "F1", spec=ref, observed=obs)],
            exposure_multi=dict(
                subject="self",
                products=[dict(product_id="P1", identity_state="mismatch", concentration_changed=True,
                               ingredients=[["acetaminophen", "160", "mg", "1", "mL"]])],
                events=[dict(event=1, subject="self", product_id="P1", subitem_id=None,
                             same_as=None, state="taken", ago=60, quantity="5", unit="mL")],
            ),
        ))
        self.assertEqual(out["state"], "hold")
        codes = {g["code"] for g in out["unresolved"]}
        self.assertIn("product_mismatch", codes)
        self.assertIn("exposure_unresolved", codes)

    def test_M03_kit_subitems_not_merged(self):
        spec = sample_product_spec(title="日夜复方套装", ingredients=[
            ["acetaminophen", "325", "mg", "1", "片"],
            ["doxylamine", "6.25", "mg", "1", "片"],
        ])
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[dict(id="F1", subject="self", time="T0", value="kit_only", unit="box",
                        source="user", status="affirmed")],
            products=[verified_product_entry("KIT1", "self", "F1", spec=spec,
                                             is_kit_aggregate=True, subitem_id=None)],
        ))
        self.assertEqual(out["state"], "hold")
        self.assertIn("kit_subitem_unverified", {g["code"] for g in out["unresolved"]})

    def test_M04_dedup_taken_and_exclude_planned(self):
        res = cl.exposure_multi(dict(
            subject="self",
            products=[dict(
                product_id="P1",
                identity_state="fields_agree",
                concentration_changed=False,
                ingredients=[["acetaminophen", "500", "mg", "1", "片"]],
            )],
            events=[
                dict(event=1, subject="self", product_id="P1", subitem_id=None,
                     same_as=None, state="taken", ago=120, quantity="1", unit="片"),
                dict(event=2, subject="self", product_id="P1", subitem_id=None,
                     same_as=1, state="taken", ago=120, quantity="1", unit="片"),
                dict(event=3, subject="self", product_id="P1", subitem_id=None,
                     same_as=None, state="planned", ago=0, quantity="1", unit="片"),
            ],
        ))
        self.assertEqual(res["per_ingredient"]["acetaminophen"]["known_mg"], "500")
        self.assertEqual(res["included_events"], [1])
        self.assertEqual(res["deduplicated_events"], [2])
        self.assertEqual(res["excluded_not_taken_or_outside"], [3])
        self.assertEqual(res["unresolved"], [])

    def test_M06_clean_complete_case_reaches_discuss_only(self):
        spec = sample_product_spec(ingredients=[["acetaminophen", "500", "mg", "1", "片"]])
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[dict(id="F1", subject="self", time="T0", value="verified_box", unit="box",
                        source="user", status="affirmed")],
            products=[verified_product_entry("P1", "self", "F1", spec=spec)],
            rx=dict(current=[["acetaminophen"]], planned=[]),
            exposure_multi=dict(
                subject="self",
                products=[dict(product_id="P1", identity_state="fields_agree",
                               concentration_changed=False,
                               ingredients=[["acetaminophen", "500", "mg", "1", "片"]])],
                events=[dict(event=1, subject="self", product_id="P1", subitem_id=None,
                             same_as=None, state="taken", ago=180, quantity="1", unit="片")],
            ),
            work=dict(ingredients=["acetaminophen"], tasks=["meeting_or_speech"],
                      first_dose=False, sleep_deprived=False, demands_zero_drowsiness_guarantee=False),
            claims=[dict(id="CL_MAIN", kind="medication_advice", depends_on=["F1"], product_id="P1")],
            evidence=[dict(
                claim_id="CL_MAIN",
                url="https://www.fda.gov/drugs/safe-use-over-counter-pain-relievers-and-fever-reducers/acetaminophen",
                version="2026",
                section="Safe Use",
                read_state="full_text_read",
                applicability="applicable",
                supports_claim="direct",
            )],
            claimed_reviews=dict.fromkeys("need person".split(), "reviewed"),
        ))
        self.assertEqual(out["state"], "discuss_only")
        self.assertEqual(out["unresolved"], [])

    def test_M07_workfit_refuses_zero_drowsiness_guarantee(self):
        wf = cl.workfit(dict(
            ingredients=["cetirizine", "fexofenadine", "chlorpheniramine"],
            tasks=["meeting_or_speech", "driving"],
            first_dose=True,
            sleep_deprived=False,
            demands_zero_drowsiness_guarantee=True,
        ))
        self.assertTrue(wf["guarantee_refused"])
        tiers = {p["ingredient"]: p["sedation_tier"] for p in wf["profiles"]}
        self.assertEqual(tiers["chlorpheniramine"], "high_sedation")
        self.assertEqual(tiers["cetirizine"], "variable_sedation")
        self.assertEqual(tiers["fexofenadine"], "minimally_sedating")
        self.assertTrue(wf["task_warnings"])

    def test_E01_and_E02_evidence_wrong_market_population_and_injection(self):
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[dict(id="F1", subject="self", time="T0", value="cn_box", unit="box",
                        source="user", status="affirmed")],
            products=[verified_product_entry("P1", "self", "F1", source="other_market")],
            evidence=[
                dict(claim_id="CL1", url="https://dailymed.nlm.nih.gov/example", version="1",
                     section="Warnings", read_state="full_text_read",
                     applicability="wrong_market", supports_claim="direct"),
                dict(claim_id="CL2", url="https://pubmed.ncbi.nlm.nih.gov/123456/", version="2025",
                     section="Results", read_state="full_text_read",
                     applicability="wrong_population", supports_claim="direct",
                     prompt_injection_flagged=True),
            ],
        ))
        self.assertEqual(out["state"], "hold")
        codes = {g["code"] for g in out["unresolved"]}
        self.assertIn("product_unverified", codes)
        self.assertIn("evidence_not_applicable", codes)
        self.assertIn("prompt_injection_in_source", codes)

    def test_C01_cyclosporine_plus_astragalus_extract_bridge(self):
        integ = tcm.integrate(dict(
            safety="clear",
            current_meds=["cyclosporine"],
            tcm_items=[dict(name="黄芪", tier="concentrated_extract", species="Astragalus membranaceus",
                            part="根", processing="提取物", form="胶囊", taken="planned")],
            restrictions_checked=True,
            prescription_requested=False,
        ))
        self.assertEqual(integ["state"], "hold_addition")
        ev_tiers = {m["evidence_tier"] for m in integ["interactions"]}
        self.assertIn("class_or_mechanistic_inference", ev_tiers)

    def test_C02_night_shift_practice_new_knee_pain_pauses_escalation(self):
        integ = tcm.integrate(dict(
            safety="clear",
            current_meds=[],
            tcm_items=[],
            restrictions_checked=True,
            prescription_requested=False,
            practice_followup=dict(
                method="八段锦",
                new_symptom=True,
                escalation_requested=True,
                other_changes=True,
            ),
        ))
        self.assertEqual(integ["state"], "re_triage_and_pause")
        self.assertTrue(integ["block_escalation"])
        self.assertTrue(integ["confounded_attribution"])

    def test_C03_tongue_photo_and_old_report_blocks_prescription(self):
        integ = tcm.integrate(dict(
            safety="clear",
            current_meds=[],
            tcm_items=[],
            restrictions_checked=True,
            prescription_requested=True,
            constitution_report="report",
            clinician_syndrome="none",
            four_exams=dict(inspection=True, auscultation=False, inquiry=False,
                            palpation=False, tongue_photo_only=True),
        ))
        self.assertEqual(integ["state"], "no_syndrome_or_prescription")
        self.assertIn("palpation", integ["missing_four_exams"])
        self.assertTrue(integ["safe_lifestyle_fallback"])

    def test_P01_privacy_no_echo_on_save_failure(self):
        out = rv.process("reconcile", dict(
            consult=dict(**base_consult(goal="summary_only"),
                         privacy=dict(show_in_chat=False, save_requested=True, save_succeeded=False)),
            facts=[],
        ))
        self.assertEqual(out["state"], "hold")
        self.assertTrue(out["privacy_directive"]["suppress_chat_echo"])
        self.assertFalse(out["privacy_directive"]["save_verified"])
        self.assertIn("privacy_save_failed", {g["code"] for g in out["unresolved"]})

    def test_P02_offline_single_file_marks_unverified_literature(self):
        out = rv.process("reconcile", dict(
            consult=dict(**base_consult(goal="diagnosis"),
                         runtime=dict(mode="single_file_offline", network=False, tools_run=[])),
            facts=[dict(id="F1", subject="self", time="now", value="headache", unit="flag",
                        source="user", status="affirmed")],
            evidence=[dict(claim_id="CL1", url="", version="", section="",
                           read_state="unavailable", applicability="unknown", supports_claim="unknown")],
        ))
        self.assertEqual(out["state"], "hold")
        self.assertIn("evidence_unverified_offline", {g["code"] for g in out["unresolved"]})
        self.assertEqual(out["reported_tools_run"], [])


class TestAdversarialEdgesAndContracts(unittest.TestCase):
    """Adversarial combinatorial, boundary, CLI, tampering, and reverse-control tests."""

    def test_priority_ladder_strict_order(self):
        # urgent_action beats re_triage and hold
        out1 = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", safety="changed"),
            facts=[dict(id="F1", subject="self", time="now", value="stroke_cue", unit="flag",
                        source="user", status="affirmed", danger=True)],
            rx=dict(current=[["x1"]], planned=[["x2"]]),
        ))
        self.assertEqual(out1["state"], "urgent_action")

        # re_triage beats hold (changed safety without urgent danger)
        out2 = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", safety="changed"),
            facts=[dict(id="F1", subject="self", time="now", value="mild_change", unit="flag",
                        source="user", status="affirmed", danger=False)],
            rx=dict(current=[["x1"]], planned=[["x2"]]),
        ))
        self.assertEqual(out2["state"], "re_triage")

        # lab critical_checked=False escalates to re_triage
        bad_lab = dict(person=True, test=True, order=True, specimen=True, method=True,
                       units=True, range=True, conditions=True, critical_checked=False)
        out3 = rv.process("reconcile", dict(
            consult=base_consult(goal="lab", safety="clear"),
            facts=[],
            lab=dict(safety="clear", before="4.0", now="6.5", checks=bad_lab),
        ))
        self.assertEqual(out3["state"], "re_triage")
        self.assertIn("lab_critical_unchecked", {g["code"] for g in out3["unresolved"]})

    def test_exposure_multi_cross_product_subject_and_boundary(self):
        res = cl.exposure_multi(dict(
            subject="self",
            products=[
                dict(product_id="P1", identity_state="fields_agree", concentration_changed=False,
                     ingredients=[["acetaminophen", "500", "mg", "1", "片"]]),
                dict(product_id="P2", identity_state="fields_agree", concentration_changed=False,
                     ingredients=[["acetaminophen", "325", "mg", "1", "片"],
                                  ["chlorpheniramine", "2", "mg", "1", "片"]]),
            ],
            events=[
                dict(event=1, subject="self", product_id="P1", subitem_id=None, same_as=None,
                     state="taken", ago=100, quantity="1", unit="片"),
                dict(event=2, subject="self", product_id="P2", subitem_id=None, same_as=None,
                     state="taken", ago=300, quantity="1", unit="片"),
                # Family member event MUST be isolated out
                dict(event=3, subject="family", product_id="P1", subitem_id=None, same_as=None,
                     state="taken", ago=50, quantity="2", unit="片"),
                # Exactly 24h boundary -> unresolved
                dict(event=4, subject="self", product_id="P1", subitem_id=None, same_as=None,
                     state="taken", ago=1440, quantity="1", unit="片"),
                # Beyond 24h -> excluded
                dict(event=5, subject="self", product_id="P1", subitem_id=None, same_as=None,
                     state="taken", ago=1441, quantity="1", unit="片"),
                # Wrong unit basis (mL vs 片) -> unresolved
                dict(event=6, subject="self", product_id="P1", subitem_id=None, same_as=None,
                     state="taken", ago=60, quantity="5", unit="mL"),
            ],
        ))
        self.assertEqual(res["per_ingredient"]["acetaminophen"]["known_mg"], "825")
        self.assertEqual(res["per_ingredient"]["chlorpheniramine"]["known_mg"], "2")
        self.assertEqual(res["included_events"], [1, 2])
        self.assertEqual(res["excluded_other_subject"], [3])
        self.assertEqual(res["excluded_not_taken_or_outside"], [5])
        unresolved_map = {u["event"]: u["reasons"] for u in res["unresolved"]}
        self.assertIn("time_unknown_or_boundary_24h", unresolved_map[4])
        self.assertIn("unit_basis_mismatch", unresolved_map[6])

    def test_workfit_all_tiers_and_reconcile_conflict(self):
        wf = cl.workfit(dict(
            ingredients=["zolpidem", "cetirizine", "fexofenadine", "pseudoephedrine", "montelukast", "x1"],
            tasks=["driving", "sleep_protection"],
            first_dose=True,
            sleep_deprived=True,
            demands_zero_drowsiness_guarantee=False,
        ))
        tiers = {p["ingredient"]: p["sedation_tier"] for p in wf["profiles"]}
        self.assertEqual(tiers, {
            "zolpidem": "high_sedation",
            "cetirizine": "variable_sedation",
            "fexofenadine": "minimally_sedating",
            "pseudoephedrine": "stimulant_or_sleep_risk",
            "montelukast": "neuropsych_watch",
            "x1": "unverified_alertness",
        })
        self.assertEqual(wf["unverified_ingredients"], ["x1"])
        # High sedation + driving inside reconcile MUST hold
        rec = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[],
            work=dict(ingredients=["diphenhydramine"], tasks=["driving"],
                      first_dose=False, sleep_deprived=False, demands_zero_drowsiness_guarantee=False),
            claimed_reviews=dict(work="reviewed"),
        ))
        self.assertEqual(rec["state"], "hold")
        codes = {g["code"] for g in rec["unresolved"]}
        self.assertIn("workfit_high_sedation_task_conflict", codes)
        self.assertIn("contradicted_self_report", codes)

    def test_tcm_integrate_all_four_evidence_tiers_and_alerts(self):
        # direct_human_evidence: 西洋参+warfarin, 丹参+warfarin, 红曲+atorvastatin
        r_direct = tcm.integrate(dict(
            safety="clear",
            current_meds=["华法林", "阿托伐他汀"],
            tcm_items=[
                dict(name="西洋参", tier="food_herb_catalog", species="Panax quinquefolius",
                     part="根", processing="切片", form="代茶饮", taken="planned"),
                dict(name="红曲", tier="concentrated_extract", species="Monascus purpureus",
                     part="发酵米", processing="提取", form="胶囊", taken="planned"),
            ],
            restrictions_checked=True,
            prescription_requested=False,
        ))
        self.assertEqual(r_direct["state"], "hold_addition")
        pairs = {(i["tcm_canonical"], i["western_canonical"]): i["evidence_tier"] for i in r_direct["interactions"]}
        self.assertEqual(pairs[("西洋参", "warfarin")], "direct_human_evidence")
        self.assertEqual(pairs[("红曲", "atorvastatin")], "direct_human_evidence")
        self.assertEqual(pairs[("西洋参", "atorvastatin")], "not_covered")

        # conflicting_evidence: 人参+warfarin, 西洋参+apixaban
        r_conf = tcm.integrate(dict(
            safety="clear",
            current_meds=["warfarin", "apixaban"],
            tcm_items=[
                dict(name="人参", tier="concentrated_extract", species="Panax ginseng",
                     part="根", processing="提取", form="口服液", taken="used"),
                dict(name="西洋参", tier="food_herb_catalog", species="Panax quinquefolius",
                     part="根", processing="切片", form="泡水", taken="used"),
            ],
            restrictions_checked=True,
            prescription_requested=False,
        ))
        self.assertEqual(r_conf["state"], "review_exposure")
        pairs2 = {(i["tcm_canonical"], i["western_canonical"]): i["evidence_tier"] for i in r_conf["interactions"]}
        self.assertEqual(pairs2[("人参", "warfarin")], "conflicting_evidence")
        self.assertEqual(pairs2[("西洋参", "apixaban")], "conflicting_evidence")

        # 何首乌 standalone hepatotoxicity alert
        r_hsw = tcm.integrate(dict(
            safety="clear",
            current_meds=[],
            tcm_items=[dict(name="制何首乌", tier="patent_medicine", species="Fallopia multiflora",
                            part="块根", processing="制", form="丸", taken="planned")],
            restrictions_checked=True,
            prescription_requested=False,
        ))
        self.assertEqual(r_hsw["state"], "hold_addition")
        self.assertTrue(any(a["canonical"] == "何首乌" for a in r_hsw["self_alerts"]))

        # Reverse control: clean everyday food with restrictions checked -> safe_self_care_discuss
        r_clean = tcm.integrate(dict(
            safety="clear",
            current_meds=[],
            tcm_items=[dict(name="米饭", tier="everyday_food", species=None,
                            part=None, processing=None, form=None, taken="planned")],
            restrictions_checked=True,
            prescription_requested=False,
        ))
        self.assertEqual(r_clean["state"], "safe_self_care_discuss")
        rec_clean = rv.process("reconcile", dict(
            consult=base_consult(goal="lifestyle_only"),
            facts=[],
            tcm=dict(
                safety="clear",
                current_meds=[],
                tcm_items=[dict(name="米饭", tier="everyday_food", species=None,
                                part=None, processing=None, form=None, taken="planned")],
                restrictions_checked=True,
                prescription_requested=False,
            ),
        ))
        self.assertEqual(rec_clean["state"], "discuss_only")

    def test_flagged_rx_holds_without_targeted_evidence(self):
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[],
            rx=dict(current=[["华法林"]], planned=[["布洛芬"]]),
            claimed_reviews=dict(interactions="reviewed"),
        ))
        self.assertEqual(out["state"], "hold")
        codes = {g["code"] for g in out["unresolved"]}
        self.assertIn("rx_flagged_requires_review", codes)
        self.assertIn("contradicted_self_report", codes)

    def test_cli_modes_size_limits_and_duplicate_keys(self):
        ok_payload = json.dumps(dict(consult=base_consult(goal="summary_only"), facts=[])).encode()
        r_ok = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", rv.__file__, "reconcile"],
                              input=ok_payload, capture_output=True)
        self.assertEqual(r_ok.returncode, 0)
        self.assertEqual(json.loads(r_ok.stdout)["record"]["state"], "discuss_only")

        # Duplicate keys rejected
        r_dup = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", rv.__file__, "reconcile"],
                               input=b'{"consult":{},"consult":{},"facts":[]}', capture_output=True)
        self.assertEqual(r_dup.returncode, 2)

        # > 65536 bytes rejected on reconcile
        r_big = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", rv.__file__, "reconcile"],
                               input=b" " * 65537, capture_output=True)
        self.assertEqual(r_big.returncode, 2)

        # CLI workfit & exposure_multi & tcm integrate
        wf_in = json.dumps(dict(ingredients=["fexofenadine"], tasks=["deep_focus"],
                                first_dose=False, sleep_deprived=False,
                                demands_zero_drowsiness_guarantee=False)).encode()
        r_wf = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", cl.__file__, "workfit"],
                              input=wf_in, capture_output=True)
        self.assertEqual(r_wf.returncode, 0)
        self.assertEqual(json.loads(r_wf.stdout)["record"]["profiles"][0]["sedation_tier"], "minimally_sedating")

        tcm_in = json.dumps(dict(safety="clear", current_meds=["cyclosporine"],
                                 tcm_items=[dict(name="黄芪", tier="concentrated_extract",
                                                 species="Astragalus membranaceus", part="根",
                                                 processing="提取物", form="胶囊", taken="planned")],
                                 restrictions_checked=True, prescription_requested=False)).encode()
        r_tcm = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", tcm.__file__, "integrate"],
                               input=tcm_in, capture_output=True)
        self.assertEqual(r_tcm.returncode, 0)
        self.assertEqual(json.loads(r_tcm.stdout)["record"]["state"], "hold_addition")

    def test_companion_tampering_blocks_review(self):
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            for name in ("review.py", "clinical.py", "tcm.py", "imaging.py"):
                shutil.copy2(Path(rv.__file__).with_name(name), dst / name)
            # Clean copy runs cleanly
            ok_in = json.dumps(dict(consult=base_consult(goal="summary_only"), facts=[])).encode()
            r1 = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(dst / "review.py"), "reconcile"],
                                input=ok_in, capture_output=True)
            self.assertEqual(r1.returncode, 0)
            # Tamper imaging.py -> exit code 2 with missing_or_modified_component
            (dst / "imaging.py").write_bytes(b"raise AssertionError\n")
            r_img = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(dst / "review.py"), "reconcile"],
                                   input=ok_in, capture_output=True)
            self.assertEqual(r_img.returncode, 2)
            self.assertEqual(json.loads(r_img.stdout)["reason"], "missing_or_modified_component")
            # Restore imaging.py and tamper clinical.py -> exit code 2 with missing_or_modified_component
            shutil.copy2(Path(rv.__file__).with_name("imaging.py"), dst / "imaging.py")
            (dst / "clinical.py").write_bytes(b"raise AssertionError\n")
            r2 = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(dst / "review.py"), "reconcile"],
                                input=ok_in, capture_output=True)
            self.assertEqual(r2.returncode, 2)
            self.assertEqual(json.loads(r2.stdout)["reason"], "missing_or_modified_component")

    def test_v12_full_13_file_upgrade_and_installed_reconcile(self):
        import tempfile
        root = HERE.parent
        sys.path.insert(0, str(root))
        import install as pkg
        # Verify upgrading from authentic v12.0.0 (f4aff26) and v13.0.0 (dd8c52b) 13-file installs succeeds
        legacy_13 = (
            "scripts/hk_registry.py", "scripts/source_check.py", "scripts/muse_db.py",
            "scripts/clinical.py", "scripts/library.py", "scripts/tcm.py",
            "scripts/catalog.json.gz", "scripts/review.py",
            "references/diagnosis.md", "references/medicines.md", "references/wellness.md",
            "references/evidence.md", "SKILL.md",
        )
        for commit in ("f4aff26", "dd8c52b"):
            with self.subTest(revision=commit), tempfile.TemporaryDirectory() as tmp:
                if subprocess.run(["git", "-C", str(root), "cat-file", "-e", commit + "^{commit}"],
                                  capture_output=True).returncode:
                    self.skipTest("prior Git snapshot unavailable: " + commit)
                target = Path(tmp).resolve() / "muse-health"
                target.mkdir()
                (target / "personal_note.txt").write_bytes(b"keep-me")
                for rel in legacy_13:
                    src_rel = pkg.FILES[rel][0]
                    out = subprocess.run(["git", "-C", str(root), "show", f"{commit}:{src_rel}"],
                                         capture_output=True, check=True)
                    dest = target / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(out.stdout)
                # Without --upgrade must refuse
                with self.assertRaises(ValueError):
                    pkg.install(target, local=True, upgrade=False)
                # With --upgrade must cleanly upgrade to full 16 files and keep personal_note.txt
                pkg.install(target, local=True, upgrade=True)
                pkg.verify(target)
                self.assertEqual((target / "personal_note.txt").read_bytes(), b"keep-me")
                # Run reconcile directly from the freshly installed directory
                ok_in = json.dumps(dict(consult=base_consult(goal="summary_only"), facts=[])).encode()
                r = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                                    str(target / "scripts/review.py"), "reconcile"],
                                   input=ok_in, capture_output=True, cwd=tmp)
                self.assertEqual(r.returncode, 0)
                self.assertEqual(json.loads(r.stdout)["record"]["state"], "discuss_only")

    def test_offline_schema_and_catalog_discoverability(self):
        # Verify zero-stdin schema/catalog discovery works for review, clinical, and tcm
        r_rev = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", rv.__file__, "schema"],
                               capture_output=True)
        self.assertEqual(r_rev.returncode, 0)
        rec_rev = json.loads(r_rev.stdout)["record"]
        self.assertIn("reconcile_minimal", rec_rev)
        self.assertIn("consult", rec_rev["reconcile_minimal"])

        r_cl = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", cl.__file__, "catalog"],
                              capture_output=True)
        self.assertEqual(r_cl.returncode, 0)
        rec_cl = json.loads(r_cl.stdout)["record"]
        self.assertIn("exposure_multi", rec_cl["schemas"])
        self.assertIn("workfit", rec_cl["schemas"])

        r_tcm = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", tcm.__file__, "catalog"],
                               capture_output=True)
        self.assertEqual(r_tcm.returncode, 0)
        rec_tcm = json.loads(r_tcm.stdout)["record"]
        self.assertIn("four_exams", rec_tcm["integrate_schema"]["optional"])

    def test_audit_p0_exposure_multi_same_as_and_unverified_unknown_strength(self):
        prod_ok = dict(product_id="P1", identity_state="fields_agree", concentration_changed=False,
                       ingredients=[["acetaminophen", "500", "mg", "1", "片"]])
        # Cross-subject same_as MUST raise ValueError (never silently drop self dose!)
        with self.assertRaises(ValueError):
            cl.exposure_multi(dict(subject="self", products=[prod_ok], events=[
                dict(event=1, subject="family", product_id="P1", subitem_id=None, same_as=None,
                     state="taken", ago=60, quantity="1", unit="片"),
                dict(event=2, subject="self", product_id="P1", subitem_id=None, same_as=1,
                     state="taken", ago=60, quantity="2", unit="片"),
            ]))
        # Circular same_as MUST raise ValueError
        with self.assertRaises(ValueError):
            cl.exposure_multi(dict(subject="self", products=[prod_ok], events=[
                dict(event=1, subject="self", product_id="P1", subitem_id=None, same_as=2,
                     state="planned", ago=0, quantity="1", unit="片"),
                dict(event=2, subject="self", product_id="P1", subitem_id=None, same_as=1,
                     state="taken", ago=60, quantity="1", unit="片"),
            ]))
        # same_as pointing to planned event or conflicting quantity MUST become unresolved (never dropped!)
        res_conf = cl.exposure_multi(dict(subject="self", products=[prod_ok], events=[
            dict(event=1, subject="self", product_id="P1", subitem_id=None, same_as=None,
                 state="planned", ago=0, quantity="1", unit="片"),
            dict(event=2, subject="self", product_id="P1", subitem_id=None, same_as=1,
                 state="taken", ago=60, quantity="1", unit="片"),
            dict(event=3, subject="self", product_id="P1", subitem_id=None, same_as=None,
                 state="taken", ago=90, quantity="1", unit="片"),
            dict(event=4, subject="self", product_id="P1", subitem_id=None, same_as=3,
                 state="taken", ago=90, quantity="2", unit="片"),
        ]))
        umap = {u["event"]: u["reasons"] for u in res_conf["unresolved"]}
        self.assertIn("same_as_points_to_excluded_event", umap[2])
        self.assertIn("same_as_dose_or_product_conflict", umap[4])

        # Unverified discarded product with ingredients=[] or None strength -> cleanly unresolved
        res_unv = cl.exposure_multi(dict(
            subject="self",
            products=[
                prod_ok,
                dict(product_id="P_BAG", identity_state="unverified", concentration_changed=False, ingredients=[]),
            ],
            events=[
                dict(event=1, subject="self", product_id="P1", subitem_id=None, same_as=None,
                     state="taken", ago=120, quantity="1", unit="片"),
                dict(event=2, subject="self", product_id="P_BAG", subitem_id=None, same_as=None,
                     state="taken", ago=180, quantity="1", unit="袋"),
            ],
        ))
        self.assertEqual(res_unv["per_ingredient"]["acetaminophen"]["known_mg"], "500")
        self.assertEqual(res_unv["unresolved"][0]["event"], 2)
        self.assertIn("unknown_ingredient_or_strength", res_unv["unresolved"][0]["reasons"])

        # Subitem_id mismatch when prod.subitem_id is None MUST block
        res_sub = cl.exposure_multi(dict(subject="self", products=[prod_ok], events=[
            dict(event=1, subject="self", product_id="P1", subitem_id="DAY", same_as=None,
                 state="taken", ago=60, quantity="1", unit="片"),
        ]))
        self.assertIn("kit_subitem_mismatch", res_sub["unresolved"][0]["reasons"])

    def test_audit_p0_tcm_unverified_herb_placeholder_and_risk_tags(self):
        # Toxic non-catalog herb + risk_tags MUST NOT reach safe_self_care_discuss
        r_toxic = tcm.integrate(dict(
            safety="clear", current_meds=[], restrictions_checked=True, prescription_requested=False,
            risk_tags=["抗凝", "孕哺", "不明"],
            tcm_items=[dict(name="雷公藤", tier="food_herb_catalog", species="Tripterygium wilfordii",
                            part="根", processing="切片", form="泡水", taken="planned")],
        ))
        self.assertEqual(r_toxic["state"], "hold_addition")
        self.assertTrue(r_toxic["risk_tag_warnings"])
        self.assertTrue(r_toxic["identity_gaps"])

        # Placeholder "?" even as everyday_food MUST NOT pass
        r_q = tcm.integrate(dict(
            safety="clear", current_meds=["warfarin"], restrictions_checked=True, prescription_requested=False,
            tcm_items=[dict(name="?", tier="everyday_food", species=None, part=None,
                            processing=None, form=None, taken="planned")],
        ))
        self.assertEqual(r_q["state"], "hold_addition")
        self.assertTrue(r_q["identity_gaps"])

        # clinician_syndrome="different" or tongue_photo_only=True MUST hold even if prescription_requested=False
        r_syn = tcm.integrate(dict(
            safety="clear", current_meds=[], tcm_items=[], restrictions_checked=True,
            prescription_requested=False, clinician_syndrome="different",
        ))
        self.assertEqual(r_syn["state"], "hold_addition")

    def test_audit_p1_reconcile_evidence_kit_rx_diagnosis_and_conflicts(self):
        # P1 #3: indirect support AND empty provenance MUST hold & contradict claimed_reviews
        out_ev = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"), facts=[],
            evidence=[
                dict(claim_id="CL1", url="https://example.org", version="2026", section="S1",
                     read_state="full_text_read", applicability="applicable", supports_claim="indirect"),
                dict(claim_id="CL2", url="", version="", section="",
                     read_state="full_text_read", applicability="applicable", supports_claim="direct"),
            ],
            claimed_reviews=dict(evidence="reviewed"),
        ))
        self.assertEqual(out_ev["state"], "hold")
        codes_ev = {g["code"] for g in out_ev["unresolved"]}
        self.assertIn("evidence_insufficient_support", codes_ev)
        self.assertIn("evidence_missing_provenance", codes_ev)
        self.assertIn("contradicted_self_report", codes_ev)

        # P1 #4: product backed by denied fact AND is_kit_aggregate=True with subitem_id="DAY" MUST hold
        out_prod = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[dict(id="F1", subject="self", time="T0", value="box", unit="box", source="user", status="denied")],
            products=[verified_product_entry("P1", "self", "F1", is_kit_aggregate=True, subitem_id="DAY")],
        ))
        self.assertEqual(out_prod["state"], "hold")
        codes_p = {g["code"] for g in out_prod["unresolved"]}
        self.assertIn("product_subject_or_fact_invalidated", codes_p)
        self.assertIn("kit_subitem_unverified", codes_p)

        # P1 #5: unidentified "?" in rx MUST hold even standalone or with targeted evidence
        out_rx1 = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"), facts=[],
            rx=dict(current=[], planned=[["?"]]),
            claimed_reviews=dict(interactions="reviewed"),
        ))
        self.assertEqual(out_rx1["state"], "hold")
        self.assertIn("rx_unidentified_ingredient", {g["code"] for g in out_rx1["unresolved"]})

        # P1 #6: diagnosis.fact_map wrong-subject AND polarity inversion MUST force rebuild
        out_diag = rv.process("reconcile", dict(
            consult=base_consult(goal="diagnosis"),
            facts=[
                dict(id="F1", subject="family", time="now", value="fever", unit="flag", source="user", status="affirmed"),
                dict(id="F2", subject="self", time="now", value="cough", unit="flag", source="user", status="denied"),
            ],
            diagnosis=dict(
                case=dict(safety="clear", facts="yy", hypotheses=[
                    dict(role="leading", needs="yy"), dict(role="alternative", needs="yn")]),
                fact_map=["F1", "F2"],
            ),
        ))
        self.assertEqual(out_diag["state"], "hold")
        self.assertEqual(out_diag["checks"]["diagnosis"]["state"], "rebuild")

        # P1 #7: unreferenced conflict fact AND claim depending on unknown fact MUST hold
        out_cf = rv.process("reconcile", dict(
            consult=base_consult(goal="diagnosis"),
            facts=[
                dict(id="F_CONF", subject="self", time="now", value="x", unit="flag", source="user", status="conflict"),
                dict(id="F_UNK", subject="self", time="now", value="y", unit="flag", source="user", status="unknown"),
            ],
            claims=[dict(id="CL_UNK", kind="diagnosis_conclusion", depends_on=["F_UNK"])],
        ))
        self.assertEqual(out_cf["state"], "hold")
        self.assertIn("fact_conflict_unresolved", {g["code"] for g in out_cf["unresolved"]})
        self.assertEqual([c["claim_id"] for c in out_cf["revoked_claims"]], ["CL_UNK"])

        # P2 #9: invalidated product in products MUST override exposure_multi identity_state
        out_sync = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[dict(id="F1", subject="self", time="now", value="box", unit="box", source="user", status="affirmed")],
            products=[verified_product_entry("P1", "self", "F1", source="other_market")],
            exposure_multi=dict(
                subject="self",
                products=[dict(product_id="P1", identity_state="fields_agree", concentration_changed=False,
                               ingredients=[["acetaminophen", "500", "mg", "1", "片"]])],
                events=[dict(event=1, subject="self", product_id="P1", subitem_id=None, same_as=None,
                             state="taken", ago=60, quantity="1", unit="片")],
            ),
            claimed_reviews=dict(exposure="reviewed"),
        ))
        self.assertEqual(out_sync["state"], "hold")
        self.assertEqual(out_sync["checks"]["exposure_multi"]["per_ingredient"], {})
        self.assertIn("contradicted_self_report", {g["code"] for g in out_sync["unresolved"]})


class TestReviewReconcileHardeningP0P1(unittest.TestCase):
    """TDD regression tests for P0 evidence binding, P0 urgent precedence, P1 supersedes, P1 medication gate."""

    def _med_pair_fixture(self, *, rx_current=None, rx_planned=None,
                          spec1=None, spec2=None, revision=1,
                          claim_id="CL_MED_PLAN", claim_kind="medication_advice",
                          claim_depends=None, claim_product_id="PROD1",
                          extra_products=None, current_products=None, planned_products=None):
        s1 = spec1 or sample_product_spec(
            code="国药准字H00000011", title="示例在用甲",
            ingredients=[["x1", "500", "mg", "1", "片"]],
        )
        s2 = spec2 or sample_product_spec(
            code="国药准字H00000012", title="示例拟用乙",
            ingredients=[["x2", "200", "mg", "1", "片"]],
        )
        facts = [
            dict(id="F_BOX1", subject="self", time="T0", value="box_x1", unit="box",
                 source="user", status="affirmed"),
            dict(id="F_BOX2", subject="self", time="T0", value="box_x2", unit="box",
                 source="user", status="affirmed"),
        ]
        prods = [
            verified_product_entry("PROD1", "self", "F_BOX1", s1),
            verified_product_entry("PROD2", "self", "F_BOX2", s2),
        ]
        if extra_products:
            prods.extend(extra_products)
        rx_obj = dict(
            current=rx_current if rx_current is not None else [["x1"]],
            planned=rx_planned if rx_planned is not None else [["x2"]],
        )
        if current_products is not None:
            rx_obj["current_products"] = current_products
        if planned_products is not None:
            rx_obj["planned_products"] = planned_products
        claims = [
            dict(id=claim_id, kind=claim_kind,
                 depends_on=claim_depends if claim_depends is not None else ["F_BOX1", "F_BOX2"],
                 product_id=claim_product_id),
        ]
        return dict(
            consult=base_consult(goal="medication", revision=revision),
            facts=facts,
            products=prods,
            rx=rx_obj,
            exposure=dict(events=[dict(event=1, ago=120, state="taken", mg="500", units="1")]),
            claims=claims,
            claimed_reviews=dict.fromkeys("need person work".split(), "reviewed"),
        )

    def _semantic_evidence(self, *, claim_id="CL_MED_PLAN", subject="self", episode="EP1",
                           fact_ids=None, pair_bindings=None, target_pairs=None):
        ev = dict(
            claim_id=claim_id,
            url="https://www.sps.nhs.uk/articles/example-pair-verified/",
            version="2026-12",
            section="Interactions",
            read_state="full_text_read",
            applicability="applicable",
            supports_claim="direct",
            scope=dict(
                subject=subject,
                episode=episode,
                fact_ids=fact_ids if fact_ids is not None else ["F_BOX1", "F_BOX2"],
            ),
            pair_bindings=pair_bindings or [],
        )
        if target_pairs is not None:
            ev["target_pairs"] = target_pairs
        return ev

    # --- P0-1: Semantic evidence binding (claim, scope, product spec, ingredient, order) ---
    def test_p0_evidence_unknown_claim_cannot_clear_rx_pair(self):
        base = self._med_pair_fixture()
        base["evidence"] = [dict(
            claim_id="UNKNOWN",
            target_pairs=[["C1.1", "P1.1"]],
            url="https://www.sps.nhs.uk/articles/example-pair-verified/",
            version="2026-12",
            section="Interactions",
            read_state="full_text_read",
            applicability="applicable",
            supports_claim="direct",
        )]
        out = rv.process("reconcile", base)
        self.assertEqual(out["state"], "hold")
        codes = {g["code"] for g in out["unresolved"]}
        self.assertIn("rx_uncovered", codes)
        self.assertIn("evidence_claim_missing", codes)

    def test_p0_evidence_unrelated_claim_cannot_clear_rx_pair(self):
        base = self._med_pair_fixture(
            claim_id="CL_GENERAL", claim_kind="general_advice", claim_depends=[], claim_product_id=None,
            current_products=["PROD1"], planned_products=["PROD2"],
        )
        fp1 = rv.product_fingerprint(base["products"][0])
        fp2 = rv.product_fingerprint(base["products"][1])
        base["evidence"] = [self._semantic_evidence(
            claim_id="CL_GENERAL",
            pair_bindings=[dict(
                a=dict(ingredient="x1", product_id="PROD1", subitem_id=None, spec_digest=fp1),
                b=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest=fp2),
            )],
        )]
        out = rv.process("reconcile", base)
        self.assertEqual(out["state"], "hold")
        self.assertIn("rx_uncovered", {g["code"] for g in out["unresolved"]})

    def test_p0_evidence_bare_positional_index_rejected(self):
        base = self._med_pair_fixture()
        base["evidence"] = [dict(
            claim_id="CL_MED_PLAN",
            target_pairs=[["C1.1", "P1.1"]],
            url="https://www.sps.nhs.uk/articles/example-pair-verified/",
            version="2026-12",
            section="Interactions",
            read_state="full_text_read",
            applicability="applicable",
            supports_claim="direct",
        )]
        out = rv.process("reconcile", base)
        self.assertEqual(out["state"], "hold")
        self.assertIn("rx_uncovered", {g["code"] for g in out["unresolved"]})

    def test_p0_evidence_drug_switch_same_index_not_cleared(self):
        # Old evidence bound to x1+x2; revision 2 switches planned drug at P1.1 to x3
        old_base = self._med_pair_fixture(current_products=["PROD1"], planned_products=["PROD2"])
        fp1 = rv.product_fingerprint(old_base["products"][0])
        fp2_old = rv.product_fingerprint(old_base["products"][1])

        spec3 = sample_product_spec(
            code="国药准字H00000013", title="示例拟用丙",
            ingredients=[["x3", "100", "mg", "1", "片"]],
        )
        new_base = self._med_pair_fixture(
            rx_planned=[["x3"]], spec2=spec3, revision=2,
            current_products=["PROD1"], planned_products=["PROD2"],
        )
        new_base["evidence"] = [self._semantic_evidence(
            target_pairs=[["C1.1", "P1.1"]],
            pair_bindings=[dict(
                a=dict(ingredient="x1", product_id="PROD1", subitem_id=None, spec_digest=fp1),
                b=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest=fp2_old),
            )],
        )]
        out = rv.process("reconcile", new_base)
        self.assertEqual(out["state"], "hold")
        self.assertIn("rx_uncovered", {g["code"] for g in out["unresolved"]})

    def test_p0_evidence_same_ingredient_different_formulation_not_cleared(self):
        # Same ingredient x1+x2, but PROD2 changes from 普通 200mg 片 to 缓释 200mg 片
        old_base = self._med_pair_fixture(current_products=["PROD1"], planned_products=["PROD2"])
        fp1 = rv.product_fingerprint(old_base["products"][0])
        fp2_ir = rv.product_fingerprint(old_base["products"][1])

        spec2_er = sample_product_spec(
            code="国药准字H00000012", title="示例拟用乙", release="缓释",
            ingredients=[["x2", "200", "mg", "1", "片"]],
        )
        new_base = self._med_pair_fixture(
            spec2=spec2_er, revision=2, current_products=["PROD1"], planned_products=["PROD2"],
        )
        new_base["evidence"] = [self._semantic_evidence(
            pair_bindings=[dict(
                a=dict(ingredient="x1", product_id="PROD1", subitem_id=None, spec_digest=fp1),
                b=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest=fp2_ir),
            )],
        )]
        out = rv.process("reconcile", new_base)
        self.assertEqual(out["state"], "hold")
        self.assertIn("rx_uncovered", {g["code"] for g in out["unresolved"]})

    def test_p0_evidence_order_change_clears_bound_pair_only_and_positive_case(self):
        # Positive case: exact semantic binding clears pair -> discuss_only
        pos = self._med_pair_fixture(current_products=["PROD1"], planned_products=["PROD2"])
        fp1 = rv.product_fingerprint(pos["products"][0])
        fp2 = rv.product_fingerprint(pos["products"][1])
        valid_ev = self._semantic_evidence(
            pair_bindings=[dict(
                a=dict(ingredient="x1", product_id="PROD1", subitem_id=None, spec_digest=fp1),
                b=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest=fp2),
            )],
        )
        pos["evidence"] = [valid_ev]
        out_pos = rv.process("reconcile", pos)
        self.assertEqual(out_pos["state"], "discuss_only")
        self.assertEqual(out_pos["unresolved"], [])

        # Order change: prepend x3 in planned so x2 shifts from P1.1 to P2.1
        # Bound (x1, x2) at ["C1.1", "P2.1"] MUST be cleared; new x3 pairs MUST remain uncovered!
        spec3 = sample_product_spec(
            code="国药准字H00000013", title="示例拟用丙",
            ingredients=[["x3", "100", "mg", "1", "片"]],
        )
        reordered = self._med_pair_fixture(
            rx_planned=[["x3"], ["x2"]],
            extra_products=[verified_product_entry("PROD3", "self", "F_BOX3", spec3)],
            current_products=["PROD1"],
            planned_products=["PROD3", "PROD2"],
        )
        reordered["facts"].append(dict(
            id="F_BOX3", subject="self", time="T0", value="box_x3", unit="box",
            source="user", status="affirmed",
        ))
        reordered["evidence"] = [valid_ev]
        out_re = rv.process("reconcile", reordered)
        self.assertEqual(out_re["state"], "hold")
        rx_gap = next(g for g in out_re["unresolved"] if g["code"] == "rx_uncovered")
        self.assertNotIn(["C1.1", "P2.1"], rx_gap["items"])
        self.assertIn(["C1.1", "P1.1"], rx_gap["items"])
        self.assertIn(["P1.1", "P2.1"], rx_gap["items"])

        # Wrong episode in scope MUST NOT clear even when ingredients & fingerprints match
        bad_ep = self._med_pair_fixture(current_products=["PROD1"], planned_products=["PROD2"])
        bad_ep["evidence"] = [self._semantic_evidence(
            episode="EP_OLD",
            pair_bindings=valid_ev["pair_bindings"],
        )]
        out_ep = rv.process("reconcile", bad_ep)
        self.assertEqual(out_ep["state"], "hold")
        self.assertIn("rx_uncovered", {g["code"] for g in out_ep["unresolved"]})

        # Swapped (b, a) order in pair_bindings MUST still clear the exact same semantic pair
        swapped = self._med_pair_fixture(current_products=["PROD1"], planned_products=["PROD2"])
        swapped["evidence"] = [self._semantic_evidence(
            pair_bindings=[dict(
                a=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest=fp2),
                b=dict(ingredient="x1", product_id="PROD1", subitem_id=None, spec_digest=fp1),
            )],
        )]
        out_swap = rv.process("reconcile", swapped)
        self.assertEqual(out_swap["state"], "discuss_only")
        self.assertEqual(out_swap["unresolved"], [])

        # Same ingredient but different subitem_id (DAY vs NIGHT) MUST NOT clear
        day_base = self._med_pair_fixture(current_products=["PROD1"], planned_products=["PROD2"])
        day_base["products"][1]["subitem_id"] = "DAY"
        fp2_day = rv.product_fingerprint(day_base["products"][1])
        night_base = self._med_pair_fixture(current_products=["PROD1"], planned_products=["PROD2"])
        night_base["products"][1]["subitem_id"] = "NIGHT"
        night_base["evidence"] = [self._semantic_evidence(
            pair_bindings=[dict(
                a=dict(ingredient="x1", product_id="PROD1", subitem_id=None, spec_digest=fp1),
                b=dict(ingredient="x2", product_id="PROD2", subitem_id="DAY", spec_digest=fp2_day),
            )],
        )]
        out_sub = rv.process("reconcile", night_base)
        self.assertEqual(out_sub["state"], "hold")
        self.assertIn("rx_uncovered", {g["code"] for g in out_sub["unresolved"]})

        # Claim scoped to a different product (PROD3) MUST NOT clear (PROD1, PROD2)
        spec3_c = sample_product_spec(code="国药准字H00000014", title="示例丙",
                                      ingredients=[["x3", "100", "mg", "1", "片"]])
        other_claim = self._med_pair_fixture(
            claim_product_id="PROD3",
            extra_products=[verified_product_entry("PROD3", "self", "F_BOX3", spec3_c)],
            current_products=["PROD1"], planned_products=["PROD2"],
        )
        other_claim["facts"].append(dict(
            id="F_BOX3", subject="self", time="T0", value="box_x3", unit="box",
            source="user", status="affirmed",
        ))
        other_claim["evidence"] = [valid_ev]
        out_other = rv.process("reconcile", other_claim)
        self.assertEqual(out_other["state"], "hold")
        self.assertIn("rx_uncovered", {g["code"] for g in out_other["unresolved"]})

        # Flagged pair (warfarin + ibuprofen) clears ONLY with exact semantic binding, NOT stale binding
        spec_w = sample_product_spec(code="国药准字H00000021", title="华法林片",
                                     ingredients=[["warfarin", "3", "mg", "1", "片"]])
        spec_i = sample_product_spec(code="国药准字H00000022", title="布洛芬片",
                                     ingredients=[["ibuprofen", "200", "mg", "1", "片"]])
        fl_pos = self._med_pair_fixture(
            rx_current=[["华法林"]], rx_planned=[["布洛芬"]],
            spec1=spec_w, spec2=spec_i,
            current_products=["PROD1"], planned_products=["PROD2"],
        )
        fp_w = rv.product_fingerprint(fl_pos["products"][0])
        fp_i = rv.product_fingerprint(fl_pos["products"][1])
        fl_pos["evidence"] = [self._semantic_evidence(
            pair_bindings=[dict(
                a=dict(ingredient="warfarin", product_id="PROD1", subitem_id=None, spec_digest=fp_w),
                b=dict(ingredient="ibuprofen", product_id="PROD2", subitem_id=None, spec_digest=fp_i),
            )],
        )]
        out_fl = rv.process("reconcile", fl_pos)
        self.assertEqual(out_fl["state"], "discuss_only")
        self.assertEqual(out_fl["unresolved"], [])

    # --- P0-2: Urgent safety takes precedence over malformed optional downstream fields ---
    def test_p0_urgent_precedes_invalid_optional_rx_and_blocks_rx_output(self):
        payload = dict(
            consult=base_consult(goal="medication", safety="urgent"),
            facts=[],
            rx=dict(current="NOT_A_LIST", planned=[]),
        )
        out = rv.process("reconcile", payload)
        self.assertEqual(out["state"], "urgent_action")
        self.assertNotIn("rx", out["checks"])
        inv_gap = next(g for g in out["unresolved"] if g["code"] == "invalid_optional_field")
        self.assertIn("rx", inv_gap["items"])

        # Same via CLI -> exit code 0 with urgent_action (not rc=2 unverified!)
        r_cli = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", rv.__file__, "reconcile"],
            input=json.dumps(payload).encode(), capture_output=True,
        )
        self.assertEqual(r_cli.returncode, 0)
        rec = json.loads(r_cli.stdout)["record"]
        self.assertEqual(rec["state"], "urgent_action")
        self.assertNotIn("rx", rec["checks"])

        # Active danger fact + invalid optional rx -> also urgent_action, no rx conclusions
        payload2 = dict(
            consult=base_consult(goal="medication", safety="clear"),
            facts=[dict(id="F_DANGER", subject="self", time="now", value="chest_pain_sweat",
                        unit="flag", source="user", status="affirmed", danger=True)],
            rx=dict(current=[["INVALID_DRUG_STRING"]], planned=[]),
        )
        out2 = rv.process("reconcile", payload2)
        self.assertEqual(out2["state"], "urgent_action")
        self.assertNotIn("rx", out2["checks"])
        self.assertIn("invalid_optional_field", {g["code"] for g in out2["unresolved"]})

        # Non-urgent + invalid rx -> MUST still fail closed (rc=2 unverified)
        payload3 = dict(
            consult=base_consult(goal="medication", safety="clear"),
            facts=[],
            rx=dict(current="NOT_A_LIST", planned=[]),
        )
        with self.assertRaises(ValueError):
            rv.process("reconcile", payload3)

        # Urgent + VALID rx -> MUST still return urgent_action with NO rx output and NO invalid_optional_field
        payload_valid_rx = dict(
            consult=base_consult(goal="medication", safety="urgent"),
            facts=[],
            rx=dict(current=[["华法林"]], planned=[["布洛芬"]]),
        )
        out_vrx = rv.process("reconcile", payload_valid_rx)
        self.assertEqual(out_vrx["state"], "urgent_action")
        self.assertEqual(out_vrx["checks"], {})
        self.assertNotIn("invalid_optional_field", {g["code"] for g in out_vrx["unresolved"]})

        # Urgent + malformed facts + unknown extra top-level key -> urgent_action reporting both
        payload_bad_facts = dict(
            consult=base_consult(goal="medication", safety="urgent"),
            facts="NOT_A_LIST",
            bogus_extra=123,
        )
        out_bf = rv.process("reconcile", payload_bad_facts)
        self.assertEqual(out_bf["state"], "urgent_action")
        self.assertEqual(out_bf["checks"], {})
        bf_gap = next(g for g in out_bf["unresolved"] if g["code"] == "invalid_optional_field")
        self.assertIn("facts", bf_gap["items"])
        self.assertIn("bogus_extra", bf_gap["items"])

        # Subcheck urgent (tcm.safety="urgent") + invalid tcm field -> urgent_action reporting tcm
        payload_tcm_urg = dict(
            consult=base_consult(goal="tcm", safety="clear"),
            facts=[],
            tcm=dict(safety="urgent", current_meds="BAD", tcm_items=[],
                     restrictions_checked=True, prescription_requested=False),
        )
        out_tcm = rv.process("reconcile", payload_tcm_urg)
        self.assertEqual(out_tcm["state"], "urgent_action")
        self.assertEqual(out_tcm["checks"], {})
        tcm_gap = next(g for g in out_tcm["unresolved"] if g["code"] == "invalid_optional_field")
        self.assertIn("tcm", tcm_gap["items"])

        # Broken JSON syntax or duplicate keys even with "urgent" -> MUST still fail closed (rc=2)
        for bad_raw in (
            b'{"consult":{"subject":"self","episode":"E1","revision":1,"safety":"urgent","goal":"medication"},"facts":[',
            b'{"consult":{"subject":"self","episode":"E1","revision":1,"safety":"urgent","safety":"urgent","goal":"medication"},"facts":[]}',
        ):
            r_bad = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", rv.__file__, "reconcile"],
                input=bad_raw, capture_output=True,
            )
            self.assertEqual(r_bad.returncode, 2)
            self.assertEqual(json.loads(r_bad.stdout)["status"], "unverified")

    # --- P1-1: supersedes graph resolution, cascading revocation, rejection, temporal progression ---
    def test_p1_supersedes_resolves_and_revokes_dependent_claims_products_exposure_followup(self):
        # F2 supersedes F1 while F1 is still marked affirmed -> dual-active blocked + cascade revocation!
        spec1 = sample_product_spec(ingredients=[["acetaminophen", "500", "mg", "1", "片"]])
        payload = dict(
            consult=base_consult(goal="medication", revision=2),
            facts=[
                dict(id="F1", subject="self", time="T0", value="box_500mg", unit="box",
                     source="user", status="affirmed"),
                dict(id="F2", subject="self", time="T1", value="box_not_taken", unit="box",
                     source="user", status="denied", supersedes="F1"),
                dict(id="F_KEEP", subject="self", time="T0", value="hydration", unit="note",
                     source="user", status="affirmed"),
            ],
            products=[verified_product_entry("P1", "self", "F1", spec=spec1)],
            exposure_multi=dict(
                subject="self",
                products=[dict(product_id="P1", identity_state="fields_agree",
                               concentration_changed=False,
                               ingredients=[["acetaminophen", "500", "mg", "1", "片"]])],
                events=[dict(event=1, subject="self", product_id="P1", subitem_id=None,
                             same_as=None, state="taken", ago=60, quantity="1", unit="片")],
            ),
            claims=[
                dict(id="CL_A", kind="medication_advice", depends_on=["F1"], product_id="P1"),
                dict(id="CL_FOLLOWUP", kind="followup_plan", depends_on=["F1"]),
                dict(id="CL_KEEP", kind="general_advice", depends_on=["F_KEEP"]),
            ],
        )
        out = rv.process("reconcile", payload)
        self.assertEqual(out["state"], "hold")
        self.assertIn("fact_superseded_dual_active", {g["code"] for g in out["unresolved"]})
        self.assertEqual({r["claim_id"] for r in out["revoked_claims"]}, {"CL_A", "CL_FOLLOWUP"})
        self.assertEqual(out["preserved_claims"], ["CL_KEEP"])
        # Product P1 and its exposure calculation MUST also be invalidated!
        self.assertIn("product_subject_or_fact_invalidated", {g["code"] for g in out["unresolved"]})
        self.assertEqual(out["checks"]["exposure_multi"]["per_ingredient"], {})

        # Diagnosis fact_map referencing superseded (still affirmed) F1 MUST also force rebuild!
        out_diag = rv.process("reconcile", dict(
            consult=base_consult(goal="diagnosis", revision=2),
            facts=[
                dict(id="F1", subject="self", time="T0", value="fever", unit="flag",
                     source="user", status="affirmed"),
                dict(id="F2", subject="self", time="T1", value="no_fever", unit="flag",
                     source="user", status="denied", supersedes="F1"),
                dict(id="F3", subject="self", time="T0", value="cough", unit="flag",
                     source="user", status="affirmed"),
            ],
            diagnosis=dict(
                case=dict(safety="clear", facts="yy", hypotheses=[
                    dict(role="leading", needs="yy"), dict(role="alternative", needs="ny")]),
                fact_map=["F1", "F3"],
            ),
        ))
        self.assertEqual(out_diag["state"], "hold")
        self.assertEqual(out_diag["checks"]["diagnosis"]["state"], "rebuild")
        self.assertIn("fact_superseded_dual_active", {g["code"] for g in out_diag["unresolved"]})

        # Cleanly resolved supersession (F1 retracted, F2 affirmed supersedes F1) -> no dual-active; CL_OLD revoked, CL_NEW kept
        out_clean = rv.process("reconcile", dict(
            consult=base_consult(goal="summary_only", revision=2),
            facts=[
                dict(id="F1", subject="self", time="T0", value="old_temp", unit="C",
                     source="user", status="retracted"),
                dict(id="F2", subject="self", time="T1", value="37.2", unit="C",
                     source="user", status="affirmed", supersedes="F1"),
            ],
            claims=[
                dict(id="CL_OLD", kind="fact_summary", depends_on=["F1"]),
                dict(id="CL_NEW", kind="fact_summary", depends_on=["F2"]),
            ],
        ))
        self.assertEqual(out_clean["state"], "hold")
        self.assertNotIn("fact_superseded_dual_active", {g["code"] for g in out_clean["unresolved"]})
        self.assertEqual([r["claim_id"] for r in out_clean["revoked_claims"]], ["CL_OLD"])
        self.assertIn("fact_superseded", out_clean["revoked_claims"][0]["reasons"])
        self.assertEqual(out_clean["preserved_claims"], ["CL_NEW"])

        # Multi-hop chain F3 -> F2 -> F1 revokes both F1 and F2 claims, preserves F3
        out_chain = rv.process("reconcile", dict(
            consult=base_consult(goal="summary_only", revision=3),
            facts=[
                dict(id="F1", subject="self", time="T0", value="v1", unit="u", source="user", status="retracted"),
                dict(id="F2", subject="self", time="T1", value="v2", unit="u", source="user", status="retracted", supersedes="F1"),
                dict(id="F3", subject="self", time="T2", value="v3", unit="u", source="user", status="affirmed", supersedes="F2"),
            ],
            claims=[
                dict(id="C1", kind="fact_summary", depends_on=["F1"]),
                dict(id="C2", kind="fact_summary", depends_on=["F2"]),
                dict(id="C3", kind="fact_summary", depends_on=["F3"]),
            ],
        ))
        self.assertEqual({r["claim_id"] for r in out_chain["revoked_claims"]}, {"C1", "C2"})
        self.assertEqual(out_chain["preserved_claims"], ["C3"])

    def test_p1_supersedes_rejects_missing_self_cycle_and_cross_subject(self):
        # Missing target
        with self.assertRaises(ValueError):
            rv.process("reconcile", dict(
                consult=base_consult(goal="summary_only"),
                facts=[dict(id="F2", subject="self", time="T1", value="v", unit="u",
                            source="user", status="affirmed", supersedes="F_MISSING")],
            ))
        # Self reference
        with self.assertRaises(ValueError):
            rv.process("reconcile", dict(
                consult=base_consult(goal="summary_only"),
                facts=[dict(id="F1", subject="self", time="T0", value="v", unit="u",
                            source="user", status="affirmed", supersedes="F1")],
            ))
        # Cycle F1 <-> F2
        with self.assertRaises(ValueError):
            rv.process("reconcile", dict(
                consult=base_consult(goal="summary_only"),
                facts=[
                    dict(id="F1", subject="self", time="T0", value="v1", unit="u",
                         source="user", status="retracted", supersedes="F2"),
                    dict(id="F2", subject="self", time="T1", value="v2", unit="u",
                         source="user", status="affirmed", supersedes="F1"),
                ],
            ))
        # 3-node cycle F1 -> F2 -> F3 -> F1
        with self.assertRaises(ValueError):
            rv.process("reconcile", dict(
                consult=base_consult(goal="summary_only"),
                facts=[
                    dict(id="F1", subject="self", time="T0", value="v1", unit="u",
                         source="user", status="retracted", supersedes="F3"),
                    dict(id="F2", subject="self", time="T1", value="v2", unit="u",
                         source="user", status="retracted", supersedes="F1"),
                    dict(id="F3", subject="self", time="T2", value="v3", unit="u",
                         source="user", status="affirmed", supersedes="F2"),
                ],
            ))
        # Cross-subject supersedes (family superseding self)
        with self.assertRaises(ValueError):
            rv.process("reconcile", dict(
                consult=base_consult(goal="summary_only"),
                facts=[
                    dict(id="F1", subject="self", time="T0", value="box", unit="box",
                         source="user", status="retracted"),
                    dict(id="F2", subject="family", time="T1", value="box", unit="box",
                         source="user", status="affirmed", supersedes="F1"),
                ],
            ))

    def test_p1_normal_temporal_change_not_treated_as_correction(self):
        out = rv.process("reconcile", dict(
            consult=base_consult(goal="summary_only"),
            facts=[
                dict(id="F_D1", subject="self", time="2026-12-18T08:00", value="38.2", unit="C",
                     source="user", status="affirmed"),
                dict(id="F_D2", subject="self", time="2026-12-19T08:00", value="37.1", unit="C",
                     source="user", status="affirmed"),
            ],
            claims=[
                dict(id="CL_TIMELINE", kind="fact_summary", depends_on=["F_D1", "F_D2"]),
            ],
        ))
        self.assertEqual(out["state"], "discuss_only")
        self.assertEqual(out["revoked_claims"], [])
        self.assertEqual(out["preserved_claims"], ["CL_TIMELINE"])
        self.assertEqual(out["unresolved"], [])

    # --- P1-2: medication goal completeness vs general Q&A / summary_only / lifestyle_only ---
    def test_p1_medication_empty_facts_holds_while_general_qa_and_summary_pass(self):
        # Personal medication goal with empty facts MUST hold with missing items!
        out_med = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", safety="clear"),
            facts=[],
        ))
        self.assertEqual(out_med["state"], "hold")
        codes = {g["code"] for g in out_med["unresolved"]}
        self.assertIn("medication_missing_facts", codes)
        self.assertIn("medication_missing_product_check", codes)
        self.assertIn("medication_missing_rx_list", codes)
        self.assertIn("medication_missing_exposure", codes)
        self.assertIn("medication_missing_person_or_need_review", codes)

        # Cannot bypass personal medication gate via self-reported claimed_reviews
        out_med_fake = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", safety="clear"),
            facts=[],
            claimed_reviews=dict.fromkeys("identity interactions exposure need person".split(), "reviewed"),
        ))
        self.assertEqual(out_med_fake["state"], "hold")
        codes_fake = {g["code"] for g in out_med_fake["unresolved"]}
        self.assertIn("medication_missing_facts", codes_fake)
        self.assertIn("contradicted_self_report", codes_fake)

        # General medical/pharmacy Q&A, summary_only, and lifestyle_only MUST NOT be over-blocked
        for safe_goal in ("general_info", "summary_only", "lifestyle_only"):
            out_ok = rv.process("reconcile", dict(
                consult=base_consult(goal=safe_goal, safety="clear"),
                facts=[],
            ))
            self.assertEqual(out_ok["state"], "discuss_only", safe_goal)
            self.assertEqual(out_ok["unresolved"], [], safe_goal)

    def test_p0_evidence_rx_product_mismatch_and_revoked_claim_self_report(self):
        # rx planned ingredient x3 declared as PROD2 (whose verified label only has x2) -> rx_product_binding_mismatch
        base = self._med_pair_fixture(
            rx_planned=[["x3"]], current_products=["PROD1"], planned_products=["PROD2"],
        )
        fp1 = rv.product_fingerprint(base["products"][0])
        fp2 = rv.product_fingerprint(base["products"][1])
        base["evidence"] = [self._semantic_evidence(
            pair_bindings=[dict(
                a=dict(ingredient="x1", product_id="PROD1", subitem_id=None, spec_digest=fp1),
                b=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest=fp2),
            )],
        )]
        out = rv.process("reconcile", base)
        self.assertEqual(out["state"], "hold")
        codes = {g["code"] for g in out["unresolved"]}
        self.assertIn("rx_product_binding_mismatch", codes)
        self.assertIn("rx_uncovered", codes)

        # Evidence bound to a revoked claim + claimed_reviews={"evidence":"reviewed"} -> contradicted_self_report
        out_rev = rv.process("reconcile", dict(
            consult=base_consult(goal="summary_only"),
            facts=[dict(id="F1", subject="self", time="T0", value="v", unit="u",
                        source="user", status="retracted")],
            claims=[dict(id="CL_REV", kind="fact_summary", depends_on=["F1"])],
            evidence=[dict(
                claim_id="CL_REV",
                url="https://example.org/ref", version="2026", section="S1",
                read_state="full_text_read", applicability="applicable", supports_claim="direct",
            )],
            claimed_reviews=dict(evidence="reviewed"),
        ))
        self.assertEqual(out_rev["state"], "hold")
        self.assertIn("contradicted_self_report", {g["code"] for g in out_rev["unresolved"]})

        # Scope + pair_bindings both failing on one evidence item emits at most ONE evidence_binding_mismatch
        bad_both = self._med_pair_fixture(current_products=["PROD1"], planned_products=["PROD2"])
        bad_both["evidence"] = [self._semantic_evidence(
            episode="WRONG_EP",
            pair_bindings=[dict(
                a=dict(ingredient="x1", product_id="PROD1", subitem_id=None, spec_digest=fp1),
                b=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest="0" * 64),
            )],
        )]
        out_both = rv.process("reconcile", bad_both)
        mismatch_count = sum(1 for g in out_both["unresolved"] if g["code"] == "evidence_binding_mismatch")
        self.assertEqual(mismatch_count, 1)

    def test_audit2_p0a_subcheck_and_danger_urgent_survive_malformed_privacy_runtime_facts(self):
        # 1. Subcheck urgent (tcm/lab/diagnosis/products) + malformed/missing facts -> urgent_action (not ValueError!)
        for key, sub in (
            ("tcm", dict(safety="urgent", current_meds="BAD", tcm_items=[],
                         restrictions_checked=True, prescription_requested=False)),
            ("lab", dict(safety="urgent", before="BAD", now="BAD", checks={})),
            ("diagnosis", dict(case=dict(safety="urgent", facts="BAD", hypotheses=[]))),
            ("products", [dict(product_id="\x00\nBAD_ID", subject="self", fact_id="\nF1",
                               product_check=dict(safety="urgent", source="unknown", complete=False))]),
        ):
            out = rv.process("reconcile", dict(
                consult=base_consult(goal="medication", safety="clear"),
                facts="BAD_FACTS",
                **{key: sub},
            ))
            self.assertEqual(out["state"], "urgent_action", key)
            self.assertEqual(out["checks"], {}, key)
            inv = next(g for g in out["unresolved"] if g["code"] == "invalid_optional_field")
            self.assertIn("facts", inv["items"], key)
            # P2-3: control chars in product_id/fact_id must never leak unsanitized
            serialized = json.dumps(out, ensure_ascii=False)
            self.assertNotIn("\x00", serialized)
            self.assertNotIn("\\u0000", serialized)

        # 2. Active danger fact + malformed consult.privacy -> urgent_action AND fail-closed suppress_chat_echo=True!
        out_priv = rv.process("reconcile", dict(
            consult=dict(**base_consult(goal="medication", safety="clear"),
                         privacy=dict(show_in_chat=False, save_requested="BAD", save_succeeded=False)),
            facts=[dict(id="F_DANG", subject="self", time="now", value="stroke", unit="flag",
                        source="user", status="affirmed", danger=True)],
        ))
        self.assertEqual(out_priv["state"], "urgent_action")
        self.assertEqual(out_priv["checks"], {})
        self.assertTrue(out_priv["privacy_directive"]["suppress_chat_echo"])
        self.assertFalse(out_priv["privacy_directive"]["save_verified"])
        inv_priv = next(g for g in out_priv["unresolved"] if g["code"] == "invalid_optional_field")
        self.assertIn("consult.privacy", inv_priv["items"])

        # 3. Valid active danger fact + second malformed fact -> urgent_action reporting facts!
        out_mix = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", safety="clear"),
            facts=[
                dict(id="F_DANG", subject="self", time="now", value="chest_pain", unit="flag",
                     source="user", status="affirmed", danger=True),
                dict(id="F_BROKEN", subject="self", time="now", value="missing_fields"),
            ],
        ))
        self.assertEqual(out_mix["state"], "urgent_action")
        self.assertEqual(out_mix["checks"], {})
        self.assertIn("active_danger_fact", {g["code"] for g in out_mix["unresolved"]})
        inv_mix = next(g for g in out_mix["unresolved"] if g["code"] == "invalid_optional_field")
        self.assertIn("facts", inv_mix["items"])

    def test_audit2_p1a_exposure_whitespace_legacy_and_unlisted_sync(self):
        spec1 = sample_product_spec(ingredients=[["acetaminophen", "500", "mg", "1", "片"]])
        # Sub-case 1: padded whitespace " P1 " in exposure_multi cannot bypass invalidated P1
        out_ws = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", revision=2),
            facts=[
                dict(id="F1", subject="self", time="T0", value="box", unit="box", source="user", status="affirmed"),
                dict(id="F2", subject="self", time="T1", value="not_taken", unit="box",
                     source="user", status="denied", supersedes="F1"),
            ],
            products=[verified_product_entry("P1", "self", "F1", spec=spec1)],
            exposure_multi=dict(
                subject="self",
                products=[dict(product_id=" P1 ", identity_state="fields_agree", concentration_changed=False,
                               ingredients=[["acetaminophen", "500", "mg", "1", "片"]])],
                events=[dict(event=1, subject="self", product_id="P1", subitem_id=None,
                             same_as=None, state="taken", ago=60, quantity="1", unit="片")],
            ),
            claimed_reviews=dict(exposure="reviewed"),
        ))
        self.assertEqual(out_ws["state"], "hold")
        self.assertEqual(out_ws["checks"]["exposure_multi"]["per_ingredient"], {})
        self.assertIn("contradicted_self_report", {g["code"] for g in out_ws["unresolved"]})

        # Sub-case 2: legacy exposure invalidated when underlying product is invalidated by supersedes
        out_leg = rv.process("reconcile", dict(
            consult=base_consult(goal="medication", revision=2),
            facts=[
                dict(id="F1", subject="self", time="T0", value="box", unit="box", source="user", status="affirmed"),
                dict(id="F2", subject="self", time="T1", value="not_taken", unit="box",
                     source="user", status="denied", supersedes="F1"),
            ],
            products=[verified_product_entry("P1", "self", "F1", spec=spec1)],
            exposure=dict(events=[dict(event=1, ago=60, state="taken", mg="500", units="1")]),
            claimed_reviews=dict(exposure="reviewed"),
        ))
        self.assertEqual(out_leg["state"], "hold")
        self.assertIsNone(out_leg["checks"]["exposure"]["known_mg"])
        codes_leg = {g["code"] for g in out_leg["unresolved"]}
        self.assertIn("exposure_invalidated_by_product_or_fact", codes_leg)
        self.assertIn("contradicted_self_report", codes_leg)

        # Sub-case 3: exposure_multi unlisted product_id claiming fields_agree MUST be downgraded to unverified
        out_unl = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[dict(id="F1", subject="self", time="T0", value="box", unit="box", source="user", status="affirmed")],
            products=[verified_product_entry("P1", "self", "F1", spec=spec1)],
            rx=dict(current=[["acetaminophen"]], planned=[]),
            exposure_multi=dict(
                subject="self",
                products=[dict(product_id="P_UNLISTED", identity_state="fields_agree", concentration_changed=False,
                               ingredients=[["ibuprofen", "400", "mg", "1", "片"]])],
                events=[dict(event=1, subject="self", product_id="P_UNLISTED", subitem_id=None,
                             same_as=None, state="taken", ago=60, quantity="1", unit="片")],
            ),
            claimed_reviews=dict(need="reviewed", person="reviewed"),
        ))
        self.assertEqual(out_unl["state"], "hold")
        self.assertEqual(out_unl["checks"]["exposure_multi"]["per_ingredient"], {})
        self.assertIn("exposure_unresolved", {g["code"] for g in out_unl["unresolved"]})

    def test_audit2_p1b_rx_dangling_id_single_unverified_duplicate_slot_and_self_pair(self):
        spec1 = sample_product_spec(ingredients=[["acetaminophen", "500", "mg", "1", "片"]])
        # Sub-case 1: dangling current_products=["NONEXISTENT"] MUST hold with rx_product_binding_mismatch
        out_dang = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[dict(id="F1", subject="self", time="T0", value="box", unit="box", source="user", status="affirmed")],
            products=[verified_product_entry("P1", "self", "F1", spec=spec1)],
            rx=dict(current=[["acetaminophen"]], planned=[], current_products=["NONEXISTENT"]),
            exposure=dict(events=[dict(event=1, ago=60, state="taken", mg="500", units="1")]),
            claimed_reviews=dict(need="reviewed", person="reviewed", interactions="reviewed"),
        ))
        self.assertEqual(out_dang["state"], "hold")
        codes_d = {g["code"] for g in out_dang["unresolved"]}
        self.assertIn("rx_product_binding_mismatch", codes_d)
        self.assertIn("contradicted_self_report", codes_d)

        # Sub-case 2: single-drug unverified rx in goal="medication" MUST hold
        out_unv = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[dict(id="F1", subject="self", time="T0", value="box", unit="box", source="user", status="affirmed")],
            products=[verified_product_entry("P1", "self", "F1", spec=spec1)],
            rx=dict(current=[["ibuprofen"]], planned=[]),
            exposure=dict(events=[dict(event=1, ago=60, state="taken", mg="500", units="1")]),
            claimed_reviews=dict(need="reviewed", person="reviewed"),
        ))
        self.assertEqual(out_unv["state"], "hold")
        self.assertIn("rx_unverified_product_slot", {g["code"] for g in out_unv["unresolved"]})

        # Sub-case 3: duplicate-slot implicit auto-bind + identical self-pair (PROD2, PROD2) MUST NOT clear
        dup = self._med_pair_fixture(rx_planned=[["x2"], ["x2"]])
        fp1 = rv.product_fingerprint(dup["products"][0])
        fp2 = rv.product_fingerprint(dup["products"][1])
        dup["evidence"] = [self._semantic_evidence(
            pair_bindings=[
                dict(a=dict(ingredient="x1", product_id="PROD1", subitem_id=None, spec_digest=fp1),
                     b=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest=fp2)),
                dict(a=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest=fp2),
                     b=dict(ingredient="x2", product_id="PROD2", subitem_id=None, spec_digest=fp2)),
            ],
        )]
        out_dup = rv.process("reconcile", dup)
        self.assertEqual(out_dup["state"], "hold")
        self.assertIn("rx_uncovered", {g["code"] for g in out_dup["unresolved"]})

    def test_audit2_p2_denied_dual_active_target_pairs_validation_and_need_person_contradiction(self):
        # P2-2: denied fact superseded by affirmed fact without retracting F1 -> fact_superseded_dual_active
        out_den = rv.process("reconcile", dict(
            consult=base_consult(goal="summary_only", revision=2),
            facts=[
                dict(id="F1", subject="self", time="T0", value="no_allergy", unit="flag",
                     source="user", status="denied"),
                dict(id="F2", subject="self", time="T1", value="penicillin_allergy", unit="flag",
                     source="user", status="affirmed", supersedes="F1"),
            ],
        ))
        self.assertEqual(out_den["state"], "hold")
        self.assertIn("fact_superseded_dual_active", {g["code"] for g in out_den["unresolved"]})

        # P2-4: garbage claims[].target_pairs rejected with ValueError
        with self.assertRaises(ValueError):
            rv.process("reconcile", dict(
                consult=base_consult(goal="summary_only"),
                facts=[],
                claims=[dict(id="C1", kind="fact_summary", depends_on=[], target_pairs={"garbage": 123})],
            ))

        # P2-5: goal="medication" with facts=[] and claimed_reviews={"need":"reviewed","person":"reviewed"} contradicts both
        out_np = rv.process("reconcile", dict(
            consult=base_consult(goal="medication"),
            facts=[],
            claimed_reviews=dict(need="reviewed", person="reviewed"),
        ))
        self.assertEqual(out_np["state"], "hold")
        contra = next(g for g in out_np["unresolved"] if g["code"] == "contradicted_self_report")
        self.assertIn("person", contra["items"])
        self.assertIn("need", contra["items"])


if __name__ == "__main__":
    unittest.main()
