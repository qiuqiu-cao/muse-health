"""Offline laboratory medicine report validator, unit converter, formulas, and longitudinal comparator (Muse Health 15.4).

Pure Python 3.10+ standard library. Zero network access, zero disk writes.
Covers 10 core panels (CBC, liver, renal, electrolytes, lipids, glucose, HbA1c, thyroid, urinalysis, coagulation).
Strictly separates reference intervals, clinical decision thresholds, and institutional critical-value alerts.
Never swaps eGFR and Cockcroft-Gault CrCl against a drug label's specified renal metric.
"""
from datetime import date
from decimal import Decimal, InvalidOperation
import json
import re
import sys

VERSION = "15.0.0-rc4"
LIMIT_BYTES = 65536

PANELS = {
    "cbc": ("血常规", ("wbc", "hb", "plt", "mcv", "neutrophils")),
    "liver": ("肝功能", ("alt", "ast", "alp", "ggt", "tbil", "dbil", "albumin")),
    "renal": ("肾功能", ("creatinine", "bun", "urea", "uric_acid", "egfr", "uacr")),
    "electrolytes": ("电解质", ("potassium", "sodium", "chloride", "calcium", "magnesium", "phosphorus")),
    "lipids": ("血脂", ("tc", "tg", "ldl_c", "hdl_c", "non_hdl_c")),
    "glucose": ("血糖", ("fpg", "ppg_2h", "random_glucose")),
    "hba1c": ("糖化血红蛋白", ("hba1c",)),
    "thyroid": ("甲状腺功能", ("tsh", "ft4", "ft3")),
    "urinalysis": ("尿常规", ("urine_protein", "urine_rbc", "urine_wbc", "urine_nitrite", "urine_ketones", "urine_glucose")),
    "coagulation": ("凝血功能", ("pt", "inr", "aptt", "fibrinogen", "d_dimer")),
}

ALL_ANALYTES = {a for _, items in PANELS.values() for a in items}
ANALYTE_TO_PANEL = {a: p for p, (_, items) in PANELS.items() for a in items}

# Analyte-specific conversion factors to canonical SI unit (strictly per-analyte; NEVER share factors across analytes!)
# Each entry: canonical_unit, {unit: multiplier_to_canonical}
ANALYTE_UNITS = {
    "fpg": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("18.0182")}),
    "ppg_2h": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("18.0182")}),
    "random_glucose": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("18.0182")}),
    "tc": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("38.67")}),
    "ldl_c": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("38.67")}),
    "hdl_c": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("38.67")}),
    "non_hdl_c": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("38.67")}),
    "tg": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("88.57")}),
    "creatinine": ("umol/L", {"umol/L": Decimal("1"), "µmol/L": Decimal("1"), "μmol/L": Decimal("1"), "mg/dL": Decimal("88.42")}),
    "uric_acid": ("umol/L", {"umol/L": Decimal("1"), "µmol/L": Decimal("1"), "μmol/L": Decimal("1"), "mg/dL": Decimal("59.48")}),
    "tbil": ("umol/L", {"umol/L": Decimal("1"), "µmol/L": Decimal("1"), "μmol/L": Decimal("1"), "mg/dL": Decimal("17.1")}),
    "dbil": ("umol/L", {"umol/L": Decimal("1"), "µmol/L": Decimal("1"), "μmol/L": Decimal("1"), "mg/dL": Decimal("17.1")}),
    "bun": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("2.801")}),
    "urea": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("6.006")}),
    "calcium": ("mmol/L", {"mmol/L": Decimal("1"), "mg/dL": Decimal("1") / Decimal("4.008")}),
    "hb": ("g/L", {"g/L": Decimal("1"), "g/dL": Decimal("10")}),
    "albumin": ("g/L", {"g/L": Decimal("1"), "g/dL": Decimal("10")}),
    "potassium": ("mmol/L", {"mmol/L": Decimal("1"), "mEq/L": Decimal("1")}),
    "sodium": ("mmol/L", {"mmol/L": Decimal("1"), "mEq/L": Decimal("1")}),
    "chloride": ("mmol/L", {"mmol/L": Decimal("1"), "mEq/L": Decimal("1")}),
    "alt": ("U/L", {"U/L": Decimal("1"), "IU/L": Decimal("1")}),
    "ast": ("U/L", {"U/L": Decimal("1"), "IU/L": Decimal("1")}),
    "alp": ("U/L", {"U/L": Decimal("1"), "IU/L": Decimal("1")}),
    "ggt": ("U/L", {"U/L": Decimal("1"), "IU/L": Decimal("1")}),
    "wbc": ("10^9/L", {"10^9/L": Decimal("1"), "K/uL": Decimal("1")}),
    "plt": ("10^9/L", {"10^9/L": Decimal("1"), "K/uL": Decimal("1")}),
    "tsh": ("mIU/L", {"mIU/L": Decimal("1"), "uIU/mL": Decimal("1"), "µIU/mL": Decimal("1")}),
    "ft4": ("pmol/L", {"pmol/L": Decimal("1"), "ng/dL": Decimal("12.87")}),
    "ft3": ("pmol/L", {"pmol/L": Decimal("1"), "pg/mL": Decimal("1.536")}),
    "inr": ("ratio", {"ratio": Decimal("1"), "INR": Decimal("1"), "1": Decimal("1")}),
    "pt": ("s", {"s": Decimal("1"), "sec": Decimal("1")}),
    "aptt": ("s", {"s": Decimal("1"), "sec": Decimal("1")}),
    "egfr": ("mL/min/1.73m2", {"mL/min/1.73m2": Decimal("1"), "mL/min/1.73m²": Decimal("1")}),
    "uacr": ("mg/g", {"mg/g": Decimal("1"), "mg/mmol": Decimal("8.84")}),
}

