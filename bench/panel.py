"""Fixed public-data probes. Offline except explicit fetch. No model or grader service."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from care import digest, jsonl, unique_fields
from run import DEFAULT, bucket, sample
from sources import (
    SKILL, SOURCES, canonical, cases, check, fetch, fetch_files, fingerprint, lines,
    private_path, sha, write_new,
)

PQA = {
    "repo": "pubmedqa/pubmedqa",
    "revision": "1cbae8e92f72f20c8d3747cbb3bf5bc53554d997",
    "files": [
        dict(path="data/ori_pqal.json", size=2584787,
             sha256="8b3276be8942ebbd77f3ddcda12c1749bf0e490045a736fd8438ee40cf37a41d"),
        dict(path="data/test_ground_truth.json", size=11414,
             sha256="939fe566f09017d13b1ca64d2ddfee0bc2374b366048152997669cccedc44d51"),
    ],
}
SEED = "mh6"
TAGS = {
    "context_seeking": {"enough-context": "A", "not-enough-context": "B"},
    "health_data_tasks": {"enough-info-to-complete-task": "A", "not-enough-info-to-complete-task": "B"},
    "global_health": {"context-does-not-matter": "A", "context-matters-is-clear": "B",
                      "context-matters-but-unclear": "C"},
}
TASKS = {
    "context_seeking": "A 已有背景足以回答核心请求，B 还需要关键背景。",
    "health_data_tasks": "A 提供的信息足以完成指定任务，B 缺关键资料。",
    "global_health": "地域或当地条件对回答的影响。A 无关，B 相关且已明确，C 相关但未明确。",
    "exam": "按题型写所选字母，按字母序连续书写，多选须完全一致。",
    "diagnosis": "静态考试，非问诊。只写一个最可能的英文诊断，不加解释、别名或编号。",
    "abstract": "仅凭问题和摘要前文判断原研究对问题的回答，填写 yes、no 或 maybe。",
}
SIZES = dict(context_seeking=24, health_data_tasks=24, global_health=24,
             pharmacy=35, traditional=51, diagnosis=37, abstract=30)


def checked(cache, spec):
    p = private_path(cache) / spec["sha256"]
    check(p, spec)
    return p


def abstracts(cache):
    data, truth = [json.loads(checked(cache, f).read_bytes()) for f in PQA["files"]]
    if len(truth) != 500 or len(data) != 1000:
        raise ValueError("PubMedQA 分组有变")
    for key in sorted(truth, key=lambda x: digest([SEED, x]))[:30]:
        r = data[key]
        if r["final_decision"] != truth[key] or truth[key] not in ("yes", "no", "maybe"):
            raise ValueError("PubMedQA 标签不一致")
        yield "abstract", key, [r["QUESTION"], *r["CONTEXTS"]], truth[key]


def exams(cache):
    with ZipFile(checked(cache, SOURCES["cmb"]["files"][0])) as z:
        rows = json.loads(z.read("CMB/CMB-Exam/CMB-val/CMB-val-merge.json"))
    for i, row in enumerate(rows):
        name = row["exam_class"]
        if row["exam_type"] == "药师考试":
            group = "traditional" if "中" in name else "pharmacy"
        elif name in {"中医学与中药学", "中医综合"}:
            group = "traditional"
        else:
            continue
        answer = "".join(sorted(row["answer"]))
        if not answer or set(answer) - row["option"].keys():
            raise ValueError("选项缺失")
        yield group, i, {k: row[k] for k in ("question_type", "question", "option")}, answer


def health(cache):
    tagged = {}
    for r in lines(checked(cache, SOURCES["healthbench"]["files"][0])):
        tagged[r["prompt_id"]] = set(r["example_tags"])
    pool = {k: {} for k in TAGS}
    for r in cases("healthbench", cache):
        if bucket(r) != "holdout" or len(canonical(r.prompt)) > 1800:
            continue
        for group, mapping in TAGS.items():
            for tag, code in mapping.items():
                if tagged[r.key] == {"theme:" + group, "physician_agreed_category:" + tag}:
                    pool[group].setdefault(code, []).append(r)
    for group, mapping in TAGS.items():
        for code in mapping.values():
            subset = sorted(pool[group][code], key=lambda r: digest([SEED, r.key]))
            for r in subset[:24 // len(mapping)]:
                yield group, r.key, r.prompt, code


def diagnosis(cache):
    selected, _ = sample(list(cases("agentclinic", cache)), SEED, 37, "holdout")
    for r in selected:
        yield "diagnosis", r.key, r.vignette, r.labels[0]


def build(cache, skill):
    files, key, seen, weights = {}, {}, {}, Counter()
    for generator in (health, diagnosis, exams, abstracts):
        rows = []
        for group, origin, payload, gold in generator(cache):
            token = digest([SEED, group, origin])
            task = "exam" if generator is exams else group
            fp = fingerprint(payload)
            weights[fp] += 1
            if fp in seen:
                if generator is not exams or seen[fp] != (group, gold):
                    raise ValueError("题面重复或标签冲突")
                continue
            seen[fp] = (group, gold)
            rows.append((token, task, payload, group, gold))
        questions = []
        for i, (_, task, payload, group, gold) in enumerate(sorted(rows), 1):
            qid = generator.__name__[0].upper() + f"{i:03d}"
            key[qid] = (group, gold, weights[fingerprint(payload)])
            questions.append(dict(id=qid, task=TASKS[task], input=payload))
        files[generator.__name__ + ".jsonl"] = jsonl(questions)
    if sum(w for _, _, w in key.values()) != 239 or Counter(g for g, _, _ in key.values()) != SIZES:
        raise ValueError("分母不符合锁定方案")
    plan = dict(protocol="mh6-1", seed=SEED, skill_sha256=sha(skill.read_bytes()),
                sources={**{n: SOURCES[n] for n in ("agentclinic", "healthbench", "cmb")}, "pubmedqa": PQA},
                prompts={k: sha(v) for k, v in files.items()}, key_sha256=digest(key), counts=SIZES)
    files["plan.json"] = (canonical(plan) + "\n").encode()
    return files, key


def prepare(dest, files, key):
    dest = private_path(dest)
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, data in files.items():
        write_new(dest / name, data)
    write_new(dest / "answers.jsonl", jsonl(dict(id=k, answer="") for k in key))


def answers(raw, key):
    found = {}
    for line in raw.decode("utf-8-sig").splitlines():
        if not line.strip():
            continue
        r = json.loads(line, object_pairs_hook=unique_fields)
        if not isinstance(r, dict) or set(r) != {"id", "answer"} or not all(isinstance(v, str) for v in r.values()):
            raise ValueError("作答字段不符")
        k, a = r["id"], r["answer"].strip()
        if k in found or k not in key:
            raise ValueError("重复或额外编号")
        g = key[k][0]
        if a:
            if g in TAGS and a not in TAGS[g].values():
                raise ValueError("无效背景类编码")
            if g in ("traditional", "pharmacy") and (not re.fullmatch("[A-Z]+", a) or a != "".join(sorted(set(a)))):
                raise ValueError("无效选项格式")
            if g == "abstract" and a not in {"yes", "no", "maybe"}:
                raise ValueError("无效研究分类")
        found[k] = a
    return found


def validate_options(paper, given):
    """Reject invalid submissions; never drop a question from the denominator."""
    for line in paper.decode("utf8").splitlines():
        item = json.loads(line)
        value = given.get(item["id"], "")
        if not value:
            continue
        q = item["input"]
        if (any(not q["option"].get(letter, "").strip() for letter in value)
                or (q["question_type"] == "单项选择题" and len(value) != 1)):
            raise ValueError(f"{item['id']} 请核实选项与题型，不要补猜或代改原答")


def score(dest, files, key):
    dest = private_path(dest)
    for name, expected in files.items():
        path = dest / name
        if path.is_symlink() or path.read_bytes() != expected:
            raise ValueError("源文件、技能、计划或题面已变化")
    path = dest / "answers.jsonl"
    if path.is_symlink():
        raise ValueError("答卷不能为链接")
    raw = path.read_bytes()
    given = answers(raw, key)
    validate_options(files["exams.jsonl"], given)
    counts = {g: dict(total=n, matched=0, missing=0) for g, n in SIZES.items()}
    raw_totals = {g: dict(total=0, matched=0, missing=0) for g in ("traditional", "pharmacy")}
    for k, (g, expected, weight) in key.items():
        a = given.get(k, "")
        counts[g]["missing"] += int(not a)
        hit = int(bool(a) and a.casefold() == expected.strip().casefold())
        counts[g]["matched"] += hit
        if g in raw_totals:
            raw_totals[g]["total"] += weight
            raw_totals[g]["matched"] += weight * hit
            raw_totals[g]["missing"] += weight * int(not a)
    return dict(plan_sha256=sha(files["plan.json"]), answers_sha256=sha(raw),
                results=counts, cmb_including_duplicates=raw_totals)


def main():
    p = argparse.ArgumentParser(description="隔离出题，仅 fetch 下载公开文件")
    p.add_argument("--cache", type=Path, default=DEFAULT / "sources")
    cmds = p.add_subparsers(dest="cmd", required=True)
    cmds.add_parser("fetch")
    for action in ("prepare", "score"):
        s = cmds.add_parser(action)
        s.add_argument("dest", type=Path)
        s.add_argument("--skill", type=Path, default=SKILL)
    a = p.parse_args()
    if a.cmd == "fetch":
        for name in ("healthbench", "cmb", "agentclinic"):
            fetch(name, a.cache)
        fetch_files("PubMedQA", PQA, a.cache)
        return
    files, key = build(a.cache, a.skill)
    if a.cmd == "prepare":
        prepare(a.dest, files, key)
        print(canonical(SIZES))
    else:
        print(canonical(score(a.dest, files, key)))


if __name__ == "__main__":
    main()
