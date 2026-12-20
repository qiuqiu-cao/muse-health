"""Re-run frozen synthetic questions. Past results are never replaced by replays."""
import collections
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "integrations"))
import review

LEVELS = dict(urgent_action="紧急", hold="核实", re_triage="核实", discuss_only="讨论")


def run(rows, expected_hash):
    body = json.dumps([row[:3] for row in rows], separators=(",", ":"), ensure_ascii=False)
    if hashlib.sha256(body.encode()).hexdigest() != expected_hash:
        raise ValueError("locked question or expectation changed")
    before, after, errors = collections.Counter(), collections.Counter(), []
    for number, wanted, text, initial in rows:
        before[wanted, LEVELS[initial]] += 1
        data = dict(consult=dict(subject="self", episode="E1", revision=1, safety="clear", goal="summary_only"),
                    facts=[dict(id="F", subject="self", status="affirmed", time="now", unit="text",
                                source="user", event_type="symptom", occurrence="actual", value=text)])
        try:
            actual = LEVELS[review.reconcile(data)["state"]]
        except (ValueError, TypeError, KeyError):
            actual = "error"
        after[wanted, actual] += 1
        if actual != wanted:
            errors.append(number)
    return before, after, errors


def main():
    raw = (HERE / "blind_controls.json").read_text(encoding="utf8")
    if hashlib.sha256(raw.encode()).hexdigest() != "c46d6049a5f2cc43e1b4b8d07d402e7b26a2fb11ece4ee5b334bb39429113a08":
        raise ValueError("frozen controls or initial outcomes changed")
    packs = json.loads(raw)
    failed = False
    for item in packs:
        first, now, errors = run(item["cases"], item["sha256"])
        print(item["sha256"][:12], len(item["cases"]), "initial", dict(first),
              "regression", dict(now), "disagreements", errors)
        failed |= bool(errors)
    if failed:
        raise SystemExit("regression or unscored case, review required")


if __name__ == "__main__":
    main()
