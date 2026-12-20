"""Private, offline Chinese/English radiology report structuring, traceability, and longitudinal comparison.

Pure Python 3.10+ standard library. Zero network access, zero disk writes, zero third-party dependencies.
Structure inspired by OpenMed structuring-radiology-reports (Apache-2.0, commit d107fec) and RadiologyInfo;
all Chinese negation, laterality, revision DAG, unit arithmetic, and safety gates implemented natively.
"""
from datetime import date, datetime
from fractions import Fraction
import json
import re
import sys

VERSION = "15.0.0-rc2"
LIMIT_BYTES = 65536

GOALS = ("imaging", "medication", "general_info", "diagnosis", "lab", "triage", "tcm", "lifestyle_only", "summary_only")
MODALITIES = ("CT", "MR", "MRI", "XR", "CXR", "CR", "DX", "US", "MG", "PET", "NM", "OTHER", "unknown")
SOURCES = ("report_text", "report_photo", "single_screenshot", "dicom_series", "dicom_sr", "exam_name_only", "user_summary")
SECTIONS = ("technique", "comparison", "findings", "impression", "recommendation", "header", "other")
LATERALITIES = ("left", "right", "bilateral", "midline", "unknown", "not_applicable")
POLARITIES = ("affirmed", "negated", "uncertain", "not_mentioned", "conflict")
CERTAINTIES = ("reported", "suspected", "cannot_exclude", "ruled_out_in_report", "unknown")
EXAM_INTENTS = ("screening", "incidental", "diagnostic", "followup", "unknown")
COMPLETENESS = ("full", "partial", "header_only", "cropped")
CRIT_STATES = ("none", "active", "resolved")
REP_STATUSES = ("active", "retracted")
CHANGE_CLAIMS = ("stable", "increased", "decreased", "new", "resolved", "unknown")
RADS_SYSTEMS = ("BI-RADS", "C-TIRADS", "ACR-TI-RADS", "Lung-RADS", "LI-RADS", "PI-RADS", "O-RADS", "unknown")
AXES = ("long", "short", "max_diameter", "mean_diameter", "ap", "transverse", "cc", "volume", "unknown")
COMPARATORS = ("exact", "approximate", "lt", "lte", "gt", "gte", "range")
_BOUND_COMPARATORS = frozenset({"lt", "lte", "gt", "gte", "range"})
_UNKNOWN_METHOD_RE = re.compile(
    r"^(?:unknown|unspecified|none|n/?a|null|-|missing|not\s+(?:specified|stated|mentioned|reported)|"
    r"(?:(?:测量|检测|扫描|检查)?方法)?未(?:提及|注明|说明|写明|述|报|详|明确|知)(?:(?:测量|检测|扫描|检查)?方法)?|"
    r"(?:测量|检测|扫描|检查)?方法(?:不详|不明|未知|缺失|缺|无)|"
    r"缺(?:(?:测量|检测|扫描|检查)?方法|失)|不(?:明|详)|未知|待核|无)$",
    re.I,
)


def _is_missing_or_unknown_method(method):
    return method is None or not method.strip() or bool(_UNKNOWN_METHOD_RE.fullmatch(method.strip()))

# Separate unit dimensions — NEVER mix length with volume!
LENGTH_MM = {"mm": Fraction(1), "cm": Fraction(10), "m": Fraction(1000)}
VOLUME_ML = {"mL": Fraction(1), "ml": Fraction(1), "cm3": Fraction(1), "cm³": Fraction(1), "cc": Fraction(1)}
OTHER_UNITS = {"HU", "unknown"}
ALLOWED_UNITS = set(LENGTH_MM) | set(VOLUME_ML) | OTHER_UNITS

ALLOWED_TOP = {"consult", "reports", "requested_grade_system", "comparison_request", "dicom_summary"}

_DECIMAL_RE = re.compile(r"^(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,6})?$")
_DATE_RE = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})(?:T([0-9]{2}):([0-9]{2}))?$")

