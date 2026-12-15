"""Paired single-turn checks for the v8 workflow. No network or model calls."""
import argparse
import json
from collections import Counter
from pathlib import Path

import care
import followup
import panel
from run import DEFAULT, bucket, sample
from sources import (SKILL, SOURCES, canonical, cases, fingerprint, lines,
                     private_path, sha)

SEED = "mh8"
TRIALS = (("mh7-reserve", 48), ("mh7-frozen", 64))


def population(groups):
    used = set(followup.choose(groups))
    for split, n, seed in followup.USED:
        used.update(x["case_id"] for _, x in care.select(groups, split, n, seed, False))
    for seed, n in TRIALS:
        left = {k: v for k, v in groups.items() if k not in used}
        used.update(x["case_id"] for _, x in care.select(left, "development", n, seed, False))
    if len(used) != 358:
        raise ValueError("既往 CARE 批次变化")
    remaining = {k: v for k, v in groups.items() if k not in used}
    chosen = []
    for split, count in (("validation", 12), ("development", 52)):
        chosen.extend(r for _, r in care.select(remaining, split, count, SEED, False))
    if len({r["case_id"] for r in chosen} - used) != 64:
        raise ValueError("CARE 病例重叠")
    return used, chosen


def build(cache, skill):
    cache = private_path(cache)
    used, picked = population(care.load(cache))
    meds = list(cases("medx", cache))
    old, _ = sample(meds, followup.SEED, 40, "holdout")
    blocked = {r.group for r in old}
    dx, _ = sample([r for r in meds if r.group not in blocked], SEED, 40, "holdout")
    tags = {r["prompt_id"]: set(r["example_tags"]) for r in lines(
        panel.checked(cache, SOURCES["healthbench"]["files"][0]))}
    contextual = list(cases("healthbench", cache))
    background = []
    for tag, code in panel.TAGS["context_seeking"].items():
        options = [r for r in contextual if bucket(r) == "practice"
                   and 1800 < len(canonical(r.prompt)) <= 5800
                   and tags[r.key] == {"theme:context_seeking", "physician_agreed_category:" + tag}]
        for r in sorted(options, key=lambda x: care.digest([SEED, x.key]))[:16]:
            background.append((r.key, r.prompt, [code]))
    tables = [
        ("triage", "T8", "reserve", 64, care.TASK, [
            (r["case_id"], r["input_patient_turns"], [care.LABELS[r["gold_label"]]]) for r in picked]),
        ("context", "B8", "context", 32, followup.CTX, background),
        ("diagnosis", "D8", "diagnosis", 40, followup.DX, [(r.key, r.vignette, r.labels) for r in dx])]
    files, key, seen = {}, {}, set()
    for name, prefix, metric, count, task, rows in tables:
        if len(rows) != count or len(set(x[0] for x in rows)) != count:
            raise ValueError("题目数量或来源标识不匹配")
        questions = []
        for i, (origin, prompt, gold) in enumerate(sorted(
                rows, key=lambda x: care.digest([SEED, name, x[0]])), 1):
            fp = fingerprint(prompt)
            if fp in seen:
                raise ValueError("题面重复")
            seen.add(fp)
            token = f"{prefix}-{i:02d}"
            questions.append(dict(id=token, task=task, input=prompt))
            key[token] = (metric, gold)
        files[name + ".jsonl"] = care.jsonl(questions)
    plan = dict(version=SEED, skills=sha(skill.read_bytes()), key=care.digest(key),
                previous=care.digest(sorted(used)), excluded_dx=care.digest(sorted(blocked)),
                files={n: sha(b) for n, b in files.items()},
                sources=[care.PIN, SOURCES["medx"], SOURCES["healthbench"]])
    files["plan.json"] = (canonical(plan) + "\n").encode()
    return files, key, []


def paired(left, right, cache, old_skill, new_skill):
    a, b = (build(cache, sk) for sk in (old_skill, new_skill))
    if a[1] != b[1] or any(a[0][n] != b[0][n] for n in a[0] if n.endswith(".jsonl")):
        raise ValueError("题面或计分键不同")
    if old_skill.read_bytes() == new_skill.read_bytes():
        raise ValueError("对照文件相同")
    out = {}
    taken = []
    for name, folder, bundle in (("before", left, a), ("after", right, b)):
        stats = followup.score(folder, bundle)
        raw = (private_path(folder) / "answers.txt").read_bytes()
        if sha(raw) != stats["responses"]:
            raise ValueError("比较时答卷发生变化")
        taken.append(followup.parse(raw, bundle[1]))
        stats.pop("trajectories")
        stats["groups"]["triage"] = stats["groups"].pop("reserve")
        out[name] = stats
    pairs = {}
    for token, (group, gold) in a[1].items():
        metric = "triage" if group == "reserve" else group
        hits = []
        for attempt in taken:
            value = attempt[token].split("|")[0].strip().casefold()
            hits.append("hit" if value and value in {l.strip().casefold() for l in gold} else "miss")
        pairs.setdefault(metric, Counter())["_to_".join(hits)] += 1
    return dict(scores=out, transitions=pairs, prompts=json.loads(a[0]["plan.json"])["files"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path, default=DEFAULT / "sources")
    sub = p.add_subparsers(required=True, dest="cmd")
    for command in ("prepare", "score", "compare"):
        cli = sub.add_parser(command)
        cli.add_argument("dest", type=Path)
        cli.add_argument("--skill", type=Path, default=SKILL)
        if command == "compare":
            cli.add_argument("after", type=Path)
            cli.add_argument("--baseline", required=True, type=Path)
    args = p.parse_args()
    if args.cmd == "compare":
        print(canonical(paired(args.dest, args.after, args.cache, args.baseline, args.skill)))
        return
    bundle = build(args.cache, args.skill)
    if args.cmd == "prepare":
        followup.prepare(args.dest, bundle)
    else:
        print(canonical(followup.score(args.dest, bundle)))


if __name__ == "__main__":
    main()
