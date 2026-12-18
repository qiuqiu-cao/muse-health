"""Local structured cross-checks only. Read one anonymous JSON object on stdin."""
import itertools
import json
import re
import sys
from fractions import Fraction

VERSION = "12.0.0"
NCCIH = "https://www.nccih.nih.gov/health/"
NHS = "https://www.nhs.uk/medicines/"
FDA = "https://www.fda.gov/"
SOURCES = {
    "dxm": "https://www.medsafe.govt.nz/PROFS/PUArticles/September2022/Opioids-and-serotonergic%20medicines-risk-of-serotonin-syndrome.html",
    "pseudo": "https://www.gov.uk/drug-safety-update/pseudoephedrine-very-rare-risk-of-posterior-reversible-encephalopathy-syndrome-pres-and-reversible-cerebral-vasoconstriction-syndrome-rcvs",
    "diclo": NHS+"diclofenac/taking-diclofenac-with-other-medicines-and-herbal-supplements/",
    "astragalus": NCCIH+"astragalus",
    "reishi": "https://www.mskcc.org/cancer-care/integrative-medicine/herbs/reishi-mushroom",
    "ssri": "https://pubmed.ncbi.nlm.nih.gov/36002638/",
    "sertraline": NHS+"sertraline/",
    "doac": "https://sps.nhs.uk/articles/managing-interactions-with-direct-oral-anticoagulants-doacs/",
    "statin": "https://sps.nhs.uk/articles/managing-interactions-between-macrolides-and-statins/",
    "ppi": "https://sps.nhs.uk/articles/using-clopidogrel-with-proton-pump-inhibitors-ppis/",
    "herbs": NCCIH+"tips/tips-how-herbs-can-interact-with-medicines",
    "acetaminophen": FDA+"drugs/safe-use-over-counter-pain-relievers-and-fever-reducers/acetaminophen",
    "drive": FDA+"consumers/consumer-updates/some-medicines-and-driving-dont-mix",
    "allergy": NHS+"cetirizine/common-questions-about-cetirizine/",
    "ibuprofen": NHS+"ibuprofen-for-adults/",
    "mtx": "https://www.sps.nhs.uk/articles/managing-interactions-with-methotrexate/",
    "warfarin": NHS+"warfarin/",
    "dongquai": "https://www.mskcc.org/cancer-care/integrative-medicine/herbs/dong-quai",
    "interactions": NCCIH+"providers/digest/herb-drug-interactions",
    "ginseng": NCCIH+"asian-ginseng",
    "licorice": NCCIH+"licorice-root",
    "sjw": NCCIH+"st-johns-wort",
}
# No spelling similarity or automatic salt/strength/route conversions.
NAMES = {
    "levocetirizine": "左西替利嗪", "desloratadine": "地氯雷他定", "phenylephrine": "去氧肾上腺素",
    "budesonide": "布地奈德", "famotidine": "法莫替丁", "amlodipine": "氨氯地平",
    "oseltamivir": "奥司他韦", "azithromycin": "阿奇霉素", "empagliflozin": "恩格列净",
    "doxycycline": "多西环素", "lisinopril": "赖诺普利", "azelastine": "氮卓斯汀",
    "dextromethorphan": "右美沙芬 氢溴酸右美沙芬", "fluticasone": "氟替卡松",
    "diclofenac": "双氯芬酸 双氯芬酸钠 双氯芬酸钾", "amoxicillin": "阿莫西林",
    "pseudoephedrine": "伪麻黄碱 盐酸伪麻黄碱", "losartan": "氯沙坦", "oxymetazoline": "羟甲唑啉",
    "albuterol": "沙丁胺醇 salbutamol", "gabapentin": "加巴喷丁", "levothyroxine": "左甲状腺素",
    "mometasone": "莫米松", "guaifenesin": "愈创甘油醚", "doxylamine": "多西拉敏 琥珀酸多西拉敏",
    "astragalus": "黄芪", "reishi": "灵芝",
    "apixaban": "阿哌沙班", "rivaroxaban": "利伐沙班", "dabigatran": "达比加群 达比加群酯",
    "edoxaban": "艾多沙班", "clopidogrel": "氯吡格雷", "ticagrelor": "替格瑞洛",
    "heparin": "普通肝素", "carbamazepine": "卡马西平", "phenytoin": "苯妥英",
    "phenobarbital": "苯巴比妥", "rifampicin": "利福平 rifampin", "diltiazem": "地尔硫䓬 地尔硫卓",
    "atorvastatin": "阿托伐他汀", "simvastatin": "辛伐他汀", "clarithromycin": "克拉霉素",
    "erythromycin": "红霉素", "pantoprazole": "泮托拉唑", "omeprazole": "奥美拉唑",
    "esomeprazole": "艾司奥美拉唑 埃索美拉唑", "trimethoprim": "甲氧苄啶",
    "sulfamethoxazole": "磺胺甲噁唑", "fluoxetine": "氟西汀", "sertraline": "舍曲林",
    "escitalopram": "艾司西酞普兰", "citalopram": "西酞普兰", "paroxetine": "帕罗西汀",
    "venlafaxine": "文拉法辛", "duloxetine": "度洛西汀", "metformin": "二甲双胍",
    "green_tea_extract": "浓缩绿茶补充剂", "nadolol": "纳多洛尔", "goldenseal": "北美黄连",
    "acetaminophen": "对乙酰氨基酚 扑热息痛 paracetamol apap",
    "aspirin": "阿司匹林", "ibuprofen": "布洛芬", "naproxen": "萘普生",
    "methotrexate": "甲氨蝶呤", "warfarin": "华法林", "cyclosporine": "环孢素 ciclosporin",
    "cetirizine": "西替利嗪", "loratadine": "氯雷他定",
    "fexofenadine": "非索非那定", "diphenhydramine": "苯海拉明",
    "chlorpheniramine": "氯苯那敏 扑尔敏 chlorphenamine",
    "ginkgo": "银杏叶", "dongquai": "当归", "panax_ginseng": "人参",
    "licorice": "甘草", "corticosteroid": "糖皮质激素",
    "st_johns_wort": "贯叶连翘 圣约翰草", "cranberry": "蔓越莓",
}
ALIASES = {a: name for name, names in NAMES.items() for a in [name, *names.split()]}
ANTIHIST = {"levocetirizine", "desloratadine", "doxylamine", "azelastine", "cetirizine", "loratadine", "fexofenadine", "diphenhydramine", "chlorpheniramine"}
PAIRS = {
    ("ibuprofen", "naproxen"): ("同类叠加", "核成人口服 NSAID 重叠及严重不良反应风险", "ibuprofen"),
    ("aspirin", "ibuprofen"): ("同类叠加", "核用途与剂量，抗血小板处方单独交医生确认", "ibuprofen"),
    ("ibuprofen", "warfarin"): ("需核对", "核抗凝与出血风险", "warfarin"),
    ("aspirin", "warfarin"): ("需核对", "核抗凝、抗血小板用途与出血风险", "warfarin"),
    ("ginkgo", "warfarin"): ("人体关联", "银杏制剂与重大出血风险信号，核具体制剂", "interactions"),
    ("dongquai", "warfarin"): ("风险提示", "当归补充剂可能增加出血风险", "dongquai"),
    ("panax_ginseng", "warfarin"): ("结果不一致", "人参与抗凝作用研究结果不一致", "interactions"),
    ("cranberry", "warfarin"): ("结果不一致", "蔓越莓与华法林合用资料有分歧", "interactions"),
    ("licorice", "corticosteroid"): ("报告信号", "甘草与糖皮质激素有相互作用报告", "licorice"),
    ("st_johns_wort", "warfarin"): ("官方避免提示", "核华法林治疗期间避免使用圣约翰草的要求", "warfarin"),
    ("st_johns_wort", "cyclosporine"): ("风险提示", "核圣约翰草可能削弱免疫抑制药作用", "sjw"),
}
for nsaid in ("ibuprofen", "aspirin", "naproxen"):
    PAIRS[("methotrexate", nsaid)] = (
        "需核对", "核低剂量甲氨蝶呤的清除及肾毒性，区分医嘱抗血小板用途", "mtx")