FASTING_SENSITIVE = frozenset({"fpg", "tg", "ldl_c"})
BOUND_RE = re.compile(r"^\s*(<=|>=|<|>|≤|≥)\s*([0-9]+(?:\.[0-9]+)?)\s*$")
NUM_RE = re.compile(r"^(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,6})?$")
DATE_RE = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})$")
_UNKNOWN_METHOD_RE = re.compile(
    r"^(?:unknown|unspecified|none|n/?a|null|-|missing|not\s+(?:specified|stated|mentioned|reported)|"
    r"(?:(?:测量|检测|检验|分析|检查)?方法)?未(?:提及|注明|说明|写明|述|报|详|明确|知)(?:(?:测量|检测|检验|分析|检查)?方法)?|"
    r"(?:测量|检测|检验|分析|检查)?方法(?:不详|不明|未知|缺失|缺|无)|"
    r"缺(?:(?:测量|检测|检验|分析|检查)?方法|失)|未知|不明|不详|无|缺)$",
    re.IGNORECASE,
)
_HOLD_PATTERN_CLUES = frozenset({
    "hemolysis_pseudohyperkalemia_risk",
    "biotin_thyroid_interference",
    "liver_alt_tbil_co_elevation",
    "renal_cr_k_co_elevation",
})


def _need(ok, msg="invalid lab_panel input"):
    if not ok:
        raise ValueError(msg)


def _unique(pairs):
    d = dict(pairs)
    _need(len(d) == len(pairs), "duplicate JSON keys")
    return d


def _reject_constant(tok):
    raise ValueError(f"non-finite JSON constant: {tok}")


def _dec(val):
    _need(type(val) is str and NUM_RE.fullmatch(val.strip()) is not None, "invalid numeric string")
    try:
        return Decimal(val.strip())
    except InvalidOperation:
        raise ValueError("invalid decimal")


def _parse_date(val):
    if val is None or val == "unknown":
        return None
    _need(type(val) is str)
    m = DATE_RE.fullmatch(val.strip())
    _need(m is not None, "invalid ISO date")
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def convert_analyte(obj: dict) -> dict:
    """Strictly analyte-specific unit conversion (never shares factors across unrelated analytes)."""
    _need(type(obj) is dict and set(obj) == {"analyte", "value", "from_unit", "to_unit"})
    analyte = obj["analyte"]
    _need(type(analyte) is str and analyte in ALL_ANALYTES, "unknown analyte")
    fu, tu = obj["from_unit"], obj["to_unit"]
    _need(type(fu) is str and type(tu) is str)
    val = _dec(obj["value"])
    _need(val >= 0)

    if analyte == "hba1c":
        if fu == "%" and tu == "mmol/mol":
            out_v = Decimal("10.929") * (val - Decimal("2.15"))
            _need(out_v >= 0, "out-of-range HbA1c")
            return dict(
                analyte="hba1c", input=f"{val} %", output=f"{out_v.quantize(Decimal('0.1'))} mmol/mol",
                converted_value=str(out_v.quantize(Decimal("0.1"))), unit="mmol/mol",
                formula="IFCC = 10.929 × (NGSP − 2.15)", evidence_id="EV_LAB_HBA1C_IFCC",
                caveat="溶血性贫血、缺铁、近期输血、血红蛋白病、晚期CKD或妊娠期HbA1c可能失真。",
            )
        if fu == "mmol/mol" and tu == "%":
            out_v = Decimal("0.09148") * val + Decimal("2.152")
            return dict(
                analyte="hba1c", input=f"{val} mmol/mol", output=f"{out_v.quantize(Decimal('0.01'))} %",
                converted_value=str(out_v.quantize(Decimal("0.01"))), unit="%",
                formula="NGSP = 0.09148 × IFCC + 2.152", evidence_id="EV_LAB_HBA1C_IFCC",
                caveat="溶血性贫血、缺铁、近期输血、血红蛋白病、晚期CKD或妊娠期HbA1c可能失真。",
            )
        if fu == tu and fu in ("%", "mmol/mol"):
            return dict(analyte="hba1c", input=f"{val} {fu}", output=f"{val} {tu}",
                        converted_value=str(val), unit=tu, formula="identity", evidence_id="EV_LAB_HBA1C_IFCC")
        raise ValueError("unsupported HbA1c units")

    _need(analyte in ANALYTE_UNITS, "analyte has no verified unit conversion table")
    canon_unit, table = ANALYTE_UNITS[analyte]
    _need(fu in table and tu in table, "unsupported unit for this specific analyte")
    in_canon = val * table[fu]
    out_v = in_canon / table[tu]
    rounded = out_v.quantize(Decimal("0.01"))
    return dict(
        analyte=analyte,
        panel=ANALYTE_TO_PANEL[analyte],
        input=f"{val} {fu}",
        converted_value=str(rounded),
        unit=tu,
        canonical_unit=canon_unit,
        limit="仅按特定检验项目分子量/主方程做单位换算，严禁跨项目套用相同单位换算系数，亦不替代原实验室参考区间。",
    )


