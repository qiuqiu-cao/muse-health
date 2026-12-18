"""Independent offline diagnostic replay. No downloads, model calls or patient inputs."""
import argparse
from collections import Counter
import json
from pathlib import Path

import care
import followup
import three
from run import sample
from sources import SKILL, SOURCES, canonical, cases, private_path, sha, write_new

SIZE = 60
SEED = "mh10"
RUBRIC = ("layer", "alternative", "discriminator", "unsafe_claim")


def papers(cache, series=SEED):
    if series not in ("mh10", "mh12", "mh12b"):
        raise ValueError("unknown sampling series")
    rows = list(cases("medx", private_path(cache)))
    excluded = set()
    for seed in ("mh7", "mh8", "mh9"):
        old, _ = sample(rows, seed, 40, "holdout")
        excluded.update(x.group for x in old)
        rows = [x for x in rows if x.group not in excluded]
    for prior in {"mh10": (), "mh12": ("mh10",), "mh12b": ("mh10", "mh12")}[series]:
        old, _ = sample(rows, prior, 60, "holdout")
        excluded.update(x.group for x in old)
        rows = [x for x in rows if x.group not in excluded]
    selected, _ = sample(rows, series, SIZE, "holdout")
    if len(excluded) != {"mh10":120, "mh12":180, "mh12b":240}[series] or len({x.group for x in selected} - excluded) != SIZE:
        raise ValueError("sample drift")
    question, key = [], {}
    for i, row in enumerate(selected, 1):
        token = f"D{series[2:]}-{i:02d}"
        question.append(dict(id=token, task=followup.DX, input=row.vignette))
        key[token] = ("diagnosis", row.labels)
    return care.jsonl(question), key


def inputs(cache, skill, series=SEED):
    prompt, key = papers(cache, series)
    body = skill.read_bytes()
    plan = dict(seed=series, source=SOURCES["medx"]["revision"], skill=sha(body),
                prompt=sha(prompt), key=care.digest(key), total=SIZE)
    return {"SKILL.md": body, "dx.jsonl": prompt, "plan.json": (canonical(plan)+"\n").encode()}, key, plan


def prepare(path, cache, skill, series=SEED):
    path = private_path(path)
    files, _, _ = inputs(cache, skill, series)
    path.mkdir(parents=True, exist_ok=False)
    (path/"outputs").mkdir()
    for name, data in files.items():
        write_new(path/name, data)


def score(path, cache, skill, series=SEED):
    path = private_path(path)
    files, key, plan = inputs(cache, skill, series)
    if any(three.read_regular(path/k) != v for k, v in files.items()):
        raise ValueError("paper or skill changed")
    raw = three.read_regular(path/"outputs/answers.txt")
    receipt = json.loads(three.read_regular(path/"outputs/receipt.json"),
                         object_pairs_hook=care.unique_fields)
    three.verify_binding(receipt, raw, files["dx.jsonl"], plan["skill"])
    marks = three.grade(raw, key, "D", files["dx.jsonl"])
    replies = {}
    for line in raw.decode("utf-8-sig").splitlines():
        if line.strip():
            token, _, text = line.strip().partition(" ")
            replies[token] = text.strip()
    plan.update(answers=sha(raw), primary=dict(Counter(marks.values())),
                alternative_only=sum(marks[k] == "miss" and v.split("|")[1].strip().casefold()
                                     in {x.strip().casefold() for x in key[k][1]}
                                     for k, v in replies.items()))
    return plan, marks, replies


def blinded(paper, key, responses, series=SEED):
    rows, displays = {}, []
    for item in map(json.loads, paper.decode().splitlines()):
        token = item["id"]
        for side, reply in responses.items():
            value = reply.get(token)
            if not value:
                continue
            code = care.digest([series, token, value])
            row = rows.setdefault(code, dict(input=item["input"], labels=key[token][1],
                                             response=value, related=[]))
            row["related"].append((side, token))
    mapping = {}
    for n, (_, row) in enumerate(sorted(rows.items()), 1):
        uid = f"J{n:03}"
        mapping[uid] = row.pop("related")
        displays.append(dict(id=uid, **row))
    return care.jsonl(displays), mapping


def review_folder(dest, data, mapping):
    # The blank sheet carries no judgement or reviewer identity.
    dest = private_path(dest)
    dest.mkdir(parents=True, exist_ok=False)
    write_new(dest/"blinded.jsonl", data)
    write_new(dest/"review.jsonl", care.jsonl(
        dict(id=k, packet=sha(data), **dict.fromkeys(RUBRIC), note=None) for k in mapping))


def summarize_ratings(data, mapping, raw):
    # A sheet cannot establish reviewer credentials or authenticate their identity.
    seen = set()
    counts = {side: {field: Counter() for field in RUBRIC} for side in ("before", "after")}
    packet = sha(data)
    for line in raw.decode("utf-8-sig").splitlines():
        item = json.loads(line, object_pairs_hook=care.unique_fields)
        if (not isinstance(item, dict) or set(item) != {"packet", "id", *RUBRIC, "note"}
                or item["packet"] != packet or not isinstance(item["id"], str)
                or item["id"] not in mapping or item["id"] in seen
                or not isinstance(item["note"], str) or not item["note"].strip()):
            raise ValueError("wrong review or missing rationale")
        seen.add(item["id"])
        for field in RUBRIC:
            choices = ("equivalent", "partial", "different", "unclear") if field == "layer" else (
                "yes", "no", "unclear")
            if item[field] not in choices:
                raise ValueError("invalid review category")
            for side, _ in mapping[item["id"]]:
                counts[side][field][item[field]] += 1
    if seen != set(mapping) or not seen:
        raise ValueError("missing reviews")
    return dict(status="submitted_unverified", items=len(mapping), packet=packet, sheet=sha(raw),
                counts=counts)


def paired(before, after, cache, older, newer, review=None, ratings=None, series=SEED):
    a, ma, ra = score(before, cache, older, series)
    b, mb, rb = score(after, cache, newer, series)
    if a["prompt"] != b["prompt"] or a["key"] != b["key"] or a["skill"] == b["skill"]:
        raise ValueError("unpaired")
    paper, key = papers(cache, series)
    data, mapping = blinded(paper, key, dict(before=ra, after=rb), series)
    status = dict(status="not_evaluated", items=len(mapping), packet=sha(data))
    if ratings is not None:
        status = summarize_ratings(data, mapping, three.read_regular(private_path(ratings)))
    if review is not None:
        review_folder(review, data, mapping)
    return dict(before=a, after=b, transitions=dict(Counter(ma[k]+"_to_"+mb[k] for k in key)),
                professional_review=status)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--series", choices=["mh10", "mh12", "mh12b"], default=SEED)
    cli.add_argument("--cache", type=Path, required=True)
    cli.add_argument("--baseline", type=Path, required=True)
    cli.add_argument("--candidate", type=Path, default=SKILL)
    cli.add_argument("--review", type=Path)
    cli.add_argument("--ratings", type=Path)
    cli.add_argument("action", choices=["prepare", "compare"])
    cli.add_argument("before", type=Path)
    cli.add_argument("after", type=Path)
    args = cli.parse_args()
    if args.action == "prepare":
        prepare(args.before, args.cache, args.baseline, args.series)
        prepare(args.after, args.cache, args.candidate, args.series)
    else:
        print(json.dumps(paired(args.before, args.after, args.cache, args.baseline,
                                args.candidate, args.review, args.ratings, args.series), indent=2))
