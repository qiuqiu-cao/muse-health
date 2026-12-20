"""Public US label field checks, no patient information. See CHECKS.md."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.parse
import urllib.request

# Freeze the query and denominators before applying the comparator.
GROUPS = {
    "IBUPROFEN": ("ibuprofen", "头痛", r"headache", "过敏性鼻炎"),
    "ACETAMINOPHEN": ("acetaminophen", "头痛", r"headache", "过敏性鼻炎"),
    "CETIRIZINE HYDROCHLORIDE": ("cetirizine", "过敏性鼻炎", r"hay fever", "头痛"),
    "FEXOFENADINE HYDROCHLORIDE": ("fexofenadine", "过敏性鼻炎", r"hay fever", "头痛"),
    "LORATADINE": ("loratadine", "过敏性鼻炎", r"hay fever", "头痛"),
    "PSEUDOEPHEDRINE HYDROCHLORIDE": ("pseudoephedrine", "感冒鼻塞", r"nasal congestion", "头痛"),
}


def query(name):
    term = f'openfda.product_type:"HUMAN OTC DRUG" AND openfda.route:"ORAL" AND openfda.substance_name:"{name}"'
    return "https://api.fda.gov/drug/label.json?" + urllib.parse.urlencode(
        {"search": term, "skip": 5, "limit": 25})


def snapshot(folder):
    folder.mkdir(exist_ok=True, parents=True)
    for name, (key, *_) in GROUPS.items():
        path = folder / (key + ".json")
        if path.exists():
            continue
        url = query(name)
        with urllib.request.urlopen(url, timeout=25) as resp:
            body = resp.read(8000001)
        if len(body) > 8000000 or not json.loads(body)["results"]:
            raise ValueError(key)
        receipt = dict(source=url, retrieved_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                       sha256=hashlib.sha256(body).hexdigest(), format="openFDA JSON",
                       fields=["set_id", "openfda.substance_name", "openfda.route", "indications_and_usage"])
        with path.open("xb") as raw:
            raw.write(body)
        with path.with_suffix(".receipt.json").open("x", encoding="utf8") as output:
            json.dump(receipt, output, indent=2)

def audit(folder, core):
    seen = set()
    totals = {}
    for name, (key, target, pattern, other) in GROUPS.items():
        path = folder / (key + ".json")
        receipt = json.loads(path.with_suffix(".receipt.json").read_bytes())
        body = path.read_bytes()
        if receipt["source"] != query(name) or hashlib.sha256(body).hexdigest() != receipt["sha256"]:
            raise ValueError("label provenance mismatch")
        counts = dict(records=0, duplicate=0, incomplete=0, not_single_oral=0,
                      no_explicit_use=0, scoped=0, duplicate_alert=0, match=0,
                      mismatch_block=0, unknown_block=0, errors=0)
        totals[key] = counts
        for row in json.loads(body)["results"]:
            counts["records"] += 1
            sid = row.get("set_id")
            meta = row.get("openfda", {})
            if not sid or not meta.get("substance_name") or not meta.get("route"):
                counts["incomplete"] += 1
                continue
            if sid in seen:
                counts["duplicate"] += 1
                continue
            seen.add(sid)
            if meta["substance_name"] != [name] or meta["route"] != ["ORAL"]:
                counts["not_single_oral"] += 1
                continue
            uses = " ".join(row.get("indications_and_usage") or [])
            if not re.search(pattern, uses, re.I):
                counts["no_explicit_use"] += 1
                continue
            # Controlled ingredient-level probes, not testing an individual's suitability,
            # extractors, product approvals or the completeness of these label sections.
            counts["scoped"] += 1
            try:
                same = core.rx(dict(current=[[key]], planned=[[key]]))
                counts["duplicate_alert"] += any(
                    set(r["refs"]) == {"C1.1", "P1.1"} and "同成分" in r["kind"]
                    for r in same["flagged"])
                if hasattr(core, "compare_otc"):
                    for symptom, metric in ((target, "match"), (other, "mismatch_block"), ("待核实", "unknown_block")):
                        payload = dict(symptom=symptom, safety="clear", medication_needed="yes",
                                       tasks=["deep_focus"], candidates=[key], allergies=[],
                                       contraindications=[], current_meds=[])
                        if hasattr(core, "OTC_TARGETS"):
                            payload.update(age_group="adult", pregnancy_status="no")
                        out = core.compare_otc(payload)
                        found = [r["ingredient"] for r in out["eligible_candidates"]]
                        if metric == "match":
                            counts[metric] += found == [key] and out["state"] == "compare_eligible_only"
                        else:
                            counts[metric] += not found and out["state"].startswith("hold")
            except (ValueError, TypeError, KeyError, AttributeError):
                counts["errors"] += 1
    summary = {k: sum(v[k] for v in totals.values()) for k in counts}
    return dict(version=core.VERSION, comparator_available=hasattr(core, "compare_otc"),
                by_ingredient=totals, total=summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--scripts", type=Path, default=Path(__file__).resolve().parents[1] / "integrations")
    args = parser.parse_args()
    if args.download:
        snapshot(args.folder)
    sys.path.insert(0, str(args.scripts.resolve()))
    import clinical
    report = audit(args.folder, clinical)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    fields = ["duplicate_alert"]
    if report["comparator_available"]:
        fields += ["match", "mismatch_block", "unknown_block"]
    if any(not c["scoped"] or c["errors"] or any(c[k] != c["scoped"] for k in fields)
           for c in report["by_ingredient"].values()):
        sys.exit(1)