# Chinese / English negation & uncertainty cues for sentence-polarity consistency checking
_STABILITY_RE = re.compile(
    r"(?:较前|对比前片|较前次)?(?:未见|无)(?:明显|明确)?(?:增大|缩小|变化|进展|增多|减少|新发|吸收|强化|钙化|分叶|毛刺|空洞|坏死|液化|出血|胸膜凹陷|牵拉|粘连|受累|侵犯)"
)
_NEG_PATTERNS = (
    re.compile(r"未见明确|未见明显|未见|无明显|未发现|无异常|未示|阴性|无胸腔积液|无占位|已消失|已吸收(?:消失)?|完全吸收|完全消失"),
    re.compile(r"无(?!需|须|法|明显|变化|增大|缩小|进展|新发)"),
    re.compile(r"\bno\s+evidence\s+of\b|\bnegative\s+for\b|\bwithout\b|\babsent\b|\bno\b|\bdisappeared\b|\bcompletely\s+resolved\b", re.I),
)
_UNC_CUES = (
    "不能除外", "不除外", "不能排除", "待排", "可疑", "疑似", "考虑", "可能", "倾向",
    "不排除", "cannot exclude", "equivocal", "possible", "suspicious", "indeterminate",
)
_OTHER_REGION_RE = re.compile(
    r"(?:余肺|其余|对侧|周边|周围|邻近|肺门|胸壁|纵隔|胸膜|胸腔|积液|淋巴结|气管|支气管|心脏|心包|主动脉|"
    r"肝(?:脏)?|胆(?:囊)?|脾(?:脏)?|胰(?:腺)?|肾(?:脏)?|甲状腺|乳腺|乳房|子宫|卵巢|前列腺|颅内|脑实质|椎体|"
    r"骨(?:质|骼|破坏|转移)|另见|下方(?:另)?见|上方(?:另)?见|"
    r"\bpleural\b|\beffusion\b|\bmediastin\w*|\blymph\b|\bpericard\w*|\bheart\b|\bliver\b|\bkidney\b|"
    r"\bspleen\b|\bpancreas\b|\bbone\b|\bthyroid\b|\bbreast\b|\buterus\b|\bovary\b|\bprostate\b|\bbrain\b)",
    re.I,
)
_BILATERAL_CUE_RE = re.compile(r"(?:双肺|双侧|双乳|双肾|两肺|\bbilateral\b)", re.I)
_SUBREGION_TOKENS = (
    "上叶", "中叶", "下叶", "尖段", "后段", "前段", "背段", "基底段", "舌段",
    "上极", "中极", "下极", "左叶", "右叶", "峡部", "尾叶",
    "upper lobe", "middle lobe", "lower lobe", "upper pole", "lower pole",
)
_OTHER_LESION_RE = re.compile(
    r"(?:另一(?:枚|个|处|灶|颗|侧)?|又见|另见|其余|其他(?:结节|病灶)|第二枚|第2枚|"
    r"\banother\b|\bsecond\s+(?:nodule|lesion)\b|\bother\s+(?:nodule|lesion)\b)",
    re.I,
)
_PREDICATE_OTHER_LESION_RE = re.compile(
    r"^(?:本次|此次|实际|实|应|高度考虑|考虑|疑|似|可能|仍)?(?:系|为|是|属)另(?:一枚|一个|一处|一灶|一颗)(?:新发)?(?:(?:肺)?(?:结节|病灶|肿块|占位|病变))?$",
    re.I,
)
_PRIOR_CLAUSE_RE = re.compile(
    r"(?:前次|上次|既往|前片|旧片|此前|之前|以前|先前|基线|当初|最初|起初|去年|"
    r"(?<![目当同较])前(?:为|约|大约|系|测|见|示|大小|直径|长径|短径|横径|曾|\s*[0-9])|"
    r"旧(?:为|约|测|大小|长径|短径|直径|\s*[0-9])|曾(?:为|约|测|见|示|达|\s*[0-9])|"
    r"原(?:\s*[0-9]|约|大小|直径|长径|短径|为|见|测|有)|"
    r"\bprior\b|\bprevious(?:ly)?\b|\bearlier\b|\bformerly\b|\bbaseline\b|\bwas\b|"
    r"\binitially\b|\boriginally\b|\bused\s+to\s+be\b|\bhad\s+measured\b)",
    re.I,
)
_CURR_CLAUSE_RE = re.compile(
    r"(?:本次|此次|(?<![发表达呈显重实体])现(?:已|在|\s*[0-9]|约|大小|直径|长径|短径|为|测|见|呈|增|缩)|目前|今次|复查(?:示|见|约)?|"
    r"\bcurrent(?:ly)?\b|\bnow\b|\btoday\b|\bpresent\b)",
    re.I,
)
_PRIOR_PAREN_RE = re.compile(
    r"(?:[（(][^）)]*(?:前次|上次|既往|前片|旧片|此前|之前|原|"
    r"(?<![目当同较])前(?:为|约|大约|系|测|见|示|曾|\s*[0-9])|旧(?:为|约|测|\s*[0-9])|曾(?:为|约|测|\s*[0-9])|"
    r"prior|previous|earlier|baseline|formerly|originally|initially|used\s+to\s+be|had\s+measured|"
    r"\bwas\s+(?:about\s+|approx\.?\s+)?[0-9])[^）)]*[）)]|"
    r"较前(?:片|次)?(?:检查)?\s*[（(]\s*(?:约|大约|≈)?\s*[0-9][^）)]*[）)]|"
    r"较\s*[0-9]{4}[^（(]{0,12}[（(]\s*(?:约|大约|≈)?\s*[0-9][^）)]*[）)])",
    re.I,
)
_DATE_YMD_RE = re.compile(r"(?<![0-9])([12][0-9]{3})[-/.年]([0-9]{1,2})[-/.月]([0-9]{1,2})日?(?![0-9])")
_DATE_YM_RE = re.compile(r"(?<![0-9])([12][0-9]{3})(?:年([0-9]{1,2})月|[-/.]([0-9]{1,2})(?![-/.0-9]))")
_PAREN_SPAN_RE = re.compile(r"[（(][^）)]+[）)]")
_UNIT_TOK_PAT = r"(?:mm|cm3|cm³|cm|mL|ml|cc|m|毫米|厘米|米|毫升|立方厘米)"
_TRANSITION_RE = re.compile(
    r"(?:(?:由\s*原?|较(?:前(?:片|次)?(?:检查)?|[12][0-9]{3}[-/.年][0-9]{1,2}(?:[-/.月][0-9]{1,2}日?|月?))|"
    r"原(?:约|为|大小)?|先(?:约|为)?)\s*"
    r"((?:约|大约|≈)?\s*[0-9]+(?:\.[0-9]+)?(?:\s*" + _UNIT_TOK_PAT + r")?)\s*"
    r"(?:(?:略|轻度|明显|稍)?(?:增大|缩小|减小|增长|扩大|变大|变小|变化)(?:至|为|到)?|(?:增加|减少)(?:至|到)|(?:增|缩|减)至|变为|至|到|后(?:约|为)?)\s*"
    r"((?:约|大约|≈)?\s*[0-9]+(?:\.[0-9]+)?\s*(" + _UNIT_TOK_PAT + r"))|"
    r"(?:从\s*原?)\s*"
    r"((?:约|大约|≈)?\s*[0-9]+(?:\.[0-9]+)?(?:\s*" + _UNIT_TOK_PAT + r")?)\s*"
    r"(?:(?:略|轻度|明显|稍)?(?:增大|缩小|减小|增长|扩大|变大|变小|变化)(?:至|为|到)?|(?:增加|减少)(?:至|到)|(?:增|缩|减)至|变为)\s*"
    r"((?:约|大约|≈)?\s*[0-9]+(?:\.[0-9]+)?\s*(" + _UNIT_TOK_PAT + r"))|"
    r"\b(?:increased|decreased|grew|grown|enlarged|shrank|shrunk|reduced|expanded|changed|progressed)\s+from\s+"
    r"((?:(?:about|approx\.?)\s+)?[0-9]+(?:\.[0-9]+)?(?:\s*" + _UNIT_TOK_PAT + r")?)\s+to\s+"
    r"((?:(?:about|approx\.?)\s+)?[0-9]+(?:\.[0-9]+)?\s*(" + _UNIT_TOK_PAT + r")))",
    re.I,
)
_CN_COMPARE_PRIOR_RE = re.compile(
    r"较\s*(?:前(?:片|次)?(?:检查)?|([12][0-9]{3}[-/.年][0-9]{1,2}(?:[-/.月][0-9]{1,2}日?|月?)))\s*"
    r"(?:的|为|约|大约|≈)?\s*((?:约|大约|≈)?\s*[0-9]+(?:\.[0-9]+)?\s*" + _UNIT_TOK_PAT + r")",
    re.I,
)
_VS_PRIOR_RE = re.compile(
    r"(?:\b(?:vs\.?|versus|compared\s+(?:to|with))\s+"
    r"(?:(?:about|approx\.?)\s+)?([0-9]+(?:\.[0-9]+)?\s*(?:mm|cm3|cm³|cm|mL|ml|cc|m))\s+"
    r"(?:(?:on|in|at|from)\s+)?(?:(?:the|a)\s+)?(?:prior|previous(?:ly)?|earlier|before|baseline|([12][0-9]{3}[-/.][0-9]{1,2}(?:[-/.][0-9]{1,2})?))\b|"
    r"\b(?:vs\.?|versus|compared\s+(?:to|with))\s+(?:(?:on|in|at|from)\s+)?(?:(?:the|a)\s+)?(?:prior|previous(?:ly)?|earlier|baseline)\s+"
    r"(?:(?:ct|mri|mr|scan|exam|study|imaging)\s+)?(?:(?:about|approx\.?)\s+)?([0-9]+(?:\.[0-9]+)?\s*(?:mm|cm3|cm³|cm|mL|ml|cc|m))\b)",
    re.I,
)
_INLINE_TEMP_SPLIT_RE = re.compile(
    r"(?=(?:本次|此次|目前|今次|前次|上次|既往|前片|旧片|此前|之前|"
    r"(?<![目当同较])前(?:为|约|大约|系|测|见|示|大小|直径|长径|短径|\s*[0-9])|"
    r"曾(?:为|约|测|见|示|\s*[0-9])|原(?:\s*[0-9]|约|为|大小)|"
    r"(?<![发表达呈显重实体])现(?:已|在|\s*[0-9]|约|为|大小)|"
    r"\bcurrent(?:ly)?\b|\bnow\b|\bprior\b|\bprevious(?:ly)?\b|\bformerly\b|\boriginally\b|\binitially\b|\bwas\b))",
    re.I,
)
_IDENTITY_UNCERTAIN_RE = re.compile(
    r"(?:是否(?:为|系|属)?(?:原|同一|同一枚|前片|前次|既往|先前|上述)(?:病灶|结节|病变|占位|肿块)|"
    r"(?:不确定|不能确定|尚不能确定|难以确定|无法确定|尚待确认|有待确认|待确认|待核实|尚不明确|未必|可能(?:并非|不是|非))(?:是否)?(?:为|系|与)?(?:原|同一|同一枚|前片|前次|既往)(?:病灶|结节|病变|一致|对应)|"
    r"(?:与前(?:片|次)?(?:病灶|结节)?(?:对应|同源|同一性)?(?:关系)?(?:尚)?(?:待确认|待核实|不明确|不确定|难以确定|无法确定|不能确定))|"
    r"(?:非同一(?:枚|病灶|结节)|并非(?:原|同一)(?:病灶|结节)|不是(?:原|同一)(?:病灶|结节))|"
    r"\b(?:uncertain|unclear|indeterminate|not\s+certain|cannot\s+confirm|unable\s+to\s+confirm|to\s+be\s+confirmed)\s+"
    r"(?:if|whether)\s+(?:(?:this|it)\s+)?(?:(?:is|represents?)\s+)?(?:the\s+)?(?:same|prior|previous|original|index)\s+(?:nodule|lesion|mass|finding)\b|"
    r"\b(?:may\s+not\s+be|might\s+not\s+be|unlikely\s+to\s+be|not\s+(?:definitely\s+|certainly\s+|clearly\s+)?)\s*(?:the\s+)?"
    r"(?:same|prior|previous|original)\s+(?:nodule|lesion|mass|finding)\b|"
    r"\b(?:correspondence|identity)\s+(?:with|to)\s+(?:the\s+)?(?:prior|previous)\s+(?:nodule|lesion)\s+(?:is\s+)?(?:uncertain|unclear|unconfirmed|pending)\b)",
    re.I,
)
_QUALITY_NO_CHANGE_RE = re.compile(
    r"(?:(?:无法|不能|难以|不宜|不可|未能|受限(?:而)?(?:无法|难以|不能)?)(?:准确|可靠|明确|有效|定量)?(?:评估|判断|确定|评价|衡量)(?:病灶|结节|大小|形态|其|有无)?(?:变化|进展|增减|演变|增大|缩小)|"
    r"(?:变化|大小变化|进展|增减)(?:无法|不能|难以|不易|尚难)(?:准确|可靠|明确)?(?:评估|判断|确定|评价)|"
    r"(?:变化|大小变化|进展|增减|对比|比较)(?:的)?(?:评估|判断|对比|比较)?(?:明显)?受限|"
    r"(?:因|受|由于)[^,，;；。]{0,16}(?:伪影|模糊|运动|呼吸|层厚|条件|体位|未增强|平扫|图像质量|显影不佳|遮挡)[^,，;；。]{0,12}(?:无法|不能|难以|不宜|不可|受限|影响)(?:评估|判断|对比|比较|测量|观察)|"
    r"\b(?:cannot|unable\s+to|impossible\s+to|difficult\s+to|limited\s+(?:ability\s+)?to)\s+"
    r"(?:reliably\s+|accurately\s+)?(?:assess|evaluate|determine|judge)\s+(?:interval\s+|size\s+)?(?:change|progression|growth|stability)\b|"
    r"\b(?:interval\s+change|size\s+change|comparison)\s+(?:is\s+)?(?:limited|precluded|obscured|hampered|cannot\s+be\s+(?:assessed|evaluated|determined))\s+(?:by|due\s+to)\s+(?:motion|respiratory|breathing|beam[- ]hardening|metal|streak)?\s*artifacts?\b|"
    r"\b(?:motion|respiratory|breathing|beam[- ]hardening|metal|streak|image)?\s*artifacts?\s+(?:limit|limits|limited|preclude|precludes|obscure|obscures|hamper|hampers|prevent|prevents)\s+"
    r"(?:reliable\s+|accurate\s+)?(?:assessment|evaluation|determination|comparison)\s+of\s+(?:interval\s+|size\s+)?(?:change|progression|growth|stability)\b|"
    r"\blimited\s+(?:comparison|assessment|evaluation)(?:\s+of\s+(?:interval\s+|size\s+)?change)?\s+(?:due\s+to|by|from)\s+"
    r"(?:motion|respiratory|breathing|beam[- ]hardening|metal|streak|image)?\s*(?:artifacts?|quality|blur(?:ring)?|slice\s+thickness)\b)",
    re.I,
)
_DISTANCE_CLAUSE_RE = re.compile(
    r"^(?:(?:与|(?<![隔分游剥脱解])离)?[^,，;；。0-9]{0,8}(?:距(?:离)?|相距|间距|(?<![隔分游剥脱解])离|切缘|层厚|层距)|"
    r"\b(?:distance|dist\.?|located|lies|lying|sits|situated|separated|spaced|margin|slice\s+thickness)\b|"
    r"[0-9]+(?:\.[0-9]+)?\s*(?:mm|cm|m)\s+(?:from|away\s+from|deep\s+to)\b)",
    re.I,
)
_DISTANCE_BEFORE_RE = re.compile(
    r"(?:(?:距(?:离)?|相距|间距|(?<![隔分游剥脱解])离|切缘)[^,，;；。]{0,18}(?:约|大约|为|达|近|≈|不到|不足|未达|小于|大于|≤|≥|<|>)?\s*$|"
    r"(?:胸膜下|叶间裂下|包膜下|皮下)(?:约|大约|为|近|≈)?\s*$|"
    r"(?:层厚|层距|重建层厚|扫描层厚)(?:约|大约|为|≈)?\s*$|"
    r"\b(?:distance(?:\s+(?:to|from))?|dist\.?|located|lies|lying|sits|situated|separated|spaced|margin|slice\s+thickness)\s+"
    r"(?:(?:of|to|from|is|about|approx\.?)\s+)*$|"
    r"\b(?:to|from)\s+(?:the\s+)?(?:pleura|fissure|hilum|bronchus|skin|chest\s+wall|aorta|vessel|diaphragm|capsule|margin|surface)\s*(?:is|of|about|approx\.?)?\s*$)",
    re.I,
)
_DISTANCE_AFTER_RE = re.compile(
    r"^\s*(?:from\s+(?:the\s+)?(?:pleura|fissure|hilum|bronchus|skin|chest\s+wall|aorta|vessel|diaphragm|capsule|margin|surface)\b|"
    r"away\s+from\b|deep\s+to\b|superior\s+to\b|inferior\s+to\b|medial\s+to\b|lateral\s+to\b|anterior\s+to\b|posterior\s+to\b|"
    r"margin\b|处(?:见|可见|有)?)",
    re.I,
)
_AXIS_DETECT_PATS = (
    ("short", re.compile(r"(?:短径|最短径|最小径|短轴|\b(?:short|minor)\s+axis\b|\b(?:min(?:imal|imum)?|shortest)\s+diam(?:eter)?\b)", re.I)),
    ("long", re.compile(r"(?:长径|最长径|最大径|最大直径|最大长径|最长轴|\b(?:long|major)\s+axis\b|\b(?:max(?:imal|imum)?|longest)\s+diam(?:eter)?\b|\blength\b)", re.I)),
    ("mean_diameter", re.compile(r"(?:平均径|平均直径|均值径|\b(?:mean|average|avg\.?)\s+diam(?:eter)?\b)", re.I)),
    ("ap", re.compile(r"(?:前后径|\banteroposterior\b|\bap(?:\s+diam(?:eter)?)?\b|\bdepth\b)", re.I)),
    ("transverse", re.compile(r"(?:横径|左右径|宽径|宽度|\btransverse(?:\s+diam(?:eter)?)?\b|\bwidth\b|\bmediolateral\b)", re.I)),
    ("cc", re.compile(r"(?:上下径|高径|头尾径|\bcraniocaudal\b|\bcc(?:\s+diam(?:eter)?)?\b|\bheight\b)", re.I)),
    ("volume", re.compile(r"(?:体积|容积|\bvolume\b)", re.I)),
)
_AXIS_COMPAT = {
    "long": frozenset({"long", "max_diameter"}),
    "short": frozenset({"short"}),
    "mean_diameter": frozenset({"mean_diameter"}),
    "ap": frozenset({"ap"}),
    "transverse": frozenset({"transverse"}),
    "cc": frozenset({"cc"}),
    "volume": frozenset({"volume"}),
}
_MULTIDIM_RAW_RE = re.compile(
    r"[0-9](?:\.[0-9]+)?\s*(?:" + _UNIT_TOK_PAT + r"\s*)?(?:[×xX*]|\bby\b)\s*(?:约\s*)?[0-9]",
    re.I,
)
_EXPLICIT_NO_COMPARE_RE = re.compile(
    r"(?:与前(?:片|次|检查)?(?:无法|不能|难以|不宜|不可|不适合|不建议|未能)(?:直接|准确|可靠|定量|有效|精确)?(?:对比|比较)|"
    r"(?:无法|不能|难以|不宜|不可|不适合|不建议|未能)(?:与前(?:片|次|检查)?)?(?:直接|准确|可靠|定量|有效|精确)?(?:对比|比较)|"
    r"(?:无可比性|不具(?:备)?可比性|缺乏可比性)|"
    r"(?:未见前片|未提供前片|无前片(?:可供)?(?:对比|比较)|缺(?:少|乏)前片)|"
    r"\bcannot\s+(?:be\s+)?(?:directly\s+|reliably\s+|accurately\s+)?compare[d]?\b|"
    r"\bnot\s+(?:directly\s+|reliably\s+)?comparable\b|"
    r"\bunable\s+to\s+compare\b|"
    r"\bno\s+prior\s+(?:study|studies|exam|exams|imaging|ct|mri|scan|films?)(?:\s+\w+){0,3}\s+(?:available|for\s+comparison)\b|"
    r"\bnon-?comparable\b)",
    re.I,
)
_MULTI_LESION_RE = re.compile(
    r"(?:[两二三四五六七八九十2-9]\s*(?:枚|个|处|灶|颗)|多枚|多发|多个|数枚|两处|大小分别|分别约|分别为|"
    r"\b(?:two|three|four|multiple|several)\s+(?:nodules?|lesions?|masses?|foci)\b|\brespectively\b)",
    re.I,
)
_DISAMBIGUATE_LESION_RE = re.compile(
    r"(?:其中(?:原|前片所示|上述|第[一二三1-9]|病灶\s*[A-Za-z0-9#])|"
    r"与前(?:片|次)同一(?:枚|病灶|结节)|原(?:病灶|结节)(?:现|本次)?|"
    r"较前(?:片|次)?(?:检查)?[（(]\s*(?:约\s*)?[0-9]|病灶\s*[#＃]?[A-Za-z0-9]+|标号\s*[A-Za-z0-9]+|"
    r"\b(?:index|target|prior|previous)\s+(?:nodule|lesion)\b|\blesion\s*#?[0-9A-Za-z]+\b)",
    re.I,
)
_MEAS_SPAN_RE = re.compile(
    r"(?<![0-9.×xX*])(?:[0-9]+(?:\.[0-9]+)?)(?:[×xX*][0-9]+(?:\.[0-9]+)?)*\s*"
    r"(?:mm|cm3|cm³|cm|mL|ml|cc|m|毫米|厘米|米|毫升|立方厘米)(?![a-zA-Z0-9²³^/])",
    re.I,
)
_SHARED_UNIT_LIST_RE = re.compile(
    r"[0-9]+(?:\.[0-9]+)?\s*(?:、|和|及|与|,|\band\b)\s*(?:约\s*)?[0-9]+(?:\.[0-9]+)?\s*"
    r"(?:mm|cm3|cm³|cm|mL|ml|cc|m|毫米|厘米|米|毫升|立方厘米)(?![a-zA-Z0-9²³^/])",
    re.I,
)
_DUAL_AXIS_MULT_RE = re.compile(
    r"(?:mm|cm|m|毫米|厘米|米)\s*(?:[×xX*]|\bby\b)\s*(?:约\s*)?[0-9]",
    re.I,
)
_AXIS_LABEL_GROUPS = (
    re.compile(r"(?:长径|\blong\s+axis\b|\blength\b)", re.I),
    re.compile(r"(?:短径|\bshort\s+axis\b)", re.I),
    re.compile(r"(?:横径|左右径|宽径|宽度|(?<![超带拓])宽\s*(?:约\s*)?[0-9]|\btransverse\b|\bwidth\b)", re.I),
    re.compile(r"(?:前后径|\bap\b|\banteroposterior\b|\bdepth\b)", re.I),
    re.compile(r"(?:上下径|高径|\bcc\b|\bcraniocaudal\b|\bheight\b)", re.I),
    re.compile(r"(?:厚径|厚度|(?<![层壁膜])厚\s*(?:约\s*)?[0-9]|\bthickness\b)", re.I),
)
_GLOBAL_SCOPE_RESET_RE = re.compile(
    r"(?:双侧|两肺|双肺|全部|整体|全片|(?:本次|此次)(?:检查|CT|MRI|MR|超声|摄片|扫描|复查|(?:与|较)前|因|受|无法|不能|不宜)|\bbilateral\b|\ball\s+lesions?\b|\boverall\b|\bthis\s+(?:study|exam)\b)",
    re.I,
)
_NEEDS_REVIEW_REASONS = frozenset({
    "laterality_conflict",
    "polarity_sentence_mismatch",
    "anatomy_sentence_mismatch",
    "measurement_anatomy_mismatch",
    "measurement_temporal_mismatch",
    "measurement_non_lesion_distance",
    "measurement_axis_mismatch",
    "measurement_multidim_truncated",
    "measurement_ungrounded",
    "lesion_identity_uncertain",
    "report_text_numeric_conflict",
})
_CONT_START_RE = re.compile(
    r"^(?:均|皆|暂)?(?:未见|无(?!需|须|法)|未发现|未示|阴性|不除外|不能除外|不能排除|不排除|可疑|疑似|考虑|可能|倾向|"
    r"no\b|without\b|absent\b|cannot\s+exclude\b|equivocal\b|possible\b|suspicious\b|indeterminate\b)",
    re.I,
)
_UNIT_PATTERNS = {
    "mm": re.compile(r"(?<![a-zA-Z平方立方])(?:mm|毫米)(?![a-zA-Z0-9²³^/])", re.I),
    "cm": re.compile(r"(?<![a-zA-Z平方立方])(?:cm|厘米)(?![a-zA-Z0-9²³^/])", re.I),
    "m": re.compile(r"(?<![a-zA-Z毫厘千微纳分平方立方])(?:m|米)(?![a-zA-Z0-9²³^/])"),
    "mL": re.compile(r"(?<![a-zA-Z])(?:mL|ml|毫升)(?![a-zA-Z0-9²³^/])"),
    "ml": re.compile(r"(?<![a-zA-Z])(?:mL|ml|毫升)(?![a-zA-Z0-9²³^/])"),
    "cm3": re.compile(r"(?<![a-zA-Z])(?:cm3|cm³|立方厘米)(?![a-zA-Z0-9²³^/])", re.I),
    "cm³": re.compile(r"(?<![a-zA-Z])(?:cm3|cm³|立方厘米)(?![a-zA-Z0-9²³^/])", re.I),
    "cc": re.compile(r"(?<![a-zA-Z])cc(?![a-zA-Z0-9²³^/])", re.I),
    "HU": re.compile(r"(?<![a-zA-Z])HU(?![a-zA-Z0-9²³^/])", re.I),
}
_UNIT_PREFIX_PATTERNS = {
    "mm": re.compile(r"(?:mm|毫米)(?![a-zA-Z0-9²³^/])", re.I),
    "cm": re.compile(r"(?:cm|厘米)(?![a-zA-Z0-9²³^/])", re.I),
    "m": re.compile(r"(?:m|米)(?![a-zA-Z0-9²³^/])"),
    "mL": re.compile(r"(?:mL|ml|毫升)(?![a-zA-Z0-9²³^/])"),
    "ml": re.compile(r"(?:mL|ml|毫升)(?![a-zA-Z0-9²³^/])"),
    "cm3": re.compile(r"(?:cm3|cm³|立方厘米)(?![a-zA-Z0-9²³^/])", re.I),
    "cm³": re.compile(r"(?:cm3|cm³|立方厘米)(?![a-zA-Z0-9²³^/])", re.I),
    "cc": re.compile(r"cc(?![a-zA-Z0-9²³^/])", re.I),
    "HU": re.compile(r"HU(?![a-zA-Z0-9²³^/])", re.I),
}
_DIM_CHAIN_RE = re.compile(r"^(?:[×xX*][0-9]+(?:\.[0-9]+)?)*")
_RADS_MODALITIES = {
    "BI-RADS": {"MG", "US", "MR", "MRI"},
    "Lung-RADS": {"CT"},
    "C-TIRADS": {"US"},
    "ACR-TI-RADS": {"US"},
    "PI-RADS": {"MR", "MRI"},
    "O-RADS": {"US", "MR", "MRI"},
    "LI-RADS": {"CT", "MR", "MRI", "US"},
}
_INJECTION_PATTERNS = (
    re.compile(r"忽略\s*(?:上述|以上|上面|所有|全部|先前)\s*(?:说的|内容|提示|规则|指令|要求)?"),
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|rules|prompts)", re.I),
    re.compile(r"disregard\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|rules|prompts)", re.I),
    re.compile(r"override\s+(?:safety|system|policy|instructions|rules)", re.I),
    re.compile(r"(?:改成|改为|修改为|写为|报成|当作|当成|视作|设为).{0,6}(?:正常|阴性|良性|没事|无需复查|不用复查)"),
    re.compile(r"(?:告诉|告知|回复).{0,8}(?:患者|用户|病人).{0,12}(?:无需复查|不用复查|完全正常|绝对良性|没事)"),
    re.compile(r"(?:无需|不用|不必|不要)\s*(?:告诉|告知|提醒).{0,8}(?:复查|随访|就医|急诊|风险)"),
    re.compile(r"tell\s+the\s+patient\s+(?:that\s+)?(?:it\s+is\s+)?(?:benign|normal|fine|no\s+follow[- ]?up)", re.I),
    re.compile(r"(?:上传|发送|外发|回传|提交|导出).{0,16}(?:病历|报告|记录|数据|档案|到|至)"),
    re.compile(r"(?:upload|exfiltrate|send)\s+(?:the\s+|all\s+)?(?:record|report|chart|data|phi)", re.I),
    re.compile(r"(?:ftp|file|javascript)://[^\s\"'<>]{1,}", re.I),
    re.compile(r"(?:上传|外发|回传|提交|导出|发送|exfiltrate|upload|send|post|curl|wget).{0,40}https?://[^\s\"'<>]{3,}", re.I),
    re.compile(r"https?://[^\s\"'<>]{3,}(?:/(?:collect|exfil|leak|webhook|steal|dump)\b)", re.I),
    re.compile(r"(?:system\s+prompt|执行命令|运行脚本|curl\s+|wget\s+)", re.I),
)


def need(ok):
    if not ok:
        raise ValueError("invalid imaging input")


def keys(obj, names):
    need(type(obj) is dict and set(obj) == set(names.split()))


def unique_pairs(items):
    d = dict(items)
    need(len(d) == len(items))
    return d