# Class-derived prompts identify questions, never replace pair-specific product labelling.
DOAC = ("apixaban", "rivaroxaban", "dabigatran", "edoxaban")
SEROTONERGIC = ("fluoxetine", "sertraline", "escitalopram", "citalopram", "paroxetine",
                "venlafaxine", "duloxetine")
for agent in ("fluoxetine", "sertraline", "escitalopram", "citalopram", "paroxetine"):
    for nsaid in ("ibuprofen", "naproxen"):
        PAIRS[agent, nsaid] = ("类别线索", "核 SSRI 与口服 NSAID 合用的上消化道出血风险，另核病史与其他用药", "ssri")
PAIRS["sertraline", "aspirin"] = ("合用核查", "核舍曲林与阿司匹林的合用和出血风险，勿自行停处方药", "sertraline")
for agent in DOAC:
    for related in ("aspirin", "clopidogrel", "ticagrelor", "ibuprofen", "naproxen"):
        PAIRS[agent, related] = ("出血信号", "核抗血小板药或口服抗炎止痛药与抗凝药叠加", "doac")
    for related in SEROTONERGIC:
        PAIRS[agent, related] = ("类别线索", "核 SSRI 或 SNRI 与抗凝药的出血风险", "doac")
    for related in ("phenytoin", "phenobarbital", "carbamazepine", "rifampicin"):
        PAIRS[agent, related] = ("药效减弱", "核诱导作用、适应证及血栓风险", "doac")
    for related in ("erythromycin", "clarithromycin"):
        PAIRS[agent, related] = ("暴露增加", "仅全身用药，按具体抗凝药核肾功能及出血风险", "doac")
    PAIRS[agent, "diltiazem"] = ("理论风险", "可能增加抗凝药暴露，复核个体条件", "doac")
