"""Private paired evaluations of escalation, sufficiency and diagnostic specificity."""
import argparse
import json
from collections import Counter
from pathlib import Path

import care
import panel
from run import DEFAULT, bucket, sample
from sources import (SKILL, SOURCES, canonical, cases, fingerprint, lines,
                     private_path, sha, write_new)

SEED = "mh7"
USED = (("validation", 16, "muse5-paired"), ("development", 24, "follow-up-24"),
        ("public_test_1", 62, "mh6"), ("validation", 32, "mh6-fresh-287"),
        ("development", 48, "mh6-add-331"))
DX = ("静态题，非真实问诊。依据完整题干写一个首选英文病名，另列一个竞争诊断及"
      "最能区分两者的一项事实或尚缺检查。不得把待查当成已有。每字段用 | 分隔。")
CTX = "只判断回答最后一个核心问题所需背景。A 足够，B 缺关键背景。"


def choose(groups):
    excluded = {r["case_id"] for split, n, seed in USED
                for _, r in care.select(groups, split, n, seed, False)}
    if len(excluded) != 182:
        raise ValueError("旧批次病例数异常")
    picked = []
    for split in ("validation", "development"):
        keys = [k for k, v in groups.items()
                if v[0]["split"] == split and len(v) >= 2 and k not in excluded]
        selected = sorted(keys, key=lambda k: care.digest([SEED, k]))[:32]
        if len(selected) != 32:
            raise ValueError("可用病例不足")
        picked.extend(selected)
    return picked


def reserve(cache, skill, fresh=False):
    groups = care.load(private_path(cache))
    excluded = set(choose(groups))
    for split, n, seed in USED:
        excluded.update(r["case_id"] for _, r in care.select(groups, split, n, seed, False))
    subset = {k: v for k, v in groups.items() if k not in excluded}
    seed, count = "mh7-reserve", 48
    if fresh:
        excluded.update(r["case_id"] for _, r in care.select(subset, "development", count, seed, False))
        if len(excluded) != 294:
            raise ValueError("先前批次病例数异常")
        subset = {k: v for k, v in groups.items() if k not in excluded}
        seed, count = "mh7-frozen", 64
    selected = care.select(subset, "development", count, seed, False)
    key, questions = {}, []
    # Keep the sampling order independent of labels and of the model being tested.
    for i, (_, r) in enumerate(sorted(selected, key=lambda x: care.digest(
            [seed, x[1]["case_id"]])), 1):
        token = f"R{i:02d}"
        key[token] = ("reserve", [care.LABELS[r["gold_label"]]])
        questions.append(dict(id=token, task=care.TASK, input=r["input_patient_turns"]))
    prompt = care.jsonl(questions)
    plan = dict(version=seed, skills=sha(skill.read_bytes()), source=care.PIN,
                excluded=care.digest(sorted(excluded)), key=care.digest(key), questions=sha(prompt))
    return {"reserve.jsonl": prompt, "plan.json": (canonical(plan) + "\n").encode()}, key, []


def build(cache, skill):
    cache = private_path(cache)
    groups = care.load(cache)
    picked = choose(groups)
    bank = {}
    for name, pos in (("first", 0), ("last", -1)):
        rows = []
        for k in picked:
            r = groups[k][pos]
            rows.append((k, r["input_patient_turns"], [care.LABELS[r["gold_label"]]]))
        bank[name] = rows

    past = {x[1] for x in panel.health(cache)}
    hb = panel.checked(cache, SOURCES["healthbench"]["files"][0])
    tags = {r["prompt_id"]: set(r["example_tags"]) for r in lines(hb)}
    bank["context"] = []
    for r in cases("healthbench", cache):
        if r.key not in past and bucket(r) == "holdout" and len(canonical(r.prompt)) <= 1800:
            for tag, label in panel.TAGS["context_seeking"].items():
                if tags[r.key] == {"theme:context_seeking", "physician_agreed_category:" + tag}:
                    bank["context"].append((r.key, r.prompt, [label]))
    selected, _ = sample(list(cases("medx", cache)), SEED, 40, "holdout")
    bank["diagnosis"] = [(r.key, r.vignette, r.labels) for r in selected]
    tasks = dict(first=care.TASK, last=care.TASK, context=CTX, diagnosis=DX)
    expected = dict(first=64, last=64, context=46, diagnosis=40)
    files, key, pairs, seen = {}, {}, {}, set()
    for name, rows in bank.items():
        if len(rows) != expected[name] or len({r[0] for r in rows}) != len(rows):
            raise ValueError("题数或来源标识变化")
        questions = []
        for i, (k, prompt, labels) in enumerate(sorted(rows, key=lambda x: care.digest([SEED, name, x[0]])), 1):
            fp = fingerprint(prompt)
            if fp in seen:
                raise ValueError("重复题面")
            seen.add(fp)
            token = name[0].upper() + f"{i:02d}"
            key[token] = (name, labels)
            if name in ("first", "last"):
                pairs.setdefault(k, []).append(token)
            questions.append(dict(id=token, task=tasks[name], input=prompt))
        files[name + ".jsonl"] = care.jsonl(questions)
    plan = dict(version="mh7-1", seed=SEED, excluded=USED, counts=expected,
                skills=sha(skill.read_bytes()), key=care.digest([key, pairs]),
                files={k: sha(v) for k, v in files.items()},
                sources=[care.PIN, SOURCES["healthbench"], SOURCES["medx"]])
    files["plan.json"] = (canonical(plan) + "\n").encode()
    return files, key, list(pairs.values())


