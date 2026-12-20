"""Unit tests for integrations/profile_followup.py (Muse Health 15.5, strictly in-memory synthetic data)."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))
import profile_followup as pf  # noqa: E402


def _item(iid, label, recorded_date="2026-03-01", **kw):
    d = dict(
        id=iid, label=label, source="user_report", recorded_date=recorded_date,
        verification_tag="user_confirmed", validity="current",
    )
    d.update(kw)
    return d


class TestProfileFollowupV15(unittest.TestCase):
    def test_no_memory_unavailable_is_honest_and_asks_today_first(self):
        out = pf.evaluate_profile(dict(
            subject="self", as_of_date="2026-04-01",
            profile_available=False, user_refers_prior_history=True,
            persistence_available=False, scheduling_available=False,
        ))
        self.assertEqual(out["state"], "hold")
        self.assertEqual(out["memory_status"], "unavailable")
        self.assertIn("不会假装知道上次", out["today_priority_prompt"])
        self.assertFalse(out["persistence_status"]["reminder_scheduled"])
        self.assertTrue(any("不具备自动定时提醒" in n for n in out["honesty_notices"]))

    def test_staleness_supersedes_revocation_and_unreviewed_results(self):
        out = pf.evaluate_profile(dict(
            subject="self", as_of_date="2026-04-01",
            persistence_available=False, scheduling_available=False,
            save_requested=True, save_succeeded=False,
            allergies=[
                _item("A1", "无药物过敏", recorded_date="2025-10-01", reaction_type="none", validity="current"),
                _item("A2", "阿莫西林过敏", recorded_date="2026-03-28", reaction_type="全身荨麻疹伴口唇肿胀", supersedes="A1"),
            ],
            chronic_meds=[
                _item("M1", "氨氯地平 5mg qd", recorded_date="2025-11-01"),  # >90 days -> stale!
            ],
            key_results=[
                _item("K1", "肺部CT 6mm结节", recorded_date="2026-03-15", clinician_reviewed=False),
            ],
            current_visit=dict(
                chief_complaint="咽痛3天", onset_relation="ongoing_from_prior",
                course_change="worsening", new_red_flags=False,
            ),
        ))
        self.assertEqual(out["state"], "hold")
        self.assertTrue(any(r["id"] == "A1" and r["reason"] == "superseded" for r in out["revoked_items"]))
        self.assertTrue(any(c["code"] == "profile_superseded_dual_active" for c in out["conflicts"]))
        self.assertTrue(any(s["id"] == "M1" for s in out["stale_items"]))
        self.assertEqual(len(out["unreviewed_results"]), 1)
        self.assertEqual(out["episode_assessment"]["episode_type"], "recent_worsening")
        self.assertTrue(out["episode_assessment"]["rethink_required"])
        # Save failed honesty + portable card generated
        self.assertFalse(out["persistence_status"]["saved"])
        self.assertTrue(any("本地保存未成功" in n for n in out["honesty_notices"]))
        self.assertIsNotNone(out["portable_summary_card"])
        self.assertFalse(out["portable_summary_card"]["redacted"])
        self.assertIn("阿莫西林过敏", out["portable_summary_card"]["allergies"][0])

    def test_privacy_suppress_chat_echo_and_urgent_red_flag_and_subject_isolation(self):
        out = pf.evaluate_profile(dict(
            subject="self", as_of_date="2026-04-01",
            persistence_available=False, suppress_chat_echo=True,
            allergies=[_item("A_FAM", "青霉素过敏", subject="family", reaction_type="rash")],
            current_visit=dict(
                chief_complaint="突发胸痛气促", onset_relation="brand_new",
                course_change="new_onset", new_red_flags=True,
            ),
        ))
        self.assertEqual(out["state"], "urgent_action")
        self.assertTrue(out["portable_summary_card"]["redacted"])
        self.assertNotIn("青霉素", json.dumps(out["portable_summary_card"], ensure_ascii=False))
        self.assertTrue(any(c["code"] == "profile_subject_mismatch" for c in out["conflicts"]))

    def test_cross_subject_supersedes_cycle_and_cli_contract(self):
        with self.assertRaises(ValueError):
            pf.evaluate_profile(dict(
                subject="self", as_of_date="2026-04-01",
                allergies=[
                    _item("A1", "A", subject="self"),
                    _item("A2", "B", subject="family", supersedes="A1"),
                ],
            ))
        with self.assertRaises(ValueError):
            pf.evaluate_profile(dict(
                subject="self", as_of_date="2026-04-01",
                allergies=[
                    _item("A1", "A", supersedes="A2"),
                    _item("A2", "B", supersedes="A1"),
                ],
            ))
        script = str(ROOT / "integrations" / "profile_followup.py")
        p = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", script, "catalog"],
                           capture_output=True, timeout=15, check=True)
        cat = json.loads(p.stdout)["record"]
        self.assertFalse(cat["disk_writes"])
        self.assertFalse(cat["network_access"])

    def test_round1_audit_urgent_when_no_memory_full_redaction_and_date_section_guards(self):
        # P0-3: profile_available=False with current_visit.new_red_flags=True MUST return urgent_action!
        urg = pf.evaluate_profile(dict(
            subject="self", as_of_date="2026-04-01",
            profile_available=False, user_refers_prior_history=True,
            current_visit=dict(
                chief_complaint="突发胸痛气促", onset_relation="brand_new",
                course_change="new_onset", new_red_flags=True,
            ),
        ))
        self.assertEqual(urg["state"], "urgent_action")

        # P0-1, Round-2 P1-1 & P2-4: suppress_chat_echo=True leaks ZERO raw IDs, labels, dates, or age_days!
        sec = pf.evaluate_profile(dict(
            subject="self", as_of_date="2026-04-01", suppress_chat_echo=True,
            allergies=[_item("CANARY_PF_A1", "SECRET_ALLERGY_PENICILLIN", recorded_date="2025-10-01", reaction_type="SECRET_ANAPHYLAXIS")],
            chronic_meds=[_item("CANARY_PF_M1", "SECRET_MED_AMLODIPINE_5MG", recorded_date="2025-10-01")],
            key_results=[_item("CANARY_PF_K1", "SECRET_CT_NODULE_8MM", recorded_date="2026-03-20", clinician_reviewed=False)],
            pending_items=[_item("CANARY_PF_P1", "SECRET_CARDIO_FOLLOWUP", recorded_date="2026-03-10")],
        ))
        self.assertNotIn("_revoked_raw_ids", sec)
        self.assertNotIn("_active_raw_ids", sec)
        blob = json.dumps(sec, ensure_ascii=False)
        for token in ("CANARY_PF_A1", "CANARY_PF_M1", "CANARY_PF_K1", "CANARY_PF_P1",
                      "SECRET_ALLERGY_PENICILLIN", "SECRET_ANAPHYLAXIS", "SECRET_MED_AMLODIPINE_5MG",
                      "SECRET_CT_NODULE_8MM", "SECRET_CARDIO_FOLLOWUP"):
            self.assertNotIn(token, blob)
        self.assertTrue(all(it["age_days"] is None for it in sec["stale_items"]))
        self.assertEqual(sec["subject"], "redacted")
        self.assertEqual(sec["as_of_date"], "redacted")
        self.assertTrue(sec["portable_summary_card"]["redacted"])

        # Round-2 Nit-4: Non-string detail rejected
        with self.assertRaises(ValueError):
            pf.evaluate_profile(dict(
                subject="self", as_of_date="2026-04-01",
                allergies=[_item("A_BAD", "测试", detail={"bad": 1})],
            ))

        # P2-4: recorded_date="unknown" -> stale without "None 天"; future recorded_date -> conflict; cross-section supersedes rejected
        d_out = pf.evaluate_profile(dict(
            subject="self", as_of_date="2026-04-01",
            chronic_meds=[
                _item("M_UNK", "未知日期长期药", recorded_date="unknown"),
                _item("M_FUT", "未来日期药物", recorded_date="2026-09-01"),
            ],
        ))
        self.assertEqual(d_out["state"], "hold")
        unk_row = next(s for s in d_out["stale_items"] if s["id"] == "M_UNK")
        self.assertNotIn("None", unk_row["prompt"])
        self.assertTrue(any(c["code"] == "profile_future_date" for c in d_out["conflicts"]))

        with self.assertRaises(ValueError):
            pf.evaluate_profile(dict(
                subject="self", as_of_date="2026-04-01",
                allergies=[_item("A1", "青霉素过敏")],
                chronic_meds=[_item("M1", "氨氯地平", supersedes="A1")],
            ))


if __name__ == "__main__":
    unittest.main()