for a, b in itertools.combinations((*DOAC, "warfarin", "heparin"), 2):
    if a in DOAC:
        PAIRS[a, b] = ("抗凝重叠", "区分医生安排的转换期、专科方案与误叠加", "doac")
for antibiotic in ("clarithromycin", "erythromycin"):
    PAIRS["simvastatin", antibiotic] = (
        "重点核禁忌", "核全身用大环内酯与辛伐他汀，立即交处方团队确认，勿自行改药", "statin")
    PAIRS["atorvastatin", antibiotic] = (
        "重点核暴露", "核全身用大环内酯下的他汀暴露与肌肉损伤风险", "statin")
for acid in ("omeprazole", "esomeprazole"):
    PAIRS["clopidogrel", acid] = ("官方避免提示", "核氯吡格雷活化受影响，勿外推全部抑酸药", "ppi")
PAIRS["methotrexate", "trimethoprim"] = (
    "重点核毒性", "核低剂量甲氨蝶呤与甲氧苄啶（含复方）相关骨髓抑制，及时联系处方团队", "mtx")
for agent in ("nadolol", "atorvastatin"):
    PAIRS["green_tea_extract", agent] = ("暴露降低", "仅浓缩绿茶补充剂线索，勿套用普通饮茶", "herbs")
PAIRS["metformin", "goldenseal"] = (
    "人体研究线索", "核 Hydrastis canadensis 对二甲双胍暴露的影响，不适用于中药黄连", "herbs")
for agent in SEROTONERGIC:
    PAIRS["dextromethorphan", agent] = ("类别线索", "复方止咳药也要核血清素综合征风险，先交药师核原文", "dxm")
    PAIRS["st_johns_wort", agent] = ("类别线索", "核血清素相关严重反应风险，不自行加用或改变原处方", "sjw")
for agent in ("aspirin", "ibuprofen", "naproxen"):
    PAIRS["diclofenac", agent] = ("同类叠加", "核全身用 NSAID 叠加，另核剂型及抗血小板医嘱", "diclo")
PAIRS["astragalus", "cyclosporine"] = ("类别线索", "核黄芪制品和免疫抑制治疗，交处方团队", "astragalus")
PAIRS["reishi", "warfarin"] = ("风险提示", "核具体制品及出血风险，不外推所有部位", "reishi")
INDEX = {frozenset(k): v for k, v in PAIRS.items()}


def require(condition):
    if not condition:
        raise ValueError("invalid or incomplete data")


def fields(obj, keys):
    require(type(obj) is dict and set(obj) == set(keys.split()))


