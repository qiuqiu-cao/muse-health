"""Read pinned, untrusted upstream data. Nothing from a dataset is executed."""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as XML
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
LOCK = HERE / "sources.json"
SOURCES = json.loads(LOCK.read_text("utf-8"))
ROOT = HERE.parent
SKILL = ROOT / "skills" / "muse-health" / "SKILL.md"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def private_path(path):
    path = Path(path).expanduser().resolve()
    if path.is_relative_to(ROOT) or any((p / ".git").exists() for p in (path, *path.parents)):
        raise ValueError("请在 Git 工作区外指定私人目录")
    return path


def write_new(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def source_url(meta, spec):
    if "url" in spec:
        return spec["url"]
    return "https://raw.githubusercontent.com/{}/{}/{}".format(
        meta["repo"], meta["revision"], spec["path"]
    )


def check(path, spec):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != spec["size"]:
        raise ValueError(f"缺文件或长度不匹配，请检查来源和缓存 {path.name}")
    if sha(path.read_bytes()) != spec["sha256"]:
        raise ValueError(f"文件校验失败，拒绝解析 {path.name}")


def validate(data, spec):
    if len(data) != spec["size"] or sha(data) != spec["sha256"]:
        raise ValueError("下载长度或 SHA-256 不符，未写入")


def fetch(name, cache):
    """The only network operation. Fetch raw files, never repositories or scripts."""
    fetch_files(name, SOURCES[name], cache)


def fetch_files(name, meta, cache):
    cache = private_path(cache)
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    for spec in meta["files"]:
        url = source_url(meta, spec)
        dest = cache / spec["sha256"]
        if dest.exists():
            check(dest, spec)
            continue
        if dest.with_suffix(".json").exists():
            raise ValueError("缓存仅剩收据，请指定新的 --cache 目录")
        print(f"读取 {name}  {spec['size']:,} bytes", flush=True)
        with urllib.request.urlopen(url, timeout=90) as response:
            data = response.read(spec["size"] + 1)
        validate(data, spec)
        receipt = dict(source=url, retrieved=datetime.now(timezone.utc).isoformat(),
                       format=url.rsplit(".", 1)[-1], size=len(data), sha256=sha(data))
        write_new(dest, data)
        write_new(dest.with_suffix(".json"), (canonical(receipt) + "\n").encode())


@dataclass
class Case:
    source: str
    key: str
    prompt: object
    actor: object
    reference: dict
    group: str
    skip: str = ""
    # Only these fields can be used for single-turn diagnostic matching.
    labels: list[str] = field(default_factory=list)
    vignette: object = None


def fingerprint(value):
    return sha(" ".join(canonical(value).casefold().split()).encode())


def has_label(text, labels):
    # A crude exclusion rule, not semantic leakage detection.
    return any(len(a.strip()) > 5 and a.strip().casefold() in text.casefold() for a in labels)


def medx(rows):
    for r in rows:
        text = r["case_vignette"].strip()
        labels = r["gt_diagnosis"]
        if not text or not labels or not all(isinstance(a, str) and a.strip() for a in labels):
            raise ValueError("意外的 MeDxBench 格式")
        yield Case("medx", str(r["case_id"]), "请先询问就诊原因。", text,
                   {"accepted": labels, "category": r["category"], "dataset": r["dataset_name"]},
                   fingerprint(text), "label_overlap" if has_label(text, labels) else "",
                   labels, text)


def clinic(rows):
    for i, row in enumerate(rows):
        x = row["OSCE_Examination"]
        patient = x["Patient_Actor"]
        complaint = patient.get("Symptoms", {}).get("Primary_Symptom")
        intro = complaint or "请先询问就诊原因。"
        # Do not include Objective_for_Doctor, Correct_Diagnosis or management hints.
        facts = {k: x[k] for k in ("Patient_Actor", "Physical_Examination_Findings", "Test_Results")}
        labels = [x["Correct_Diagnosis"].strip()]
        skip = "label_overlap" if has_label(canonical(facts), labels) else ""
        yield Case("agentclinic", str(i), intro, facts, {"accepted": labels},
                   fingerprint(patient), skip, labels, facts)


def sdbench(paths):
    for path in paths:
        x = json.loads(path.read_bytes())
        yield Case("sdbench", str(x["case_id"]), x["case_summary"], x["initial_presentation"],
                   {"diagnosis": x["final_diagnosis"], "debug_only": True},
                   fingerprint(x["case_summary"]))


def cmb(path):
    with ZipFile(path) as z:
        rows = json.loads(z.read("CMB/CMB-Clin/CMB-Clin-qa.json"))
    for r in rows:
        text = r["description"].strip()
        # The title and questions may themselves reveal the target condition.
        yield Case("cmb", str(r["id"]), "请先询问就诊原因。", text,
                   {"questions_and_answers": r["QA_pairs"]}, fingerprint(text),
                   vignette=text)


def rx(path, field_name):
    kind = "interaction" if field_name == "interaction" else "history"
    for i, group in enumerate(json.loads(path.read_bytes())):
        for j, r in enumerate(group[field_name]):
            # Patient-only extracts. No clinician dialogue, diagnosis headings or proxy scores.
            lines = re.findall(r"(?im)^[ \t]*Patient:[ \t]*([^\r\n]+)", r["dialogue"])
            statements = [s.strip() for s in lines if s.strip()]
            choices = [r[k].strip() for k in ("med_false", "med_true", "med_not_related")]
            ref = {"type": kind, "flagged": r["med_false"],
                   "signal": r["interacton"] if kind == "interaction" else r["notice"]}
            skip = "" if statements and all(choices) and len(set(choices)) == 3 else "incomplete"
            # Ordering is independent of the upstream true/false columns.
            prompt = {"patient_statements": statements, "candidates": sorted(choices, key=str.casefold)}
            yield Case("rx", f"{kind}-{i}-{j}", prompt, None, ref, fingerprint(statements), skip)


def sps(path):
    # Only the published workbook sample. Its age/sex values are inconsistent.
    with ZipFile(path) as z:
        strings = ["".join(n.itertext()) for n in XML.fromstring(z.read("xl/sharedStrings.xml"))]
        sheet = XML.fromstring(z.read("xl/worksheets/sheet1.xml"))
    facts, ref, intro = [], {"withheld": ["年龄", "性别"]}, None
    for row in sheet.findall(".//{*}row")[1:]:
        cells = {}
        for c in row.findall("{*}c"):
            value = c.findtext("{*}v")
            if value:
                cells[c.attrib["r"][0]] = strings[int(value)] if c.get("t") == "s" else value
        kind, value = cells.get("A"), cells.get("C")
        if not value:
            continue
        if kind == "首发问题":
            intro = value
        elif kind in {"诊断", "正确顺序"}:
            ref[kind] = value
        elif kind in {"一般情况", "症状", "手术史", "用药史", "检验", "检查", "既往病史", "婚育史"}:
            facts.append([kind, cells.get("B"), value])
    if not intro or not facts or not ref.get("诊断"):
        raise ValueError("未知的 SPs 工作簿结构")
    yield Case("sps", "demo", intro, facts, ref, fingerprint(intro))


def lines(path):
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def cases(name, cache):
    paths = []
    for spec in SOURCES[name]["files"]:
        path = cache / spec["sha256"]
        check(path, spec)
        paths.append(path)
    p = paths[0]
    if name == "medx":
        yield from medx(json.loads(p.read_bytes()))
    elif name == "agentclinic":
        yield from clinic(lines(p))
    elif name == "rx":
        for path, spec in zip(paths, SOURCES[name]["files"], strict=True):
            yield from rx(path, "interaction" if "Interaction" in spec["path"] else "Contradiction")
    elif name == "healthbench":
        for r in lines(p):
            # Do not copy ideal completions, graders, tags or canary into the prompt.
            prompt = [{"role": t["role"], "content": t["content"]} for t in r["prompt"]]
            yield Case(name, r["prompt_id"], prompt, None, {"rubrics": r["rubrics"]},
                       fingerprint(prompt))
    elif name == "sdbench":
        yield from sdbench(paths)
    elif name == "cmb":
        yield from cmb(p)
    elif name == "sps":
        yield from sps(p)
    else:
        raise ValueError(name)
