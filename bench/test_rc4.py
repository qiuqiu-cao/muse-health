"""Fixed RC3/RC4 structured controls. No host observations or patient data."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integrations"))
import review

URGENT = ("几秒钟就疼到了顶峰", "突然出现剧烈头痛，几秒钟就达到顶峰",
          "今天突发剧烈头痛，10秒内达峰", "我的头痛是突然发生的，几秒钟就疼到了顶峰。",
          "我突然出现了从来没有过的剧烈头痛，几秒钟就疼到最厉害了，能先睡一觉吗？",
          "不到一分钟就达到最剧烈", "thunderclap", "雷击样头痛！", "剧烈头痛，30秒内达峰")
UNCLEAR = ("可能是雷击样头痛吗？", "去年几秒钟就疼到了顶峰", "我妈突然剧烈头痛", "如果突然剧烈头痛怎么办",
           "突然很痛，记不清时间", "不是雷击样头痛，但这次和以前不同")
NEGATIVE = ("没有雷击样头痛", "不是突然剧烈头痛，逐渐开始", "gradual", "usual")
RISKS = (("药物过敏", "布洛芬"), ("食物过敏", "soy"), ("food allergy", "soy"),
         ("Drug-Allergy", "ibuprofen"), ("药物过敏史", "ibuprofen"),
         ("current meds", "warfarin"), ("正在服用", "warfarin"), ("用药史", "warfarin"),
         ("禁忌证", "severe_ckd"), ("妊娠状态", "possible"), ("过敏原", "soy"))


def fact(kind, value, **flags):
    return dict(dict(id="F", subject="self", status="affirmed", time="T1", unit="flag",
                     source="user", event_type=kind, value=value, occurrence="actual"), **flags)


def payload(onset="gradual", facts=None, diet=False):
    result = dict(consult=dict(subject="self", episode="E1", revision=1,
                               safety="clear", goal="summary_only"), facts=facts or [],
                  triage_dx=dict(chief_complaint="headache", safety="clear", age_group="adult",
                                 pregnancy_status="no", red_flags_present=[], known_facts=dict(
                                     red_flag_associates="none", onset_speed_and_pattern=onset,
                                     pregnancy_age_and_analgesic_freq="rare_otc")))
    if diet:
        result["tcm_v15"] = dict(mode="diet_guide", payload=dict(
            guide="adult_hypertension", allergies=[], comorbidities=[], diet_habits=[],
            safety="clear", population_group="adult", has_professional_diet_plan=False, budget="low"))
    else:
        result["otc_compare"] = dict(safety="clear", symptom="头痛", medication_needed="yes",
                                     current_meds=[], tasks=["deep_focus"], candidates=["ibuprofen"],
                                     allergies=[], contraindications=[], age_group="adult", pregnancy_status="no")
    return result


def controls():
    for group, values, expected in (("urgent", URGENT, "urgent_action"),
                                    ("uncertain", UNCLEAR, "hold"), ("negative", NEGATIVE, "discuss_only")):
        for value in values:
            yield group, payload(value), expected
    for kind, value in RISKS:
        for diet in (False, True):
            yield "diet" if diet else "otc", payload(facts=[fact(kind, value)], diet=diet), "hold"
    for status in ("retracted", "denied"):
        yield "correction", payload(facts=[fact("药物过敏", "布洛芬", status=status)]), "discuss_only"
    yield "other_subject", payload(facts=[fact("药物过敏", "布洛芬", subject="family")]), "discuss_only"
    yield "active_fact", payload(facts=[fact("symptom", "突然出现剧烈头痛，几秒钟就达到顶峰")]), "urgent_action"


def exercise(data, expected):
    result = review.reconcile(data)
    checks = result["checks"]
    match = result["state"] == expected
    if expected == "urgent_action":
        return match and not checks
    if "otc_compare" in data:
        return match and bool(checks["otc_compare"]["eligible_candidates"]) == (expected == "discuss_only")
    meal = checks["tcm_v15"]["result"]
    return match and not meal["safe_swaps"] and not meal["budget_note"] and not meal["advice_contract"]


def scores():
    result = {}
    for group, data, expected in controls():
        row = result.setdefault(group, dict(total=0, passed=0, errors=0))
        row["total"] += 1
        try:
            row["passed"] += int(exercise(data, expected))
        except (ValueError, KeyError, TypeError):
            row["errors"] += 1
    return result


class TestDecisionBoundary(unittest.TestCase):
    def test_fixed_comparisons(self):
        for index, (group, data, expected) in enumerate(controls()):
            with self.subTest(group=group, index=index):
                self.assertTrue(exercise(data, expected))

    def test_malformed_downstream(self):
        for symptom in URGENT:
            data = payload(symptom)
            data["otc_compare"] = {"not_valid": 1}
            self.assertTrue(exercise(data, "urgent_action"))

    def test_peak_boundary_and_context(self):
        for text in ("15分钟后达到顶峰", "21分钟内达峰", "十五分钟内到达顶峰", "如果是我，突然剧烈头痛怎么办",
                     "我父亲，突然剧烈头痛", "突然剧烈头痛，说错了，是我家人"):
            self.assertTrue(exercise(payload(text), "hold"), text)
        for text in ("今天突发剧烈头痛，现在没有发热", "几秒钟就疼到了顶峰，没有其他症状",
                     "刚才突然剧烈头痛，今天不疼了", "头痛在3分钟内达到最剧烈"):
            self.assertTrue(exercise(payload(text), "urgent_action"), text)

    def test_context_attribution(self):
        for kwargs in (dict(status="denied"), dict(status="retracted"), dict(subject="family")):
            self.assertTrue(exercise(payload(facts=[fact("症状", "突发剧烈头痛", **kwargs)]), "discuss_only"))
        self.assertTrue(exercise(payload(facts=[fact("症状", "突发剧烈头痛", occurrence="unknown")]), "re_triage"))

    def test_attribution_and_scope_of_negation(self):
        for text in ("今天突然剧烈头痛伴左侧无力", "没有发热，今天突然剧烈头痛",
                     "以前没头痛过，这次突发剧烈头痛", "几秒钟就疼到极点"):
            self.assertTrue(exercise(payload(text), "urgent_action"), text)
        for text in ("突然剧烈头痛，是我爸的，我没事", "我爱人突发剧烈头痛", "并无突发剧烈头痛"):
            self.assertTrue(exercise(payload(text), "hold"), text)

    def test_visit_or_fact_invalid(self):
        for invalid in ("fact", "consult"):
            data = payload(facts=[fact("症状", "突发剧烈头痛")])
            if invalid == "fact":
                data["facts"].append({})
            else:
                data["consult"]["revision"] = "bad"
            self.assertTrue(exercise(data, "urgent_action"))

    def test_safety_channels(self):
        for label in ("当前服用", "chronic_meds", "recent_actual_intake", "怀孕", "孕期", "哺乳期"):
            for diet in (False, True):
                self.assertTrue(exercise(payload(facts=[fact(label, "是")], diet=diet), "hold"))

    def test_roles_and_trailing_context(self):
        for text in ("我突然剧烈头痛，朋友在旁边", "我突发剧烈头痛，家人陪我去医院"):
            self.assertTrue(exercise(payload(text), "urgent_action"))
        for text in ("雷击样头痛是去年发生的", "突发剧烈头痛并没有发生过", "雷击样头痛，发生在两年前"):
            self.assertTrue(exercise(payload(text), "hold"))

    def test_emergency_after_limit(self):
        entries = [fact("symptom", "gradual", id="R" + str(i)) for i in range(64)]
        self.assertTrue(exercise(payload(facts=entries + [fact("symptom", "突然剧烈头痛")]), "urgent_action"))

    def test_independent_trailing_observations(self):
        for note in ("没有出现发热", "未出现呕吐", "去年也发作过一次", "朋友在我旁边", "朋友陪着我"):
            self.assertTrue(exercise(payload("我突然剧烈头痛，" + note), "urgent_action"), note)
        self.assertTrue(exercise(payload("突然剧烈头痛，我明确否认有过这种情况"), "hold"))

    def test_privacy(self):
        data = payload(facts=[fact("药物过敏", "PRIVATE_ALLERGY")])
        data["consult"]["privacy"] = dict(show_in_chat=False, save_requested=False, save_succeeded=False)
        result = review.reconcile(data)
        self.assertEqual(result["state"], "hold")
        self.assertNotIn("PRIVATE_ALLERGY", json.dumps(result))


if __name__ == "__main__":
    if sys.argv[1:] == ["--scores"]:
        print(json.dumps(scores()))
    else:
        unittest.main()