def number(value):
    require(type(value) is str and re.fullmatch(r"(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,8})?", value))
    return Fraction(value)


def criteria(obj):
    """Apply only the logic of one verified rule. Each branch is a conjunction."""
    fields(obj, "scope branches")
    require(obj["scope"] in ("yes", "no", "unknown"))
    groups = obj["branches"]
    require(type(groups) is list and 1 <= len(groups) <= 15)
    result = []
    for group in groups:
        require(type(group) is str and re.fullmatch("[yn?!]{1,32}", group))
        row = {"state": "conflict" if "!" in group else "not_met" if "n" in group else
               "incomplete" if "?" in group else "met"}
        for key, char in (("missing", "?"), ("conflict", "!"), ("failed", "n")):
            row[key] = [i for i, symbol in enumerate(group, 1) if char == symbol]
        result.append(row)
    states = {r["state"] for r in result}
    state = ("outside_scope" if obj["scope"] == "no" else
             "unknown_scope" if obj["scope"] == "unknown" else
             next(x for x in ("conflict", "met", "incomplete", "not_met") if x in states))
    return dict(state=state, branches=result,
                limit="只复核输入的逻辑。未核原标准、输入真实性或诊断。冲突先复核，未达标不表示排除。")


def lr(obj):
    fields(obj, "pre ratio")
    bounds = []
    for key in ("pre", "ratio"):
        require(type(obj[key]) is list and len(obj[key]) == 2)
        a, b = map(number, obj[key])
        require(0 < a <= b and (key != "pre" or b < 1))
        bounds.append((a, b))
    result = [p*r/(1-p+p*r) for p, r in zip(*bounds)]
    def percent(value):
        return "<0.0001" if value < Fraction(1, 1000000) else (
            ">99.9999" if value > Fraction(999999, 1000000) else f"{float(100*value):.4f}")

    return dict(low=str(result[0]), high=str(result[1]),
                low_pct=percent(result[0]), high_pct=percent(result[1]),
                limit="单次似然比的假设情景上下界。不能当成置信区间、确诊概率或处置阈值。")


def lead(spec):
    level, reason, source = spec
    return dict(kind=level, check=reason, link=SOURCES[source])


def ingredient(text):
    require(type(text) is str)
    name = text.casefold()
    if name in ALIASES:
        return ALIASES[name]
    require(re.fullmatch(r"x[1-9][0-9]?|[?]", name))
    return name


def rx(obj):
    fields(obj, "current planned")
    items, alerts, gaps = [], [], []
    for phase, prefix in (("current", "C"), ("planned", "P")):
        products = obj[phase]
        require(type(products) is list)
        for i, product in enumerate(products, 1):
            require(type(product) is list and product)
            for j, raw in enumerate(product, 1):
                name = ingredient(raw)
                ref = f"{prefix}{i}.{j}"
                items.append(dict(ref=ref, name=name))
                require(len(items) <= 32)
                if name.startswith("x") or name == "?":
                    gaps.append(ref)
                if name in ANTIHIST:
                    alerts.append(dict(ref=ref, **lead(("任务安全", "逐品核反应速度与驾驶警示", "drive"))))
                if name == "pseudoephedrine":
                    alerts.append(dict(ref=ref, **lead((
                        "重点核禁忌", "核严重或未控制高血压、严重肾病及本地警示，突发剧烈头痛等先急救", "pseudo"))))
                if name == "licorice":
                    alerts.append(dict(ref=ref, **lead((
                        "个体风险", "核甘草酸、血压、心肾情况及其他来源", "licorice"))))
                if name == "panax_ginseng":
                    alerts.append(dict(ref=ref, **lead(("个体风险", "核物种、失眠和血糖影响", "ginseng"))))
    require(bool(items))
    flagged, unknown = [], []
    for a, b in itertools.combinations(items, 2):
        pair, refs = frozenset((a["name"], b["name"])), [a["ref"], b["ref"]]
        if "?" in pair:
            unknown.append(refs)
        elif len(pair) == 1:
            match = dict(refs=refs, kind="同成分线索", check="核是否同次、同品、同一活性成分或重复使用")
            if "acetaminophen" in pair:
                match["link"] = SOURCES["acetaminophen"]
            if "corticosteroid" in pair:
                match.update(kind="同类线索", check="类名相同，须核具体成分")
            flagged.append(match)
        elif pair <= ANTIHIST:
            flagged.append(dict(refs=refs, **lead(("同类叠加", "核是否医生明确安排两种抗组胺药", "allergy"))))
        elif pair in INDEX:
            flagged.append(dict(refs=refs, **lead(INDEX[pair])))
        else:
            unknown.append(refs)
    # Detect multiple prompts converging on one ingredient. No severity score.
    shared = []
    for item in items:
        linked = [p["refs"] for p in flagged if item["ref"] in p["refs"]]
        if len(linked) > 1:
            shared.append(dict(ref=item["ref"], implicated_pairs=linked))
    return dict(items=items, alerts=alerts, flagged=flagged, uncovered=unknown, unindexed=gaps,
                check_together=shared,
                pairs=len(flagged)+len(unknown),
                limit="只列待核线索。所有组合仍须读原文，未命中或同一产品内的两项均不能据此判定安全或禁用。")