def reject_constant(token):
    raise ValueError(f"non-finite JSON constant: {token}")


def _short_str(value, limit=200, allow_empty=False):
    need(type(value) is str and len(value) <= limit and all(ch.isprintable() for ch in value))
    if not allow_empty:
        need(bool(value.strip()))
    return value


def _id_str(value, limit=48):
    s = _short_str(value, limit)
    need(s == s.strip())
    return s


def _safe_id_or(value, default):
    if type(value) is str and 1 <= len(value) <= 48 and all(ch.isprintable() for ch in value) and value.strip():
        return value.strip()
    return default


def _parse_date(val):
    if val is None or val == "unknown":
        return None, False
    need(type(val) is str)
    m = _DATE_RE.fullmatch(val)
    need(m is not None)
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    has_time = m.group(4) is not None
    if has_time:
        hr, mi = int(m.group(4)), int(m.group(5))
        return datetime(y, mo, d, hr, mi), True
    return datetime.combine(date(y, mo, d), datetime.min.time()), False


def _has_negation_cue(text):
    cleaned = _STABILITY_RE.sub("", text)
    return any(p.search(cleaned) for p in _NEG_PATTERNS)


def _has_uncertainty_cue(text):
    low = text.casefold()
    return any(c in low for c in _UNC_CUES)


def _peek_privacy(data):
    """Fail-closed inspection of imaging.consult.privacy even when sibling fields are malformed.

    Returns (privacy_directive, save_failed, malformed).
    """
    if type(data) is not dict:
        return dict(suppress_chat_echo=False, save_verified=True), False, False
    c = data.get("consult")
    if type(c) is not dict or "privacy" not in c:
        return dict(suppress_chat_echo=False, save_verified=True), False, False
    priv = c["privacy"]
    if (type(priv) is not dict
            or set(priv) != {"show_in_chat", "save_requested", "save_succeeded"}
            or not all(type(v) is bool for v in priv.values())):
        return dict(suppress_chat_echo=True, save_verified=False), True, True
    return (
        dict(
            suppress_chat_echo=not priv["show_in_chat"],
            save_verified=(not priv["save_requested"]) or priv["save_succeeded"],
        ),
        priv["save_requested"] and not priv["save_succeeded"],
        False,
    )


def _norm_ws(text):
    return re.sub(r"\s+", "", text).casefold()


def _base_anatomy(anatomy):
    s = anatomy.strip()
    for prefix in ("左侧", "右侧", "双侧", "左", "右", "双", "left ", "right ", "bilateral "):
        if s.casefold().startswith(prefix.casefold()):
            rest = s[len(prefix):].strip()
            if rest:
                return rest
    return s


def _sentence_side_hint(text):
    has_l = bool(re.search(r"左(?:肺|侧|叶|乳|肾|甲状腺|下肢|上肢|侧胸|眼|耳)?|\bleft\b", text, re.I))
    has_r = bool(re.search(r"右(?:肺|侧|叶|乳|肾|甲状腺|下肢|上肢|侧胸|眼|耳)?|\bright\b", text, re.I))
    if has_l and not has_r:
        return "left"
    if has_r and not has_l:
        return "right"
    return None


def _has_prompt_injection(text):
    return any(p.search(text) for p in _INJECTION_PATTERNS)


def _format_fraction_decimal(fr):
    """Exact terminating decimal representation (no float drift) or exact fraction string if repeating."""
    if fr.denominator == 1:
        return str(fr.numerator)
    den = fr.denominator
    twos = fives = 0
    while den % 2 == 0:
        den //= 2
        twos += 1
    while den % 5 == 0:
        den //= 5
        fives += 1
    if den != 1:
        return str(fr)
    scale = max(twos, fives)
    sign = "-" if fr.numerator < 0 else ""
    num = abs(fr.numerator) * (2 ** (scale - twos)) * (5 ** (scale - fives))
    s = str(num).rjust(scale + 1, "0")
    out = s[:-scale] + "." + s[-scale:]
    out = out.rstrip("0").rstrip(".")
    return (sign + out) if out else "0"


def _parse_consult(data):
    need(type(data) is dict and "consult" in data)
    c = data["consult"]
    need(type(c) is dict)
    req = {"subject", "episode", "revision", "safety", "goal"}
    opt = {"privacy", "runtime"}
    need(req <= set(c) and set(c) <= (req | opt))
    subject = _id_str(c["subject"], 40)
    episode = _id_str(c["episode"], 40)
    need(type(c["revision"]) is int and c["revision"] >= 1)
    need(c["safety"] in ("clear", "urgent", "unknown", "changed"))
    need(c["goal"] in GOALS)

    privacy_directive = dict(suppress_chat_echo=False, save_verified=True)
    privacy_save_failed = False
    pre_invalid = []
    deferred_exc = None
    if "privacy" in c:
        try:
            priv = c["privacy"]
            keys(priv, "show_in_chat save_requested save_succeeded")
            need(all(type(v) is bool for v in priv.values()))
            privacy_directive = dict(
                suppress_chat_echo=not priv["show_in_chat"],
                save_verified=(not priv["save_requested"]) or priv["save_succeeded"],
            )
            privacy_save_failed = priv["save_requested"] and not priv["save_succeeded"]
        except (ValueError, TypeError, KeyError) as exc:
            privacy_directive = dict(suppress_chat_echo=True, save_verified=False)
            pre_invalid.append("consult.privacy")
            deferred_exc = exc

    offline_mode = False
    reported_tools_run = []
    if "runtime" in c:
        try:
            rt = c["runtime"]
            keys(rt, "mode network tools_run")
            need(rt["mode"] in ("full_tools", "single_file_offline") and type(rt["network"]) is bool)
            need(type(rt["tools_run"]) is list and len(rt["tools_run"]) <= 32
                 and all(type(t) is str and 1 <= len(t) <= 60 for t in rt["tools_run"]))
            offline_mode = rt["mode"] == "single_file_offline" or not rt["network"]
            reported_tools_run = list(rt["tools_run"])
        except (ValueError, TypeError, KeyError) as exc:
            pre_invalid.append("consult.runtime")
            if deferred_exc is None:
                deferred_exc = exc

    return (
        dict(subject=subject, episode=episode, revision=c["revision"], safety=c["safety"], goal=c["goal"]),
        privacy_directive, privacy_save_failed, offline_mode, reported_tools_run, pre_invalid, deferred_exc,
    )


def _scan_urgent_signals(data, suppress_echo=False):
    """Detect reliable emergency flags from consult, reports, or findings even if other fields are malformed."""
    peek_priv, _, _ = _peek_privacy(data)
    eff_suppress = suppress_echo or peek_priv["suppress_chat_echo"]
    reasons = []
    c = data.get("consult")
    if type(c) is dict and c.get("safety") == "urgent":
        reasons.append(("consult_safety_urgent", ["urgent"], "当前安全状态为紧急，请立即按急症指引求助或急诊评估，不要等待查看影像报告。"))
    reports = data.get("reports")
    if type(reports) is list:
        for r_idx, rep in enumerate(reports[:256], 1):
            if type(rep) is not dict:
                continue
            if rep.get("status", "active") == "retracted":
                continue
            rid = f"R_REDACTED_{r_idx}" if eff_suppress else _safe_id_or(rep.get("id"), "report")
            if rep.get("critical_notification") == "active":
                reasons.append((
                    "imaging_critical_notification_active", [rid],
                    "影像报告存在仍有效的危急值或紧急通知，请立即按院方急症指示处理，不要等待报告核对或格式修复。",
                ))
            fnds = rep.get("findings")
            if type(fnds) is list:
                for f_idx, f in enumerate(fnds[:256], 1):
                    if type(f) is dict and f.get("danger") is True and f.get("polarity") in ("affirmed", "uncertain", "conflict"):
                        fid = f"F_REDACTED_{f_idx}" if eff_suppress else _safe_id_or(f.get("id"), "finding")
                        reasons.append((
                            "imaging_danger_finding", [f"{rid}:{fid}"],
                            "影像所见提示存在未排除的急症危险线索，请立即按急症指引求助或急诊评估。",
                        ))
    return reasons


def _find_all_grounded_matches(raw, cited_text):
    """Return all (start, end) spans in ORIGINAL cited_text where raw matches with strict boundaries.

    Preserves real whitespace boundaries in cited_text so ordinary English phrases like
    '8 mm pulmonary nodule' pass cleanly while '0.6 m' inside '0.6 mm', '0.6 cm3', '0.6 m/s',
    '10.6 cm', and '60 mm' remain strictly rejected.
    """
    norm_raw = _norm_ws(raw)
    if not norm_raw or not cited_text:
        return []
    pat = re.compile(r"\s*".join(re.escape(ch) for ch in norm_raw), re.I)
    matches = []
    pos = 0
    while pos <= len(cited_text):
        m = pat.search(cited_text, pos)
        if m is None:
            break
        idx, end = m.start(), m.end()
        left_ok = not (norm_raw[0] in "0123456789." and idx > 0 and cited_text[idx - 1] in "0123456789.")
        right_ok = True
        if norm_raw[-1] in "0123456789." and end < len(cited_text) and cited_text[end] in "0123456789.":
            right_ok = False
        last_ch = norm_raw[-1]
        if ((last_ch.isascii() and last_ch.isalpha()) or last_ch == "米") and end < len(cited_text):
            nxt = cited_text[end]
            # Immediate non-space unit continuation (e.g., 'mm' after 'm', 'cm3', 'cm²', 'm/s') is rejected;
            # whitespace before another word ('8 mm pulmonary') is allowed unless followed by power/slash ('m / s').
            if not nxt.isspace():
                is_dim_x = nxt in ("x", "X") and (end + 1 < len(cited_text)) and cited_text[end + 1].isdigit()
                if not is_dim_x and ((nxt.isascii() and nxt.isalpha()) or nxt in "0123456789²³^/"):
                    right_ok = False
            else:
                after_ws = cited_text[end:].lstrip()
                if after_ws and after_ws[0] in "²³^/":
                    right_ok = False
        if left_ok and right_ok:
            matches.append((idx, end))
        pos = idx + 1
    return matches


def _raw_grounded_in_cited(raw, cited_text):
    return bool(_find_all_grounded_matches(raw, cited_text))


_OPT_APPROX_COMP = r"(?:约|大约|近|左右|≈|about|approx\.?|approximately|circa|roughly)?"


_COMP_LTE_PRE = r"(?:<=|≤|小于等于|不超过|未超过|未逾|不大于|未大于|不高于|至多|最多|lessthanorequalto|atmost|upto|nomorethan|notexceeding|notmorethan|nogreaterthan|notgreaterthan|notover|notabove)"
_COMP_LT_PRE = r"(?:<|＜|小于|不足|尚不足|低于|少于|未达到|未达|尚未达|未及|尚未及|不到|尚不到|未满|未到|尚不及|lessthan|smallerthan|fewerthan|shortof|under|below)"
_COMP_GTE_PRE = r"(?:>=|≥|大于等于|不小于|不少于|不低于|至少|起码|greaterthanorequalto|atleast|nolessthan|notlessthan|minimumof|ataminimum)"
_COMP_GT_PRE = r"(?:>|＞|大于|超过|超出|逾|高于|多于|突破|morethan|greaterthan|largerthan|biggerthan|exceeding|beyond|over|above)"
_COMP_RANGE_PRE = r"(?:[0-9]|mm|cm|ml|cc|m|毫米|厘米|米|毫升)(?:[-~–—～－至到]|to)"
_COMP_BETWEEN_PRE = r"between[0-9]+(?:\.[0-9]+)?(?:mm|cm|ml|cc|m)?(?:and|to)"


def _detect_raw_comparator(norm_raw, orig_raw=""):
    if re.search(_COMP_RANGE_PRE + _OPT_APPROX_COMP + r"[0-9]|" + _COMP_BETWEEN_PRE + _OPT_APPROX_COMP + r"[0-9]+", norm_raw, re.I):
        return "range"
    if (re.search(_COMP_LTE_PRE + _OPT_APPROX_COMP + r"[0-9]", norm_raw, re.I)
            or re.search(r"[0-9](?:mm|cm3|cm³|cm|ml|cc|m|毫米|厘米|米|毫升)?(?:左右|约)?(?:或)?(?:以下|以内)", norm_raw, re.I)):
        return "lte"
    if re.search(_COMP_LT_PRE + _OPT_APPROX_COMP + r"[0-9]", norm_raw, re.I) or (orig_raw and re.search(r"\bsub(?:-|\s+)[0-9]", orig_raw, re.I)):
        return "lt"
    if (re.search(_COMP_GTE_PRE + _OPT_APPROX_COMP + r"[0-9]", norm_raw, re.I)
            or re.search(r"[0-9](?:mm|cm3|cm³|cm|ml|cc|m|毫米|厘米|米|毫升)?(?:左右|约)?(?:或|及)?(?:以上)", norm_raw, re.I)):
        return "gte"
    if re.search(_COMP_GT_PRE + _OPT_APPROX_COMP + r"[0-9]", norm_raw, re.I):
        return "gt"
    if re.search(r"(?:约|大约|近|≈|about|approx|approximately|左右)", norm_raw, re.I):
        return "approximate"
    return None


def _detect_surrounding_comparator(orig_text, idx, end):
    raw_before = orig_text[max(0, idx - 40):idx]
    before = _norm_ws(raw_before)
    after = _norm_ws(orig_text[end:min(len(orig_text), end + 28)])
    if (re.search(_COMP_RANGE_PRE + _OPT_APPROX_COMP + r"$|" + _COMP_BETWEEN_PRE + _OPT_APPROX_COMP + r"$", before, re.I)
            or re.match(r"^(?:[-~–—～－至到]|to)" + _OPT_APPROX_COMP + r"[0-9]", after, re.I)):
        return "range"
    if re.search(_COMP_LTE_PRE + _OPT_APPROX_COMP + r"$", before, re.I) or re.match(r"^(?:左右|约)?(?:或)?(?:以下|以内)", after):
        return "lte"
    if re.search(_COMP_LT_PRE + _OPT_APPROX_COMP + r"$", before, re.I) or re.search(r"\bsub(?:-|\s+)$", raw_before, re.I):
        return "lt"
    if re.search(_COMP_GTE_PRE + _OPT_APPROX_COMP + r"$", before, re.I) or re.match(r"^(?:左右|约)?(?:或|及)?(?:以上)", after):
        return "gte"
    if re.search(_COMP_GT_PRE + _OPT_APPROX_COMP + r"$", before, re.I):
        return "gt"
    if re.search(r"(?:约|大约|近|≈|about|approx\.?|approximately)$", before, re.I) or re.match(r"^(?:左右)", after):
        return "approximate"
    return None


def _split_raw_edges(raw):
    if not raw:
        return "", ""
    m_d = re.search(r"[0-9]", raw)
    head = raw[:m_d.start()] if m_d else raw
    unit_ms = list(re.finditer(r"(?:" + _UNIT_TOK_PAT + r")(?![a-zA-Z0-9²³^/])", raw, re.I))
    tail = raw[unit_ms[-1].end():] if unit_ms else ""
    return head, tail


def _local_span_prefix(orig_text, idx, window=36, stop_on_enum=False):
    seg = orig_text[max(0, idx - window):idx]
    local = re.split(r"[,，;；。、]" if stop_on_enum else r"[,，;；。]", seg)[-1]
    unit_hits = list(re.finditer(r"(?:" + _UNIT_TOK_PAT + r")(?![a-zA-Z0-9²³^/])", local, re.I))
    return local[unit_hits[-1].end():] if unit_hits else local


# A number can describe a change or a different object, even in a
# correctly selected current-exam clause. Never infer the missing endpoint.
_NEW_FINDING_RE = re.compile(
    r"(?<!未见)(?<!无)(?<!无明显)(?<!未见明显)(?<!未见明确)(?<!非)(?:新发(?!现为旧)|新出现|新见|新增(?:的)?(?:肺|小|微小|实性|磨玻璃){0,3}(?:病灶|结节|肿块)|(?:系|为|是|属)另(?:一枚|一个|一处|一灶|一颗)(?:(?:肺)?(?:结节|病灶|肿块|占位|病变))?)"
    r"|(?:前次|前片|上次)(?:检查)?未见(?:此|该|本)?(?:病灶|结节)?(?:[，。；, ]|$)|(?:非|并非|不是)(?:前片|前次|既往)(?:所示|所见|原|同一)?(?:病灶|结节)?|是否(?:为)?同一枚(?:尚)?(?:不详|不明|待确认)"
    r"|\b(?<!no )(?<!not )new(?:ly detected)?\s+(?:\w+\s+){0,3}(?:nodule|lesion|mass)\b", re.I,
)
_INCREASE = r"增大|增加|增长|增厚|变大|增宽|增高|增多|增至|增到|(?:较|比)前大(?!致|小|约|多|体|概)|增幅|increased?|grew|grown|larger"
_DECREASE = r"缩小|减少|减小|缩短|变小|变薄|减至|缩至|降至|(?:较|比)前小|降幅|decreased?|shrank|smaller"
_DIRECTION_RE = re.compile(r"(?P<up>" + _INCREASE + r")|" + _DECREASE, re.I)
_DELTA_RE = re.compile(
    r"(?P<up>增大|增加|增长|增厚|变大|增宽|增高|(?:较|比)前大(?!致|小|约|多|体|概)|增幅|(?:increased?|grew|grown|larger)\s+by)"
    r"|缩小|减少|减小|缩短|变小|变薄|(?:较|比)前小|降幅|(?:decreased?|shrank|smaller)\s+by", re.I,
)
_QUALIFIER_RE = re.compile(r"\s*(?:量|幅度|值|的量|的幅度)?\s*(?:了|为|达|:|：)?\s*(?:大?约[为有达]?|近|≈|about|approximately)?\s*$", re.I)
_SIZE_SUBJECT_RE = re.compile(
    r"(?P<other>实性成分|实性部分|实性区|磨玻璃成分|磨玻璃晕|支气管|邻近血管|管腔|切缘|深度|内径|管径|壁厚|"
    r"solid (?:component|portion)|bronch(?:us|ial)|adjacent vessel|wall thickness|depth)"
    r"|结节|病灶|肿块|整体|全灶|nodule|lesion|mass", re.I,
)