def run_formula(obj: dict) -> dict:
    """Verified laboratory formulas with strict population, unit, boundary & drug-label renal metric guards."""
    _need(type(obj) is dict and "formula" in obj)
    fname = obj["formula"]
    _need(fname in ("ckd_epi_2021_cr", "cockcroft_gault", "hba1c_convert", "friedewald_ldl", "non_hdl_c"))

    if fname == "ckd_epi_2021_cr":
        req = {"formula", "age_years", "sex", "creatinine", "unit"}
        opt = {"steady_state", "pregnant", "extreme_muscle_mass", "drug_label_requires"}
        _need(req <= set(obj) and set(obj) <= (req | opt))
        age = _dec(obj["age_years"])
        sex = obj["sex"]
        scr = _dec(obj["creatinine"])
        unit = obj["unit"]
        steady = obj.get("steady_state", True)
        preg = obj.get("pregnant", False)
        ext_m = obj.get("extreme_muscle_mass", False)
        label_req = obj.get("drug_label_requires")
        _need(sex in ("female", "male") and unit in ("mg/dL", "umol/L", "µmol/L", "μmol/L"))
        _need(type(steady) is bool and type(preg) is bool and type(ext_m) is bool)
        _need(label_req is None or label_req in ("eGFR", "CrCl", "unknown"))
        _need(scr > 0 and age > 0)

        blocks = []
        if age < Decimal("18") or age >= Decimal("130"):
            blocks.append("age_out_of_scope: CKD-EPI 2021 仅适用于 18–129 岁成人")
        if not steady:
            blocks.append("non_steady_state_aki: 急性肾损伤或肌酐快速波动期 eGFR 公式不可靠")
        if preg:
            blocks.append("pregnancy_out_of_scope: 妊娠期肾小球滤过生理变化，公式不可直接套用")
        if ext_m:
            blocks.append("extreme_muscle_mass: 截肢、重度肌少症或极端肌肉量者肌酐法 eGFR 失真，建议核胱抑素C")
        if label_req == "CrCl":
            blocks.append("renal_metric_substitution_blocked: 所核药物说明书要求 Cockcroft-Gault 肌酐清除率（CrCl），不得直接用 eGFR 替代调量")
        if blocks:
            return dict(formula=fname, state="out_of_scope_or_blocked", blocks=blocks, value=None, evidence_id="EV_LAB_CKDEPI_2021")

        scr_mg = float(scr / Decimal("88.42")) if unit != "mg/dL" else float(scr)
        k = 0.7 if sex == "female" else 0.9
        a = -0.241 if sex == "female" else -0.302
        sex_f = 1.012 if sex == "female" else 1.0
        egfr = 142.0 * (min(scr_mg / k, 1.0) ** a) * (max(scr_mg / k, 1.0) ** -1.200) * (0.9938 ** float(age)) * sex_f
        return dict(
            formula=fname, state="calculated", value=round(egfr, 1), unit="mL/min/1.73m2",
            population=">=18岁稳态肌酐非孕成人", evidence_id="EV_LAB_CKDEPI_2021",
            drug_dosing_note="慢性肾病分期需间隔>=90天复查确认；若药物说明书要求 CrCl（mL/min），不得直接拿 eGFR 替代。",
        )

    if fname == "cockcroft_gault":
        req = {"formula", "age_years", "sex", "weight_kg", "creatinine", "unit"}
        opt = {"steady_state", "pregnant", "drug_label_requires"}
        _need(req <= set(obj) and set(obj) <= (req | opt))
        age = _dec(obj["age_years"])
        sex = obj["sex"]
        wt = _dec(obj["weight_kg"])
        scr = _dec(obj["creatinine"])
        unit = obj["unit"]
        steady = obj.get("steady_state", True)
        preg = obj.get("pregnant", False)
        label_req = obj.get("drug_label_requires")
        _need(sex in ("female", "male") and unit in ("mg/dL", "umol/L", "µmol/L", "μmol/L"))
        _need(type(steady) is bool and type(preg) is bool and age > 0 and wt > 0 and scr > 0)
        _need(label_req is None or label_req in ("eGFR", "CrCl", "unknown"))

        blocks = []
        if age < Decimal("18") or age >= Decimal("130"):
            blocks.append("age_out_of_scope")
        if not steady:
            blocks.append("non_steady_state_aki")
        if preg:
            blocks.append("pregnancy_out_of_scope: 妊娠期肾清除率生理改变，Cockcroft-Gault 公式不可直接套用")
        if label_req == "eGFR":
            blocks.append("renal_metric_substitution_blocked: 所核药物说明书要求 eGFR，请勿与 Cockcroft-Gault CrCl 混用")
        if blocks:
            return dict(formula=fname, state="out_of_scope_or_blocked", blocks=blocks, value=None, evidence_id="EV_LAB_COCKCROFT_GAULT")

        scr_mg = float(scr / Decimal("88.42")) if unit != "mg/dL" else float(scr)
        crcl = ((140.0 - float(age)) * float(wt) / (72.0 * scr_mg)) * (0.85 if sex == "female" else 1.0)
        return dict(
            formula=fname, state="calculated", value=round(crcl, 1), unit="mL/min",
            population=">=18岁稳态肌酐成人（肥胖或极端体重须核理想/调整体重口径）",
            evidence_id="EV_LAB_COCKCROFT_GAULT",
            drug_dosing_note="仅用于对照明确要求 CrCl 的药品说明书，不作为独立处方调量指令。",
        )

    if fname == "hba1c_convert":
        _need(set(obj) == {"formula", "value", "from_unit", "to_unit"})
        return convert_analyte(dict(analyte="hba1c", value=obj["value"], from_unit=obj["from_unit"], to_unit=obj["to_unit"]))

    if fname == "friedewald_ldl":
        req = {"formula", "tc", "hdl_c", "tg", "unit", "fasting"}
        _need(set(obj) == req)
        unit = obj["unit"]
        fasting = obj["fasting"]
        _need(unit in ("mmol/L", "mg/dL") and type(fasting) is bool)
        tc, hdl, tg = _dec(obj["tc"]), _dec(obj["hdl_c"]), _dec(obj["tg"])
        _need(tc > 0 and hdl >= 0 and tg >= 0)
        blocks = []
        if not fasting:
            blocks.append("non_fasting_friedewald_invalid: Friedewald 公式要求空腹血脂标本")
        tg_limit = Decimal("4.5") if unit == "mmol/L" else Decimal("400")
        if tg >= tg_limit:
            blocks.append(f"high_tg_friedewald_invalid: 甘油三酯 >= {tg_limit} {unit} 时 Friedewald 估算 LDL-C 失效，请看直接法 LDL-C 与非 HDL-C")
        if blocks:
            return dict(formula=fname, state="out_of_scope_or_blocked", blocks=blocks, value=None, evidence_id="EV_LAB_FRIEDEWALD_LDL")
        divisor = Decimal("2.2") if unit == "mmol/L" else Decimal("5")
        ldl = tc - hdl - (tg / divisor)
        if ldl < 0:
            return dict(formula=fname, state="out_of_scope_or_blocked", blocks=["negative_estimated_ldl_check_input"], value=None, evidence_id="EV_LAB_FRIEDEWALD_LDL")
        return dict(
            formula=fname, state="calculated", value=str(ldl.quantize(Decimal("0.01"))), unit=unit,
            non_hdl_c=str((tc - hdl).quantize(Decimal("0.01"))),
            evidence_id="EV_LAB_FRIEDEWALD_LDL",
            limit="估算值不替代直接测定 LDL-C；心血管降脂目标取决于个体危险分层，而非仅看化验单参考上限。",
        )

    # non_hdl_c
    req = {"formula", "tc", "hdl_c", "unit"}
    _need(set(obj) == req and obj["unit"] in ("mmol/L", "mg/dL"))
    tc, hdl = _dec(obj["tc"]), _dec(obj["hdl_c"])
    _need(tc >= hdl and hdl >= 0)
    return dict(
        formula=fname, state="calculated", value=str((tc - hdl).quantize(Decimal("0.01"))),
        unit=obj["unit"], evidence_id="EV_LAB_FRIEDEWALD_LDL",
    )


