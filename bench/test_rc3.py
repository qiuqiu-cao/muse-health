"""Safety regressions. Synthetic inputs, no clinical accuracy claims."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_rc2 import join, otc, clinical, triage_dx, _ocr_side
import tcm
from test_cross_module_v15 import _fact, _cn_prod


def headache(**kw):
    return dict(dict(safety="clear", chief_complaint="headache", age_group="adult",
                     pregnancy_status="no", red_flags_present=[], known_facts=dict(
                         onset_speed_and_pattern="gradual", red_flag_associates="none",
                         pregnancy_age_and_analgesic_freq="rare_otc")), **kw)


def meals(**kw):
    return dict(dict(safety="clear", guide="adult_hypertension", population_group="adult",
                     has_professional_diet_plan=False, comorbidities=[], diet_habits=[],
                     allergies=[], budget="low", meal_mode="meal_prep"), **kw)


def profile():
    return dict(subject="self", as_of_date="2026-04-02", allergies=[
        dict(id="A1", label="soy", source="user", validity="current",
             recorded_date="2026-04-01", verification_tag="user_confirmed")])


class TestSafety(unittest.TestCase):
    def blocked(self, payload, **context):
        result = join(otc_compare=payload, **context)
        self.assertIn(result["state"], ("hold", "re_triage"))
        self.assertFalse(result["checks"]["otc_compare"]["eligible_candidates"])

    def test_published_standalone_matches_manifest(self):
        import manual
        self.assertEqual((Path(__file__).resolve().parents[1] / "dist" / "muse-health.md").read_bytes(),
                         manual.build())

    def test_symptom_requires_positive_specific_target(self):
        for name in ("待核实", "unknown", "没有头痛", "?", "脚癣", "头疼伴意识混乱", "鼻塞", "过敏性鼻炎", ""):
            with self.subTest(name=name):
                case = otc(symptom=name)
                self.assertFalse(clinical.compare_otc(case)["eligible_candidates"])
                self.blocked(case)

    def test_target_pairs_and_duplicate_alias(self):
        for target, good in (("头疼", "ibuprofen"), ("fever", "acetaminophen"),
                             ("牙痛", "ibuprofen"), ("过敏性鼻炎", "loratadine"),
                             ("感冒鼻塞", "pseudoephedrine")):
            wrong = "loratadine" if good != "loratadine" else "ibuprofen"
            case = otc(symptom=target, candidates=[good, wrong, good], direct_head_to_head_evidence=True)
            result = clinical.compare_otc(case)
            self.assertEqual([r["ingredient"] for r in result["eligible_candidates"]], [good])
            self.assertTrue(result["forced_ranking_refused"])
            self.assertTrue(result["eligible_candidates"][0]["indication_source"].startswith("https://"))
        aliases = clinical.compare_otc(otc(candidates=["布洛芬", "ibuprofen"]))
        self.assertEqual(len(aliases["eligible_candidates"]), 1)

    def test_explicit_screening_and_special_population(self):
        for key in ("age_group", "pregnancy_status", "allergies", "contraindications"):
            case = otc()
            del case[key]
            self.assertFalse(clinical.compare_otc(case)["eligible_candidates"])
            self.blocked(case)
        for fields in (dict(pregnancy_status="possible"), dict(age_group="child_5_17"),
                       dict(tasks=["driving"]), dict(tasks=["driving"], first_dose=False,
                       sleep_deprived=True), dict(allergies=["aspirin"]), dict(current_meds=["布洛芬"]),
                       dict(contraindications=["severe_liver_disease"])):
            self.blocked(otc(**fields))

    def test_cross_module_shortlist(self):
        self.assertEqual(join(otc_compare=otc(), triage_dx=headache())["state"], "discuss_only")
        for tri in (headache(current_meds=["warfarin"]), headache(pregnancy_status="pregnant"),
                    headache(population_flags=["renal_impairment"]), headache(known_facts={}),
                    headache(safety="changed"), headache(chronic_conditions=["unmapped"])):
            self.blocked(otc(), triage_dx=tri)
        self.blocked(otc(symptom="发热"), triage_dx=headache())
        self.blocked(otc(), rx=dict(current=[["ibuprofen"]], planned=[]))
        self.blocked(otc(), tcm_v15=dict(mode="diet_guide", payload=meals(allergies=["soy"])))

    def test_ocr_other_drug(self):
        side = _ocr_side()
        ocr = dict(market="CN", purchase_market="CN", label_source="local_current_label",
                   is_kit_aggregate=False, ocr_extracted=side, label_reference=side)
        self.assertEqual(clinical.ocr_verify(ocr)["state"], "verified_match")
        self.blocked(otc(candidates=["acetaminophen"]), ocr_verify=ocr)

    def test_red_flag_fact_overrides_negative_and_malformed_data(self):
        for topic, cc in triage_dx.CHIEF_COMPLAINTS.items():
            for code in cc["red_flags"]:
                with self.subTest(topic=topic, code=code):
                    for facts in ({code: True}, {"clue": code}):
                        tri = headache(chief_complaint=topic, known_facts=facts)
                        self.assertEqual(triage_dx.assess(tri)["state"], "urgent_action")
                        result = join(triage_dx=tri, otc_compare={"invalid": True})
                        self.assertEqual(result["state"], "urgent_action")
                        self.assertEqual(result["checks"], {})
        for clue in ("雷击样头痛", "喘到说不出完整句子", "胸痛伴冷汗"):
            tri = headache(known_facts={"clue": clue}, chronic_conditions=[{}])
            self.assertEqual(triage_dx.assess(tri)["state"], "urgent_action")
            self.assertEqual(join(triage_dx=tri)["state"], "urgent_action")

    def test_missing_screen_and_negation(self):
        tri = headache()
        tri["known_facts"]["thunderclap_headache"] = False
        tri["known_facts"]["onset_speed_and_pattern"] = "没有雷击样头痛"
        self.assertEqual(triage_dx.assess(tri)["state"], "discuss_only")
        tri["known_facts"]["thunderclap_headache"] = "不清楚"
        self.assertEqual(triage_dx.assess(tri)["state"], "hold")
        tri = headache()
        del tri["red_flags_present"]
        self.assertIn("red_flags_present", triage_dx.assess(tri)["missing_critical_info"])
        self.blocked(otc(), triage_dx=tri)
        tri = headache()
        del tri["known_facts"]["red_flag_associates"]
        self.blocked(otc(), triage_dx=tri)

    def test_screen_yes_and_ambiguous(self):
        for chief, keys in triage_dx._URGENT_QUESTIONS.items():
            for key in keys:
                for val in ("是", True, "有", "yes", 1):
                    case = headache(chief_complaint=chief, known_facts={key: val})
                    self.assertEqual(triage_dx.assess(case)["state"], "urgent_action")
                    self.assertEqual(join(triage_dx=case, otc_compare=otc())["checks"], {})
        tri = headache()
        tri["known_facts"]["red_flag_associates"] = "头痛伴一侧无力"
        self.assertEqual(join(triage_dx=tri)["state"], "urgent_action")
        tri["known_facts"]["red_flag_associates"] = "描述不清"
        self.blocked(otc(), triage_dx=tri)

    def test_allergy_and_intake_across_sources(self):
        for event, name in (("allergy", "ibuprofen"), ("medication", "warfarin"),
                            ("contraindication", "history"), ("allergy", "unknown")):
            self.blocked(otc(), facts=[_fact("F1", name, event_type=event)])
        diet = dict(mode="diet_guide", payload=meals())
        for state in ("unknown", "affirmed"):
            facts = [_fact("F1", "soy", event_type="allergy", status=state)]
            out = join(tcm_v15=diet, facts=facts)
            self.no_meal(out["checks"]["tcm_v15"]["result"])
        for state in ("denied", "retracted"):
            facts = [_fact("F1", "ibuprofen", event_type="allergy", status=state)]
            self.assertEqual(join(otc_compare=otc(), facts=facts)["state"], "discuss_only")

    def test_worsening_profile_withdraws_candidate(self):
        for patch in (dict(suspected_med_trigger=True), dict(course_change="worsening"),
                      dict(adverse_reactions="new")):
            visit = dict(chief_complaint="头痛", onset_relation="ongoing_from_prior",
                         course_change="unchanged", new_red_flags=False)
            visit.update(patch)
            self.blocked(otc(), profile=dict(subject="self", as_of_date="2026-04-02", current_visit=visit))

    def test_exposure_linked_to_product_and_otc(self):
        data = dict(facts=[_fact("F1", "box", event_type="product")],
                    products=[dict(product_id="P1", subject="self", fact_id="F1",
                                   product_check=_cn_prod(title="ibuprofen", ing="ibuprofen", mg="200"))],
                    exposure_multi=dict(subject="self", products=[dict(
                        product_id="P1", identity_state="fields_agree", concentration_changed=False,
                        is_kit_aggregate=False, subitem_id=None, ingredients=[["ibuprofen", "200", "mg", "1", "片"]])],
                        events=[dict(event=1, subject="self", product_id="P1", subitem_id=None,
                                     same_as=None, state="taken", ago=20, quantity="1", unit="片")]))
        self.blocked(otc(), **data)
        self.assertEqual(join(**data)["checks"]["exposure_multi"]["per_ingredient"]["ibuprofen"]["known_mg"], "200")
        for name, val in (("ibuprofen", "400"), ("acetaminophen", "200")):
            data["exposure_multi"]["products"][0]["ingredients"] = [[name, val, "mg", "1", "片"]]
            out = join(**data)
            self.assertEqual(out["state"], "hold")
            self.assertFalse(out["checks"]["exposure_multi"]["per_ingredient"])

    def test_no_medication_still_preserves_patient_limits(self):
        meal = dict(mode="diet_guide", payload=meals())
        for opts in (dict(age_group="child_5_17"), dict(contraindications=["severe_ckd"]),
                     dict(pregnancy_status="possible"), dict(current_meds=["warfarin"])):
            out = join(otc_compare=otc(medication_needed="no", **opts), tcm_v15=meal)
            self.assertEqual(out["state"], "hold")
            self.no_meal(out["checks"]["tcm_v15"]["result"])

    def test_typography_and_negative_reactions(self):
        for answer in ("雷击样头痛，", "“雷击样头痛”。", " 雷击样头痛；", "突然剧烈头痛！"):
            h = headache()
            h["known_facts"]["onset_speed_and_pattern"] = answer
            self.assertEqual(join(otc_compare=otc(), triage_dx=h)["state"], "urgent_action")
        for answer in ("无", "无不良反应。", "none"):
            visit = dict(chief_complaint="头痛", onset_relation="ongoing_from_prior",
                         course_change="unchanged", new_red_flags=False, adverse_reactions=answer)
            out = join(profile=dict(subject="self", as_of_date="2026-04-02", current_visit=visit),
                       otc_compare=otc())
            self.assertEqual(out["state"], "discuss_only")

    def no_meal(self, row):
        self.assertNotEqual(row["state"], "diet_guide_applicable")
        for key in ("practical_meal_guidance", "budget_note", "safe_swaps", "core_principles",
                    "advice_contract", "region_note"):
            self.assertNotRegex(json.dumps(row[key], ensure_ascii=False), "豆腐|鸡胸|鸡蛋|无乳糖奶")
        self.assertFalse(row["safe_swaps"])
        self.assertFalse(row["advice_contract"])

    def test_diet_limits_cover_all_fields(self):
        self.assertTrue(tcm.diet_guide(meals())["advice_contract"])
        for key in ("allergies", "diet_habits", "comorbidities", "has_professional_diet_plan"):
            payload = meals()
            del payload[key]
            self.no_meal(tcm.diet_guide(payload))
        for group in (dict(allergies=["soy", "egg"]), dict(allergies=["dairy"]),
                      dict(allergies=["大豆"]), dict(diet_habits=["vegetarian"]),
                      dict(has_professional_diet_plan=True), dict(guide="adult_ckd"),
                      dict(comorbidities=["ckd"])):
            self.no_meal(tcm.diet_guide(meals(**group)))

    def test_revoke_meals_on_late_conflict(self):
        for context in (dict(profile=profile()), dict(triage_dx=headache(age_group="child_5_17")),
                        dict(triage_dx=headache(known_facts={})), dict(otc_compare=otc(symptom="unknown"))):
            out = join(tcm_v15=dict(mode="diet_guide", payload=meals()), **context)
            self.assertEqual(out["state"], "hold")
            self.no_meal(out["checks"]["tcm_v15"]["result"])


if __name__ == "__main__":
    unittest.main()
