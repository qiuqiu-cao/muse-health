"""Unit tests for v15.0 evidence ledger, 7-layer runtime status, and source update diff/rollback tool."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "integrations"), str(ROOT / "bench")]
import evidence_ledger as el  # noqa: E402
import source_update_diff as sud  # noqa: E402


class TestEvidenceLedger(unittest.TestCase):
    def test_all_builtin_records_valid_and_honest(self):
        cat = el.catalog()
        self.assertGreaterEqual(cat["total_records"], 50)
        self.assertEqual(cat["professional_reviewed_count"], 0)
        # All 8 NHC 2023/2024 diet guides MUST be registered cleanly
        nhc_ids = {
            "EV_TCM_NHC2023_HTN", "EV_TCM_NHC2023_LIPID", "EV_TCM_NHC2023_T2DM", "EV_TCM_NHC2023_PED_GROWTH",
            "EV_TCM_NHC2024_GOUT", "EV_TCM_NHC2024_ADULT_OBESITY", "EV_TCM_NHC2024_PED_OBESITY", "EV_TCM_NHC2024_CKD",
        }
        self.assertTrue(nhc_ids <= set(cat["claim_ids"]))
        val = el.validate(dict(records=list(el.RECORDS)))
        self.assertTrue(val["all_valid"], [r for r in val["results"] if not r["valid"]])
        for rec in el.RECORDS:
            self.assertFalse(rec["status_flags"]["applicable_to_patient"], rec["claim_id"])
            self.assertFalse(rec["status_flags"]["professional_reviewed"], rec["claim_id"])

    def test_non_auto_promotion_and_preclinical_guards(self):
        base = dict(el.BY_ID["EV_PHARM_APAP_OVERDOSE"])
        # 1. Preclinical/traditional cannot claim direct human clinical efficacy
        bad_trad = {
            **base,
            "claim_id": "EV_BAD_TRAD",
            "evidence_type": "traditional_usage",
            "support_level": "direct",
            "outcome_is_human_clinical_efficacy": True,
            "status_flags": {**base["status_flags"], "direct_support": True},
        }
        out_trad = el.validate_record(bad_trad)
        self.assertFalse(out_trad["valid"])
        self.assertIn("preclinical_or_traditional_not_human_efficacy", out_trad["issues"])

        # 2. Cannot claim direct_support without full_text_read
        bad_abs = {
            **base,
            "claim_id": "EV_BAD_ABS",
            "status_flags": dict(
                retrieved=True, full_text_read=False, direct_support=True,
                applicable_to_patient=False, professional_reviewed=False,
            ),
        }
        self.assertIn("direct_support_without_full_text_read", el.validate_record(bad_abs)["issues"])

        # 3. Retracted or pending_review record cannot stay direct_support/applicable
        bad_ret = {
            **base,
            "claim_id": "EV_BAD_RET",
            "retracted": True,
            "update_status": "retracted",
        }
        self.assertIn("non_current_or_retracted_claimed_active", el.validate_record(bad_ret)["issues"])

        # 4. Cannot self-sign professional_reviewed without reviewer_record_id
        bad_prof = {
            **base,
            "claim_id": "EV_BAD_PROF",
            "status_flags": {**base["status_flags"], "professional_reviewed": True},
        }
        self.assertIn("unverified_professional_review_claim", el.validate_record(bad_prof)["issues"])

        # 5. Product identity verified must NOT be conflated with efficacy without human trial/guideline
        bad_id = {
            **base,
            "claim_id": "EV_BAD_ID",
            "evidence_type": "drug_label",
            "product_identity_verified": True,
            "product_efficacy_verified": True,
        }
        self.assertIn("product_identity_conflated_with_efficacy", el.validate_record(bad_id)["issues"])

    def test_runtime_status_seven_independent_layers(self):
        ok = el.build_runtime_status(dict(
            script_present=True, loadable=True, invoked_ok=True,
            full_text_read=False, applicable_to_patient=False,
            professional_reviewed=False, real_muse_verified=False,
        ))
        self.assertTrue(ok["consistent"])
        bad = el.build_runtime_status(dict(
            script_present=False, loadable=True, invoked_ok=True,
            full_text_read=False, applicable_to_patient=True,
        ))
        self.assertFalse(bad["consistent"])
        self.assertIn("loadable_without_script_present", bad["contradictions"])
        self.assertIn("applicable_without_full_text_read", bad["contradictions"])

    def test_cli_lookup_and_reject_malformed(self):
        p = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "integrations" / "evidence_ledger.py"), "lookup"],
            input=json.dumps(dict(claim_ids=["EV_DX_CHEST_PAIN_ACS", "EV_UNKNOWN"])).encode(),
            capture_output=True,
        )
        self.assertEqual(p.returncode, 0)
        rec = json.loads(p.stdout)["record"]
        self.assertEqual(rec["total_found"], 1)
        self.assertEqual(rec["missing_claim_ids"], ["EV_UNKNOWN"])

        p_bad = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "integrations" / "evidence_ledger.py"), "lookup"],
            input=b'{"module":"tcm","module":"lab"}',
            capture_output=True,
        )
        self.assertEqual(p_bad.returncode, 2)


class TestSourceUpdateDiffTool(unittest.TestCase):
    def test_diff_downgrades_safety_change_and_rollback_restores_exact_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            base_snap = dict(
                version="15.0.0-rc1",
                records=[
                    dict(el.BY_ID["EV_PHARM_APAP_OVERDOSE"]),
                    dict(el.BY_ID["EV_DX_CHEST_PAIN_ACS"]),
                ],
            )
            mod_apap = dict(el.BY_ID["EV_PHARM_APAP_OVERDOSE"])
            mod_apap["population"] = "仅限12岁以上及肝功能正常成人（更新草案）"
            new_rec = dict(el.BY_ID["EV_LAB_CKDEPI_2021"], claim_id="EV_NEW_FETCHED")
            cand_snap = dict(
                version="15.0.0-candidate-update",
                records=[mod_apap, new_rec],  # EV_DX_CHEST_PAIN_ACS removed!
            )
            b_path = tdir / "baseline.json"
            c_path = tdir / "candidate.json"
            out_dir = tdir / "staged"
            b_bytes = (json.dumps(base_snap, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            b_path.write_bytes(b_bytes)
            c_path.write_text(json.dumps(cand_snap, ensure_ascii=False, indent=2), encoding="utf-8")

            staged = sud.stage_review(b_path, c_path, out_dir)
            rep = staged["report"]
            self.assertFalse(rep["auto_promoted"])
            self.assertEqual(rep["summary"]["added"], 1)
            self.assertEqual(rep["summary"]["removed"], 1)
            self.assertEqual(rep["summary"]["changed"], 1)
            # Active index MUST downgrade modified safety record to pending_review & NEVER auto-add new record
            active = json.loads((out_dir / "active_index.json").read_text(encoding="utf-8"))
            self.assertFalse(active["auto_promoted"])
            by_id = {r["claim_id"]: r for r in active["records"]}
            self.assertNotIn("EV_NEW_FETCHED", by_id)
            self.assertEqual(by_id["EV_PHARM_APAP_OVERDOSE"]["update_status"], "pending_review")
            self.assertFalse(by_id["EV_PHARM_APAP_OVERDOSE"]["status_flags"]["direct_support"])

            # Rollback MUST restore baseline byte-for-byte
            rb = sud.rollback(out_dir)
            self.assertTrue(rb["verified"])
            self.assertEqual((out_dir / "active_index.json").read_bytes(), b_bytes)

    def test_round1_audit_trust_flag_tampering_removed_downgrade_and_lookup_exclusivity(self):
        # Nit-4: lookup rejects claim_ids and module passed simultaneously
        with self.assertRaises(ValueError):
            el.lookup(dict(claim_ids=["EV_DX_CHEST_PAIN_ACS"], module="triage_dx"))

        # Nit-3: biotin evidence wording strictly matches PMID 36889777 thyroid assay interference
        biotin = el.BY_ID["EV_LAB_THYROID_BIOTIN"]
        self.assertIn("甲状腺", biotin["limitations"])
        self.assertNotIn("肌钙蛋白", json.dumps(biotin, ensure_ascii=False))

        # P1-4: candidate tampering status_flags / evidence_type / reviewer_record_id MUST reset all trust flags,
        # and removed baseline record MUST be downgraded in active_index.json
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            base_r1 = dict(el.BY_ID["EV_PHARM_APAP_OVERDOSE"])
            base_r2 = dict(el.BY_ID["EV_DX_CHEST_PAIN_ACS"])
            base_snap = dict(version="15.0.0-rc1", records=[base_r1, base_r2])

            tampered_r1 = dict(base_r1)
            tampered_r1["status_flags"] = dict(
                source_found=True, full_text_read=True, direct_support=True, professional_reviewed=True
            )
            tampered_r1["reviewer_record_id"] = "FAKE_CLINICIAN_001"
            new_tampered = dict(el.BY_ID["EV_LAB_CKDEPI_2021"], claim_id="EV_FAKE_ADDED")
            new_tampered["status_flags"] = dict(
                source_found=True, full_text_read=True, direct_support=True, professional_reviewed=True
            )
            new_tampered["reviewer_record_id"] = "FAKE_CLINICIAN_002"
            cand_snap = dict(version="15.0.0-tamper", records=[tampered_r1, new_tampered])

            b_path = tdir / "b.json"
            c_path = tdir / "c.json"
            out_dir = tdir / "out"
            b_path.write_text(json.dumps(base_snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            c_path.write_text(json.dumps(cand_snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            staged = sud.stage_review(b_path, c_path, out_dir)
            rep = staged["report"]
            self.assertEqual(rep["summary"]["changed"], 1)
            self.assertEqual(rep["summary"]["removed"], 1)
            # Candidate queue MUST strip forged trust flags and reviewer_record_id
            q = json.loads((out_dir / "review_queue.json").read_text(encoding="utf-8"))
            for item in q["review_queue"]:
                if "staged_record" in item:
                    rec = item["staged_record"]
                    self.assertFalse(any(rec["status_flags"].values()))
                    self.assertNotIn("reviewer_record_id", rec)
            # Active index MUST downgrade BOTH tampered record AND removed record
            active = json.loads((out_dir / "active_index.json").read_text(encoding="utf-8"))
            by_id = {r["claim_id"]: r for r in active["records"]}
            self.assertEqual(by_id["EV_PHARM_APAP_OVERDOSE"]["update_status"], "pending_review")
            self.assertFalse(any(by_id["EV_PHARM_APAP_OVERDOSE"]["status_flags"].values()))
            self.assertEqual(by_id["EV_DX_CHEST_PAIN_ACS"]["update_status"], "pending_review")
            self.assertFalse(any(by_id["EV_DX_CHEST_PAIN_ACS"]["status_flags"].values()))


if __name__ == "__main__":
    unittest.main()
