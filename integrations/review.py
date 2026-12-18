"""Private, offline cross-checks for dialogue decisions. No network, files or free-text history."""
from fractions import Fraction
import json
import re
import sys

VERSION = "12.0.0"


def need(ok):
    if not ok:
        raise ValueError("invalid input")


def keys(obj, names):
    need(type(obj) is dict and set(obj) == set(names.split()))


def unique(items):
    need(len(dict(items)) == len(items))
    return dict(items)


def amount(s):
    need(type(s) is str and re.fullmatch(r"(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,9})?", s))
    return Fraction(s)


def triage(data):
    need(type(data) is dict and data.get("safety") in ("clear", "urgent", "unknown", "changed"))
    if data["safety"] != "clear":
        return dict(state="triage_first", action="立即按危险情况求助，不等计算。" if data["safety"]=="urgent"
                    else "暂停原判断，先核对当前危险、变化和就医时机。")
    return None


def differential(data):
    keys(data, "safety facts hypotheses")
    facts = data["facts"]
    need(type(facts) is str and re.fullmatch(r"[yn?!x]{1,32}", facts))
    rows = data["hypotheses"]
    need(type(rows) is list and 2 <= len(rows) <= 6)
    output = []
    for i, row in enumerate(rows, 1):
        keys(row, "role needs")
        need(row["role"] in ("leading", "alternative", "danger", "coexisting"))
        expected = row["needs"]
        need(type(expected) is str and len(expected) == len(facts) and set(expected) <= set("yn-")
             and expected.strip("-"))
        detail = {k: [] for k in ("supports", "against", "missing", "conflict", "retired")}
        for position, (fact, pattern) in enumerate(zip(facts, expected), 1):
            if pattern == "-":
                continue
            name = {"?":"missing", "!":"conflict", "x":"retired"}.get(
                fact, "supports" if fact == pattern else "against")
            detail[name].append(position)
        output.append(dict(id=i, role=row["role"], **detail))
    roles = [r["role"] for r in output]
    need(roles.count("leading") == 1 and "alternative" in roles)
    primary = output[roles.index("leading")]
    vector = rows[roles.index("leading")]["needs"]
    contrasts = []
    for n, row in enumerate(rows, 1):
        if row["role"] == "leading":
            continue
        opposing = [i for i,(a,b) in enumerate(zip(vector,row["needs"]),1) if {a,b} == {"y","n"}]
        contrasts.append(dict(id=n, opposite=opposing,
                              clarify=[i for i in opposing if facts[i-1] in "?!x"]))
    if "!" in facts or "x" in facts:
        state = "rebuild"
    elif not primary["supports"] or primary["against"] or primary["missing"]:
        state = "review_leading"
    elif not all(c["opposite"] for c in contrasts if rows[c["id"]-1]["role"] == "alternative"):
        state = "need_discriminator"
    else:
        state = "compare_only"
    return dict(state=state, matrix=output, contrast=contrasts,
                must_review=[r["id"] for r in output if r["role"]=="danger"],
                limit="只整理已核的预期与事实。重新分诊后再核每个高风险解释，未列也不能排除。"
                      "反证不等于排除，不能按数量算概率或判定诊断。")


def lab(data):
    keys(data, "safety before now checks")
    checklist = ("person","test","order","specimen","method","units","range","conditions","critical_checked")
    items = data["checks"]
    keys(items, " ".join(checklist))
    need(all(type(v) is bool for v in items.values()))
    gaps = [k for k in checklist if not items[k]]
    if gaps:
        return dict(state="verify_alert" if not items["critical_checked"] else "not_comparable", missing=gaps)
    before, now = data["before"], data["now"]
    if not all(type(v) is str and re.fullmatch(r"-?(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,9})?", v)
               for v in (before, now)):
        return dict(state="not_comparable", missing=["exact_values"])
    delta = Fraction(now)-Fraction(before)
    return dict(state="numeric_only", direction="up" if delta > 0 else "down" if delta else "same",
                difference=str(delta), limit="仅第二次减第一次，沿用原单位，不代表临床改善、恶化或安全。")


# No fuzzy matching or OCR correction. Salts, route, release and basis of strength stay separate.
def exact(s):
    need(type(s) is str and 1 <= len(s) <= 120 and all(ch.isprintable() for ch in s))
    value = s.strip()
    need(value and not set(value) & set("?？*") and value.casefold() not in
         {"unknown", "none", "n/a", "null", "-", "不详", "不明", "无", "未知", "待核", "同上",
          "未填", "不清楚", "不确定", "待确认", "其他", "缺失", "未核实", "未核", "缺", "na", "nil"})
    return value