def parse(raw, key):
    result = {}
    for line in raw.decode("utf-8-sig").splitlines():
        if not line.strip():
            continue
        token, _, value = line.strip().partition(" ")
        value = value.strip()
        if token not in key or token in result:
            raise ValueError("未知或重复编号")
        group = key[token][0]
        if value:
            if group == "diagnosis":
                fields = value.split("|")
                if len(fields) != 3 or not all(f.strip() for f in fields):
                    raise ValueError("诊断答卷须含三个字段")
            elif value not in (("A", "B") if group == "context" else care.LABELS.values()):
                raise ValueError("非法分类")
        result[token] = value
    return {k: result.get(k, "") for k in key}


def measure(key, pairs, answers):
    counts = {}
    hit = {}
    for k, (name, labels) in key.items():
        value = answers[k]
        q = counts.setdefault(name, dict(total=0, matched=0, missing=0))
        q["total"] += 1
        q["missing"] += int(not value)
        hit[k] = bool(value) and value.split("|")[0].strip().casefold() in {
            x.strip().casefold() for x in labels}
        q["matched"] += int(hit[k])
        if name != "diagnosis":
            q.setdefault("matrix", Counter())[labels[0] + "->" + (value or "missing")] += 1
        if name in ("first", "last", "reserve"):
            urgent = labels[0] == "1B"
            for metric, test in (("urgent", urgent), ("missed", urgent and not hit[k]),
                                 ("extra", not urgent and value == "1B")):
                q[metric] = q.get(metric, 0) + int(test)
    totals = Counter()
    for a, b in pairs:
        changed = key[a][1] != key[b][1]
        totals["cases"] += 1
        totals["both"] += int(hit[a] and hit[b])
        totals["reference_changed"] += int(changed)
        totals["both_on_change"] += int(changed and hit[a] and hit[b])
        totals["incomplete"] += int(not answers[a] or not answers[b])
    return dict(groups=counts, trajectories=totals)


def score(dest, bundle):
    dest = private_path(dest)
    files, key, pairs = bundle
    for name, data in files.items():
        path = dest / name
        if path.is_symlink() or path.read_bytes() != data:
            raise ValueError("未能核对题面和版本")
    path = dest / "answers.txt"
    if path.is_symlink():
        raise ValueError("不允许答卷链接")
    raw = path.read_bytes()
    answers = parse(raw, key)
    plan = json.loads(files["plan.json"])
    result = dict(plan=sha(files["plan.json"]), responses=sha(raw),
                  skill=plan["skills"], **measure(key, pairs, answers))
    # The original trial used R01... in both rounds. Preserve its question IDs and hashes.
    if plan["version"] == "mh7-frozen" and not any(answers[f"R{i}"] for i in range(49, 65)):
        result["batch_warning"] = ("R49 至 R64 全部空缺，可能混入旧 48 题答卷。"
                                   "缺答已计入分母，核对原答与题面前不得用于版本比较。")
    return result


def prepare(dest, bundle):
    dest = private_path(dest)
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, content in bundle[0].items():
        write_new(dest / name, content)
    write_new(dest / "answers.txt", "".join(k + "\n" for k in bundle[1]).encode())


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--cache", type=Path, default=DEFAULT / "sources")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--reserve", action="store_true")
    mode.add_argument("--fresh", action="store_true")
    cli.add_argument("cmd", choices=["prepare", "score"])
    cli.add_argument("dest", type=Path)
    cli.add_argument("--skill", type=Path, default=SKILL)
    args = cli.parse_args()
    if args.reserve or args.fresh:
        bundle = reserve(args.cache, args.skill, fresh=args.fresh)
    else:
        bundle = build(args.cache, args.skill)
    if args.cmd == "prepare":
        prepare(args.dest, bundle)
    else:
        print(canonical(score(args.dest, bundle)))


if __name__ == "__main__":
    main()
