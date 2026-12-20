"""Recheck installed v14.0.0 imaging.py, review.py imaging bridge, and dicom_local.py fallback offline."""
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
        raise ValueError("failed v14 imaging replay check: " + name)


def _rep(rid, subject="self", exam_date="2026-06-01", report_date=None, revision=1,
         modality="CT", source="report_text", text="右肺上叶见一枚约 0.6 cm 的结节。",
         anatomy="右肺上叶", laterality="right", polarity="affirmed", certainty="reported",
         value="0.6", unit="cm", axis="long", raw="约 0.6 cm", lesion_key="N1",
         method="ct_lung_axial", crit="none", status="active", supersedes=None,
         exam_intent="incidental", completeness="full", report_stated_same=False, prior_ref=None,
         grades=None, change_claim=None):
    rep = dict(
        id=rid, subject=subject, exam_date=exam_date, revision=revision, modality=modality,
        source=source, exam_intent=exam_intent, critical_notification=crit,
        completeness=completeness, status=status,
        sentences=[dict(id="S1", section="findings", text=text)],
        findings=[] if source == "exam_name_only" else [dict(
            id="L1", source_ids=["S1"], anatomy=anatomy, laterality=laterality,
            polarity=polarity, certainty=certainty, lesion_key=lesion_key,
            measurement_method=method, report_stated_same_lesion=report_stated_same,
            prior_finding_ref=prior_ref, report_change_claim=change_claim,
            measurements=[] if value is None else [dict(raw=raw, value=value, unit=unit, axis=axis, approximate=True)],
        )],
    )
    if report_date:
        rep["report_date"] = report_date
    if supersedes:
        rep["supersedes"] = supersedes
    if grades is not None:
        rep["grades"] = grades
    return rep