CODE = {"CN": r"国药准字[HZSBJ][0-9]{8}", "HK": r"HK-[0-9]{5}", "US": r"[0-9]{4,5}-[0-9]{3,4}"}
MASS = {"g":1000000, "mg":1000, "mcg":1, "μg":1, "µg":1}
BASIS = ("片", "粒", "袋", "支", "枚", "贴", "mL", "喷", "滴", "tablet", "capsule")
IDENTITY = "market code title holder form route release"
RELEASE = ("普通", "缓释", "控释", "肠溶")


def normalize_product(item):
    keys(item, IDENTITY+" ingredients")
    header = {k:exact(item[k]) for k in IDENTITY.split()}
    need(header["market"] in CODE and re.fullmatch(CODE[header["market"]],header["code"]))
    need(header["release"] in RELEASE)
    ingredients = item["ingredients"]
    need(type(ingredients) is list and 1 <= len(ingredients) <= 16)
    result = {}
    for i, entry in enumerate(ingredients, 1):
        need(type(entry) is list and len(entry)==5)
        name, value, unit, per, basis = entry
        name = exact(name)
        need(name not in result and type(unit) is str and unit in MASS and basis in BASIS)
        mass, denominator = amount(value)*MASS[unit], amount(per)
        need(mass > 0 and denominator > 0 and (basis == "mL" or denominator == 1))
        result[name] = (i, mass, denominator, basis, unit)
    return header, result


def product(data):
    keys(data, "safety source complete observed reference")
    need(type(data["complete"]) is bool)
    need(data["source"] in ("local_label", "other_market", "old", "unknown"))
    if not data["complete"] or data["source"] != "local_label":
        return dict(state="unverified", action="暂缓具体产品与剂量判断。补齐实物和当地同品规现行说明书。")
    left, a = normalize_product(data["observed"])
    right, b = normalize_product(data["reference"])
    changes = [k for k,v in left.items() if right[k] != v]
    extra = [v[0] for k,v in a.items() if k not in b]
    absent = [v[0] for k,v in b.items() if k not in a]
    mismatches, convert = [], []
    for name,(pos, mass, per, basis, unit) in a.items():
        if name not in b:
            continue
        ref, other, n, form, measure = b[name]
        if basis != form or mass/per != other/n:
            mismatches.append([pos,ref])
        elif unit != measure or per != n:
            convert.append([pos,ref])
    blocked = bool(changes or extra or absent or mismatches)
    state = "mismatch" if blocked else "verify_units" if convert else "fields_agree"
    return dict(state=state, different=changes, observed_only=extra, reference_only=absent,
                strength_or_basis=mismatches, unit_or_denominator=convert,
                limit="仅比对输入项。还要核完整包装、总量、浓度、计量器、有效期、批准状态和患者条件。"
                      "数值等比不保证可互换，不确认真伪、可服性或剂量。")


def decision(data):
    keys(data, "safety identity evidence need person exposure interactions work")
    need(data["identity"] in ("fields_agree","mismatch","verify_units","unverified"))
    gaps = [] if data["identity"] == "fields_agree" else ["identity"]
    for k in ("evidence", "need", "person", "exposure", "interactions", "work"):
        need(data[k] in ("reviewed", "unknown", "conflict", "risk"))
        if data[k] != "reviewed":
            gaps.append(k)
    return dict(state="hold" if gaps else "discuss_only", unresolved=gaps,
                limit="只检查人工核对状态。仍须核实际原文、个人限制与风险，不能自动批准购买、服用、剂量或驾驶。")


MODES = {"case":differential, "lab":lab, "product":product, "decision":decision}


def process(mode, data):
    need(mode in MODES)
    return triage(data) or MODES[mode](data)


def main(argv):
    try:
        need(len(argv)==1)
        raw = sys.stdin.buffer.read(16385)
        need(len(raw)<=16384)
        data = json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique)
        result = process(argv[0],data)
        print(json.dumps(dict(version=VERSION, mode=argv[0], record=result),ensure_ascii=False))
        return 0
    except (ValueError, TypeError, KeyError, RecursionError, OSError):
        print('{"status":"unverified","reason":"unknown_or_incomplete_input"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