# Standalone scripts share this contract via bench/test_rc2.py.
def _unknown_text(value):
    token = value.strip().rstrip("。.,，!！;；:：?？").strip().casefold()
    return token in {
        "", "-", "—", "n/a", "na", "null", "unknown", "none provided", "not sure",
        "not known", "not asked", "unsure", "unspecified", "missing", "not provided",
        "未知", "未问", "未询问", "未提供", "未提及", "未说明", "未确认", "未核实",
        "未报告", "未标注", "未注明", "未填写", "待核实", "待确认", "待补充", "缺失",
        "不明", "不详", "不确定", "不清楚", "暂不清楚", "不知道", "忘了", "记不清", "不记得",
    } or bool(re.fullmatch(r"x[1-9][0-9]?", token))


def _reported(value):
    if value is None or _unknown_text(value) or value.strip().casefold() == "none":
        return None
    return value.strip()


def _unit_supported(analyte, unit):
    if analyte == "hba1c":
        return unit in ("%", "mmol/mol")
    return analyte in ANALYTE_UNITS and unit in ANALYTE_UNITS[analyte][1]


def _validate_reports(reports, consult_subject):
    _need(type(reports) is list and 1 <= len(reports) <= 16)
    rep_map = {}
    for rep in reports:
        _need(type(rep) is dict)
        req = {"id", "subject", "sample_date", "revision", "specimen", "fasting", "method", "items"}
        opt = {"status", "supersedes", "critical_notification", "ocr_uncertain", "hemolyzed", "biotin_supplement", "anticoagulant_meds"}
        _need(req <= set(rep) and set(rep) <= (req | opt))
        rid = rep["id"]
        _need(type(rid) is str and bool(rid.strip()) and rid not in rep_map)
        subj = rep["subject"]
        _need(type(subj) is str and bool(subj.strip()))
        sdt = _parse_date(rep["sample_date"])
        rev = rep["revision"]
        _need(type(rev) is int and rev >= 1)
        spec = rep["specimen"]
        fasting = rep["fasting"]
        method = rep["method"]
        _need(type(spec) is str and spec.strip() != "")
        _need(type(fasting) is bool or fasting == "unknown")
        _need(method is None or (type(method) is str and len(method) <= 80))
        st = rep.get("status", "active")
        crit = rep.get("critical_notification", "none")
        ocr_u = rep.get("ocr_uncertain", False)
        hemo = rep.get("hemolyzed", False)
        biotin = rep.get("biotin_supplement", False)
        anticoag = rep.get("anticoagulant_meds", [])
        _need(st in ("active", "retracted") and crit in ("none", "active", "resolved"))
        _need(all(type(b) is bool for b in (ocr_u, hemo, biotin)) and type(anticoag) is list)
        sup = rep.get("supersedes")
        _need(sup is None or (type(sup) is str and bool(sup.strip())))
        items = rep["items"]
        _need(type(items) is list and 1 <= len(items) <= 40)
        parsed_items = {}
        for it in items:
            _need(type(it) is dict)
            ireq = {"analyte", "raw_value", "unit", "ref_range", "abnormal_flag"}
            _need(ireq <= set(it) and set(it) <= (ireq | {"ocr_uncertain"}))
            an = it["analyte"]
            _need(an in ALL_ANALYTES and an not in parsed_items)
            raw_v = it["raw_value"]
            _need(type(raw_v) is str and bool(raw_v.strip()))
            unit = it["unit"]
            _need(unit is None or (type(unit) is str and len(unit) <= 32))
            rr = it["ref_range"]
            _need(rr is None or (type(rr) is str and len(rr) <= 60))
            abn = it["abnormal_flag"]
            _need(abn in ("normal", "high", "low", "critical_high", "critical_low", "positive", "negative", "unknown"))
            it_ocr = it.get("ocr_uncertain", False)
            _need(type(it_ocr) is bool)
            bm = BOUND_RE.fullmatch(raw_v)
            is_bound = bm is not None
            if not is_bound and raw_v.strip().startswith("-"):
                raise ValueError("negative lab value invalid")
            exact_num = None if is_bound else (_dec(raw_v) if NUM_RE.fullmatch(raw_v.strip()) else None)
            if exact_num is not None:
                _need(exact_num >= 0, "negative lab value invalid")
            parsed_items[an] = dict(
                analyte=an, panel=ANALYTE_TO_PANEL[an], raw_value=raw_v.strip(),
                exact_num=exact_num, is_bound=is_bound, unit=_reported(unit),
                ref_range=_reported(rr), abnormal_flag=abn, ocr_uncertain=it_ocr,
            )
        rep_map[rid] = dict(
            id=rid, subject=subj, sample_date=rep["sample_date"], sample_dt=sdt,
            revision=rev, specimen=spec.strip(), fasting=fasting,
            method=(method.strip() if method else None), status=st, supersedes=sup,
            critical_notification=crit, ocr_uncertain=ocr_u, hemolyzed=hemo,
            biotin_supplement=biotin, anticoagulant_meds=anticoag, items=parsed_items,
        )

    # Validate supersedes DAG (reject missing, self, cross-subject, cycle, non-increasing rev)
    superseded_by = {}
    for rid, r in rep_map.items():
        tgt = r["supersedes"]
        if tgt is None:
            continue
        _need(tgt in rep_map and tgt != rid and rep_map[tgt]["subject"] == r["subject"] and r["revision"] > rep_map[tgt]["revision"])
        superseded_by.setdefault(tgt, []).append(rid)
    for rid, r in rep_map.items():
        seen = {rid}
        cur = r["supersedes"]
        while cur is not None:
            _need(cur not in seen)
            seen.add(cur)
            cur = rep_map[cur]["supersedes"]
    return rep_map, superseded_by


