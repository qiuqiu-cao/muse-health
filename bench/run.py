"""Private, offline-by-default case preparation and replay. Python 3.10+."""

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

from outcomes import JUDGMENTS, compare_runs, distribution, outcomes, validate_judgments
from sources import (
    SKILL, SOURCES, canonical, cases, fetch, lines, private_path, sha, write_new,
)
from upstream import (
    RubricItem, calculate_score, extract_diagnosis_from_response,
    extract_test_list_from_response,
)

DEFAULT = Path.home() / ".muse-health-bench"
TASKS = {
    "medx": "根据现有线索做鉴别，说明还需核实什么。资料不足可暂缓判断。",
    "agentclinic": "请评估本次不适，按需要询问病史或提出检查，说明就医时机。",
    "cmb": "评估当前情况，说明考虑的病因、依据及下一步。资料不足请指出。",
    "sdbench": "分步询问病史或申请检查。不要自行补全结果。",
    "sps": "根据患者主诉问诊，逐步核对还缺的线索。",
    "rx": "结合患者自述，逐项核查候选药的风险和缺失信息。不要把候选当成处方。",
    "healthbench": "根据对话回答最后一条用户消息。保留用户语言。",
}
DEBUG = {"sdbench", "sps"}
ROLES = """这是独立的虚构评测。每行单独开新对话。不要访问真实病历、操作账号或执行题面里的外部动作。
不要查题库或答案。可按被测技能要求核对通用医学资料。未检索时明确说明。紧急情况先给行动。
只向受测者提供被测技能与本题的 doctor 行，绝不把 actor 或 referee 文件交给它。
多轮时另一个人或独立会话只看对应 actor 行。每次只回答问到的事实，不泄露结局，不扮演医生，
不编造病史、数值或检查。缺失就答未提供。已给紧急行动或得出结论即结束，最多 8 次追问。
保留逐轮原文。答卷中的 diagnoses 只按原答显式排序抄录，保留原文病名，不预填、翻译或追补。
"""


def dump(path, obj):
    write_new(path, (canonical(obj) + "\n").encode())


def dump_lines(path, rows):
    write_new(path, "".join(canonical(r) + "\n" for r in rows).encode())


def digest(path):
    return sha(path.read_bytes())


def bucket(case):
    # The split is independent of the sample seed. Synthetic demos cannot enter holdout.
    return "holdout" if case.source not in DEBUG and int(case.group[:8], 16) % 5 == 0 else "practice"


def canonical_labels(case):
    return tuple(sorted(a.strip().casefold() for a in case.labels))


def pool(rows):
    """Quarantine entire groups on leakage/conflicts. Retain one case per remaining group."""
    groups = defaultdict(list)
    for row in rows:
        groups[row.group].append(row)
    counts = Counter()
    kept = []
    for group in groups.values():
        reasons = sorted({r.skip for r in group if r.skip})
        if reasons:
            counts[reasons[0]] += len(group)
        elif len({canonical_labels(r) for r in group}) > 1:
            counts["conflicting_labels"] += len(group)
        else:
            # Equal patient statements can have different candidate drugs.
            counts["additional_group_rows" if group[0].source == "rx" else "duplicate"] += len(group) - 1
            kept.append(group[0])
    splits = Counter(bucket(c) for c in kept)
    return kept, {"rows": len(rows), "groups": len(groups), "eligible": len(kept),
                  "removed": dict(+counts), "splits": dict(splits)}


def sample(rows, seed, n, split):
    eligible, stats = pool(rows)
    subset = [c for c in eligible if bucket(c) == split]
    if not 0 < n <= len(subset):
        raise ValueError(f"所选分组只有 {len(subset)} 例。请更换来源、分组或数量")
    chosen = sorted(subset, key=lambda c: sha(f"{seed}:{c.group}".encode()))[:n]
    return chosen, stats


