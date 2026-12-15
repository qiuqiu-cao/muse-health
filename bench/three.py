"""Reproducible private replay. No model calls. Only aggregates leave the test folder."""
import argparse
from collections import Counter
import json
from pathlib import Path

import care
import compare
import followup
import panel
from run import sample
from sources import (SKILL, SOURCES, canonical, cases, fingerprint, private_path, sha,
                     write_new)


def build(cache):
    rows = list(cases("medx", cache))
    excluded = set()
    for seed in (followup.SEED, compare.SEED):
        prior, _ = sample(rows, seed, 40, "holdout")
        excluded.update(x.group for x in prior)
        rows = [x for x in rows if x.group not in excluded]
    dx, _ = sample(rows, "mh9", 40, "holdout")
    if len(excluded) != 80 or len({r.group for r in dx} - excluded) != 40:
        raise ValueError("overlapping groups")
    files, key = {}, {}
    questions = []
    for i, item in enumerate(dx, 1):
        token = f"D{i:02}"
        questions.append(dict(id=token, task=followup.DX, input=item.vignette))
        key[token] = ("diagnosis", item.labels)
    files["dx.jsonl"] = care.jsonl(questions)
    seen, exam = {}, []
    for group, origin, payload, gold in panel.exams(cache):
        fp = fingerprint(payload)
        if fp in seen:
            if seen[fp] != (group, gold):
                raise ValueError("conflicting duplicate")
            continue
        seen[fp] = (group, gold)
        exam.append((care.digest(["mh9", group, origin]), payload, group, gold))
    questions = []
    for i, (_, payload, group, gold) in enumerate(sorted(exam), 1):
        token = f"E{i:02}"
        questions.append(dict(id=token, task=panel.TASKS["exam"], input=payload))
        key[token] = (group, [gold])
    files["exam.jsonl"] = care.jsonl(questions)
    if Counter(g for g, _ in key.values()) != dict(diagnosis=40, pharmacy=35, traditional=51):
        raise ValueError("unexpected case counts")
    return files, key


def packet(cache, skill):
    files, key = build(cache)
    record = dict(seed="mh9", source={k: SOURCES[k]["revision"] for k in ("medx", "cmb")},
                  prompts={k: sha(v) for k, v in files.items()},
                  key=care.digest(key), skill=sha(skill.read_bytes()))
    files["SKILL.md"] = skill.read_bytes()
    files["plan.json"] = (canonical(record)+"\n").encode()
    return files, key, record


def prepare(folder, cache, skill):
    files, _, _ = packet(cache, skill)
    folder = private_path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        write_new(folder / name, data)
    for task in ("exam", "dx"):
        (folder / task / "outputs").mkdir(parents=True)


def grade(raw, key, prefix, paper):
    answers = {}
    for line in raw.decode("utf-8-sig").splitlines():
        if not line.strip():
            continue
        token, _, value = line.strip().partition(" ")
        value = value.strip()
        if token not in key or not token.startswith(prefix) or token in answers:
            raise ValueError("unknown or duplicate response")
        if prefix == "D" and value:
            fields = value.split("|")
            if len(fields) != 3 or not all(x.strip() for x in fields):
                raise ValueError("expected diagnosis, alternative, distinction")
            value = fields[0].strip()
        if prefix == "E" and (any(x not in "ABCDEFGH" for x in value)
                              or value != "".join(sorted(set(value)))):
            raise ValueError("malformed options")
        answers[token] = value
    if prefix == "E":
        panel.validate_options(paper, answers)
    out = {}
    for token, (_, labels) in key.items():
        if token.startswith(prefix):
            ans = answers.get(token, "").casefold()
            out[token] = "blank" if not ans else (
                "hit" if ans in {s.strip().casefold() for s in labels} else "miss")
    return out