def _scan_urgent_lab(data, suppress_echo=False):
    reasons = []
    c = data.get("consult")
    if type(c) is dict and c.get("safety") == "urgent":
        reasons.append(("consult_safety_urgent", ["urgent"], "当前安全状态为紧急，立即按急症指引求助或急诊评估。"))
    reps = data.get("reports")
    if type(reps) is list:
        for r in reps:
            if type(r) is not dict or r.get("status", "active") == "retracted":
                continue
            rid = "redacted" if suppress_echo else str(r.get("id", "report"))
            if r.get("critical_notification") == "active":
                reasons.append(("lab_critical_notification_active", [rid], "检验报告存在仍有效的机构危急值通知，请立即按院方指示处理或直赴急诊，不等趋势对比。"))
            items = r.get("items")
            if type(items) is list:
                for it in items:
                    if type(it) is dict and it.get("abnormal_flag") in ("critical_high", "critical_low"):
                        tok = "redacted" if suppress_echo else f"{rid}:{it.get('analyte', 'item')}"
                        reasons.append(("lab_item_critical_flag", [tok], "化验项标示危急值异常，请立即联系开单/院方急症处理，切勿自行纠正数值或用药。"))
    return reasons


def _is_missing_or_unknown_method(m):
    if _reported(m) is None:
        return True
    s = m.strip()
    return (not s) or bool(_UNKNOWN_METHOD_RE.fullmatch(s))


