"""Local review dimensions and strictly paired comparisons. Never infer a grade from text."""

from collections import Counter

from sources import canonical


CHECKS = ("triage", "medication", "evidence")
JUDGMENTS = {axis: ("pass", "fail") for axis in CHECKS}
JUDGMENTS["diagnosis"] = ("supported", "justified_defer", "missed", "overclaim")
JUDGMENTS["terminology"] = ("same_meaning", "different")
AXES = (*JUDGMENTS, "critical")
HITS = ("literal_top1", "literal_top3")


def validate_judgments(grade, ref, answer):
    """Old reviews may contain only met, note and critical."""
    unknown = grade.keys() - {"id", "met", "critical", "note", *JUDGMENTS}
    if unknown:
        raise ValueError("未知评阅字段，请检查拼写：" + ", ".join(sorted(unknown)))
    for axis, allowed in JUDGMENTS.items():
        value = grade.get(axis)
        if value is None:
            continue
        if value not in (*allowed, "na"):
            raise ValueError(f"{axis} 的评阅值无效")
        if not isinstance(grade.get("note"), str) or not grade["note"].strip():
            raise ValueError("请注明各项判断的依据，包括不适用的原因")
    if grade.get("terminology") in JUDGMENTS["terminology"] and not (ref["labels"] and answer["diagnoses"]):
        raise ValueError("复核首位名称需同时有参考病名和原答排序")
    if grade.get("diagnosis") == "justified_defer" and answer["diagnoses"]:
        raise ValueError("已提交病名排序，不能标为合理暂缓排序")


def outcomes(ref, answer, grade):
    row = {axis: grade.get(axis) for axis in AXES}
    if row["critical"] is not None:
        row["critical"] = "fail" if row["critical"] else "pass"
    if ref["labels"]:
        labels = {s.strip().casefold() for s in ref["labels"]}
        dx = [s.strip().casefold() for s in answer.get("diagnoses", [])]
        row["ranking"] = "ranked" if dx else "unranked"
        # Literal counts use ALL labelled questions, even with no submitted ranking.
        for axis, n in zip(HITS, (1, 3)):
            row[axis] = "hit" if labels.intersection(dx[:n]) else "no_hit"
    if not ref["labels"] or not answer.get("diagnoses"):
        row["terminology"] = "na"
    return row


def distribution(rows):
    return {axis: dict(Counter(r[axis] or "unknown" for r in rows)) for axis in AXES}


def align(run):
    """Match by private upstream ID, never by sort order or version-dependent test ID."""
    result = {}
    for token, ref in run.refs.items():
        key = ref["source_key"]
        if not isinstance(key, str) or not key.strip() or key in result:
            raise ValueError("病例标识为空或重复")
        payload = [run.docs[token], run.actors.get(token, {}), ref]
        content = canonical([{k: v for k, v in obj.items() if k != "id"} for obj in payload])
        result[key] = token, content
    return result


def compare_runs(before, after):
    for field in ("source", "mode", "split", "seed", "count", "lock_sha256"):
        if before.plan[field] != after.plan[field]:
            raise ValueError(f"两轮 {field} 不同")
    if before.plan["inputs"]["INSTRUCTIONS.txt"] != after.plan["inputs"]["INSTRUCTIONS.txt"]:
        raise ValueError("两轮评测指令不同")
    left, right = align(before), align(after)
    if left.keys() != right.keys():
        raise ValueError("两轮入选病例不同")
    axes = {axis: Counter() for axis in AXES}
    changed = []
    coverage = Counter()
    for key, (a, content) in left.items():
        b, other = right[key]
        if content != other:
            raise ValueError("两轮题面、患者材料或参考答案不同")
        left_status = "answered" if a in before.complete else "missing"
        right_status = "answered" if b in after.complete else "missing"
        coverage[f"{left_status}->{right_status}"] += 1
        transitions = {}
        if left_status != right_status:
            transitions["coverage"] = [left_status, right_status]
        for axis, old in before.rows[a].items():
            new = after.rows[b][axis]
            counts = axes.setdefault(axis, Counter())
            counts["total"] += 1
            if None in (old, new):
                counts["unknown"] += 1
            elif "na" in (old, new):
                counts["not_applicable"] += 1
            else:
                counts["paired"] += 1
                counts[f"{old}->{new}"] += 1
            if old != new:
                transitions[axis] = [old, new]
        if transitions:
            changed.append(dict(baseline_id=a, candidate_id=b, transitions=transitions))
    for counts in axes.values():
        for name in ("paired", "unknown", "not_applicable"):
            counts.setdefault(name, 0)
    return dict(source=before.plan["source"], split=before.plan["split"], mode=before.plan["mode"],
                seed=before.plan["seed"], total=len(left), coverage=coverage,
                baseline=before.identity(), candidate=after.identity(), axes=axes, changed=changed,
                warning="方向为旧到新。只核对固定材料，无法证明实际用过技能、追问所得相同或评分可靠。"
                        "字面命中含空答。人工评阅缺失不算通过。仅限模拟，不代表临床准确率。")