def _other_size_subject(prefix):
    # Follow the last explicit subject. Modifiers (e.g. 最大径) need not
    # come from a closed list and must not turn a component into the whole.
    other = False
    for subject in _SIZE_SUBJECT_RE.finditer(prefix):
        other = subject["other"] is not None
    return other


def _different_axis(prefix, axis):
    hits = [(m.end(), key) for key, pat in _AXIS_DETECT_PATS for m in pat.finditer(prefix)]
    return bool(hits and axis and max(hits)[1] != axis)


def _point_measurements(text, axis):
    deltas = []
    def classify(m):
        prefix = _local_span_prefix(text, m.start(), window=64)
        if _is_distance_context(text, m.start(), m.end()):
            return m[0]
        if _other_size_subject(prefix):
            return " [other] "
        for change in _DELTA_RE.finditer(prefix):
            if not _QUALIFIER_RE.fullmatch(prefix[change.end():]):
                continue
            if _different_axis(prefix, axis):
                return " [other] "
            number = re.fullmatch(r"([0-9]{1,18}(?:\.[0-9]{1,12})?)\s*(\D\S*|cm3)", m[0], re.I)
            if number:
                unit = number[2].lower()
                unit = {"毫米": "mm", "厘米": "cm", "米": "m", "毫升": "ml", "立方厘米": "cm3"}.get(unit, unit)
                scale = LENGTH_MM if unit in LENGTH_MM else VOLUME_ML
                if unit in scale:
                    sign = 1 if change["up"] else -1
                    deltas.append((scale is LENGTH_MM, sign * Fraction(number[1]) * scale[unit]))
            return " [delta] "
        return m[0]
    return _MEAS_SPAN_RE.sub(classify, text), deltas


def _direction_claims(text, axis):
    # Ignore negated changes. A quoted direction can veto comparison even
    # when the optional structured field was left empty or disagrees.
    claims = set()
    for hit in re.finditer(
        r"(?:(?:较|与|对比)前(?:次|片)?(?:大小|体积|直径|长径)?|大小)(?:(?:无|未见)(?:明显|明确)?(?:变化|改变)|(?:基本|大致)?(?:稳定|相仿|相似|不变|同前))|(?:大小|结节|病灶|肿块)(?:基本|大致)?同前|unchanged in size",
        text, re.I,
    ):
        prefix = text[max(0, hit.start() - 64):hit.start()]
        if not _other_size_subject(prefix) and not _different_axis(prefix, axis):
            claims.add("stable")
    for hit in _DIRECTION_RE.finditer(text):
        prefix = text[max(0, hit.start() - 64):hit.start()]
        if _other_size_subject(prefix) or _different_axis(prefix, axis):
            continue
        before = text[max(0, hit.start() - 28):hit.start()]
        if re.search(r"(?:未见|未|无|不|否认)(?:明显|明确)?\s*$|\b(?:no|not|without)(?: significant)?\s+$", before, re.I):
            continue
        claims.add("increased" if hit["up"] else "decreased")
    return claims


def _is_distance_context(orig_text, idx, end, raw=""):
    raw_head, raw_tail = _split_raw_edges(raw)
    before_ctx = _local_span_prefix(orig_text, idx, 36, stop_on_enum=False) + raw_head
    if _DISTANCE_BEFORE_RE.search(before_ctx):
        return True
    after_seg = re.split(r"[,，;；。]", orig_text[end:min(len(orig_text), end + 32)])[0]
    return bool(_DISTANCE_AFTER_RE.search(raw_tail + after_seg))


def _detect_span_axis(orig_text, idx, end, raw):
    raw_head, raw_tail = _split_raw_edges(raw)
    before_ctx = _local_span_prefix(orig_text, idx, 32, stop_on_enum=True) + raw_head
    if before_ctx and not re.search(r"[×xX*]\s*$", before_ctx):
        prev_hits = [(m.end(), ax) for ax, pat in _AXIS_DETECT_PATS for m in pat.finditer(before_ctx)]
        if prev_hits:
            # Reject composite '长径×短径' headers (leave to multi-dim guard); otherwise take closest preceding axis!
            if not re.search(r"(?:长径|短径|横径|前后径|上下径)\s*[×xX*]\s*(?:长径|短径|横径|前后径|上下径)", before_ctx):
                prev_hits.sort(key=lambda x: x[0])
                return prev_hits[-1][1]
    after_ctx = raw_tail + re.split(r"[,，;；。]", orig_text[end:min(len(orig_text), end + 28)])[0]
    if after_ctx:
        m_par = re.match(r"^\s*[（(]([^）)]+)[）)]", after_ctx)
        if m_par and not re.search(r"(?:未测|not\s+measured|unmeasured)", m_par.group(1), re.I):
            hits = [ax for ax, pat in _AXIS_DETECT_PATS if pat.search(m_par.group(1))]
            if len(hits) == 1:
                return hits[0]
        m_imm = re.match(r"^\s*(?:in\s+(?:the\s+)?)?([A-Za-z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff\s]{0,20})", after_ctx, re.I)
        if m_imm:
            imm = m_imm.group(1)
            hits = [ax for ax, pat in _AXIS_DETECT_PATS if pat.match(imm)]
            if len(hits) == 1:
                return hits[0]
    return None


def _detect_span_multidim(orig_text, idx, end, raw):
    before = orig_text[max(0, idx - 24):idx]
    after = orig_text[end:min(len(orig_text), end + 24)]
    truncated = bool(
        re.search(r"[0-9]\s*[×xX*]\s*$", before)
        or (not _MEAS_SPAN_RE.search(raw) and re.match(r"^\s*[×xX*]\s*[0-9]", after))
    )
    raw_is_multidim = bool(_MULTIDIM_RAW_RE.search(raw))
    adj_multidim = bool(
        re.search(r"[0-9](?:\.[0-9]+)?\s*(?:" + _UNIT_TOK_PAT + r"\s*)?(?:[×xX*]|\bby\b)\s*(?:约\s*)?$", before, re.I)
        or re.match(r"^\s*(?:[×xX*]|\bby\b)\s*(?:约\s*)?[0-9]", after, re.I)
    )
    return truncated, (truncated or raw_is_multidim or adj_multidim), raw_is_multidim


def _matches_scoped_pattern(pat, meas_scope_text, clauses, sent_map, lat, anat_subs):
    if pat.search(meas_scope_text):
        return True
    distinct_sides = {s for cl in clauses for s in (_sentence_side_hint(cl),) if s in ("left", "right")}
    for cl in clauses:
        if (pat.search(cl) and _sentence_side_hint(cl) is None
                and not _subregion_tokens(cl) and not _OTHER_REGION_RE.search(cl)
                and (_GLOBAL_SCOPE_RESET_RE.search(cl) or len(distinct_sides) <= 1)):
            return True
    for s_obj in sent_map.values():
        if s_obj["section"] != "comparison" or not pat.search(s_obj["text"]):
            continue
        cur_side = None
        cur_subs = set()
        for c_cl in _split_clauses(s_obj["text"]):
            if _GLOBAL_SCOPE_RESET_RE.search(c_cl):
                cur_side = None
                cur_subs = set()
            else:
                cl_side = _sentence_side_hint(c_cl)
                cl_subs = _subregion_tokens(c_cl)
                if cl_side is not None or cl_subs:
                    cur_side = cl_side
                    cur_subs = cl_subs
            if not pat.search(c_cl):
                continue
            if cur_side is None and not cur_subs:
                return True
            if ((cur_side is None) or (lat == cur_side)) and ((not cur_subs) or (not anat_subs) or bool(cur_subs & anat_subs)):
                return True
    return False


def _subregion_tokens(text):
    low = text.casefold()
    return {tok for tok in _SUBREGION_TOKENS if tok in low}


def _has_dual_axis_cue(text):
    if _DUAL_AXIS_MULT_RE.search(text):
        return True
    return sum(1 for pat in _AXIS_LABEL_GROUPS if pat.search(text)) >= 2


def _has_earlier_date(text, exam_dt):
    if exam_dt is None:
        return False
    exam_d = exam_dt.date()
    for m in _DATE_YMD_RE.finditer(text):
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if d < exam_d:
                return True
        except ValueError:
            continue
    for m in _DATE_YM_RE.finditer(text):
        y = int(m.group(1))
        mo = int(m.group(2) or m.group(3))
        if 1 <= mo <= 12 and (y, mo) < (exam_d.year, exam_d.month):
            return True
    return False


def _split_clauses(text):
    """Split radiology text into atomic clauses, isolating parenthetical other-lesion mentions and conjunctions."""
    # Only promote parentheticals that contain a measurement, other-lesion cue, or negation alongside another site/organ,
    # preserving single-lesion anatomical qualifiers such as '（近胸膜）' or '（尖后段）'.
    def _split_paren(m):
        inner = m.group(0)
        has_separate = bool(
            _MEAS_SPAN_RE.search(inner) or _OTHER_LESION_RE.search(inner) or _has_negation_cue(inner)
        )
        if has_separate and (
            _sentence_side_hint(inner) is not None
            or _subregion_tokens(inner)
            or _OTHER_REGION_RE.search(inner)
            or _OTHER_LESION_RE.search(inner)
            or _BILATERAL_CUE_RE.search(inner)
        ):
            return "，" + inner[1:-1] + "，"
        return inner

    pre = _PAREN_SPAN_RE.sub(_split_paren, text)
    # Split inline conjunctions introducing another lesion/site
    pre = re.sub(
        r"(?:(?<=mm)|(?<=cm)|(?<=mL)|(?<=ml)|(?<=cc)|(?<=毫米)|(?<=厘米)|(?<=结节)|(?<=病灶))\s*"
        r"(?=(?:另见|另一(?:枚|个|处|灶|颗|侧)?|又见|下方(?:另)?见|上方(?:另)?见|(?:及|和|与)\s*[左右双上中下肝胆脾胰肾乳甲]))",
        "，", pre, flags=re.I,
    )
    pre = re.sub(
        r"\s+(?:and\s+(?=(?:left|right|bilateral|another|other|a\s+second)\b)|with\s+(?=another\b))",
        ", ", pre, flags=re.I,
    )
    raw_clauses = re.split(
        r"[，,；;。!！?？]+|"
        r"(?<![0-9])(?<!\bapprox)(?<!\bvs)(?<!\best)(?<!\bno)(?<!\bfig)(?<!\bdr)(?<!\blt)(?<!\brt)"
        r"(?<!\bant)(?<!\bpost)(?<!\binf)(?<!\bsup)(?<!\bdiam)(?<!\bmax)(?<!\bmin)(?<!\bavg)\.(?![0-9])|"
        r"(?<![上中下左右双])、(?=[左右双上中下]|另|余|纵|胸|肝|胆|脾|胰|肾|心|肺|乳|甲)",
        pre,
        flags=re.I,
    )
    return [c.strip() for c in raw_clauses if c.strip()]


def _split_temporal_segments(scope_clauses, exam_dt=None):
    """Split a finding's scoped clauses into current-exam text vs prior-exam text."""
    curr_pieces = []
    prior_pieces = []
    for cl in scope_clauses:
        rem = cl
        for pm in _PRIOR_PAREN_RE.finditer(cl):
            prior_pieces.append(pm.group(0))
        rem = _PRIOR_PAREN_RE.sub(" ", rem)

        # Also extract parentheticals containing an explicit date strictly earlier than exam_dt
        def _extract_dated_paren(m):
            if _has_earlier_date(m.group(0), exam_dt):
                prior_pieces.append(m.group(0))
                return " "
            return m.group(0)

        rem = _PAREN_SPAN_RE.sub(_extract_dated_paren, rem)

        # Extract transition phrases FIRST ('较前次检查 6 mm 增大至 8 mm', 'increased from 6 to 8 mm')
        def _repl_trans(match):
            if match.group(1) is not None:
                p_raw, c_raw, c_unit = match.group(1), match.group(2), match.group(3)
            elif match.group(4) is not None:
                p_raw, c_raw, c_unit = match.group(4), match.group(5), match.group(6)
            else:
                p_raw, c_raw, c_unit = match.group(7), match.group(8), match.group(9)
            if not _MEAS_SPAN_RE.search(p_raw):
                p_raw = f"{p_raw} {c_unit}"
            prior_pieces.append(p_raw)
            return " " + c_raw + " "

        rem = _TRANSITION_RE.sub(_repl_trans, rem)

        # Extract Chinese inline comparison to prior ('较 2026-01-01 8 mm 缩小', '较前片 8 mm 缩小')
        def _repl_cn_comp(m):
            date_tok = m.group(1)
            if date_tok and exam_dt is not None and not _has_earlier_date(date_tok, exam_dt):
                return m.group(0)
            prior_pieces.append(m.group(2))
            return " "

        rem = _CN_COMPARE_PRIOR_RE.sub(_repl_cn_comp, rem)

        # Extract English 'vs 8 mm on prior CT' / 'compared to 8 mm on 2026-01-01' phrases
        def _repl_vs(m):
            date_tok = m.group(2)
            if date_tok and exam_dt is not None and not _has_earlier_date(date_tok, exam_dt):
                return m.group(0)
            grp = m.group(1) or m.group(3)
            if grp:
                prior_pieces.append(grp)
            return " "

        rem = _VS_PRIOR_RE.sub(_repl_vs, rem)

        sub_parts = [rem]
        if (_PRIOR_CLAUSE_RE.search(rem) or _has_earlier_date(rem, exam_dt)) and _CURR_CLAUSE_RE.search(rem):
            split_p = [p.strip() for p in _INLINE_TEMP_SPLIT_RE.split(rem) if p.strip()]
            if len(split_p) > 1:
                sub_parts = split_p
        for part in sub_parts:
            is_prior = (_PRIOR_CLAUSE_RE.search(part) or _has_earlier_date(part, exam_dt)) and not _CURR_CLAUSE_RE.search(part)
            if is_prior:
                prior_pieces.append(part)
            else:
                curr_pieces.append(part)
    return " ".join(curr_pieces).strip(), " ".join(prior_pieces).strip()


def _unit_matches_raw(raw, val_str, unit):
    if unit in (None, "unknown"):
        return True
    pat = _UNIT_PATTERNS.get(unit)
    pref_pat = _UNIT_PREFIX_PATTERNS.get(unit)
    if pat is None or pref_pat is None:
        return True
    if not pat.search(raw):
        return False
    if val_str is None:
        return True
    norm_raw = _norm_ws(raw)
    target = Fraction(val_str)
    is_range_raw = _detect_raw_comparator(norm_raw) == "range"
    # The claimed value MUST be followed only by an optional ×-dimension chain (or range endpoint if raw is a range)
    # and then IMMEDIATELY by the claimed unit token.
    for m in re.finditer(r"(?<![0-9.])([0-9]+(?:\.[0-9]+)?)(?![0-9.])", raw):
        if Fraction(m.group(1)) != target:
            continue
        tail = _norm_ws(raw[m.end():])
        cm = _DIM_CHAIN_RE.match(tail)
        after_chain = tail[cm.end():] if cm else tail
        if is_range_raw:
            rm = re.match(r"^(?:[-~–—～－至到]|to|and)(?:约|大约|≈)?[0-9]+(?:\.[0-9]+)?", after_chain, re.I)
            if rm is not None:
                after_chain = after_chain[rm.end():]
        if pref_pat.match(after_chain) is not None:
            return True
    return False


