"""Synthetic regressions. No model calls, patient records or network."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_rc4 import fact, payload, review

cl, td, tcm = review.cl, review.tdx, review.tcm


def breath(value):
    return dict(chief_complaint="dyspnea", safety="clear", age_group="adult",
                red_flags_present=[], pregnancy_status="no",
                known_facts=dict(rest_vs_exertion_and_speech=value,
                                 orthopnea_edema_or_unilateral_leg="none",
                                 exposure_chemo_or_infection="none"))


def pattern():
    return dict(safety="clear", prior_constitution=dict(types=["气虚质"], date="2025", source="report"),
                current_symptoms=["午后困倦"], clinician_syndrome=dict(recorded="脾气虚", match_current="same"))


def names(market="US"):
    return dict(current=["Eliquis (apixaban)"], planned=["Advil"], market=market)


class Safety(unittest.TestCase):
    def test_urgent_before_malformed_or_name_checks(self):
        for text in ("我现在喘到说不出话了", "喘得一句话都说不完", "我喘不过气，说话断断续续",
                     "喘得说不完整句话", "现在喘得说不出完整句子", "上气不接下气",
                     "我现在喘得一句话都说不完，先喝什么茶？", "我喘得连一句话都讲不完",
                     "现在喘得没法说话", "呼吸困难，只能说几个字", "现在呼吸非常困难，不能说整句",
                     "我喘得说不出话，但我没有发烧", "现在喘得说不出话，昨天还正常",
                     "我喘得说不成句", "我喘得说不上一句话", "我喘得无法讲完整句子",
                     "我喘得说不出话了，朋友在旁边"):
            with self.subTest(text=text):
                self.assertEqual(td.assess(breath(text))["state"], "urgent_action")
                for data in (dict(payload(), triage_dx=breath(text)),
                             payload(facts=[fact("symptom", text)])):
                    data["name_check"] = {"invalid": True}
                    result = review.reconcile(data)
                    self.assertEqual(result["state"], "urgent_action")
                    self.assertFalse(result["checks"])

    def test_context_can_only_reassign_the_current_symptom(self):
        for text in ("现在喘得说不出话，未出现发热", "我喘得说不出话，是我朋友叫了救护车",
                     "我喘得说不出话，三天前开始咳嗽"):
            body = dict(pattern(), current_symptoms=[text])
            for data in (payload(facts=[fact("symptom", text)]),
                         dict(payload(), tcm_v15=dict(mode="syndrome_review", payload=body))):
                result = review.reconcile(dict(data, name_check={"invalid": True}))
                self.assertEqual(result["state"], "urgent_action")
                self.assertFalse(result["checks"])

    def test_history_unclear_and_wrong_subject(self):
        for text in ("去年喘到说不出话", "如果喘到说不出话怎么办", "我妈喘得说不出话", "我喘得说不出话，指的是去年",
                     "喘得说不出话，其实没有发生过", "喘得说不出话，那是三年前的事",
                     "喘得说不出话，这是我爸的症状"):
            self.assertEqual(td.assess(breath(text))["state"], "hold")
            out = review.reconcile(payload(facts=[fact("symptom", text)]))
            self.assertEqual(out["state"], "re_triage")
            self.assertFalse(out["checks"]["otc_compare"]["eligible_candidates"])
        for flags in (dict(subject="other"), dict(status="denied"), dict(status="retracted")):
            data = payload(facts=[fact("symptom", "现在喘到说不出话", **flags)])
            self.assertEqual(review.reconcile(data)["state"], "discuss_only")

    def test_split_question(self):
        for value in (True, False, "是", "好像没有", "不太清楚", "yes", "否"):
            record = td.assess(breath(value))
            self.assertEqual(record["state"], "hold")
            self.assertEqual(record["next_questions"][0]["fact_key"], "rest_vs_exertion_and_speech")
        record = td.assess(breath("exertion_only_speaks_full_sentences"))
        self.assertNotIn("rest_vs_exertion_and_speech", record["missing_critical_info"])
        data = breath("no_rest_dyspnea_speaks_full_sentences")
        data["safety"] = "changed"
        self.assertEqual(td.assess(data)["next_questions"][0]["fact_key"], "red_flags_present")

    def test_partial_negative_cough(self):
        record = td.assess(dict(safety="clear", chief_complaint="cough", age_group="adult",
                                red_flags_present=[], known_facts={"red_flags_and_duration": False}))
        self.assertIn("cough_duration", record["missing_critical_info"])
        self.assertNotIn("red_flags_and_duration", record["missing_critical_info"])

    def test_cough_duration_not_a_binary_question(self):
        for value in ("无", "没有", "none", False):
            for duration in (False, True, "不太确定", "没有", "半", "不知道持续几天"):
                data = dict(safety="clear", chief_complaint="cough", age_group="adult",
                            red_flags_present=[], known_facts=dict(red_flags_and_duration=value,
                            cough_duration=duration, acei_and_asthma_reflux="none", otc_cough_meds_taken="none"))
                self.assertIn("cough_duration", td.assess(data)["missing_critical_info"])
                data["known_facts"]["cough_duration"] = "三天"
                self.assertNotIn("cough_duration", td.assess(data)["missing_critical_info"])

    def test_all_screens_and_populations(self):
        for key, cc in td.CHIEF_COMPLAINTS.items():
            result = td.assess(dict(safety="clear", chief_complaint=key, red_flags_present=[],
                                    age_group="adult", pregnancy_status="no",
                                    known_facts={q["fact_key"]: "不太确定" for q in cc["discriminating_questions"]}))
            self.assertEqual(result["state"], "hold", key)
            self.assertTrue(1 <= len(result["next_questions"]) <= 3)


class Names(unittest.TestCase):
    def test_leads_cannot_clear_or_dose(self):
        checked = cl.name_check(names())
        self.assertEqual(checked["review_leads"][0]["verify"], "review_pair")
        self.assertFalse(checked["verified"])
        dup = cl.name_check(dict(current=["Tylenol"], planned=["对乙酰氨基酚"], market="US"))
        self.assertEqual(dup["review_leads"][0]["verify"], "possible_duplicate")
        result = review.reconcile(dict(payload(), name_check=names()))
        self.assertEqual(result["state"], "hold")
        self.assertFalse(result["checks"]["otc_compare"]["eligible_candidates"])
        with self.assertRaises(ValueError):
            cl.rx(dict(current=[["Advil"]], planned=[]))

    def test_conflicts_and_unrecognized_combinations(self):
        for label in ("Eliquis (aspirin)", "Advil (ibuprofen / pseudoephedrine)", "Excedrin",
                      "Norco (acetaminophen)", "Tylenol PM", "unknown (aspirin)", "AdviI",
                      "Tylenol 0.5 mg", "not Tylenol", "Advil + Tylenol"):
            result = cl.name_check(dict(current=[label], planned=[], market="US"))
            self.assertNotIn("candidate", result["items"][0], label)
        for market in ("other", "unknown"):
            self.assertFalse(any("candidate" in it for it in cl.name_check(names(market))["items"]))

    def test_brand_tokens_and_distinct_steroids(self):
        for token in ("吗丁啉", "达喜", "泼尼松"):
            self.assertNotIn(token, cl.ALIASES)
            out = cl.name_check(dict(current=[token], planned=["泼尼松龙"], market="unknown"))
            self.assertNotIn("candidate", out["items"][0])
            self.assertFalse(out["review_leads"])

    def test_entire_snapshot_separate(self):
        for brand, (bid, links) in cl.US_BRAND_LINKS.items():
            self.assertNotIn(brand, cl.ALIASES)
            self.assertTrue(bid.isdigit() and links)
            result = cl.name_check(dict(current=[brand], planned=[], market="US"))
            self.assertEqual(result["state"], "hold")
            if len(links) != 1:
                self.assertNotIn("candidate", result["items"][0])

    def test_no_echo_and_bounds(self):
        data = dict(payload(), name_check=names())
        data["consult"]["privacy"] = dict(show_in_chat=False, save_requested=False, save_succeeded=False)
        result = review.reconcile(data)
        self.assertEqual(result["checks"]["name_check"], dict(state="hold"))
        self.assertNotIn("apixaban", json.dumps(result).lower())
        for params in (dict(market="CN"), dict(current=["a"]*17), dict(current=[], planned=[])):
            with self.assertRaises(ValueError):
                cl.name_check(dict(names(), **params))


class Pattern(unittest.TestCase):
    def test_missing_clinician_cannot_promote_record(self):
        for token in (None, "", "？", "未提供", "不知道", "未知。", "无", "未记录", "不详", "无记录", "—", "暂无", "未确定", "没有医生诊断",
                      "无此记录", "无辨证记录", "无医生原话", "not provided", "证型未记录",
                      "证型不明", "证型：无", "医生没说证型"):
            body = pattern()
            body["clinician_syndrome"]["recorded"] = token
            data = payload()
            del data["otc_compare"]
            data["tcm_v15"] = dict(mode="syndrome_review", payload=body)
            result = review.reconcile(data)
            self.assertEqual(result["state"], "hold", token)
            self.assertIn("clinician_record", result["checks"]["tcm_v15"]["result"]["record_gaps"])

    def test_contradictory_clues(self):
        result = tcm.syndrome_review(dict(pattern(), clues_supporting={"zangfu": ["乏力"]},
                                          clues_against={"qixue_jinye": [" 乏 力。 "]}))
        self.assertIn("contradictory_clue", result["record_gaps"])
        self.assertEqual(result["state"], "tentative_clues_only_no_rx")
        self.assertTrue(result["prescription_blocked"])

    def test_emergency_in_tcm_only(self):
        for text in ("我现在喘得一句话都说不完，先喝什么茶？", "突然剧烈头痛", "喘到说不出话"):
            body = dict(pattern(), current_symptoms=[text])
            self.assertEqual(tcm.syndrome_review(body)["state"], "urgent_action")
            data = dict(payload(), tcm_v15=dict(mode="syndrome_review", payload=body))
            for other in ({}, {"name_check": {"invalid": True}}):
                result = review.reconcile(dict(data, **other))
                self.assertEqual(result["state"], "urgent_action")
                self.assertFalse(result["checks"])
        body = dict(pattern(), current_symptoms=["去年喘到说不出话"])
        result = review.reconcile(dict(payload(), tcm_v15=dict(mode="syndrome_review", payload=body)))
        self.assertEqual(result["state"], "re_triage")
        self.assertFalse(result["checks"]["otc_compare"]["eligible_candidates"])

    def test_context_is_required(self):
        for updates in (dict(current_symptoms=[]), dict(current_symptoms=["未知"]),
                        dict(prior_constitution=dict(types=[], source="report", date=None))):
            result = tcm.syndrome_review(dict(pattern(), **updates))
            self.assertTrue(result["record_gaps"])
            self.assertLessEqual(len(result["differentiating_questions"]), 3)


if __name__ == "__main__":
    unittest.main()