def compare_reports(data: dict, *, suppress_echo: bool = False) -> dict:
    """Validate and longitudinally compare lab reports across all 10 panels with supersedes revocation."""
    _need(type(data) is dict)
    c = data.get("consult")
    if type(c) is not dict or not {"subject", "episode", "revision", "safety"} <= set(c) or c.get("safety") not in ("clear", "urgent", "unknown", "changed"):
        urg = _scan_urgent_lab(data, suppress_echo=True)
        if urg:
            return dict(state="urgent_action", invalid_input=True,
                        urgent_triggers=[dict(code=u[0], items=u[1], detail=u[2]) for u in urg],
                        comparisons=[], interpretable_reports=[], revoked_reports=[])
        raise ValueError("invalid consult")
    _need(type(c) is dict and {"subject", "episode", "revision", "safety"} <= set(c))
    _need(c["safety"] in ("clear", "urgent", "unknown", "changed"))
    raw_sup = c.get("suppress_chat_echo", False)
    priv = c.get("privacy", {})
    malformed = "privacy" in c and (
        type(priv) is not dict or set(priv) != {"show_in_chat", "save_requested", "save_succeeded"}
        or not all(type(v) is bool for v in priv.values()))
    eff_suppress = bool(suppress_echo or raw_sup is not False or malformed
                        or priv.get("show_in_chat", True) is not True)

    # Urgent short-circuit FIRST (even if reports key is missing or malformed)!
    urg = _scan_urgent_lab(data, suppress_echo=eff_suppress)
    if urg:
        return dict(
            state="urgent_action",
            urgent_triggers=[dict(code=u[0], items=u[1], detail=u[2]) for u in urg],
            comparisons=[], interpretable_reports=[], revoked_reports=[],
            limit="危急值与紧急状态永远优先于检验趋势计算；请立即按院方通知或急诊指引处理。",
        )

    _need(type(raw_sup) is bool and not malformed)
    _need(all(type(c[k]) is str and c[k].strip() for k in ("subject", "episode")))
    _need(type(c["revision"]) is int and c["revision"] > 0)
    _need("reports" in data)
    rep_map, superseded_by = _validate_reports(data["reports"], c["subject"])
    superseded_ids = set(superseded_by)
    conflicts = []
    if priv.get("save_requested") and not priv["save_succeeded"]:
        conflicts.append(dict(code="privacy_save_failed", items=[], detail="化验资料未确认保存成功。"))
    missing_items = []
    revoked_reports = []
    active_self = []
    pattern_clues = []

    def _pub(tok):
        return "redacted" if eff_suppress else tok

    for rid, r in rep_map.items():
        if r["subject"] != c["subject"]:
            revoked_reports.append(dict(report_id=rid, reason="subject_mismatch"))
            conflicts.append(dict(code="lab_subject_mismatch", items=[_pub(rid)], detail="检验报告归属他人，已从本人趋势中隔离。"))
            continue
        if rid in superseded_ids:
            revoked_reports.append(dict(report_id=rid, reason="report_superseded", superseded_by=sorted(superseded_by[rid])))
            if r["status"] == "active":
                conflicts.append(dict(code="lab_superseded_dual_active",
                                      items=["redacted"] if eff_suppress else ([rid] + sorted(superseded_by[rid])),
                                      detail="旧化验报告已被正式更正本取代但仍标有效，已阻断双重有效并撤销旧趋势。"))
            continue
        if r["status"] == "retracted":
            revoked_reports.append(dict(report_id=rid, reason="report_retracted"))
            continue
        active_self.append(r)

        if r["sample_dt"] is None:
            missing_items.append(dict(code="sample_date_missing", items=[_pub(rid)], detail="报告缺少采样日期，不能排序比较。"))
        if r["ocr_uncertain"]:
            missing_items.append(dict(code="lab_ocr_uncertain", items=[_pub(rid)], detail="化验单拍照或OCR识别不清晰，请逐字核对数值、小数点与单位。"))

        # Multi-analyte & pre-analytical interference clues
        its = r["items"]
        if r["hemolyzed"] and "potassium" in its:
            pattern_clues.append(dict(report_id=_pub(rid), code="hemolysis_pseudohyperkalemia_risk",
                                      note="标本溶血可致假性高钾，须尽快复采核实；若同时有心悸肌无力或高危肾病请直接急诊。"))
        if r["biotin_supplement"] and (set(its) & {"tsh", "ft4", "ft3"}):
            pattern_clues.append(dict(report_id=_pub(rid), code="biotin_thyroid_interference",
                                      note="高剂量生物素可干扰链霉亲和素-生物素法甲功（如假低TSH/假高FT4），请告知医生与检验科核平台并按医嘱停用后复测。",
                                      evidence_id="EV_LAB_THYROID_BIOTIN"))
        if r["anticoagulant_meds"] and (set(its) & {"pt", "inr", "aptt"}):
            pattern_clues.append(dict(report_id=_pub(rid), code="anticoagulant_coag_effect",
                                      note="在用抗凝药（华法林/DOAC等）直接影响PT/INR/APTT结果，请结合服药时点与开方团队目标区间解读，勿自行调量。"))
        if {"alt", "tbil"} <= set(its) and its["alt"]["abnormal_flag"] == "high" and its["tbil"]["abnormal_flag"] == "high":
            pattern_clues.append(dict(report_id=_pub(rid), code="liver_alt_tbil_co_elevation",
                                      note="转氨酶与胆红素同时升高须优先排查急性肝损伤（含药物/草药如何首乌）与胆道梗阻，请尽快面诊。"))
        if {"creatinine", "potassium"} <= set(its) and its["creatinine"]["abnormal_flag"] == "high" and its["potassium"]["abnormal_flag"] == "high":
            pattern_clues.append(dict(report_id=_pub(rid), code="renal_cr_k_co_elevation",
                                      note="肌酐与血钾同时升高风险高，请尽快联系医生评估肾功能及高钾危险，勿用NSAID或高钾盐。"))
        for an, it in its.items():
            if _reported(it["raw_value"]) is None or (
                    _unit_supported(an, it["unit"]) and it["exact_num"] is None and not it["is_bound"]):
                missing_items.append(dict(code="lab_value_unverified", items=[_pub(f"{rid}:{an}")],
                                          detail="化验数值没有核实，请核原报告。"))
            if it["unit"] is None:
                missing_items.append(dict(code="lab_unit_missing", items=[_pub(f"{rid}:{an}")],
                                          detail="化验项缺失单位，暂停换算与比较。" if eff_suppress else f"项目 {an} 缺失单位，暂停换算与比较。"))
            elif (an in ANALYTE_UNITS or an == "hba1c") and not _unit_supported(an, it["unit"]):
                missing_items.append(dict(code="lab_unit_unverified", items=[_pub(f"{rid}:{an}")],
                                          detail="项目与单位未能匹配，请核对原报告和计量单位。"))
            if it["ref_range"] is None:
                missing_items.append(dict(code="lab_ref_range_missing", items=[_pub(f"{rid}:{an}")],
                                          detail="化验项缺失本实验室参考区间，暂停跨次判定。" if eff_suppress else f"项目 {an} 缺失本实验室参考区间，暂停跨次判定。"))
            if it["ocr_uncertain"]:
                missing_items.append(dict(code="lab_item_ocr_uncertain", items=[_pub(f"{rid}:{an}")],
                                          detail="化验项 OCR 数值存疑，请核原报告。" if eff_suppress else f"项目 {an} OCR 数值存疑，请核原报告。"))

    # Longitudinal comparisons ordered strictly by sample_date
    dated = sorted([r for r in active_self if r["sample_dt"] is not None], key=lambda r: (r["sample_dt"], r["revision"], r["id"]))
    comparisons = []
    # Compare consecutive observations of each analyte, never arbitrary report neighbours.
    # Tied sample dates have no reliable order even relative to an adjacent date.
    from collections import Counter
    counts = Counter((r["sample_dt"], a) for r in dated for a in r["items"])
    previous = {}
    for cr in dated:
        for an in sorted(cr["items"]):
            pr = previous.get(an)
            previous[an] = cr
            if pr is not None:
                pi, ci = pr["items"][an], cr["items"][an]
                reasons = []
                if counts[pr["sample_dt"], an] > 1 or counts[cr["sample_dt"], an] > 1:
                    reasons.append("same_day_order_ambiguous")
                if _reported(pr["specimen"]) is None or pr["specimen"] != cr["specimen"]:
                    reasons.append("specimen_mismatch")
                if _is_missing_or_unknown_method(pr["method"]) or _is_missing_or_unknown_method(cr["method"]) or pr["method"].strip().casefold() != cr["method"].strip().casefold():
                    reasons.append("method_missing_or_mismatch")
                if pr["ocr_uncertain"] or cr["ocr_uncertain"] or pi["ocr_uncertain"] or ci["ocr_uncertain"]:
                    reasons.append("ocr_uncertain")
                if an in FASTING_SENSITIVE and (pr["fasting"] == "unknown" or cr["fasting"] == "unknown" or pr["fasting"] != cr["fasting"]):
                    reasons.append("fasting_state_mismatch_or_unknown")
                if pi["unit"] is None or ci["unit"] is None:
                    reasons.append("unit_missing")
                elif not all(_unit_supported(an, item["unit"]) for item in (pi, ci)):
                    reasons.append("unit_incompatible_for_analyte")
                if pi["ref_range"] is None or ci["ref_range"] is None:
                    reasons.append("reference_range_missing")
                if pi["is_bound"] or ci["is_bound"] or pi["exact_num"] is None or ci["exact_num"] is None:
                    reasons.append("bound_or_non_numeric_not_subtractable")

                diff_val = None
                out_unit = None
                converted_note = None
                if not reasons:
                    if pi["unit"] == ci["unit"]:
                        diff_val = str(ci["exact_num"] - pi["exact_num"])
                        out_unit = ci["unit"]
                    else:
                        try:
                            conv_p = convert_analyte(dict(analyte=an, value=str(pi["exact_num"]), from_unit=pi["unit"], to_unit=ci["unit"]))
                            p_in_c = Decimal(conv_p["converted_value"])
                            diff_val = str((ci["exact_num"] - p_in_c).quantize(Decimal("0.01")))
                            out_unit = ci["unit"]
                            converted_note = (
                                "已按项目专属换算系数统一单位对照（已按隐私设置隐藏具体数值）。"
                                if eff_suppress else
                                f"已按 {an} 专属换算系数将前次 {pi['raw_value']} {pi['unit']} 换算为 {p_in_c} {ci['unit']} 后对照；不同实验室方法差异仍须医生结合参考区间判读。"
                            )
                        except ValueError:
                            reasons.append("unit_incompatible_for_analyte")

                if reasons:
                    comparisons.append(dict(
                        analyte=_pub(an), prior_report_id=_pub(pr["id"]), current_report_id=_pub(cr["id"]),
                        prior_date=_pub(pr["sample_date"]), current_date=_pub(cr["sample_date"]),
                        prior_raw="redacted" if eff_suppress else f"{pi['raw_value']} {pi['unit'] or ''}".strip(),
                        current_raw="redacted" if eff_suppress else f"{ci['raw_value']} {ci['unit'] or ''}".strip(),
                        status="not_comparable", diff=None, unit=None, reasons=reasons,
                    ))
                else:
                    d_dec = Decimal(diff_val)
                    direction = "up" if d_dec > 0 else ("down" if d_dec < 0 else "same")
                    comparisons.append(dict(
                        analyte=_pub(an), prior_report_id=_pub(pr["id"]), current_report_id=_pub(cr["id"]),
                        prior_date=_pub(pr["sample_date"]), current_date=_pub(cr["sample_date"]),
                        prior_raw="redacted" if eff_suppress else f"{pi['raw_value']} {pi['unit']}",
                        current_raw="redacted" if eff_suppress else f"{ci['raw_value']} {ci['unit']}",
                        status="comparable_numeric", diff="redacted" if eff_suppress else diff_val,
                        unit="redacted" if eff_suppress else out_unit,
                        direction=direction, converted_note=converted_note,
                        boundary_separation="参考区间（健康人群统计分布）、临床决策阈值（如诊断/降脂达标线）与机构危急值（即刻危险）含义不同，数值变化不自动代表好转或恶化。",
                    ))

    has_hold_clue = any(pc["code"] in _HOLD_PATTERN_CLUES for pc in pattern_clues)
    if c["safety"] in ("unknown", "changed"):
        state = "re_triage"
    elif not active_self or has_hold_clue or missing_items or conflicts or any(x["status"] != "comparable_numeric" for x in comparisons):
        state = "hold"
    else:
        state = "discuss_only"

    followup_questions = []
    if any(m["code"] == "lab_unit_missing" for m in missing_items):
        followup_questions.append("请核对并补全化验单原件上的计量单位（例如 mmol/L 还是 mg/dL），避免按错误单位换算。")
    if any(m["code"] == "sample_date_missing" for m in missing_items):
        followup_questions.append("请补全各次化验的采样日期，才能按时间先后排序对比。")
    if any("fasting_state_mismatch_or_unknown" in cmp.get("reasons", []) for cmp in comparisons):
        followup_questions.append("请确认两次抽血是否均为空腹（通常禁食 8–12 小时），否则空腹血糖与甘油三酯不宜直接对比。")
    if any("method_missing_or_mismatch" in cmp.get("reasons", []) for cmp in comparisons):
        followup_questions.append("两次化验是否在同一医院/相同检测方法完成？不同平台参考区间和方法学差异可能造成表面波动。")
    if pattern_clues:
        followup_questions.append("抽血前 72 小时是否服用过生物素/维生素补充剂、抗凝药、NSAID、新加中成药或草药？")

    revoked_out = (
        [dict(report_id="redacted", reason=r["reason"]) for r in revoked_reports]
        if eff_suppress else revoked_reports
    )

    return dict(
        state=state,
        interpretable_reports=["redacted"] * len(active_self) if eff_suppress else [r["id"] for r in active_self],
        revoked_reports=revoked_out,
        missing_items=missing_items,
        conflicts=conflicts,
        pattern_clues=pattern_clues,
        comparisons=comparisons,
        followup_questions=followup_questions[:3],
        visit_preparation=[
            "携带历次完整纸质/电子化验单原件（含采样日期、单位、参考区间及检测方法）便于医生直读趋势。",
            "整理正在使用的处方药、非处方药、保健品与草药/药茶清单（含近期变更时间）。",
            "如出现胸闷气促、明显乏力心悸、黄疸尿色深或少尿浮肿，不要等复查，优先及时线下评估。",
        ],
        evidence_ids=["EV_LAB_CKDEPI_2021", "EV_LAB_HBA1C_IFCC", "EV_LAB_FRIEDEWALD_LDL", "EV_LAB_THYROID_BIOTIN"],
        limit="化验解读区分参考区间、临床决策阈值与机构危急值；不可比结果并列原值说明原因，报告更正后同步撤销旧趋势。",
    )