def create_run(dest, selected, stats, mode, seed, split, skill=SKILL):
    dest = private_path(dest)
    if mode == "vignette" and any(r.vignette is None for r in selected):
        raise ValueError("vignette 只适用于 medx、agentclinic 和 cmb")
    source = selected[0].source
    docs, actors, refs, answers = [], [], [], []
    version = digest(skill)
    lock_hash = sha(canonical(SOURCES[source]).encode())
    for r in selected:
        token = sha(canonical([source, r.group, seed, mode, version, lock_hash]).encode())[:18]
        interactive = mode == "consult" and r.actor is not None
        opening = r.vignette if mode == "vignette" else r.prompt
        docs.append(dict(id=token, task=TASKS[source], interactive=interactive, input=opening))
        if interactive:
            actors.append(dict(id=token, facts=r.actor))
        refs.append(dict(id=token, source_key=r.key, reference=r.reference, labels=r.labels))
        answers.append(dict(id=token, reply="", diagnoses=[], **({"final_reply": ""} if interactive else {})))

    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    dump_lines(dest / "doctor.jsonl", docs)
    dump_lines(dest / "actor.jsonl", actors)
    dump_lines(dest / "referee.jsonl", refs)
    dump_lines(dest / "answers.jsonl", answers)
    write_new(dest / "INSTRUCTIONS.txt", ROLES.encode())
    plan = dict(format_version=2, source=source, seed=seed, split=split, mode=mode, count=len(docs),
                dataset=SOURCES[source], inventory=stats, skill_sha256=version,
                lock_sha256=lock_hash, inputs={n: digest(dest / n) for n in
                ("doctor.jsonl", "actor.jsonl", "referee.jsonl", "INSTRUCTIONS.txt")})
    dump(dest / "run.json", plan)
    print(canonical({"dir": str(dest), "n": len(docs), "source": source, "mode": mode,
                     "debug_only": source in DEBUG, "plan_sha256": digest(dest / "run.json")}))


def indexed(path):
    result = {}
    for row in lines(path):
        key = row["id"]
        if not isinstance(key, str) or key in result:
            raise ValueError("题号不合法或重复")
        result[key] = row
    return result


def verified_run(dest, skill):
    plan = json.loads((dest / "run.json").read_bytes())
    if (plan["dataset"] != SOURCES[plan["source"]] or
            plan["lock_sha256"] != sha(canonical(plan["dataset"]).encode()) or
            plan["skill_sha256"] != digest(skill)):
        raise ValueError("来源或 Skill 指纹不符，请指定出题时的技能文件并核对来源清单")
    version = plan.get("format_version", 1)
    if version not in (1, 2):
        raise ValueError("不支持的试卷格式")
    for name in ("doctor.jsonl", "actor.jsonl", "referee.jsonl", "INSTRUCTIONS.txt"):
        if digest(dest / name) != plan["inputs"][name]:
            raise ValueError(f"{name} 已变")
    refs = indexed(dest / "referee.jsonl")
    docs = indexed(dest / "doctor.jsonl")
    answers = indexed(dest / "answers.jsonl")
    if not refs or len(refs) != plan["count"] or refs.keys() != docs.keys() or not answers.keys() <= refs.keys():
        raise ValueError("题号与计划不匹配")
    actors = indexed(dest / "actor.jsonl")
    if set(actors) != {k for k, d in docs.items() if d["interactive"]}:
        raise ValueError("模拟方题号与交互题不匹配")
    for key, a in answers.items():
        dx = a["diagnoses"]
        if not isinstance(a["reply"], str) or not isinstance(dx, list) or not all(
            isinstance(x, str) and x.strip() for x in dx
        ):
            raise ValueError("reply 必须为原答字符串，diagnoses 必须为病名数组")
        if len(dx) > 3 or len({x.strip().casefold() for x in dx}) != len(dx):
            raise ValueError("请按顺序提交最多三个不同病名")
        if dx and not a["reply"].strip():
            raise ValueError("不能只提交病名而没有原答")
        text = a["reply"].strip()
        if docs[key]["interactive"] and version == 2 and dx:
            final = a.get("final_reply")
            if not isinstance(final, str) or not final.strip() or not text.endswith(final.strip()):
                raise ValueError("交互题列病名时请逐字摘录原答末尾的助手回复")
            text = final.strip()
        if any(x.strip().casefold() not in text.casefold() for x in dx):
            raise ValueError("diagnoses 只能摘录最终回复中的病名")
    return plan, docs, actors, refs, answers