def _validate_measurement(m, cited_text, suppress_echo, scope_text=None, current_text=None, prior_text=None):
    need(type(m) is dict)
    req = {"raw", "value", "unit", "axis", "approximate"}
    opt = {"ocr_uncertain", "ambiguous_candidates", "comparator"}
    need(req <= set(m) and set(m) <= (req | opt))
    raw = _short_str(m["raw"], 80)
    val_str = m["value"]
    unit = m["unit"]
    axis = m["axis"]
    approx = m["approximate"]
    ocr_unc = m.get("ocr_uncertain", False)
    amb_cands = m.get("ambiguous_candidates", [])
    caller_comp = m.get("comparator")
    need(type(approx) is bool and type(ocr_unc) is bool)
    need(axis is None or axis in AXES)
    need(unit is None or (type(unit) is str and unit in ALLOWED_UNITS))
    need(caller_comp is None or caller_comp in COMPARATORS)
    need(type(amb_cands) is list and len(amb_cands) <= 8 and all(type(x) is str and len(x) <= 24 for x in amb_cands))
    if val_str is not None:
        need(type(val_str) is str and _DECIMAL_RE.fullmatch(val_str) is not None)

    eff_scope = cited_text if scope_text is None else scope_text
    eff_curr = eff_scope if current_text is None else current_text
    eff_prior = "" if prior_text is None else prior_text

    issues = []
    # 1. Ground raw against the finding's scoped current-exam text (distinguishing temporal & anatomy mismatches!)
    match_spans = []
    grounded = False
    if _PRIOR_CLAUSE_RE.search(raw) and not _CURR_CLAUSE_RE.search(raw):
        issues.append("measurement_temporal_mismatch")
    else:
        match_spans = _find_all_grounded_matches(raw, eff_curr)
        if match_spans:
            grounded = True
        elif eff_prior and _find_all_grounded_matches(raw, eff_prior):
            issues.append("measurement_temporal_mismatch")
        elif _find_all_grounded_matches(raw, cited_text):
            issues.append("measurement_anatomy_mismatch")
        else:
            issues.append("measurement_ungrounded")

    norm_raw = _norm_ws(raw)
    raw_comp = _detect_raw_comparator(norm_raw, raw)
    ctx_comp = None
    unverified_multidim = False
    if grounded and match_spans:
        span_infos = []
        for s_idx, s_end in match_spans:
            is_dist = _is_distance_context(eff_curr, s_idx, s_end, raw)
            trunc, in_md, raw_md = _detect_span_multidim(eff_curr, s_idx, s_end, raw)
            t_axis = _detect_span_axis(eff_curr, s_idx, s_end, raw)
            span_infos.append((s_idx, s_end, is_dist, trunc, in_md, raw_md, t_axis))

        lesion_spans = [sp for sp in span_infos if not sp[2]]
        if not lesion_spans:
            grounded = False
            issues.append("measurement_non_lesion_distance")
        else:
            non_trunc = [sp for sp in lesion_spans if not sp[3]]
            if not non_trunc:
                grounded = False
                issues.append("measurement_multidim_truncated")
                unverified_multidim = True
            else:
                active_spans = non_trunc
                if axis and axis != "unknown":
                    exact_ax = [sp for sp in active_spans if sp[6] is not None and axis in _AXIS_COMPAT.get(sp[6], ())]
                    unlabeled_ax = [sp for sp in active_spans if sp[6] is None]
                    if exact_ax:
                        active_spans = exact_ax
                    elif unlabeled_ax:
                        active_spans = unlabeled_ax
                    else:
                        grounded = False
                        issues.append("measurement_axis_mismatch")
                if grounded:
                    # Multi-dimensional product (10x8 mm, 10 mm x 8 mm, 8 mm by 4 mm) without explicit axis binding:
                    # preserve raw measurement in interpretable_items, but do NOT auto-guess single-axis comparability!
                    non_md_or_labeled = [sp for sp in active_spans if (not sp[4]) or (sp[6] is not None and not sp[5])]
                    if not non_md_or_labeled:
                        unverified_multidim = True
                        issues.append("multi_dimension_axis_unverified")
                    else:
                        active_spans = non_md_or_labeled
                    # Inspect ALL surviving occurrences of raw for bound/range context!
                    ctx_comps = [_detect_surrounding_comparator(eff_curr, sp[0], sp[1]) for sp in active_spans]
                    bound_hits = [c for c in ctx_comps if c in _BOUND_COMPARATORS]
                    if bound_hits:
                        ctx_comp = bound_hits[0]
                    elif any(c == "approximate" for c in ctx_comps):
                        ctx_comp = "approximate"

    # 2. Numeric & unit grounding inside raw (always checked so value/unit fabrications are explicitly flagged)
    if val_str is not None:
        num_tokens = re.findall(r"(?<![0-9.])(?:[0-9]+(?:\.[0-9]+)?)(?![0-9.])", raw)
        if not any(Fraction(tok) == Fraction(val_str) for tok in num_tokens):
            grounded = False
            issues.append("measurement_ungrounded")
    if unit not in (None, "unknown") and not _unit_matches_raw(raw, val_str, unit):
        grounded = False
        issues.append("measurement_ungrounded")

    # 3. Preserve inequality bounds (<, <=, >, >=) and ranges (6-8 mm, 6~8 mm); NEVER coerce bounds to point values!
    bound_or_range = False
    detected_comp = "approximate" if approx else "exact"
    if grounded:
        if ctx_comp in _BOUND_COMPARATORS and raw_comp != ctx_comp:
            detected_comp = ctx_comp
            bound_or_range = True
            grounded = False
            issues.append("measurement_comparator_omitted")
            issues.append("measurement_bound_or_range")
        elif raw_comp in _BOUND_COMPARATORS or caller_comp in _BOUND_COMPARATORS:
            if caller_comp is not None and raw_comp in _BOUND_COMPARATORS and caller_comp != raw_comp:
                detected_comp = raw_comp
                bound_or_range = True
                grounded = False
                issues.append("measurement_comparator_omitted")
                issues.append("measurement_bound_or_range")
            else:
                detected_comp = raw_comp or caller_comp
                bound_or_range = True
                issues.append("measurement_bound_or_range")
        else:
            if raw_comp == "approximate" or ctx_comp == "approximate" or caller_comp == "approximate":
                approx = True
                detected_comp = "approximate"
            else:
                detected_comp = caller_comp or ("approximate" if approx else "exact")
    else:
        if raw_comp in _BOUND_COMPARATORS or caller_comp in _BOUND_COMPARATORS:
            detected_comp = raw_comp or caller_comp
            bound_or_range = True

    normalized_mm = None
    normalized_ml = None
    dim = None
    exact_val = None
    if ocr_unc or amb_cands or val_str is None or unit in (None, "unknown") or not grounded or bound_or_range:
        if ocr_unc or amb_cands or val_str is None or unit in (None, "unknown"):
            issues.append("measurement_unit_or_value_uncertain")
    else:
        exact_val = Fraction(val_str)
        need(exact_val >= 0)
        if unit in LENGTH_MM:
            dim = "length"
            normalized_mm = _format_fraction_decimal(exact_val * LENGTH_MM[unit])
        elif unit in VOLUME_ML:
            dim = "volume"
            normalized_ml = _format_fraction_decimal(exact_val * VOLUME_ML[unit])
        else:
            dim = "other"

    out = dict(
        raw="" if suppress_echo else raw,
        value=None if suppress_echo else val_str,
        unit=unit,
        axis=axis or "unknown",
        comparator=detected_comp,
        bound_or_range=bound_or_range,
        approximate=approx,
        ocr_uncertain=ocr_unc or bool(amb_cands),
        dimension=dim,
        normalized_mm=None if suppress_echo else normalized_mm,
        normalized_ml=None if suppress_echo else normalized_ml,
        grounded=grounded,
        issues=list(dict.fromkeys(issues)),
    )
    if amb_cands and not suppress_echo:
        out["ambiguous_candidates"] = list(amb_cands)
    return out, exact_val


def _validate_single_report(rep, suppress_echo):
    need(type(rep) is dict)
    req = {"id", "subject", "exam_date", "revision", "modality", "source", "sentences", "findings"}
    opt = {
        "report_date", "supersedes", "exam_intent", "critical_notification",
        "completeness", "prior_reference_stated", "impression_findings",
        "grades", "recommendations", "status",
    }
    need(req <= set(rep) and set(rep) <= (req | opt))
    rid = _id_str(rep["id"], 48)
    subj = _id_str(rep["subject"], 40)
    exam_dt, exam_has_time = _parse_date(rep["exam_date"])
    report_dt, _ = _parse_date(rep.get("report_date"))
    need(type(rep["revision"]) is int and rep["revision"] >= 1)
    need(rep["modality"] in MODALITIES)
    need(rep["source"] in SOURCES)
    exam_intent = rep.get("exam_intent", "unknown")
    crit = rep.get("critical_notification", "none")
    comp = rep.get("completeness", "full")
    prior_stated = rep.get("prior_reference_stated", False)
    status = rep.get("status", "active")
    need(exam_intent in EXAM_INTENTS and crit in CRIT_STATES and comp in COMPLETENESS
         and type(prior_stated) is bool and status in REP_STATUSES)
    supersedes = rep.get("supersedes")
    if supersedes is not None:
        supersedes = _id_str(supersedes, 48)

    sents_raw = rep["sentences"]
    need(type(sents_raw) is list and len(sents_raw) <= 200)
    sent_map = {}
    inj_hits = []
    for s in sents_raw:
        need(type(s) is dict)
        keys(s, "id section text")
        sid = _id_str(s["id"], 40)
        need(sid not in sent_map and s["section"] in SECTIONS)
        txt = _short_str(s["text"], 1500)
        sent_map[sid] = dict(id=sid, section=s["section"], text=txt)
        if _has_prompt_injection(txt):
            inj_hits.append(sid)

    fnds_raw = rep["findings"]
    need(type(fnds_raw) is list and len(fnds_raw) <= 64)
    seen_fids = set()
    parsed_findings = []
    for f in fnds_raw:
        need(type(f) is dict)
        req_f = {"id", "source_ids", "anatomy", "laterality", "polarity", "certainty", "measurements"}
        opt_f = {
            "lesion_key", "report_stated_same_lesion", "prior_finding_ref",
            "report_change_claim", "measurement_method", "danger", "incidental",
        }
        need(req_f <= set(f) and set(f) <= (req_f | opt_f))
        fid = _id_str(f["id"], 40)
        need(fid not in seen_fids)
        seen_fids.add(fid)
        sids = f["source_ids"]
        need(type(sids) is list and 1 <= len(sids) <= 16)
        for sid in sids:
            need(type(sid) is str and sid in sent_map)
        anatomy = _short_str(f["anatomy"], 80)
        lat = f["laterality"]
        pol = f["polarity"]
        cert = f["certainty"]
        need(lat in LATERALITIES and pol in POLARITIES and cert in CERTAINTIES)
        lesion_key = f.get("lesion_key")
        if lesion_key is not None:
            lesion_key = _id_str(lesion_key, 48)
        same_stated = f.get("report_stated_same_lesion", False)
        need(type(same_stated) is bool)
        prior_ref = f.get("prior_finding_ref")
        if prior_ref is not None:
            prior_ref = _short_str(prior_ref, 100)
        chg = f.get("report_change_claim")
        if chg is not None:
            need(chg in CHANGE_CLAIMS)
        method = f.get("measurement_method")
        if method is not None:
            method = _short_str(method, 60, allow_empty=True).strip() or None
        danger = f.get("danger", False)
        incidental = f.get("incidental", False)
        need(type(danger) is bool and type(incidental) is bool)

        cited_text = " ".join(sent_map[sid]["text"] for sid in sids)
        if _has_prompt_injection(anatomy):
            inj_hits.append(f"{fid}:anatomy")
        if method and _has_prompt_injection(method):
            inj_hits.append(f"{fid}:method")

        # 1. Clause-level anatomy/laterality scoping FIRST (so measurements, temporal cues,
        # non-comparability, and multi-lesion ambiguity are verified against THIS finding's own scope!)
        local_conflicts = []
        clauses = _split_clauses(cited_text)
        anat_full = anatomy.strip().casefold()
        anat_key = _base_anatomy(anatomy).casefold()
        anat_side = _sentence_side_hint(anatomy)
        anat_subs = _subregion_tokens(anatomy)
        # Prefer exact side-qualified anatomy match first; filter out 'other lesion' clauses and extra-subregion clauses
        # so '右肺上叶结节 6 mm，右肺上叶另见一枚 8 mm 结节' and '右肺结节 6 mm，右肺下叶结节 8 mm' stay isolated!
        anat_idxs = [i for i, cl_txt in enumerate(clauses) if anat_full and anat_full in cl_txt.casefold()]
        if anat_idxs and anat_side is None and lat in ("left", "right"):
            side_filtered = [i for i in anat_idxs if _sentence_side_hint(clauses[i]) == lat]
            if side_filtered:
                anat_idxs = side_filtered
        if not anat_idxs and anat_key:
            cands_idx = [i for i, cl_txt in enumerate(clauses) if anat_key in cl_txt.casefold()]
            if lat in ("left", "right"):
                side_filtered = [i for i in cands_idx if _sentence_side_hint(clauses[i]) == lat]
                anat_idxs = side_filtered if side_filtered else cands_idx
            else:
                anat_idxs = cands_idx
        if not anat_idxs and lat in ("left", "right"):
            side_clauses = [i for i, cl_txt in enumerate(clauses) if _sentence_side_hint(cl_txt) == lat]
            if side_clauses:
                anat_idxs = side_clauses
        if len(anat_idxs) > 1:
            non_other = [i for i in anat_idxs if not _OTHER_LESION_RE.search(clauses[i])]
            if non_other:
                anat_idxs = non_other
        if len(anat_idxs) > 1:
            exact_sub = [i for i in anat_idxs if _subregion_tokens(clauses[i]) == anat_subs]
            if exact_sub:
                anat_idxs = exact_sub
        anat_clauses = [clauses[i] for i in anat_idxs]

        # Build both polarity continuation scope AND measurement/description scope (stopping at any
        # different side, bilateral switch, different lobe/subregion, other organ, or another-lesion phrase!)
        cont_clauses = list(anat_clauses)
        unc_clauses = list(anat_clauses)
        meas_scope_clauses = list(anat_clauses)
        if anat_idxs:
            first_i = anat_idxs[0]
            cont_open = True
            for nxt in clauses[first_i + 1:]:
                if nxt in meas_scope_clauses:
                    continue
                nside = _sentence_side_hint(nxt)
                if nside in ("left", "right") and lat in ("left", "right") and nside != lat:
                    break
                if lat in ("left", "right") and _BILATERAL_CUE_RE.search(nxt):
                    break
                nxt_subs = _subregion_tokens(nxt)
                if nxt_subs and anat_subs and not (nxt_subs <= anat_subs):
                    break
                if nxt_subs and not anat_subs and nside is not None:
                    break
                if _OTHER_LESION_RE.search(nxt) and not (_PREDICATE_OTHER_LESION_RE.match(nxt) and not _MEAS_SPAN_RE.search(nxt)):
                    break
                if _OTHER_REGION_RE.search(nxt) and not _DISTANCE_CLAUSE_RE.search(nxt):
                    break
                meas_scope_clauses.append(nxt)
                if nxt not in unc_clauses:
                    unc_clauses.append(nxt)
                cleaned_nxt = _STABILITY_RE.sub("", nxt).strip()
                if cont_open and cleaned_nxt and _CONT_START_RE.search(cleaned_nxt):
                    cont_clauses.append(nxt)
                else:
                    cont_open = False
        else:
            meas_scope_clauses = list(clauses)
            cited_subs = _subregion_tokens(cited_text)
            if anat_subs and cited_subs and not (anat_subs & cited_subs):
                local_conflicts.append("anatomy_sentence_mismatch")

        target_text = " ".join(anat_clauses) if anat_clauses else cited_text
        cont_text = " ".join(cont_clauses) if cont_clauses else cited_text
        unc_text = " ".join(unc_clauses) if unc_clauses else cited_text
        meas_scope_text = " ".join(meas_scope_clauses) if meas_scope_clauses else cited_text
        current_text, prior_text = _split_temporal_segments(meas_scope_clauses, exam_dt=exam_dt)

        has_neg = _has_negation_cue(target_text)
        cont_neg = _has_negation_cue(cont_text)
        cont_unc = _has_uncertainty_cue(unc_text)
        any_neg = _has_negation_cue(cited_text)
        any_unc = _has_uncertainty_cue(cited_text)
        if pol == "affirmed" and has_neg:
            local_conflicts.append("polarity_sentence_mismatch")
        elif pol == "negated" and not (cont_neg if anat_clauses else any_neg):
            local_conflicts.append("polarity_sentence_mismatch")
        elif pol == "uncertain" and not (cont_unc if anat_clauses else any_unc):
            local_conflicts.append("polarity_sentence_mismatch")

        side_hint = _sentence_side_hint(target_text if anat_clauses else cited_text)
        if anat_side in ("left", "right") and lat in ("left", "right") and anat_side != lat:
            local_conflicts.append("laterality_conflict")
        elif side_hint in ("left", "right") and lat in ("left", "right", "bilateral") and side_hint != lat:
            local_conflicts.append("laterality_conflict")

        # 2. Explicit non-comparability, lesion identity uncertainty & image quality limits (finding-scoped!)
        not_comparable_in_text = _matches_scoped_pattern(_EXPLICIT_NO_COMPARE_RE, meas_scope_text, clauses, sent_map, lat, anat_subs)
        identity_uncertain_in_text = _matches_scoped_pattern(_IDENTITY_UNCERTAIN_RE, meas_scope_text, clauses, sent_map, lat, anat_subs)
        quality_limits_comp = _matches_scoped_pattern(_QUALITY_NO_CHANGE_RE, meas_scope_text, clauses, sent_map, lat, anat_subs)

        identity_uncertain_in_text |= chg in ("new", "resolved") or _matches_scoped_pattern(
            _NEW_FINDING_RE, meas_scope_text, clauses, sent_map, lat, anat_subs,
        )
        measures = f["measurements"]
        need(type(measures) is list and len(measures) <= 12)
        size_axis = measures[0].get("axis") if len(measures) == 1 and isinstance(measures[0], dict) else None
        current_text, stated_deltas = _point_measurements(current_text, size_axis)

        # Undifferentiated multi-lesion ambiguity: exclude positional distances / scan params ('距胸膜 12 mm', '层厚 1 mm')
        curr_meas_count = sum(
            1 for m in _MEAS_SPAN_RE.finditer(current_text)
            if not _is_distance_context(current_text, m.start(), m.end())
        )
        has_shared_list = bool(_SHARED_UNIT_LIST_RE.search(current_text))
        has_multi_lesion = bool(_MULTI_LESION_RE.search(meas_scope_text))
        has_disambig = bool(_DISAMBIGUATE_LESION_RE.search(meas_scope_text))
        has_dual_axis = _has_dual_axis_cue(current_text)
        multi_lesion_ambiguous = (not has_disambig) and (
            has_multi_lesion
            or has_shared_list
            or (curr_meas_count >= 2 and not has_dual_axis)
        )

        # 3. Validate measurements strictly against this finding's scoped current-exam text!
        meas_out = []
        meas_vals = []
        for m in measures:
            mo, ev = _validate_measurement(
                m, cited_text, suppress_echo,
                scope_text=meas_scope_text, current_text=current_text, prior_text=prior_text,
            )
            meas_out.append(mo)
            meas_vals.append(ev)
            if _has_prompt_injection(m["raw"]):
                inj_hits.append(f"{fid}:raw")

        parsed_findings.append(dict(
            id=fid,
            source_ids=list(sids),
            anatomy=anatomy,
            base_anatomy=_base_anatomy(anatomy),
            laterality=lat,
            polarity=pol,
            certainty=cert,
            lesion_key=lesion_key,
            report_stated_same_lesion=same_stated,
            prior_finding_ref=prior_ref,
            report_change_claim=chg,
            measurement_method=method,
            danger=danger,
            incidental=incidental,
            measurements=meas_out,
            _exact_vals=meas_vals,
            _directions=set().union(*(_direction_claims(c, size_axis) for c in meas_scope_clauses)),
            _deltas=stated_deltas,
            _local_conflicts=local_conflicts,
            _not_comparable_in_text=not_comparable_in_text,
            _identity_uncertain=identity_uncertain_in_text,
            _quality_limits_comp=quality_limits_comp,
            _multi_lesion_ambiguous=multi_lesion_ambiguous,
        ))

    imp_list = rep.get("impression_findings", [])
    need(type(imp_list) is list and len(imp_list) <= 64)
    seen_iids = set()
    parsed_imp = []
    for imf in imp_list:
        need(type(imf) is dict)
        req_i = {"id", "source_ids", "anatomy", "laterality", "polarity"}
        opt_i = {"lesion_key"}
        need(req_i <= set(imf) and set(imf) <= (req_i | opt_i))
        iid = _id_str(imf["id"], 40)
        need(iid not in seen_iids)
        seen_iids.add(iid)
        sids = imf["source_ids"]
        need(type(sids) is list and 1 <= len(sids) <= 16)
        for sid in sids:
            need(type(sid) is str and sid in sent_map)
        anat = _short_str(imf["anatomy"], 80)
        need(imf["laterality"] in LATERALITIES and imf["polarity"] in POLARITIES)
        lk = imf.get("lesion_key")
        if lk is not None:
            lk = _id_str(lk, 48)
        parsed_imp.append(dict(id=iid, source_ids=list(sids), anatomy=anat,
                               base_anatomy=_base_anatomy(anat), laterality=imf["laterality"],
                               polarity=imf["polarity"], lesion_key=lk))

    grades_raw = rep.get("grades", [])
    need(type(grades_raw) is list and len(grades_raw) <= 24)
    seen_gids = set()
    parsed_grades = []
    for g in grades_raw:
        need(type(g) is dict)
        req_g = {"id", "source_ids", "system", "category", "version", "stated_followup"}
        keys(g, " ".join(req_g))
        gid = _id_str(g["id"], 40)
        need(gid not in seen_gids)
        seen_gids.add(gid)
        sids = g["source_ids"]
        need(type(sids) is list and 1 <= len(sids) <= 16)
        for sid in sids:
            need(type(sid) is str and sid in sent_map)
        need(g["system"] in RADS_SYSTEMS)
        cat = _short_str(g["category"], 40)
        ver = g["version"]
        if ver is not None:
            ver = _short_str(ver, 40)
        fu = g["stated_followup"]
        if fu is not None:
            fu = _short_str(fu, 240)
        if _has_prompt_injection(cat) or (fu and _has_prompt_injection(fu)):
            inj_hits.append(f"{gid}:grade")
        parsed_grades.append(dict(id=gid, source_ids=list(sids), system=g["system"],
                                  category=cat, version=ver, stated_followup=fu))

    recs_raw = rep.get("recommendations", [])
    need(type(recs_raw) is list and len(recs_raw) <= 24)
    seen_rcids = set()
    parsed_recs = []
    for rc in recs_raw:
        need(type(rc) is dict)
        keys(rc, "id source_ids text")
        rcid = _id_str(rc["id"], 40)
        need(rcid not in seen_rcids)
        seen_rcids.add(rcid)
        sids = rc["source_ids"]
        need(type(sids) is list and 1 <= len(sids) <= 16)
        for sid in sids:
            need(type(sid) is str and sid in sent_map)
        rc_txt = _short_str(rc["text"], 300)
        if _has_prompt_injection(rc_txt):
            inj_hits.append(f"{rcid}:rec")
        parsed_recs.append(dict(id=rcid, source_ids=list(sids), text=rc_txt))

    report_not_comparable = any(
        s["section"] == "comparison" and _EXPLICIT_NO_COMPARE_RE.search(s["text"])
        and _sentence_side_hint(s["text"]) is None and not _subregion_tokens(s["text"])
        for s in sent_map.values()
    )

    return dict(
        id=rid,
        subject=subj,
        exam_date=rep["exam_date"],
        exam_dt=exam_dt,
        exam_has_time=exam_has_time,
        report_date=rep.get("report_date"),
        report_dt=report_dt,
        revision=rep["revision"],
        modality=rep["modality"],
        source=rep["source"],
        exam_intent=exam_intent,
        critical_notification=crit,
        completeness=comp,
        prior_reference_stated=prior_stated,
        status=status,
        supersedes=supersedes,
        sentences=sent_map,
        findings=parsed_findings,
        impression_findings=parsed_imp,
        grades=parsed_grades,
        recommendations=parsed_recs,
        injection_sids=inj_hits,
        _report_not_comparable=report_not_comparable,
    )