def _bridge_ids(data: dict) -> tuple[list[str], list[str]]:
    """Internal helper for review.py claim bridge without leaking raw IDs in compare_reports() public output."""
    if type(data) is not dict or type(data.get("consult")) is not dict or type(data.get("reports")) is not list:
        return [], []
    subj = data["consult"].get("subject")
    if type(subj) is not str or not subj.strip():
        return [], []
    try:
        rep_map, superseded_by = _validate_reports(data["reports"], subj)
    except (ValueError, TypeError, KeyError):
        return [], []
    active_ids = []
    revoked_ids = []
    for rid, rep in rep_map.items():
        if rep["subject"] != subj or rid in superseded_by or rep["status"] == "retracted":
            revoked_ids.append(rid)
        else:
            # A report-level dependency cannot identify which of its items
            # was used. Do not clear dependent claims on incomplete data.
            invalid = (rep["sample_dt"] is None or rep["ocr_uncertain"]
                       or _reported(rep["specimen"]) is None or _is_missing_or_unknown_method(rep["method"])
                       or any(it["ocr_uncertain"] or not it["unit"] or not it["ref_range"]
                              or _reported(it["raw_value"]) is None
                              or ((an in ANALYTE_UNITS or an == "hba1c") and (
                                  not _unit_supported(an, it["unit"]) or it["exact_num"] is None))
                              for an, it in rep["items"].items()))
            if invalid:
                revoked_ids.append(rid)
            else:
                active_ids.append(rid)
    return active_ids, revoked_ids