def exposure(obj):
    """One confirmed ingredient, one person, trailing 24h, mg per unit times units."""
    fields(obj, "events")
    require(type(obj["events"]) is list and 1 <= len(obj["events"]) <= 48)
    seen, included, outside, unresolved = set(), [], [], []
    total = Fraction(0)
    for row in obj["events"]:
        fields(row, "event ago state mg units")
        token, ago, state = row["event"], row["ago"], row["state"]
        require(type(token) is int and 1 <= token <= 99 and token not in seen)
        seen.add(token)
        require(ago is None or (type(ago) is int and 0 <= ago <= 525600))
        require(state in ("taken", "unknown", "planned", "skipped"))
        # Even a skipped event must not silently accept an invalid supplied quantity.
        mg = None if row["mg"] is None else number(row["mg"])
        units = None if row["units"] is None else number(row["units"])
        require((mg is None or mg > 0) and (units is None or units > 0))
        if state in ("planned", "skipped") or (ago is not None and ago > 1440):
            outside.append(token)
            continue
        if state == "unknown" or ago in (None, 1440) or mg is None or units is None:
            unresolved.append(token)
            continue
        total += mg*units
        included.append(token)
    return dict(known_mg=str(total) if included else None, included=included,
                unresolved=unresolved, outside_or_not_taken=outside,
                limit="已确认输入的小计，分数为精确值。恰在边界单列。没有核对说明书，不能算可补量或判安全。")


def habit(obj):
    fields(obj, "done goal harm changed")
    n = len(obj["done"])
    require(1 <= n <= 31 and type(obj["changed"]) is bool)
    result = {}
    for key in ("done", "goal", "harm"):
        s = obj[key]
        require(type(s) is str and len(s) == n and set(s) <= set("yn?"))
        result[key] = dict(yes=s.count("y"), no=s.count("n"), missing=s.count("?"))
    state = ("reassess" if "y" in obj["harm"] else "clarify_harm" if "?" in obj["harm"] else
             "other_changes" if obj["changed"] else "incomplete" if "?" in obj["done"]+obj["goal"]
             else "review")
    return dict(days=n, counts=result, other_changes=obj["changed"], priority=state,
                limit="仅为同一习惯的描述性计数。先评估不适，漏记不算失败，达标不能证明疗效。")


MODES = dict(criteria=criteria, lr=lr, rx=rx, exposure=exposure, habit=habit)


def unique(pairs):
    require(len(pairs) == len(dict(pairs)))
    return dict(pairs)


def main(argv):
    try:
        require(len(argv) == 1)
        mode = argv[0]
        if mode == "catalog":
            record = dict(names=NAMES, codes="同一个 x1 至 x99 表示同一已核但未收录的成分，? 表示身份不明")
        else:
            require(mode in MODES)
            data = sys.stdin.buffer.read(16385)
            require(len(data) <= 16384)
            record = MODES[mode](json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique))
        print(json.dumps(dict(version=VERSION, mode=mode, record=record), ensure_ascii=False))
        return 0
    except (ValueError, TypeError, KeyError, RecursionError, OSError):
        print('{"status":"unverified","reason":"invalid_or_incomplete_input"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