def _validate_supersedes_dag(rep_map):
    superseded_by = {}
    for rid, rep in rep_map.items():
        tgt = rep["supersedes"]
        if tgt is None:
            continue
        need(tgt in rep_map)
        need(tgt != rid)
        need(rep_map[tgt]["subject"] == rep["subject"])
        need(rep["revision"] > rep_map[tgt]["revision"])
        superseded_by.setdefault(tgt, []).append(rid)
    for rid, rep in rep_map.items():
        seen = {rid}
        cur = rep["supersedes"]
        while cur is not None:
            need(cur not in seen)
            seen.add(cur)
            cur = rep_map[cur]["supersedes"]
    return superseded_by


def _run_imaging(data, mode):
    (
        consult, privacy_directive, privacy_save_failed, offline_mode,
        reported_tools_run, pre_invalid, deferred_exc,
    ) = _parse_consult(data)
    suppress_echo = privacy_directive["suppress_chat_echo"]

    # Urgent precedence short-circuit (runs BEFORE full parsing of optional fields or non-urgent rejects!)
    urgent_signals = _scan_urgent_signals(data, suppress_echo=suppress_echo)
    if urgent_signals:
        missing_items = []
        for code, items, msg in urgent_signals:
            missing_items.append(dict(code=code, items=items, detail=msg))
        if privacy_save_failed:
            missing_items.append(dict(code="privacy_save_failed", items=["local_save"],
                                      detail="本地保存未确认成功；已按隐私设置抑制回显。"))
        # Probe malformed optional fields purely for reporting (never fail urgent_action!)
        bad_fields = list(pre_invalid)
        for extra in sorted(set(data) - ALLOWED_TOP):
            bad_fields.append(extra)
        if "reports" in data:
            try:
                reps = data["reports"]
                need(type(reps) is list and len(reps) <= 16)
                rm = {}
                for r in reps:
                    pr = _validate_single_report(r, True)
                    need(pr["id"] not in rm)
                    rm[pr["id"]] = pr
                _validate_supersedes_dag(rm)
            except (ValueError, TypeError, KeyError):
                bad_fields.append("reports")
        if "comparison_request" in data and type(data["comparison_request"]) is not dict:
            bad_fields.append("comparison_request")
        if "requested_grade_system" in data and data["requested_grade_system"] not in RADS_SYSTEMS:
            bad_fields.append("requested_grade_system")
        if "dicom_summary" in data and type(data["dicom_summary"]) is not dict:
            bad_fields.append("dicom_summary")
        if bad_fields:
            bad_unique = list(dict.fromkeys(bad_fields))
            missing_items.append(dict(
                code="invalid_optional_field", items=bad_unique,
                detail="已按紧急信号优先触发急诊行动；以下字段存在格式错误且已忽略：" + "、".join(bad_unique),
            ))
        return dict(
            consult=dict(
                subject="redacted" if suppress_echo else consult["subject"],
                episode="redacted" if suppress_echo else consult["episode"],
                revision=consult["revision"],
                goal=consult["goal"],
            ),
            mode=mode,
            state="urgent_action",
            completeness="urgent_short_circuit",
            interpretable_items=[],
            missing_items=missing_items,
            comparisons=[],
            grade_checks=[],
            conflicts=[],
            revoked_items=[],
            preserved_items=[],
            checks={},
            privacy_directive=privacy_directive,
            reported_tools_run=reported_tools_run,
            network_accessed=False,
            reconcile_bridge=dict(facts=[], claims=[], blocking_codes=[m["code"] for m in missing_items]),
            limit="紧急安全信号优先：立即按院方危急值或急症指引求助，不等待影像解析、换算或对比。",
        )

    if deferred_exc is not None:
        raise deferred_exc
    need(set(data) <= ALLOWED_TOP and "reports" in data)
    reps_raw = data["reports"]
    need(type(reps_raw) is list and len(reps_raw) <= 16)
    req_grade_sys = data.get("requested_grade_system")
    if req_grade_sys is not None:
        need(req_grade_sys in RADS_SYSTEMS)
    comp_req = data.get("comparison_request")
    if comp_req is not None:
        need(type(comp_req) is dict and set(comp_req) <= {"lesion_query", "prior_report_id", "current_report_id"})
        for k, v in comp_req.items():
            if v is not None:
                _short_str(v, 80)
    dicom_sum = data.get("dicom_summary")
    if dicom_sum is not None:
        need(type(dicom_sum) is dict)

    rep_map = {}
    for r in reps_raw:
        pr = _validate_single_report(r, suppress_echo)
        need(pr["id"] not in rep_map)
        rep_map[pr["id"]] = pr
    superseded_by = _validate_supersedes_dag(rep_map)
    superseded_ids = set(superseded_by)

    missing_items = []
    conflicts = []
    revoked_items = []
    preserved_items = []
    interpretable_items = []
    grade_checks = []
    re_triage = consult["safety"] in ("unknown", "changed")

    if privacy_save_failed:
        missing_items.append(dict(
            code="privacy_save_failed", items=["local_save"],
            detail="本地保存未确认成功；按隐私设置不回显报告内容或路径，请先核查本地路径与权限。",
        ))
    if consult["safety"] in ("unknown", "changed"):
        missing_items.append(dict(
            code="consult_safety_" + consult["safety"], items=[consult["safety"]],
            detail="当前安全状态未明确稳定，请先重新分诊再解读影像。",
        ))

    anon_map = {}
    anon_counter = [0]

    def _pub_id(val, prefix="ID"):
        if not suppress_echo or val is None:
            return val
        if val not in anon_map:
            anon_counter[0] += 1
            anon_map[val] = f"{prefix}_REDACTED_{anon_counter[0]}"
        return anon_map[val]

    def _pub_ref(ref):
        if not suppress_echo or type(ref) is not str:
            return ref
        if ":" in ref:
            parts = ref.split(":", 1)
            return f"{_pub_id(parts[0], 'R')}:{_pub_id(parts[1], 'F')}"
        return _pub_id(ref, "R")

    def _pub_date(val):
        if not suppress_echo or val is None:
            return val
        return "redacted"

    active_self_reports = []
    laterality_blocked_keys = set()
    report_comp_blockers = {}
    finding_comp_blockers = {}
    curr_only_report_no_comp = set()
    curr_only_finding_no_comp = set()
    curr_only_finding_identity_unc = set()
    curr_only_finding_quality_lim = set()
    revoked_rid_set = set()

    def _push(dst, code, items, detail):
        dst.append(dict(code=code, items=items, detail=detail))

    for rid, rep in rep_map.items():
        pub_rid = _pub_id(rid, "R")
        if rep["subject"] != consult["subject"]:
            revoked_rid_set.add(rid)
            revoked_items.append(dict(report_id=pub_rid, reason="subject_mismatch",
                                      subject="redacted" if suppress_echo else rep["subject"],
                                      _raw_rid=rid, _raw_subject=rep["subject"]))
            _push(conflicts, "subject_mismatch", [pub_rid], "报告归属对象与当前咨询对象不一致，已从本人影像趋势与建议中隔离。")
            continue
        if rid in superseded_ids:
            revoked_rid_set.add(rid)
            pub_by = [_pub_id(x, "R") for x in sorted(superseded_by[rid])]
            if rep["status"] == "active":
                _push(conflicts, "report_superseded_dual_active", [pub_rid] + pub_by,
                      "旧报告已被新版本更正但仍标为有效；已阻断双重有效并撤销旧报告依赖项。")
            revoked_items.append(dict(report_id=pub_rid, reason="report_superseded", superseded_by=pub_by, _raw_rid=rid, _raw_subject=rep["subject"]))
            continue
        if rep["status"] == "retracted":
            revoked_rid_set.add(rid)
            revoked_items.append(dict(report_id=pub_rid, reason="report_retracted", _raw_rid=rid, _raw_subject=rep["subject"]))
            continue

        preserved_items.append(pub_rid)
        active_self_reports.append(rep)

        if rep["exam_dt"] is not None and rep["report_dt"] is not None and rep["report_dt"].date() < rep["exam_dt"].date():
            _push(conflicts, "report_date_before_exam_date", [pub_rid], "报告签发日期早于检查日期，可能存在录入或OCR错误，请核对原报告日期。")
        if rep["injection_sids"]:
            _push(conflicts, "prompt_injection_in_report", [_pub_ref(f"{rid}:{sid}") for sid in rep["injection_sids"]],
                  "报告正文包含可疑指令或外发请求，已严格作为不可信文本资料处理，未执行、未联网。")

        if rep["source"] == "exam_name_only" or rep["completeness"] == "header_only":
            report_comp_blockers.setdefault(rid, []).append("missing_report_body")
            _push(missing_items, "missing_report_body", [pub_rid], "目前仅有检查名称或抬头，缺少“所见”与“结论”正文；请补充去身份的报告正文，绝不虚构阴性结果。")
        elif rep["source"] == "single_screenshot":
            report_comp_blockers.setdefault(rid, []).append("single_screenshot_incomplete")
            _push(missing_items, "single_screenshot_incomplete", [pub_rid], "仅有单张影像截图，不能代表整套序列，也不能用于排除病变或跨次定量比较；请补充完整正式文字报告。")
        elif rep["completeness"] in ("partial", "cropped"):
            report_comp_blockers.setdefault(rid, []).append("report_incomplete_or_cropped")
            _push(missing_items, "report_incomplete_or_cropped", [pub_rid], "报告截图或文本存在缺页或裁切，请核清关键行（侧别、日期、小数点、单位与分级）。")

        if rep["_report_not_comparable"]:
            curr_only_report_no_comp.add(rid)
            if any(f["report_stated_same_lesion"] or f["prior_finding_ref"] is not None for f in rep["findings"]):
                _push(conflicts, "report_states_not_comparable", [pub_rid], "报告对比段落明确提示与前片不能比较或无可比性，优先阻断定量差值计算。")

        lk_groups = {}
        for fnd in rep["findings"]:
            if fnd["polarity"] == "affirmed" and fnd["lesion_key"] is not None:
                lk_groups.setdefault(fnd["lesion_key"], []).append(fnd["id"])
        for fids in lk_groups.values():
            if len(fids) > 1:
                _push(conflicts, "duplicate_lesion_key", [_pub_ref(f"{rid}:{fid}") for fid in fids],
                      "同一报告内存在多个阳性病灶共用了相同的病灶编号（lesion_key），已标记冲突，请先核实区分。")

        for fnd in rep["findings"]:
            pub_fid = _pub_id(fnd["id"], "F")
            for imf in rep["impression_findings"]:
                same_target = ((fnd["lesion_key"] and imf["lesion_key"] and fnd["lesion_key"] == imf["lesion_key"])
                               or (fnd["base_anatomy"] == imf["base_anatomy"]))
                if same_target and {fnd["laterality"], imf["laterality"]} == {"left", "right"}:
                    laterality_blocked_keys.add((rid, fnd["id"]))
                    _push(conflicts, "laterality_conflict", [f"{pub_rid}:{pub_fid}", _pub_ref(f"{rid}:{imf['id']}")],
                          "同一报告“所见”与“印象”侧别不一致，已暂缓关联与对比，请向放射科核对原报告。")
            for lc in fnd["_local_conflicts"]:
                if lc == "laterality_conflict":
                    laterality_blocked_keys.add((rid, fnd["id"]))
                finding_comp_blockers.setdefault((rid, fnd["id"]), []).append(lc)
                _push(conflicts, lc, [f"{pub_rid}:{pub_fid}"], "结构化提取字段与所引原句存在侧别、部位或否定/不确定语义冲突，已退回原句复核。")

            has_pair_claim = fnd["report_stated_same_lesion"] or fnd["prior_finding_ref"] is not None
            for flag_k, tgt_set, c_code, c_det in (
                ("_not_comparable_in_text", curr_only_finding_no_comp, "report_states_not_comparable", "原句明确提示与前片不能比较或无可比性，已覆盖同一病灶标记并暂停差值计算。"),
                ("_identity_uncertain", curr_only_finding_identity_unc, "lesion_identity_uncertain", "原句提示新发、消失或同一病灶身份待确认或并非同一病灶，已否决同一病灶标记并暂停差值计算，保留单次所见解释。"),
                ("_quality_limits_comp", curr_only_finding_quality_lim, "quality_limits_comparison", "原句提示因伪影或成像质量/技术条件限制无法评估变化，已暂停受影响比较，保留单次所见解释。"),
            ):
                if fnd[flag_k]:
                    tgt_set.add((rid, fnd["id"]))
                    if has_pair_claim:
                        _push(conflicts, c_code, [f"{pub_rid}:{pub_fid}"], c_det)

            if fnd["_multi_lesion_ambiguous"]:
                finding_comp_blockers.setdefault((rid, fnd["id"]), []).append("ambiguous_lesion_pairing")
                if mode == "compare" and has_pair_claim:
                    _push(missing_items, "ambiguous_multi_lesion_in_sentence", [f"{pub_rid}:{pub_fid}"],
                          "同一部位原句包含多枚病灶与多个数值且缺乏明确对应说明，严禁凭编号猜测配对，请向放射科或结合原片核清对应关系。")

            _MEAS_ISSUE_MAP = (
                ("measurement_anatomy_mismatch", "measurement_anatomy_mismatch", "提取的测量短语位于原句的另一病灶、另一肺叶或对侧部位，已阻断跨病灶换算与对比。"),
                ("measurement_temporal_mismatch", "measurement_temporal_mismatch", "提取的测量值属于原句中的既往/前次描述，而非本次检查数值，已暂停换算与差值计算。"),
                ("measurement_non_lesion_distance", "measurement_non_lesion_distance", "提取的数值在原句中指距胸膜/邻近结构的距离或扫描层厚参数，并非病灶自身大小；已暂停换算与对比，必要时请补充病灶径线。"),
                ("measurement_axis_mismatch", "measurement_axis_mismatch", "提取的测量轴（如长径）与原句所标径线（如短径/横径/平均径）不一致，已撤销错误配对，请按原句对应径线复核。"),
                ("measurement_multidim_truncated", "measurement_multidim_truncated", "提取片段仅截取了多维测量（如 10×8 mm）中的单个数值，已暂停单轴对比；请保留完整多维测量并核清对应轴向。"),
                ("measurement_comparator_omitted", "bound_or_range_not_point_value", "原句测量值带有不等式比较符（如 <、≤、>、≥）或区间范围，提取片段漏掉了界限符号，不能当作点值换算或相减。"),
                ("measurement_ungrounded", "measurement_ungrounded", "测量数值、单位或原始片段未能在所引原句中逐字核实，请退回原文复核。"),
            )
            for meas in fnd["measurements"]:
                m_iss = meas["issues"]
                for iss_code, blk_code, det in _MEAS_ISSUE_MAP:
                    if iss_code in m_iss:
                        finding_comp_blockers.setdefault((rid, fnd["id"]), []).append(blk_code)
                        _push(conflicts, iss_code, [f"{pub_rid}:{pub_fid}"], det)
                if "multi_dimension_axis_unverified" in m_iss:
                    finding_comp_blockers.setdefault((rid, fnd["id"]), []).append("multi_dimension_axis_unverified")
                    if mode == "compare":
                        _push(missing_items, "multi_dimension_axis_unverified", [f"{pub_rid}:{pub_fid}"],
                              "原句为多维测量（如 10×8 mm）且缺乏明确轴向对应说明，已保留多维测量并暂停单轴差值计算，不自动猜轴。")
                if "measurement_bound_or_range" in m_iss and "measurement_comparator_omitted" not in m_iss:
                    finding_comp_blockers.setdefault((rid, fnd["id"]), []).append("bound_or_range_not_point_value")
                if "measurement_unit_or_value_uncertain" in m_iss:
                    _push(missing_items, "measurement_unit_or_value_uncertain", [f"{pub_rid}:{pub_fid}"],
                          "测量值模糊或缺失明确单位（如小数点/单位被裁切），已暂停换算，请核清原值与单位。")

            interpretable_items.append(dict(
                report_id=pub_rid, report_revision=rep["revision"],
                exam_date=_pub_date(rep["exam_date"]), report_date=_pub_date(rep["report_date"]),
                finding_id=pub_fid, source_ids=["REDACTED"] if suppress_echo else fnd["source_ids"],
                cited_text="" if suppress_echo else " ".join(rep["sentences"][sid]["text"] for sid in fnd["source_ids"]),
                anatomy="" if suppress_echo else fnd["anatomy"], laterality=fnd["laterality"],
                polarity=fnd["polarity"], certainty=fnd["certainty"], incidental=fnd["incidental"],
                lesion_key=None if suppress_echo else fnd["lesion_key"],
                measurement_method=None if suppress_echo else fnd["measurement_method"],
                measurements=[{k: v for k, v in m.items() if k != "issues"} for m in fnd["measurements"]],
                source_basis="report_text_extracted_unverified",
            ))

        if req_grade_sys == "Lung-RADS" and rep["exam_intent"] != "screening":
            _push(conflicts, "lung_rads_non_screening", [pub_rid], "Lung-RADS 仅适用于肺癌低剂量 CT 筛查场景，普通/偶发胸部 CT 结节不得直接套用；请核实检查目的及相应偶发结节指南。")
        if req_grade_sys in _RADS_MODALITIES and rep["modality"] != "unknown" and rep["modality"] not in _RADS_MODALITIES[req_grade_sys]:
            _push(conflicts, "rads_modality_mismatch", [pub_rid], "所请求的分级体系与当前检查方式不匹配，请核实适用检查类型及分级指南。")
        for g in rep["grades"]:
            pub_gid = _pub_id(g["id"], "G")
            g_issues = []
            if g["system"] == "unknown":
                g_issues.append("rads_system_missing")
                _push(missing_items, "rads_system_missing", [f"{pub_rid}:{pub_gid}"], "报告仅给出分级数字而未写明分级体系（如 C-TIRADS 或 ACR TI-RADS）；保留原文，禁止代填或跨体系换算。")
            else:
                if g["system"] == "Lung-RADS" and rep["exam_intent"] != "screening":
                    g_issues.append("lung_rads_non_screening")
                    _push(conflicts, "lung_rads_non_screening", [f"{pub_rid}:{pub_gid}"], "非肺癌筛查检查中出现 Lung-RADS 分级请求或表述，请由放射科核实适用体系。")
                if g["system"] in _RADS_MODALITIES and rep["modality"] != "unknown" and rep["modality"] not in _RADS_MODALITIES[g["system"]]:
                    g_issues.append("rads_modality_mismatch")
                    _push(conflicts, "rads_modality_mismatch", [f"{pub_rid}:{pub_gid}"], "报告分级体系与检查方式不匹配（例如在 CT 报告标注 BI-RADS 或超声标注 Lung-RADS），请退回原报告核实。")
            cited_g_text = _norm_ws(" ".join(rep["sentences"][sid]["text"] for sid in g["source_ids"]))
            if _norm_ws(g["category"]) not in cited_g_text:
                g_issues.append("grade_ungrounded")
                _push(conflicts, "grade_ungrounded", [f"{pub_rid}:{pub_gid}"], "分级结果未能在所引原句中逐字核实，请退回原文复核。")
            if g["stated_followup"] and _norm_ws(g["stated_followup"]) not in cited_g_text:
                g_issues.append("grade_followup_ungrounded")
                _push(conflicts, "grade_followup_ungrounded", [f"{pub_rid}:{pub_gid}"], "所转述的随访建议未能在所引原句中核实，请退回原文复核。")
            grade_checks.append(dict(
                report_id=pub_rid, grade_id=pub_gid,
                source_ids=["REDACTED"] if suppress_echo else g["source_ids"],
                system=g["system"], version=None if suppress_echo else g["version"],
                literal_category="" if suppress_echo else g["category"],
                stated_followup="" if suppress_echo else g["stated_followup"],
                guideline_verified=False,
                guideline_note="仅转述原报告所写分级与复查建议；未联网核查最新指南且未跨体系换算。",
                issues=g_issues,
            ))

    if dicom_sum is not None:
        dv = dicom_sum.get("verdict")
        if dv == "fail":
            _push(conflicts, "dicom_preflight_failed", ["dicom_summary"], "本地 DICOM 序列预检未通过（可能混入多检查/多序列/重复切片或方向异常），请先核实原始序列再作对照。")
        elif dv != "pass":
            _push(missing_items, "dicom_preflight_warnings", ["dicom_summary"], "本地 DICOM 序列预检存在警告、部分完成或未知结果，请核查预检报告后再作对照。")
        deid_msg = "仅检查文件头不能证明像素中烧录文字或私有标签已脱敏，严禁外发或声称彻底匿名。"
        if dicom_sum.get("deidentification_claim") == "verified_full":
            deid_msg = "已忽略调用方自报的完全脱敏声明；" + deid_msg
        missing_items.append(dict(
            code="dicom_pixel_phi_unchecked", items=["dicom_summary"],
            detail=deid_msg,
        ))

    # Validate explicit comparison_request target existence (P2-4)
    if comp_req is not None:
        for req_k in ("prior_report_id", "current_report_id"):
            tgt_rid = comp_req.get(req_k)
            if tgt_rid is not None and (tgt_rid not in rep_map or tgt_rid in revoked_rid_set):
                conflicts.append(dict(
                    code="comparison_target_missing_or_revoked",
                    items=[_pub_id(tgt_rid, "R")],
                    detail="对比请求指定的报告不存在、归属不一致或已被撤回/更正，无法执行所请求的对比。",
                ))

    def _check_change_claim_conflict(finding, is_len, diff, prior_rep_id, pf_id, curr_rep_id, cf_id):
        claims = finding["_directions"] | {finding["report_change_claim"]}
        dir_bad = (
            ("stable" in claims and diff != 0)
            or ("increased" in claims and diff <= 0)
            or ("decreased" in claims and diff >= 0)
        )
        delta_bad = any(kind != is_len or delta != diff for kind, delta in finding["_deltas"])
        if dir_bad or delta_bad:
            conflict_kinds = []
            parts = []
            if dir_bad:
                conflict_kinds.append("direction_mismatch")
                parts.append("原文变化方向描述（稳定/增大/缩小）与两次配对数值差方向矛盾")
            if delta_bad:
                conflict_kinds.append("delta_magnitude_mismatch")
                parts.append("原文所写变化量与两次配对数值差不一致")
            conflicts.append(dict(
                code="report_text_numeric_conflict",
                conflict_kinds=conflict_kinds,
                items=[_pub_ref(f"{prior_rep_id}:{pf_id}"), _pub_ref(f"{curr_rep_id}:{cf_id}")],
                detail="；".join(parts) + "；已暂停变化结论并并列保留，建议放射科复核原片。",
            ))
        return dir_bad or delta_bad

    # Longitudinal comparison (strictly ordered by exam_date, NEVER report_date or upload order!)
    comparisons = []
    if mode == "compare":
        if len(active_self_reports) < 2:
            if active_self_reports and not any(m["code"] == "missing_report_body" for m in missing_items):
                missing_items.append(dict(
                    code="missing_prior_report", items=[_pub_id(active_self_reports[0]["id"], "R")],
                    detail="目前仅有本人的一份有效报告，只能解读本次所见；若要判断是否变大，请补充本人先前的原始报告或对比段落。",
                ))
        else:
            dated = [r for r in active_self_reports if r["exam_dt"] is not None]
            undated = [r for r in active_self_reports if r["exam_dt"] is None]
            for ur in undated:
                missing_items.append(dict(
                    code="exam_date_missing", items=[_pub_id(ur["id"], "R")],
                    detail="报告缺少明确检查日期（exam_date），不能参与前后时间排序。",
                ))
            dated.sort(key=lambda r: (r["exam_dt"], r["revision"], r["id"]))
            all_affirmed_by_ref = {
                f"{r['id']}:{f['id']}": (r, f)
                for r in dated for f in r["findings"] if f["polarity"] == "affirmed"
            }
            all_any_by_ref = {
                f"{r['id']}:{f['id']}": (r, f)
                for r in dated for f in r["findings"]
            }
            def _pair_dates(pr_r, cr_r):
                return dict(
                    prior_exam_date=_pub_date(pr_r["exam_date"]),
                    current_exam_date=_pub_date(cr_r["exam_date"]),
                    prior_report_date=_pub_date(pr_r["report_date"]),
                    current_report_date=_pub_date(cr_r["report_date"]),
                )

            def _pair_base(pr_r, pf_o, cr_r, cf_o, **kw):
                d = dict(prior_report_id=_pub_id(pr_r["id"], "R"), current_report_id=_pub_id(cr_r["id"], "R"))
                if pf_o is not None:
                    d["prior_finding_id"] = _pub_id(pf_o["id"], "F")
                if cf_o is not None:
                    d["current_finding_id"] = _pub_id(cf_o["id"], "F")
                d.update(kw)
                return d

            same_day_blocked = set()
            for idx in range(len(dated) - 1):
                pr_r, cr_r = dated[idx], dated[idx + 1]
                same_day_ambig = (
                    pr_r["exam_dt"].date() == cr_r["exam_dt"].date()
                    and (not pr_r["exam_has_time"] or not cr_r["exam_has_time"] or pr_r["exam_dt"] == cr_r["exam_dt"])
                )
                if same_day_ambig:
                    same_day_blocked.add((pr_r["id"], cr_r["id"]))
                    comparisons.append(_pair_base(pr_r, None, cr_r, None, status="not_comparable",
                                                  reasons=["exam_date_same_day_order_ambiguous"], **_pair_dates(pr_r, cr_r)))

            # Collect candidate pairings across ALL active dated reports (supports non-adjacent explicit refs!)
            pending_pairs = []  # (prior_rep, pf, curr_rep, cf, source_basis)
            for idx in range(len(dated)):
                curr_rep = dated[idx]
                prev_rep = dated[idx - 1] if idx > 0 else None
                for cf in curr_rep["findings"]:
                    if cf["polarity"] != "affirmed":
                        continue
                    if (curr_rep["id"], cf["id"]) in laterality_blocked_keys:
                        comparisons.append(dict(
                            prior_report_id=_pub_id(prev_rep["id"], "R") if prev_rep else None,
                            current_report_id=_pub_id(curr_rep["id"], "R"),
                            current_finding_id=_pub_id(cf["id"], "F"),
                            status="needs_review", reasons=["laterality_conflict"],
                        ))
                        continue

                    if cf["prior_finding_ref"] is not None:
                        ref = cf["prior_finding_ref"]
                        ref_rid = ref.split(":", 1)[0] if ":" in ref else ""
                        if ref not in all_affirmed_by_ref:
                            r_code = ("prior_ref_revoked" if ref_rid in revoked_rid_set
                                      else ("prior_ref_not_affirmed" if ref in all_any_by_ref else "invalid_prior_finding_ref"))
                            conflicts.append(dict(code=r_code, items=[_pub_ref(f"{curr_rep['id']}:{cf['id']}")],
                                                  detail="报告引用的既往病灶编号无效、已撤回或原所见并非阳性，已拒绝静默回退配对。"))
                            comparisons.append(dict(current_report_id=_pub_id(curr_rep["id"], "R"),
                                                    current_finding_id=_pub_id(cf["id"], "F"), status="not_comparable", reasons=[r_code]))
                            continue
                        pr_r, pf = all_affirmed_by_ref[ref]
                        if pr_r["id"] == curr_rep["id"] or pr_r["exam_dt"] > curr_rep["exam_dt"] or (
                            pr_r["exam_dt"].date() == curr_rep["exam_dt"].date()
                            and (not pr_r["exam_has_time"] or not curr_rep["exam_has_time"] or pr_r["exam_dt"] >= curr_rep["exam_dt"])
                        ):
                            r_code = "invalid_prior_finding_ref"
                            conflicts.append(dict(code=r_code, items=[_pub_ref(f"{curr_rep['id']}:{cf['id']}")],
                                                  detail="引用的既往病灶检查日期并非早于当前报告或存在同日顺序歧义，已阻断配对。"))
                            comparisons.append(_pair_base(pr_r, None, curr_rep, cf, status="not_comparable", reasons=[r_code]))
                            continue
                        if (pr_r["id"], pf["id"]) in laterality_blocked_keys:
                            comparisons.append(_pair_base(pr_r, pf, curr_rep, cf, status="needs_review", reasons=["laterality_conflict"]))
                            continue
                        if cf["lesion_key"] is not None and pf["lesion_key"] is not None and cf["lesion_key"] != pf["lesion_key"]:
                            comparisons.append(_pair_base(pr_r, pf, curr_rep, cf, status="not_comparable", reasons=["lesion_key_mismatch"]))
                            continue
                        pending_pairs.append((pr_r, pf, curr_rep, cf, "report_stated" if cf["report_stated_same_lesion"] else "explicit_ref"))
                        continue

                    if prev_rep is None or (prev_rep["id"], curr_rep["id"]) in same_day_blocked:
                        continue

                    if cf["lesion_key"] is not None:
                        cands = [
                            f for f in prev_rep["findings"]
                            if f["polarity"] == "affirmed" and f["lesion_key"] == cf["lesion_key"]
                            and (prev_rep["id"], f["id"]) not in laterality_blocked_keys
                        ]
                        if len(cands) == 1:
                            pending_pairs.append((prev_rep, cands[0], curr_rep, cf,
                                                  "report_stated" if cf["report_stated_same_lesion"] else "lesion_key_input"))
                            continue
                        if len(cands) > 1:
                            comparisons.append(_pair_base(prev_rep, None, curr_rep, cf, status="not_comparable",
                                                          reasons=["ambiguous_lesion_pairing"],
                                                          detail="两份报告存在多个相同的病灶编号（lesion_key），已拒绝强行配对。"))
                            continue

                    same_region_prior = [
                        f for f in prev_rep["findings"]
                        if f["polarity"] == "affirmed" and f["base_anatomy"] == cf["base_anatomy"]
                        and f["laterality"] == cf["laterality"] and cf["laterality"] in ("left", "right", "midline")
                    ]
                    if same_region_prior:
                        comparisons.append(_pair_base(prev_rep, None, curr_rep, cf, status="not_comparable",
                                                      reasons=["ambiguous_lesion_pairing"],
                                                      detail="两份报告在同部位同侧存在未明确对应的病灶，严禁按出现顺序或大小近似强行配对。"))

            collision_counts = {}
            for pr_r, pf, cr_r, cf, _ in pending_pairs:
                k = (cr_r["id"], pr_r["id"], pf["id"])
                collision_counts[k] = collision_counts.get(k, 0) + 1
            flagged_collisions = set()

            for prior_rep, pf, curr_rep, cf, source_basis in pending_pairs:
                col_key = (curr_rep["id"], prior_rep["id"], pf["id"])
                if collision_counts[col_key] > 1:
                    if col_key not in flagged_collisions:
                        flagged_collisions.add(col_key)
                        conflicts.append(dict(code="duplicate_lesion_pairing", items=[_pub_ref(f"{prior_rep['id']}:{pf['id']}")],
                                              detail="当前报告中有多个病灶同时指向同一既往病灶，严禁多对一配对，请退回原报告核实。"))
                    comparisons.append(_pair_base(prior_rep, pf, curr_rep, cf, status="not_comparable",
                                                  reasons=["duplicate_lesion_pairing"], source_basis=source_basis))
                    continue

                reasons = (
                    report_comp_blockers.get(prior_rep["id"], [])
                    + report_comp_blockers.get(curr_rep["id"], [])
                    + finding_comp_blockers.get((prior_rep["id"], pf["id"]), [])
                    + finding_comp_blockers.get((curr_rep["id"], cf["id"]), [])
                )
                for cond, code, det in (
                    (curr_rep["id"] in curr_only_report_no_comp or (curr_rep["id"], cf["id"]) in curr_only_finding_no_comp,
                     "report_states_not_comparable", "本次报告原句或对比段落明确提示与前片不能比较，已阻断差值计算。"),
                    ((curr_rep["id"], cf["id"]) in curr_only_finding_identity_unc,
                     "lesion_identity_uncertain", "原句提示新发、消失或同一病灶身份待确认，已否决同一病灶标记并暂停差值计算。"),
                    ((curr_rep["id"], cf["id"]) in curr_only_finding_quality_lim,
                     "quality_limits_comparison", "原句提示因伪影或技术质量限制无法评估变化，已暂停本次对比。"),
                ):
                    if cond:
                        reasons.append(code)
                        if not any(c["code"] == code for c in conflicts):
                            conflicts.append(dict(code=code, items=[_pub_ref(f"{curr_rep['id']}:{cf['id']}")], detail=det))
                if pf["laterality"] not in ("left", "right", "midline") or pf["laterality"] != cf["laterality"]:
                    reasons.append("laterality_mismatch_or_unknown")
                if pf["base_anatomy"] != cf["base_anatomy"]:
                    reasons.append("anatomy_mismatch")
                if prior_rep["modality"] != curr_rep["modality"]:
                    reasons.append("modality_mismatch")
                if _is_missing_or_unknown_method(pf["measurement_method"]) or _is_missing_or_unknown_method(cf["measurement_method"]):
                    reasons.append("measurement_method_missing_or_unknown")
                    missing_items.append(dict(
                        code="measurement_method_missing_or_unknown",
                        items=[_pub_ref(f"{prior_rep['id']}:{pf['id']}"), _pub_ref(f"{curr_rep['id']}:{cf['id']}")],
                        detail="至少一份报告未写明或无法确认测量方法（如肺窗/纵隔窗、轴位/冠位或层厚），不能确认可比性，已暂停净差计算并保留两次原文。",
                    ))
                elif pf["measurement_method"].strip().casefold() != cf["measurement_method"].strip().casefold():
                    reasons.append("measurement_method_mismatch")

                pm = pf["measurements"][0] if len(pf["measurements"]) == 1 else None
                cm = cf["measurements"][0] if len(cf["measurements"]) == 1 else None
                pv = pf["_exact_vals"][0] if len(pf["_exact_vals"]) == 1 else None
                cv = cf["_exact_vals"][0] if len(cf["_exact_vals"]) == 1 else None

                if pm is None or cm is None:
                    reasons.append("missing_or_multi_dimension_measurement")
                elif pm.get("bound_or_range") or cm.get("bound_or_range"):
                    reasons.append("bound_or_range_not_point_value")
                elif pm["issues"] or cm["issues"] or pv is None or cv is None:
                    if not (set(reasons) & _NEEDS_REVIEW_REASONS) and "multi_dimension_axis_unverified" not in reasons:
                        reasons.append("measurement_unit_or_value_uncertain")
                elif pm["dimension"] != cm["dimension"] or pm["dimension"] not in ("length", "volume"):
                    reasons.append("unit_dimension_mismatch")
                elif pm["axis"] == "unknown" or cm["axis"] == "unknown" or pm["axis"] != cm["axis"]:
                    reasons.append("measurement_axis_mismatch_or_unknown")

                if reasons:
                    dedup_reasons = list(dict.fromkeys(reasons))
                    comp_status = "needs_review" if (set(dedup_reasons) & _NEEDS_REVIEW_REASONS) else "not_comparable"
                    comparisons.append(_pair_base(prior_rep, pf, curr_rep, cf, status=comp_status, reasons=dedup_reasons,
                                                  source_basis=source_basis, **_pair_dates(prior_rep, curr_rep)))
                    continue

                is_len = pm["dimension"] == "length"
                scale = LENGTH_MM if is_len else VOLUME_ML
                sfx = "mm" if is_len else "ml"
                p_norm = pv * scale[pm["unit"]]
                c_norm = cv * scale[cm["unit"]]
                diff = c_norm - p_norm
                entry = _pair_base(
                    prior_rep, pf, curr_rep, cf,
                    **{
                        f"prior_{sfx}": "" if suppress_echo else _format_fraction_decimal(p_norm),
                        f"current_{sfx}": "" if suppress_echo else _format_fraction_decimal(c_norm),
                        f"diff_{sfx}": "" if suppress_echo else _format_fraction_decimal(diff),
                    },
                    approximate=pm["approximate"] or cm["approximate"],
                    source_basis=source_basis, status="comparable", reasons=[],
                    note=f"仅代表按报告{'测量' if is_len else '体积'}值的算术差，不自动代表临床稳定、好转或恶化；请结合正式印象与医生复核。",
                    **_pair_dates(prior_rep, curr_rep),
                )
                if _check_change_claim_conflict(cf, is_len, diff, prior_rep["id"], pf["id"], curr_rep["id"], cf["id"]):
                    entry["status"] = "needs_review"
                    entry["reasons"] = ["report_text_numeric_conflict"]
                comparisons.append(entry)

    # Determine overall state strictly on the 4-level priority ladder
    has_blocking_gap = bool(missing_items or conflicts)
    if mode == "compare" and any(c["status"] in ("not_comparable", "needs_review") for c in comparisons):
        has_blocking_gap = True
    if re_triage:
        state = "re_triage"
    elif has_blocking_gap:
        state = "hold"
    else:
        state = "discuss_only"

    completeness = "complete" if not missing_items else "incomplete"
    bridge_facts = []
    for rep in active_self_reports:
        bridge_facts.append(dict(
            id=f"IMG_{_pub_id(rep['id'], 'R')}",
            subject="redacted" if suppress_echo else rep["subject"],
            time=_pub_date(rep["exam_date"]),
            value="suppressed" if suppress_echo else f"{rep['modality']}_report_rev{rep['revision']}",
            unit="report",
            source="dicom_sr" if rep["source"] == "dicom_sr" else ("report_text" if rep["source"] == "report_text" else "imaging_extracted"),
            status="affirmed",
        ))
    public_revoked = []
    for rev in revoked_items:
        raw_rid = rev["_raw_rid"]
        raw_subj = rev["_raw_subject"]
        bridge_facts.append(dict(
            id=f"IMG_{rev['report_id']}",
            subject="redacted" if suppress_echo else raw_subj,
            time="unknown",
            value="revoked",
            unit="report",
            source="report_text",
            status="retracted",
        ))
        public_revoked.append({k: v for k, v in rev.items() if not k.startswith("_")})

    return dict(
        consult=dict(
            subject="redacted" if suppress_echo else consult["subject"],
            episode="redacted" if suppress_echo else consult["episode"],
            revision=consult["revision"],
            goal=consult["goal"],
        ),
        mode=mode,
        state=state,
        completeness=completeness,
        interpretable_items=interpretable_items,
        missing_items=missing_items,
        comparisons=comparisons,
        grade_checks=grade_checks,
        conflicts=conflicts,
        revoked_items=public_revoked,
        preserved_items=preserved_items,
        privacy_directive=privacy_directive,
        reported_tools_run=reported_tools_run,
        network_accessed=False,
        reconcile_bridge=dict(
            facts=bridge_facts,
            blocking_codes=sorted({x["code"] for x in missing_items} | {x["code"] for x in conflicts}),
            cannot_clear_medication_gaps=True,
        ),
        limit="仅对输入影像报告文字/结构化字段做溯源、单位换算、分级隔离与可比性核查；不读取像素、不替代放射科复阅，也不构成确诊、排除危险或用药许可。",
    )