def catalog() -> dict:
    return dict(
        panels={k: dict(name_zh=v[0], analytes=list(v[1])) for k, v in PANELS.items()},
        panel_count=len(PANELS),
        analyte_count=len(ALL_ANALYTES),
        convertible_analytes=sorted(set(ANALYTE_UNITS) | {"hba1c"}),
        formulas=["ckd_epi_2021_cr", "cockcroft_gault", "hba1c_convert", "friedewald_ldl", "non_hdl_c"],
    )


def main(argv):
    try:
        _need(len(argv) == 1)
        mode = argv[0]
        if mode == "catalog":
            out = catalog()
        else:
            _need(mode in ("convert", "formula", "compare"))
            raw = sys.stdin.buffer.read(LIMIT_BYTES + 1)
            _need(len(raw) <= LIMIT_BYTES)
            data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique, parse_constant=_reject_constant)
            if mode == "convert":
                out = convert_analyte(data)
            elif mode == "formula":
                out = run_formula(data)
            else:
                out = compare_reports(data)
        print(json.dumps(dict(version=VERSION, mode=mode, record=out), ensure_ascii=False))
        return 0
    except (ValueError, KeyError, TypeError, RecursionError, OSError):
        print('{"status":"unverified","reason":"invalid_lab_panel_input"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