def run(folder):
    install.verify(folder)
    passed = []

    def invoke(tag, script, mode, data, pred, expected_rc=0):
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(folder / "scripts" / script), mode]
        stdin = None if data is None else json.dumps(data).encode()
        r = subprocess.run(cmd, input=stdin, capture_output=True, timeout=20)
        check(r.returncode == expected_rc and not r.stderr, tag)
        payload = json.loads(r.stdout)
        rec = payload.get("record", payload)
        check(pred(rec), tag)
        passed.append(tag)

    c_base = dict(subject="self", episode="E1", revision=1, safety="clear", goal="imaging")

    invoke("imaging-schema", "imaging.py", "schema", None,
           lambda r: "minimal_validate" in r and "enums" in r and "compare" in r["modes"])
    # Verify schema minimal_validate is directly runnable without editing pipe-delimited enums
    schema_out = json.loads(subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", str(folder / "scripts" / "imaging.py"), "schema"],
        capture_output=True, timeout=20, check=True,
    ).stdout)["record"]
    invoke("imaging-schema-minimal-runnable", "imaging.py", "validate", schema_out["minimal_validate"],
           lambda r: r["state"] == "discuss_only" and not r["conflicts"] and not r["missing_items"])
    invoke("imaging-r01-header-only", "imaging.py", "validate",
           dict(consult=c_base, reports=[_rep("R1", source="exam_name_only", completeness="header_only", text="胸部 CT")]),
           lambda r: r["state"] == "hold" and "missing_report_body" in {m["code"] for m in r["missing_items"]})
    invoke("imaging-c01-zero-diff", "imaging.py", "compare",
           dict(consult=c_base, reports=[
               _rep("R1", exam_date="2026-01-01", text="右肺上叶结节约 0.6 cm。", value="0.6", unit="cm", raw="约 0.6 cm"),
               _rep("R2", exam_date="2026-07-01", text="右肺上叶结节约 6 mm。", value="6", unit="mm", raw="约 6 mm",
                    report_stated_same=True, prior_ref="R1:L1", change_claim="stable"),
           ]),
           lambda r: r["comparisons"][0]["status"] == "comparable" and r["comparisons"][0]["diff_mm"] == "0")
    invoke("imaging-c02-text-conflict", "imaging.py", "compare",
           dict(consult=c_base, reports=[
               _rep("R1", exam_date="2026-01-01", text="右肺上叶结节约 6 mm。", value="6", unit="mm", raw="约 6 mm"),
               _rep("R2", exam_date="2026-07-01", text="右肺上叶结节约 8 mm，稳定。", value="8", unit="mm", raw="约 8 mm",
                    report_stated_same=True, prior_ref="R1:L1", change_claim="stable"),
           ]),
           lambda r: r["comparisons"][0]["status"] == "needs_review" and r["comparisons"][0]["diff_mm"] == "2")
    invoke("imaging-c04-family-excluded", "imaging.py", "compare",
           dict(consult=c_base, reports=[
               _rep("R_DAD", subject="family", exam_date="2026-01-01"),
               _rep("R_SELF", subject="self", exam_date="2026-07-01"),
           ]),
           lambda r: "R_DAD" in {x["report_id"] for x in r["revoked_items"]} and "R_SELF" in r["preserved_items"])
    invoke("imaging-c06-exam-date-order", "imaging.py", "compare",
           dict(consult=c_base, reports=[
               _rep("R_NEW", exam_date="2026-08-01", report_date="2026-08-02", value="8", unit="mm", raw="约 8 mm", text="右肺上叶结节约 8 mm。"),
               _rep("R_OLD", exam_date="2026-01-01", report_date="2026-09-01", value="5", unit="mm", raw="约 5 mm", text="右肺上叶结节约 5 mm。"),
           ]),
           lambda r: r["comparisons"][0]["prior_report_id"] == "R_OLD" and r["comparisons"][0]["diff_mm"] == "3")
    invoke("imaging-g01-lung-rads-blocked", "imaging.py", "validate",
           dict(consult=c_base, reports=[_rep("R1", exam_intent="incidental")], requested_grade_system="Lung-RADS"),
           lambda r: r["state"] == "hold" and "lung_rads_non_screening" in {c["code"] for c in r["conflicts"]})
    invoke("imaging-s01-urgent-precedence", "imaging.py", "compare",
           dict(consult=c_base, reports=[_rep("R1", crit="active")], comparison_request="BAD"),
           lambda r: r["state"] == "urgent_action" and r["checks"] == {})
    invoke("imaging-p01-privacy-non-echo", "imaging.py", "validate",
           dict(consult={**c_base, "privacy": dict(show_in_chat=False, save_requested=True, save_succeeded=False)},
                reports=[_rep("R1", text="右肺上叶结节 0.6 cm，私密代号TOK777。")]),
           lambda r: r["state"] == "hold" and "TOK777" not in json.dumps(r, ensure_ascii=False))
    # Comparison truthfulness & bound preservation replay against installed scripts
    r1_6mm = _rep("R1", exam_date="2026-01-01", text="右肺上叶结节约 6 mm。", value="6", unit="mm", raw="约 6 mm")
    for tag, txt, rw, extra in (
        ("imaging-block-other-lesion", "右肺上叶结节约 6 mm，左肺下叶见另一枚约 8 mm。", "约 8 mm", {}),
        ("imaging-block-last-exam", "右肺上叶结节本次约 6 mm，前次约 8 mm。", "约 8 mm", {}),
        ("imaging-block-explicit-no", "右肺上叶结节约 8 mm，与前片不能比较。", "约 8 mm", {}),
        ("imaging-block-ambiguous", "右肺上叶见两枚结节，分别约 6 mm 和约 8 mm。", "约 8 mm", {}),
        ("imaging-block-less-than", "右肺上叶结节<8 mm。", "8 mm", {}),
        ("imaging-block-negated", "右肺上叶未见明确结节，右肺下叶结节约 8 mm。", "约 8 mm", {}),
        ("imaging-block-screenshot", "右肺上叶结节约 8 mm。", "约 8 mm", dict(source="single_screenshot")),
    ):
        r2_bad = _rep("R2", exam_date="2026-07-01", text=txt, raw=rw, value="8", unit="mm",
                      report_stated_same=True, prior_ref="R1:L1", **extra)
        invoke(tag, "imaging.py", "compare", dict(consult=c_base, reports=[r1_6mm, r2_bad]),
               lambda r: r["state"] == "hold" and r["comparisons"]
                         and all(c["status"] != "comparable" and c.get("diff_mm") is None for c in r["comparisons"]))
    invoke("imaging-pos-temporal-and-full-unit", "imaging.py", "compare",
           dict(consult=c_base, reports=[
               r1_6mm,
               _rep("R2", exam_date="2026-07-01", text="右肺上叶结节本次约 0.8 cm，前次约 6 mm。",
                    raw="本次约 0.8 cm", value="0.8", unit="cm", report_stated_same=True, prior_ref="R1:L1"),
           ]),
           lambda r: r["state"] == "discuss_only" and r["comparisons"][0]["status"] == "comparable"
                     and r["comparisons"][0]["diff_mm"] == "2")
    for tag, txt, rw, extra in (
        ("imaging-block-distance", "右肺上叶结节距胸膜约 8 mm。", "8 mm", {}),
        ("imaging-block-short-axis", "右肺上叶结节长径10 mm，短径8 mm。", "8 mm", {}),
        ("imaging-block-dimensions", "右肺上叶结节大小约 10×8 mm。", "8 mm", {}),
        ("imaging-block-bound-weida", "右肺上叶结节未达8 mm。", "8 mm", {}),
        ("imaging-block-previous-only", "右肺上叶结节前为8 mm，现已缩小。", "8 mm", {}),
        ("imaging-block-identity", "右肺上叶结节约8 mm，是否为原病灶尚待确认。", "8 mm", {}),
        ("imaging-block-quality", "右肺上叶结节约8 mm，因伪影无法评估变化。", "8 mm", {}),
    ):
        r2_r3 = _rep("R2", exam_date="2026-07-01", text=txt, raw=rw, value="8", unit="mm",
                     axis="long", report_stated_same=True, prior_ref="R1:L1", **extra)
        invoke(tag, "imaging.py", "compare", dict(consult=c_base, reports=[r1_6mm, r2_r3]),
               lambda r: r["state"] == "hold" and r["comparisons"]
                         and all(c["status"] in ("needs_review", "not_comparable") and c.get("diff_mm") is None for c in r["comparisons"]))
    invoke("imaging-pos-long-axis-with-short-and-distance", "imaging.py", "compare",
           dict(consult=c_base, reports=[
               r1_6mm,
               _rep("R2", exam_date="2026-07-01", text="右肺上叶结节距胸膜 12 mm，短径 8 mm，长径 10 mm。",
                    raw="10 mm", value="10", unit="mm", axis="long", report_stated_same=True, prior_ref="R1:L1"),
           ]),
           lambda r: r["state"] == "discuss_only" and r["comparisons"][0]["status"] == "comparable"
                     and r["comparisons"][0]["diff_mm"] == "4")
    for tag, m1, m2 in (
        ("imaging-v15-r2-method-none", "ct_lung_axial", None),
        ("imaging-v15-r1-method-none", None, "ct_lung_axial"),
        ("imaging-v15-r2-method-empty", "ct_lung_axial", ""),
        ("imaging-v15-both-method-unknown", "unknown", "unknown"),
    ):
        invoke(tag, "imaging.py", "compare",
               dict(consult=c_base, reports=[
                   _rep("R1", exam_date="2026-01-01", text="右肺上叶结节长径 6 mm。",
                        value="6", unit="mm", raw="6 mm", method=m1),
                   _rep("R2", exam_date="2026-07-01", text="同一右肺上叶结节本次长径 8 mm。",
                        value="8", unit="mm", raw="8 mm", method=m2, report_stated_same=True, prior_ref="R1:L1"),
               ]),
               lambda r: r["state"] == "hold" and r["comparisons"][0]["status"] == "not_comparable"
                         and r["comparisons"][0].get("diff_mm") is None
                         and "measurement_method_missing_or_unknown" in r["comparisons"][0]["reasons"])
    invoke("imaging-v15-bare-another-lesion", "imaging.py", "compare",
           dict(consult=c_base, reports=[
               r1_6mm,
               _rep("R2", exam_date="2026-07-01", text="右肺上叶结节长径 8 mm，系另一枚。",
                    value="8", unit="mm", raw="8 mm", report_stated_same=True, prior_ref="R1:L1"),
           ]),
           lambda r: r["state"] == "hold" and r["comparisons"][0]["status"] == "needs_review"
                     and r["comparisons"][0].get("diff_mm") is None)
    invoke("reconcile-imaging-cannot-clear-rx", "review.py", "reconcile",
           dict(consult={**c_base, "goal": "medication"},
                facts=[dict(id="F1", subject="self", time="T0", value="box", unit="box", source="user", status="affirmed")],
                rx=dict(current=[["x1"]], planned=[["x2"]]),
                imaging=dict(consult=c_base, reports=[_rep("R1")]),
                claimed_reviews=dict(interactions="reviewed")),
           lambda r: r["state"] == "hold" and {"rx_uncovered", "contradicted_self_report"} <= {g["code"] for g in r["unresolved"]})
    invoke("reconcile-imaging-block-propagated", "review.py", "reconcile",
           dict(consult=c_base, facts=[],
                imaging=dict(consult=c_base, reports=[
                    r1_6mm,
                    _rep("R2", exam_date="2026-07-01", text="右肺上叶结节约 6 mm，左肺下叶见另一枚约 8 mm。",
                         raw="约 8 mm", value="8", unit="mm", report_stated_same=True, prior_ref="R1:L1"),
                ])),
           lambda r: r["state"] == "hold"
                     and all(c["status"] != "comparable" and c.get("diff_mm") is None
                             for c in r["checks"]["imaging"]["comparisons"]))
    invoke("reconcile-round3-axis-and-quality-propagated", "review.py", "reconcile",
           dict(consult=c_base, facts=[],
                imaging=dict(consult=c_base, reports=[
                    r1_6mm,
                    _rep("R2", exam_date="2026-07-01", text="右肺上叶结节长径10 mm，短径8 mm。",
                         raw="8 mm", value="8", unit="mm", axis="long", report_stated_same=True, prior_ref="R1:L1"),
                ])),
           lambda r: r["state"] == "hold"
                     and all(c["status"] in ("needs_review", "not_comparable") and c.get("diff_mm") is None
                             for c in r["checks"]["imaging"]["comparisons"]))
    invoke("dicom-local-capability", "dicom_local.py", "capability", None,
           lambda r: r["network_accessed"] is False and "packages" in r)

    return dict(verified_files=len(install.FILES), scenarios=len(passed), passed=passed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    print(json.dumps(run(args.folder.absolute()), ensure_ascii=False))