def read_regular(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError("expected regular file")
    return path.read_bytes()


def verify_binding(receipt, data, paper, skill_sha):
    if receipt != dict(skill=skill_sha, prompt=sha(paper), answer=sha(data)):
        raise ValueError("receipt does not match this prompt, skill and answer")


def score(folder, cache, skill):
    folder = private_path(folder)
    files, key, record = packet(cache, skill)
    if any(read_regular(folder / name) != b for name, b in files.items()):
        raise ValueError("inputs changed")
    record["answers"], record["results"], status = {}, {}, {}
    for name, prefix in (("dx", "D"), ("exam", "E")):
        parent = folder / name / "outputs"
        data = read_regular(parent / "answers.txt")
        paper = files[name + ".jsonl"]
        receipt = json.loads(read_regular(parent / "receipt.json"), object_pairs_hook=care.unique_fields)
        verify_binding(receipt, data, paper, record["skill"])
        record["answers"][name] = sha(data)
        status.update(grade(data, key, prefix, paper))
    for token, (group, _) in key.items():
        totals = record["results"].setdefault(group, dict(total=0, matched=0, missing=0))
        totals["total"] += 1
        totals["matched"] += status[token] == "hit"
        totals["missing"] += status[token] == "blank"
    return record, status, key


def paired(before, after, cache, baseline, candidate=SKILL):
    left, a, key = score(before, cache, baseline)
    right, b, other = score(after, cache, candidate)
    if key != other or left["prompts"] != right["prompts"] or left["skill"] == right["skill"]:
        raise ValueError("invalid comparison")
    counts = {}
    for q, (group, _) in key.items():
        counts.setdefault(group, Counter())[a[q] + "_to_" + b[q]] += 1
    return dict(before=left, after=right, transitions=counts)


def terms(before, after, cache, result):
    _, key = build(cache)
    groups = {}
    for side, folder in (("before", before), ("after", after)):
        raw = read_regular(private_path(folder) / "dx/outputs/answers.txt")
        if sha(raw) != result[side]["answers"]["dx"]:
            raise ValueError("response changed")
        for line in raw.decode("utf-8-sig").splitlines():
            token, _, text = line.strip().partition(" ")
            first = text.split("|")[0].strip()
            if not first:
                continue
            code = care.digest([token, first.casefold(), "mh9-term"])
            row = groups.setdefault(code, dict(first=first, reference=key[token][1], rows=[]))
            row["rows"].append((token, side))
    mapping, questions = {}, []
    for i, (_, row) in enumerate(sorted(groups.items()), 1):
        tag = f"M{i:02}"
        mapping[tag] = row.pop("rows")
        questions.append(dict(id=tag, **row))
    return care.jsonl(questions), mapping


def equivalence(raw, mapping):
    counts = {k: Counter() for k in ("before", "after")}
    seen = set()
    for line in raw.decode("utf-8-sig").splitlines():
        tag, _, code = line.strip().partition(" ")
        if tag not in mapping or tag in seen or code not in ("A", "B", "C"):
            raise ValueError("invalid or duplicate judgement")
        for token, side in mapping[tag]:
            counts[side][code] += 1
        seen.add(tag)
    if seen != set(mapping):
        raise ValueError("incomplete judgements")
    for row in counts.values():
        row["blank"] = 40-sum(row.values())
    return dict(counts=counts, rows=len(seen), responses=sha(raw))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "compare", "terms"))
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=SKILL)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--terms", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.before, args.cache, args.baseline)
        prepare(args.after, args.cache, args.candidate)
    else:
        result = paired(args.before, args.after, args.cache, args.baseline, args.candidate)
        if args.action == "terms" and args.terms is None:
            parser.error("terms needs --terms DIRECTORY")
        if args.terms is not None:
            data, mapping = terms(args.before, args.after, args.cache, result)
            dest = private_path(args.terms)
            if args.action == "terms":
                (dest / "outputs").mkdir(parents=True, exist_ok=False)
                write_new(dest / "terms.jsonl", data)
            else:
                if data != read_regular(dest / "terms.jsonl"):
                    raise ValueError("term packet changed")
                review = equivalence(read_regular(dest / "outputs/answers.txt"), mapping)
                result["terminology"] = dict(**review, inputs=sha(data))
        print(json.dumps(result, ensure_ascii=False, indent=2))
