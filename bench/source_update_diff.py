"""Public-source update diff & human review queue tool (Muse Health 15.0).

Strictly offline on local snapshots (or user-provided candidate files).
- Compares a pinned baseline evidence/source snapshot against a candidate update snapshot.
- Preserves a rollbackable prior index snapshot before writing any staged review queue.
- Automatically downgrades any record whose safety, dose, population, contraindications,
  applicability, or URL/version changed into `pending_review` (NEVER auto-promotes to trusted).
- Supports explicit `--rollback` to restore the prior index cleanly.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

VERSION = "15.0.0-rc6"

SAFETY_CRITICAL_FIELDS = frozenset({
    "population", "region", "intervention", "comparator", "outcome",
    "support_level", "limitations", "conflicts", "retracted",
    "dose_or_limit", "contraindications", "safety_warning",
    "url", "version", "section", "published_date",
    "status_flags", "evidence_type", "module", "reviewer_record_id",
})


def _strip_trust_flags(rec: dict) -> dict:
    staged = dict(rec)
    staged["update_status"] = "pending_review"
    staged["status_flags"] = {
        "retrieved": False,
        "full_text_read": False,
        "direct_support": False,
        "applicable_to_patient": False,
        "professional_reviewed": False,
    }
    staged.pop("reviewer_record_id", None)
    return staged


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_json(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _index_records(snapshot: dict) -> dict:
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("records"), list):
        raise ValueError("snapshot must be a JSON object with a 'records' list")
    indexed = {}
    for row in snapshot["records"]:
        if not isinstance(row, dict) or not isinstance(row.get("claim_id"), str) or not row["claim_id"].strip():
            raise ValueError("every record must have a non-empty string claim_id")
        cid = row["claim_id"].strip()
        if cid in indexed:
            raise ValueError(f"duplicate claim_id in snapshot: {cid}")
        indexed[cid] = row
    return indexed


def compute_diff(baseline_snapshot: dict, candidate_snapshot: dict) -> dict:
    """Compare baseline vs candidate records; never auto-trust any new or changed item."""
    base_map = _index_records(baseline_snapshot)
    cand_map = _index_records(candidate_snapshot)

    added = []
    removed = []
    changed = []
    unchanged = []
    review_queue = []

    all_ids = sorted(set(base_map) | set(cand_map))
    for cid in all_ids:
        in_base = cid in base_map
        in_cand = cid in cand_map
        if not in_base and in_cand:
            cand = dict(cand_map[cid])
            # New fetched entries ALWAYS enter pending_review; NEVER auto-trusted!
            staged = _strip_trust_flags(cand)
            added.append(cid)
            review_queue.append(dict(
                claim_id=cid,
                change_kind="added",
                downgraded_to="pending_review",
                changed_fields=sorted(cand.keys()),
                safety_or_scope_impact=True,
                reason="新增外部抓取条目默认降级为待审核（pending_review），未人工核验原文与适用范围前不得进入可信规则。",
                staged_record=staged,
            ))
        elif in_base and not in_cand:
            removed.append(cid)
            review_queue.append(dict(
                claim_id=cid,
                change_kind="removed_or_missing_in_candidate",
                downgraded_to="pending_review",
                changed_fields=[],
                safety_or_scope_impact=True,
                reason="候选快照缺少原有条目；不得静默删除既有规则，请核对原来源是否撤稿、改址或下线。",
                prior_record=base_map[cid],
            ))
        else:
            b_rec = base_map[cid]
            c_rec = cand_map[cid]
            diff_fields = sorted(
                k for k in (set(b_rec) | set(c_rec))
                if k != "verified_date" and b_rec.get(k) != c_rec.get(k)
            )
            if not diff_fields:
                unchanged.append(cid)
                continue
            changed.append(cid)
            safety_hit = bool(set(diff_fields) & SAFETY_CRITICAL_FIELDS)
            # Untrusted candidate snapshots can NEVER inject trust/review flags!
            staged = _strip_trust_flags(c_rec)
            review_queue.append(dict(
                claim_id=cid,
                change_kind="modified",
                downgraded_to="pending_review",
                changed_fields=diff_fields,
                safety_or_scope_impact=safety_hit,
                reason=(
                    "涉及安全性、剂量、适用人群、限制或原文版本变动，已自动降级为 pending_review 并清零直接支持与专业复核状态，须人工核对原文后再决定是否采纳。"
                    if safety_hit else
                    "元数据有变动，已进入待审核清单（pending_review），不会自动生效。"
                ),
                before={k: b_rec.get(k) for k in diff_fields},
                after={k: c_rec.get(k) for k in diff_fields},
                staged_record=staged,
            ))

    return dict(
        version=VERSION,
        generated_at=datetime.now(timezone.utc).isoformat(),
        auto_promoted=False,
        summary=dict(
            baseline_total=len(base_map),
            candidate_total=len(cand_map),
            added=len(added),
            removed=len(removed),
            changed=len(changed),
            unchanged=len(unchanged),
            pending_review_total=len(review_queue),
            safety_impact_count=sum(1 for q in review_queue if q["safety_or_scope_impact"]),
        ),
        added=added,
        removed=removed,
        changed=changed,
        unchanged=unchanged,
        review_queue=review_queue,
        policy="默认仅输出差异与待审核清单；保留旧版可回滚索引，绝不将外部新抓取内容自动升格为可信规则。",
    )


def stage_review(baseline_path: Path, candidate_path: Path, out_dir: Path) -> dict:
    """Create a rollbackable prior index backup + diff + pending_review queue in out_dir."""
    base_raw = baseline_path.read_bytes()
    cand_raw = candidate_path.read_bytes()
    base_obj = json.loads(base_raw.decode("utf-8-sig"))
    cand_obj = json.loads(cand_raw.decode("utf-8-sig"))
    report = compute_diff(base_obj, cand_obj)

    out_dir.mkdir(parents=True, exist_ok=True)
    prior_backup = out_dir / "prior_index.rollback.json"
    active_index = out_dir / "active_index.json"
    queue_file = out_dir / "review_queue.json"
    manifest_file = out_dir / "rollback_manifest.json"

    # Always preserve rollbackable prior index untouched as baseline
    prior_backup.write_bytes(base_raw)
    # Active index retains baseline records with modified OR removed/missing items explicitly downgraded to pending_review
    downgraded_ids = {
        q["claim_id"].strip()
        for q in report["review_queue"]
        if q["change_kind"] in ("modified", "removed_or_missing_in_candidate")
    }
    active_records = []
    for rec in base_obj["records"]:
        r_copy = dict(rec)
        if str(r_copy.get("claim_id", "")).strip() in downgraded_ids:
            r_copy = _strip_trust_flags(r_copy)
        active_records.append(r_copy)
    active_payload = dict(
        version=base_obj.get("version", VERSION),
        staged_from_baseline_sha256=_sha256_bytes(base_raw),
        candidate_sha256=_sha256_bytes(cand_raw),
        auto_promoted=False,
        records=active_records,
    )
    active_bytes = _canonical_json(active_payload)
    active_index.write_bytes(active_bytes)
    queue_bytes = _canonical_json(report)
    queue_file.write_bytes(queue_bytes)

    manifest = dict(
        version=VERSION,
        baseline_sha256=_sha256_bytes(base_raw),
        candidate_sha256=_sha256_bytes(cand_raw),
        active_index_sha256=_sha256_bytes(active_bytes),
        review_queue_sha256=_sha256_bytes(queue_bytes),
        downgraded_claim_ids=sorted(downgraded_ids),
    )
    manifest_file.write_bytes(_canonical_json(manifest))
    return dict(report=report, manifest=manifest)


def rollback(out_dir: Path) -> dict:
    """Restore active_index.json byte-for-byte from prior_index.rollback.json after SHA-256 verification."""
    manifest_file = out_dir / "rollback_manifest.json"
    prior_backup = out_dir / "prior_index.rollback.json"
    active_index = out_dir / "active_index.json"
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    prior_bytes = prior_backup.read_bytes()
    if _sha256_bytes(prior_bytes) != manifest["baseline_sha256"]:
        raise ValueError("rollback backup SHA-256 mismatch; refusing to restore corrupted backup")
    active_index.write_bytes(prior_bytes)
    return dict(
        status="rolled_back",
        restored_sha256=_sha256_bytes(active_index.read_bytes()),
        verified=True,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_diff = sub.add_parser("diff", help="Compute diff and stage pending_review queue + rollback index")
    p_diff.add_argument("--baseline", type=Path, required=True)
    p_diff.add_argument("--candidate", type=Path, required=True)
    p_diff.add_argument("--out", type=Path, required=True)
    p_rb = sub.add_parser("rollback", help="Restore prior index from verified rollback backup")
    p_rb.add_argument("--dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.cmd == "diff":
        res = stage_review(args.baseline, args.candidate, args.out)
        print(json.dumps(res["report"]["summary"], ensure_ascii=False, indent=2))
        return 0
    res = rollback(args.dir)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
