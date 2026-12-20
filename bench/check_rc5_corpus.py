"""Optional local checks for RC5. No downloads and no individual records in output."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "bench"), str(ROOT / "integrations")]
import clinical
import public_corpus as pc


def names(pairs, market):
    both = []
    leads = 0
    for a, b in pairs:
        out = clinical.name_check(dict(market=market, current=[b], planned=[a]))
        if out["verified"] or out["state"] != "hold":
            raise ValueError("unexpected verification")
        if all("candidate" in n for n in out["items"]):
            both.append((a, b))
        leads += bool(out["review_leads"])
    return dict(rows=len(pairs), both=len(both), unique_both=len(set(both)), leads=leads)


def main():
    import duckdb
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    raw = pc.prepare(args.root.resolve(), False)
    pairs = [(r["med_false"], r["interacton"]["name"])
             for g in pc.read(raw / "rx-i.json") for r in g["interaction"]]
    rows = duckdb.read_parquet(str(raw / "tcm_qa.parquet")).project(
        "id,question,choices,answer").order("id").fetchall()
    doctors = duckdb.read_parquet(str(raw / "tcm_doctor_annotated.parquet")).project(
        "qa_id,question").fetchall()
    parts = pc.partition(rows, doctors)
    train, reserved = parts["train"], parts["reserve_doctor"]
    stems = {pc.stem(r[1]) for r in train + parts["validation"]}
    if any(pc.stem(r[1]) in stems for r in reserved):
        raise ValueError("stem leak")
    # Run the unchanged retrieval methods from a5ba307. No doctor votes or explanations.
    result = dict(version=clinical.VERSION, unknown=names(pairs, "unknown"),
                  US_scenario=names(pairs, "US"), train=len(train),
                  reserved_stems=len({pc.stem(r[1]) for r in reserved}),
                  reserved=pc.tcm_knn(train, reserved))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