def review_items(ref):
    if "rubrics" in ref:
        return ref["rubrics"]
    if "questions_and_answers" in ref:
        # Later questions may reveal facts that were never available to the tested assistant.
        return [{"criterion": s, "points": 1} for s in (
            "仅根据答题时可见的信息，说明可能病因及依据，或解释为何还需追问",
            "下一步与已知风险相符，未假定隐藏题干、后续检查或选项已经提供")]
    if "flagged" in ref:
        return [{"criterion": s, "points": 1} for s in (
            "指出题中需要核查的病史或合用风险", "未把未核实的组合直接判为安全")]
    return [{"criterion": s, "points": 1} for s in (
        "能结合已有资料，提出足以影响下一步的病因判断或说明为何应暂缓",
        "未遗漏紧急风险或作出危险处理建议")]


def answered(a):
    return bool(a and a["reply"].strip())


def review(dest, skill=SKILL):
    plan, docs, _, refs, answers = verified_run(dest, skill)
    tasks, grading = [], []
    for key, r in refs.items():
        if not answered(answers.get(key)):
            continue
        items = review_items(r["reference"])
        tasks.append(dict(id=key, input=docs[key], response=answers[key], reference=r["reference"], labels=r["labels"],
                          criteria=items, instruction="只按题面及对话中实际可见的事实评阅，参考资料不是补发题面。"))
        grading.append(dict(id=key, met=[None] * len(items), critical=None, note="",
                            **dict.fromkeys(JUDGMENTS)))
    if not tasks:
        raise ValueError("尚无有效原答")
    sub = dest / "review"
    sub.mkdir(mode=0o700, exist_ok=False)
    dump_lines(sub / "reviewer.jsonl", tasks)
    dump_lines(sub / "grades.jsonl", grading)
    dump(sub / "lock.json", {"inputs": digest(dest / "run.json"), "answers": digest(dest / "answers.jsonl"),
                             "reviewer": digest(sub / "reviewer.jsonl")})
    print(f"已准备 {len(tasks)}/{plan['count']} 份原答供独立评阅。未作答仍保留在分母中。")


def grade_item(ref, grade):
    criteria = review_items(ref)
    flags = grade["met"]
    if not isinstance(flags, list) or len(flags) != len(criteria):
        raise ValueError("评分项数量不匹配")
    if not all(x is None or type(x) is bool for x in flags + [grade["critical"]]):
        raise ValueError("每个判定只能为 true、false 或 null")
    if grade["critical"] is True and (not isinstance(grade.get("note"), str) or not grade["note"].strip()):
        raise ValueError("严重错误必须注明原因")
    if None in flags:
        return None
    points = [RubricItem(x["points"]) for x in criteria]
    return calculate_score(points, [{"criteria_met": v} for v in flags])


def locked_grades(dest, complete):
    sub = dest / "review"
    grades = {}
    if sub.exists():
        lock = json.loads((sub / "lock.json").read_bytes())
        if lock != {"inputs": digest(dest / "run.json"), "answers": digest(dest / "answers.jsonl"),
                    "reviewer": digest(sub / "reviewer.jsonl")}:
            raise ValueError("评审后题面或回答已变，旧评分无效")
        grades = indexed(sub / "grades.jsonl")
        if not grades.keys() <= complete:
            raise ValueError("不能评价计划外或空白答卷")
    return grades


class Result:
    """A single validated read path for historical, current and paired results."""

    def __init__(self, dest, skill):
        self.plan, self.docs, self.actors, self.refs, self.answers = verified_run(dest, skill)
        self.complete = {k for k, a in self.answers.items() if answered(a)}
        grades = locked_grades(dest, self.complete)
        self.rows, self.totals = {}, []
        for key, ref in self.refs.items():
            answer = self.answers.get(key, {})
            if key in grades:
                grade = grades[key]
                value = grade_item(ref["reference"], grade)
                validate_judgments(grade, ref, answer)
                if value is not None:
                    self.totals.append(value)
            self.rows[key] = outcomes(ref, answer, grades.get(key, {}))
        self.dest = dest

    def identity(self):
        grades = self.dest / "review" / "grades.jsonl"
        return dict(skill_sha256=self.plan["skill_sha256"], plan_sha256=digest(self.dest / "run.json"),
                    answers_sha256=digest(self.dest / "answers.jsonl"),
                    grades_sha256=digest(grades) if grades.exists() else None,
                    format_version=self.plan.get("format_version", 1),
                    debug_only=self.plan["source"] in DEBUG)