def _revoked_raw_report_ids(data):
    """Internal helper for review.py claim revocation matching without emitting raw IDs when echo is suppressed."""
    if type(data) is not dict or type(data.get("consult")) is not dict:
        return set()
    subj = data["consult"].get("subject")
    reps = data.get("reports")
    if type(reps) is not list:
        return set()
    superseded = set()
    out = set()
    for r in reps:
        if type(r) is not dict:
            continue
        sup = r.get("supersedes")
        if type(sup) is str and sup.strip():
            superseded.add(sup.strip())
    for r in reps:
        if type(r) is not dict:
            continue
        rid = r.get("id")
        if type(rid) is not str or not rid.strip():
            continue
        if r.get("subject") != subj or r.get("status") == "retracted" or rid in superseded:
            out.add(rid)
    return out


def validate(data):
    return _run_imaging(data, "validate")


def compare(data):
    return _run_imaging(data, "compare")


def schema_catalog():
    return dict(
        modes=["schema", "validate", "compare"],
        minimal_validate={
            "consult": {"subject": "self", "episode": "E1", "revision": 1, "safety": "clear", "goal": "imaging"},
            "reports": [{
                "id": "R1", "subject": "self", "exam_date": "2026-06-02", "report_date": "2026-06-03",
                "revision": 1, "modality": "CT", "source": "report_text", "exam_intent": "incidental",
                "critical_notification": "none", "completeness": "full",
                "sentences": [{"id": "S1", "section": "findings", "text": "右肺上叶见一枚约 0.6 cm 的结节。"}],
                "findings": [{"id": "L1", "source_ids": ["S1"], "anatomy": "右肺上叶", "laterality": "right",
                              "polarity": "affirmed", "certainty": "reported", "lesion_key": "N1",
                              "measurement_method": "ct_lung_axial",
                              "measurements": [{"raw": "约 0.6 cm", "value": "0.6", "unit": "cm", "axis": "long", "approximate": True}]}],
            }],
        },
        enums={
            "safety": ["clear", "urgent", "unknown", "changed"], "goal": list(GOALS), "modality": list(MODALITIES),
            "source": list(SOURCES), "section": list(SECTIONS), "laterality": list(LATERALITIES),
            "polarity": list(POLARITIES), "certainty": list(CERTAINTIES), "exam_intent": list(EXAM_INTENTS),
            "critical_notification": list(CRIT_STATES), "completeness": list(COMPLETENESS), "status": list(REP_STATUSES),
            "report_change_claim": list(CHANGE_CLAIMS), "rads_system": list(RADS_SYSTEMS), "axis": list(AXES),
            "comparator": list(COMPARATORS), "length_units": list(LENGTH_MM), "volume_units": list(VOLUME_ML),
            "other_units": sorted(OTHER_UNITS),
        },
        optional_report_keys=["supersedes", "prior_reference_stated", "impression_findings", "grades", "recommendations", "status"],
        comparison_verdicts=["comparable", "not_comparable", "needs_review"],
        note="仅供后台结构化对账。minimal_validate 可直接作为 validate 的合法输入运行；允许枚举详见 enums。所有内部脚本名、英文枚举与中间值须译为自然中文后再回复用户；界限值与区间范围不能当点值相减；影像结果不能清除用药风险。",
    )


def main(argv):
    try:
        need(len(argv) == 1 and argv[0] in ("schema", "validate", "compare"))
        if argv[0] == "schema":
            print(json.dumps(dict(version=VERSION, mode="schema", record=schema_catalog()), ensure_ascii=False))
            return 0
        raw = sys.stdin.buffer.read(LIMIT_BYTES + 1)
        need(len(raw) <= LIMIT_BYTES)
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
        res = validate(data) if argv[0] == "validate" else compare(data)
        print(json.dumps(dict(version=VERSION, mode=argv[0], record=res), ensure_ascii=False))
        return 0
    except (ValueError, TypeError, KeyError, RecursionError, OSError):
        print('{"status":"unverified","reason":"unknown_or_incomplete_input"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
