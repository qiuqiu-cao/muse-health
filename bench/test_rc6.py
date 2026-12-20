"""Synthetic RC6 acceptance controls. These are development cases, not blinded outcomes."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_rc2 import join, otc, pair, _fact
from test_imaging import consult, make_report
from test_rc5 import pattern
import review

daily = dict(mode="daily_care", payload=dict(safety="clear", scenario="sleep",
                                            shifts="白白白白白休休", restrictions_checked=True))


def profile(text, **kw):
    visit = dict(chief_complaint=text, onset_relation="brand_new",
                 course_change="new_onset", new_red_flags=False)
    return dict(subject="self", as_of_date="2026-11-30", current_visit=dict(visit, **kw))


def routes(text):
    yield dict(facts=[_fact("F1", text)])
    yield dict(triage_dx=dict(safety="clear", chief_complaint="fatigue", known_facts={"onset": text}))
    yield dict(tcm_v15=dict(mode="syndrome_review", payload=dict(pattern(), current_symptoms=[text])))
    yield dict(profile=profile(text))
    yield dict(profile=profile("访视", adverse_reactions=text))
    yield dict(otc_compare=otc(symptom=text))


def reconcile(**items):
    return review.reconcile(dict(dict(consult=consult(goal="summary_only"), facts=[],
                                      tcm_v15=daily, otc_compare=otc()), **items))


class Intake(unittest.TestCase):
    def test_same_signal_across_routes_and_invalid_optional_fields(self):
        for text in ("突然口齿不清", "突然右手抬不起来，几分钟后恢复了", "吃药后嘴唇突然肿了",
                     "我现在胸口痛还冒冷汗", "胸痛伴气短", "我现在喘得说不出话", "突然剧烈头痛"):
            for fields in routes(text):
                with self.subTest(text=text, route=list(fields)):
                    r = reconcile(**fields, name_check={"invalid": True})
                    self.assertEqual(r["state"], "urgent_action")
                    self.assertFalse(r["checks"])

    def test_uncertain_cannot_release(self):
        for text in ("胸闷待核", "我去年胸痛伴冷汗", "如果突然口齿不清怎么办"):
            for fields in routes(text):
                with self.subTest(text=text, route=list(fields)):
                    out = reconcile(**fields)
                    self.assertIn(out["state"], ("hold", "re_triage"))
                    self.assertFalse(out["checks"]["otc_compare"]["eligible_candidates"])
                    self.assertNotIn("seven_day_plan", str(out))

    def test_negative_and_stable(self):
        for text in ("没有胸痛也没有气短", "没有嘴唇肿胀", "我没有突然右手无力", "今天休息得好"):
            self.assertFalse(review.tdx.current_signals(text), text)
        self.assertEqual(reconcile(facts=[_fact("F", "没有胸痛")])["state"], "discuss_only")

    def test_current_narrative_cannot_borrow_an_old_screen(self):
        previous = dict(safety="clear", chief_complaint="headache", red_flags_present=[],
                        known_facts=dict(onset_speed_and_pattern="gradual_usual_tension"))
        fields = [dict(profile=profile("今天腹痛加重")),
                  dict(profile=profile("今天腹痛加重", course_change="improving", onset_relation="ongoing_from_prior"))]
        for missing in ((), ("event_type",), ("occurrence",), ("occurrence", "event_type")):
            fact = _fact("F", "今天腹痛加重")
            for key in missing:
                fact.pop(key)
            fields.append(dict(facts=[fact]))
        for data in fields:
            for prior in ({}, dict(triage_dx=previous)):
                with self.subTest(data=data, prior=prior):
                    out = reconcile(**data, **prior)
                    self.assertIn(out["state"], ("hold", "re_triage"))
                    self.assertFalse(out["checks"]["otc_compare"]["eligible_candidates"])
                    self.assertNotIn("seven_day_plan", str(out))

    def test_same_speaker_and_progression(self):
        for text in ("我胸痛，我出冷汗，我朋友在旁边", "我胸痛，我出冷汗，其他没有",
                     "我胸口发闷，我现在气短", "我爸胸痛，他刚才突然右腿无力",
                     "嘴唇迅速肿起来，吸气很吃力", "突然左手握不牢东西",
                     "刚呕了一杯血，眼前开始发黑", "脑袋很疼，几秒就到了顶点"):
            for fields in routes(text):
                with self.subTest(text=text, route=list(fields)):
                    self.assertEqual(reconcile(**fields, name_check={"invalid": True})["state"], "urgent_action")
        for text in ("体温额温和耳温不一致", "血氧测了两次，差距很大"):
            self.assertEqual(reconcile(facts=[_fact("F", text)])["state"], "re_triage")

    def test_companion_and_clause_boundaries(self):
        for sep in ("，", "。", "；", "！"):
            for middle in ("", "我朋友在旁边", "我妈正陪着我", "我同事在我身边"):
                text = sep.join(filter(None, ["我胸痛", middle, "我出冷汗"]))
                self.assertEqual(reconcile(facts=[_fact("X", text)], name_check={"bad": 1})["state"],
                                 "urgent_action", text)
            for left, right in (("我爸胸痛", "我妈出冷汗"), ("我胸痛", "我朋友出冷汗"),
                                ("我朋友胸口痛", "我出冷汗"), ("我去年胸痛", "我出冷汗")):
                self.assertNotEqual(review.tdx.danger_context(left + sep + right), "urgent")
        for text in ("我爸胸痛，他出冷汗", "我胸痛。还有冷汗", "我爸在旁边，我现在喘不过气",
                     "我之前没有不适，现在我很难呼吸", "胸不疼，现在喘得厉害"):
            self.assertEqual(review.tdx.danger_context(text), "urgent", text)
        self.assertEqual(review.tdx.danger_context("昨天晚上还好，现在呼吸困难"), "clarify")
        self.assertIsNone(review.tdx.danger_context("我没有呼吸困难"))

    def test_denied_or_corrected_companions(self):
        for text in ("我胸痛。我没有出冷汗", "我昨天胸痛。我现在出冷汗",
                     "我胸痛，没冒冷汗", "我喘不过气，指的是去年", "喘不过气，其实没有发生过",
                     "我喘不过气，那是三年前的事"):
            for fields in routes(text):
                with self.subTest(text=text, route=list(fields)):
                    self.assertIn(reconcile(**fields)["state"], ("hold", "re_triage"))
        for text in ("我昨天没事，我今天突然左手无力", "我喘不过气，指的是去年。现在我又喘不上气了",
                     "我没有出冷汗，但现在胸痛伴气短"):
            self.assertEqual(review.tdx.danger_context(text), "urgent", text)

    def test_onset_date_does_not_end_an_ongoing_episode(self):
        for duration in ("从昨天起一直胸痛", "前天胸口疼到现在", "昨天开始胸痛至今未缓解"):
            for fields in routes("我" + duration + "。我现在出冷汗"):
                with self.subTest(duration=duration, route=list(fields)):
                    self.assertEqual(reconcile(**fields, name_check={"bad": 1})["state"], "urgent_action")
        for sep in ("，", "。"):
            for change in ("现在越来越疼，还出冷汗", "现在没停过，出冷汗", "我现在加重了，冒冷汗"):
                for fields in routes("我昨天开始胸痛" + sep + change):
                    with self.subTest(change=change, sep=sep, route=list(fields)):
                        self.assertEqual(reconcile(**fields)["state"], "urgent_action")
            self.assertEqual(review.tdx.danger_context("我昨天胸痛已经好了" + sep + "我今天出冷汗"), "clarify")

    def test_safety_priority(self):
        for chief in review.tdx.CHIEF_COMPLAINTS:
            out = review.tdx.assess(dict(safety="unknown", chief_complaint=chief))
            self.assertEqual(out["next_decision"]["priority"], "safety")
            self.assertTrue(out["next_decision"]["confirm_before_narrowing"])
            self.assertLessEqual(len(out["next_questions"]), 3)

    def test_followup(self):
        for flags in [dict(course_change="worsening"), dict(suspected_med_trigger=True)]:
            r = reconcile(profile=profile("头痛", **flags))
            self.assertEqual(r["state"], "re_triage")
            self.assertNotIn("seven_day_plan", str(r))
            self.assertFalse(r["checks"]["otc_compare"]["eligible_candidates"])
        r = reconcile(profile=profile("头痛", course_change="unchanged",
                                       onset_relation="ongoing_from_prior", efficacy_feedback="按计划执行仍无效"))
        self.assertEqual(r["state"], "hold")
        self.assertEqual(review.pf.evaluate_profile(profile("突然嘴歪"))["state"], "urgent_action")


    def test_ambiguous_negative_and_reassignment(self):
        for text in ("胸闷，未出现气短", "突然左手无力，其实是我爸的症状", "胸闷待核"):
            out = reconcile(facts=[_fact("X", text)])
            self.assertEqual(out["state"], "re_triage")
            self.assertFalse(out["runtime_status"]["layers"]["applicable_to_patient"])

    def test_other_intake_paths_and_profile(self):
        for text in ("我突然左半身无力", "今天突然一边脸歪了", "刚刚吃药后嘴巴肿起来了",
                     "去年胸闷，但现在突然右手无力", "刚刚服药过量，但暂时没症状"):
            for event in ("current_symptoms", "adverse_reactions"):
                self.assertEqual(reconcile(facts=[_fact("X", text, event_type=event)])["state"], "urgent_action")
            case = profile("问诊", adherence_barriers=text)
            self.assertEqual(reconcile(profile=case)["state"], "urgent_action")
            direct = review.pf.evaluate_profile(case)
            self.assertIsNone(direct["followup_plan"])
            self.assertTrue(direct["action"])
            self.assertEqual(direct["portable_summary_card"], {"redacted": True})

    def test_split_people_and_preserve_recent_danger(self):
        for text in ("我爸胸痛，我出冷汗", "我朋友有胸痛，我偶尔气短"):
            for fields in routes(text):
                self.assertIn(reconcile(**fields)["state"], ("hold", "re_triage"))
        for text in ("过去三分钟我突然右手无力","过去五分钟胸痛伴冷汗"):
            for fields in routes(text):
                self.assertEqual(reconcile(**fields, name_check={})["state"], "urgent_action")

    def test_new_complaint_holds_actionable_plans(self):
        r = reconcile(facts=[_fact("NOW", "今天又不舒服")])
        self.assertEqual(r["state"], "hold")
        self.assertFalse(r["checks"]["otc_compare"]["eligible_candidates"])
        self.assertNotIn("seven_day_plan", str(r))

    def test_wrong_person_cannot_leak_followup(self):
        other = profile("随访")
        other.update(subject="other", past_conditions=[dict(
            id="OTHER_ID", label="OTHER_TEXT", source="report", recorded_date="2020-02-02",
            verification_tag="user_confirmed", validity="stale")])
        r = reconcile(profile=other)
        self.assertEqual(r["state"], "hold")
        self.assertNotIn("OTHER_", json.dumps(r))
        self.assertTrue(r["checks"]["profile"]["isolated"])

    def test_ongoing_without_feedback(self):
        for value in ("无", "无不良反应。", "none"):
            r = reconcile(profile=profile("头痛", course_change="unchanged",
                       onset_relation="ongoing_from_prior", adverse_reactions=value))
            self.assertEqual(r["state"], "hold")
            self.assertIn("profile_no_response", {it["code"] for it in r["unresolved"]})
            self.assertFalse(r["checks"]["otc_compare"]["eligible_candidates"])

    def test_script_pins(self):
        import hashlib
        import re
        root = Path(__file__).resolve().parents[1]
        merged = (root / "dist/muse-health.md").read_text(encoding="utf8")
        pins = re.findall(r"scripts/(\w+\.py)\x60[^a-z\x60\n]{0,8}SHA-256[^\x60\n]*\x60([0-9a-f]{64})", merged)
        self.assertGreaterEqual(len(pins), 9)
        for f, h in pins:
            self.assertEqual(h, hashlib.sha256((root / "integrations" / f).read_bytes()).hexdigest())

    def test_collision_with_wrong_revision(self):
        lab = pair()
        lab["consult"]["revision"] = 2
        r = join(facts=[_fact("LAB_A", "old")], lab_panel=lab,
                 claims=[dict(id="C", kind="fact_summary", depends_on=["LAB_A"])])
        self.assertNotIn("C", r["preserved_claims"])
        self.assertIn("C", {c["claim_id"] for c in r["revoked_claims"]})


class Reports(unittest.TestCase):
    def test_stale_revision(self):
        lab = pair()
        lab["consult"]["revision"] = 2
        image = dict(consult=consult(revision=2), reports=[make_report()])
        for name, obj in (("lab_panel", lab), ("imaging", image)):
            result = reconcile(**{name: obj})
            self.assertEqual(result["state"], "hold")
            self.assertTrue(result["checks"][name]["isolated"])
            self.assertFalse(result["checks"][name]["comparisons"])
            self.assertNotIn("seven_day_plan", str(result))

    def test_evidence_scope_and_metadata(self):
        data = dict(facts=[_fact("A", "已核资料"), _fact("B", "已核资料")],
                    claims=[dict(id="C", kind="general_note", depends_on=["A", "B"])])
        base = dict(claim_id="C", url="https://pubmed.ncbi.nlm.nih.gov/34709928/", version="2021",
                    section="discussion", read_state="full_text_read", supports_claim="direct",
                    applicability="applicable", scope=dict(subject="self", episode="E1", fact_ids=["A", "B"]))
        for changes in (dict(scope=dict(base["scope"], fact_ids=["A"])), dict(section="?"), dict(section="未读。"), dict(section="TBD."),
                        dict(version="待核实"), dict(url="search only"), dict(url="https://x@y.com/")):
            r = join(**data, evidence=[dict(base, **changes)])
            self.assertEqual(r["state"], "hold", changes)
            self.assertFalse(r["runtime_status"]["layers"]["applicable_to_patient"])
        self.assertTrue(join(**data, evidence=[base])["runtime_status"]["layers"]["applicable_to_patient"])
        data["claims"].append(dict(id="C2", kind="general_note", depends_on=["B"]))
        self.assertFalse(join(**data, evidence=[base])["runtime_status"]["layers"]["applicable_to_patient"])

    def test_no_unearned_evidence_review(self):
        result = join(claimed_reviews=dict(evidence="reviewed"))
        self.assertEqual(result["state"], "hold")


class PharmacyAndCare(unittest.TestCase):
    def test_combo(self):
        for market in ("US", "other", "unknown"):
            result = review.cl.name_check(dict(market=market, current=["Norco"], planned=["Tylenol"]))
            self.assertEqual(bool(result["possible_component_overlap"]), market == "US")
            self.assertNotIn("candidate", result["items"][0])
            self.assertFalse(result["verified"])
            self.assertEqual(result["state"], "hold")

    def test_no_implicit_eligibility(self):
        case = daily["payload"].copy()
        del case["restrictions_checked"]
        self.assertEqual(review.tcm.daily_care(case)["state"], "check_limits")
        self.assertIn("seven_day_plan", review.tcm.daily_care(daily["payload"]))

    def test_mixed_shifts_do_not_erase_functional_loss(self):
        r = review.tcm.review_window(dict(safety="clear", window_days=7, shifts="白白夜夜休休白",
            done="yyyyyyy", sleep_ok="yyyyyyy", alertness_ok="yyyyyyy", symptom_ok="yyyyyyy",
            bowel_ok="yyyyyyy", work_ok="nnnnnnn", harm="nnnnnnn"))
        self.assertIn("work_ok", r["reassessment"]["review_domains"])
        self.assertEqual(r["reassessment"]["priority"], "clinical_review")

    def test_privacy(self):
        p = profile("SECRET复诊")
        r = reconcile(profile=p, consult=consult(goal="summary_only", privacy=dict(
            show_in_chat=False, save_requested=False, save_succeeded=False)))
        self.assertNotIn("SECRET", json.dumps(r))


if __name__ == "__main__":
    unittest.main()