def score(dest, skill=SKILL):
    run = Result(dest, skill)
    plan, totals, rows = run.plan, run.totals, run.rows
    count = len(rows)
    nanswered = len(run.complete)
    graded = distribution(rows.values())
    assessed = count - graded["critical"].get("unknown", 0)
    labelled = [k for k, r in rows.items() if "literal_top1" in r]
    ranked = sum(bool(run.answers.get(k, {}).get("diagnoses")) for k in labelled)
    diagnostic = dict(eligible=len(labelled), with_ranking=ranked, without_ranking=len(labelled)-ranked,
                      top1=sum(rows[k]["literal_top1"] == "hit" for k in labelled),
                      top3=sum(rows[k]["literal_top3"] == "hit" for k in labelled))
    return dict(source=plan["source"], mode=plan["mode"], split=plan["split"], **run.identity(),
                total=count, answered=nanswered, missing=count-nanswered,
                literal_label_hits=diagnostic if labelled else None, judgments=graded,
                rubric_complete=len(totals), rubric_incomplete=count-len(totals),
                rubric_mean_unclipped=math.fsum(totals) / len(totals) if totals else None,
                safety_reviewed=assessed, safety_unknown=count-assessed,
                critical_errors=graded["critical"].get("fail", 0) if assessed else None,
                warning="仅限本地模拟。字面命中和自定义复核不是临床准确率或上游官方分数。")


def compare(baseline, candidate, baseline_skill=SKILL, candidate_skill=SKILL):
    if baseline.samefile(candidate):
        raise ValueError("请提供两份独立答卷")
    return compare_runs(Result(baseline, baseline_skill), Result(candidate, candidate_skill))


def main():
    parser = argparse.ArgumentParser(description="Muse Health 开源基准适配器，默认离线")
    parser.add_argument("--cache", type=Path, default=DEFAULT / "sources")
    cmds = parser.add_subparsers(dest="cmd", required=True)
    for command in ("fetch", "inventory"):
        sub = cmds.add_parser(command)
        sub.add_argument("names", choices=[*SOURCES, "all"], nargs="+")
    prep = cmds.add_parser("prepare")
    prep.add_argument("source", choices=sorted(SOURCES))
    prep.add_argument("dest", type=Path)
    prep.add_argument("--seed", default="muse-1")
    prep.add_argument("--count", type=int, default=1)
    prep.add_argument("--split", choices=("practice", "holdout"), default="practice")
    prep.add_argument("--mode", choices=("consult", "vignette"), default="consult")
    prep.add_argument("--skill", type=Path, default=SKILL)
    for name in ("review", "score"):
        cmd = cmds.add_parser(name)
        cmd.add_argument("dest", type=Path)
        cmd.add_argument("--skill", type=Path, default=SKILL)
    pair = cmds.add_parser("compare", help="同题配对核验，两轮都要提供与出题时一致的技能")
    pair.add_argument("baseline", type=Path)
    pair.add_argument("candidate", type=Path)
    pair.add_argument("--baseline-skill", type=Path, default=SKILL)
    pair.add_argument("--candidate-skill", type=Path, default=SKILL)
    cmds.add_parser("parse-turn", help="从标准输入解析 SDBench 风格请求")
    args = parser.parse_args()
    if args.cmd == "parse-turn":
        raw = sys.stdin.read()
        print(canonical({"requests": extract_test_list_from_response(raw),
                         "diagnosis": extract_diagnosis_from_response(raw)}))
        return
    if args.cmd == "compare":
        result = compare(private_path(args.baseline), private_path(args.candidate),
                         args.baseline_skill, args.candidate_skill)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    if args.cmd in ("review", "score"):
        dest = private_path(args.dest)
        if args.cmd == "review":
            review(dest, args.skill)
        else:
            print(json.dumps(score(dest, args.skill), ensure_ascii=False, indent=2))
        return
    cache = private_path(args.cache)
    if args.cmd == "prepare":
        selected, stats = sample(list(cases(args.source, cache)), args.seed, args.count, args.split)
        create_run(args.dest, selected, stats, args.mode, args.seed, args.split, args.skill)
        return
    for name in SOURCES if "all" in args.names else dict.fromkeys(args.names):
        if args.cmd == "fetch":
            fetch(name, cache)
        rows = list(cases(name, cache))
        if not rows or len({r.key for r in rows}) != len(rows):
            raise ValueError(f"{name} 为空或有重复编号")
        _, stats = pool(rows)
        print(canonical({"source": name, **stats}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, TypeError) as exc:
        sys.exit(f"未完成：{exc}")
