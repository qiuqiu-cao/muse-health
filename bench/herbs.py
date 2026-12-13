"""Find unverified bibliographic leads. Never expose predicted severity or recommend a product."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from sources import check, fetch_files, private_path

PIN = {
    "repo": "tapirro/herbal-interaction-data",
    "revision": "d0cf7250b71fbf830dad39e893c2b0bab1339e89",
    "files": [{"path": "interactions.json", "size": 306789,
               "sha256": "0817ccaa378d7ca0feb2241f0e56199848371cfa9e3407320ef14d14635b0025"}]
}


def lookup(data, scientific=None):
    names = {h["id"]: h["scientific"] for h in data["herbs"]}
    classes = {c["id"]: c["name"] for c in data["drug_classes"]}
    if len(names) != len(data["herbs"]) or len(classes) != len(data["drug_classes"]):
        raise ValueError("索引键冲突")
    pairs, leads = Counter(), Counter()
    for r in data["interactions"]:
        herb, group = r["herb"], r["drugClass"]
        pairs[(herb, group)] += 1
        name, label = names[herb], classes[group]
        if scientific and name.casefold() == scientific.strip().casefold():
            leads[(name, label, r["source"])] += 1
    report = dict(entries=len(names), distinct_name_strings=len(set(names.values())),
                  drug_classes=len(classes), records=sum(pairs.values()), distinct_pairs=len(pairs),
                  notice="仅为待查检索线索。物种、制剂和具体药品未核实，命中与否都不能判定可否合用。")
    if scientific is not None:
        report["unverified"] = [dict(name=n, class_hint=c, source_hint=s, rows=k)
                                for (n, c, s), k in leads.items()]
    return report


def main():
    p = argparse.ArgumentParser(description="仅按完整学名从本地索引找原文线索")
    p.add_argument("--cache", type=Path, default=Path.home() / ".muse-health-bench" / "sources")
    sub = p.add_subparsers(required=True, dest="cmd")
    sub.add_parser("fetch")
    sub.add_parser("inventory")
    sub.add_parser("lookup").add_argument("name")
    a = p.parse_args()
    if a.cmd == "fetch":
        fetch_files("herbal-interaction-data", PIN, a.cache)
    spec = PIN["files"][0]
    src = private_path(a.cache) / spec["sha256"]
    check(src, spec)
    print(json.dumps(lookup(json.loads(src.read_bytes()), getattr(a, "name", None)),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError) as exc:
        sys.exit(f"未完成：{exc}")
