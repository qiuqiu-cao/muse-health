"""Offline TCM self-care prompts for structured review. No diagnosis, prescription or storage."""
import json
import sys
import re
import hashlib
from pathlib import Path
from functools import lru_cache

VERSION = "15.0.0-rc6"
NCCIH = "https://www.nccih.nih.gov/health/"
MSK = "https://www.mskcc.org/cancer-care/integrative-medicine/herbs/"
NHS = "https://www.nhs.uk/medicines/"
PUBMED_HSW = "https://pubmed.ncbi.nlm.nih.gov/31920657/"
PUBMED_AG = "https://pubmed.ncbi.nlm.nih.gov/15238367/"
PUBMED_DANSHEN = "https://pubmed.ncbi.nlm.nih.gov/11302416/"
NHC23 = "https://www.nhc.gov.cn/wjw/c100175/202311/59e03b384f9a4d0b9623e19b813f6cc4/files/1734002827682_24428.pdf"
NHC24 = "https://www.nhc.gov.cn/sps/c100088/202408/53150d0918ec40899b5293147ec0dd01/files/1743489816870_85520.pdf"
EDUCATION = "https://www.haishu.gov.cn/art/2024/4/22/art_1229790084_58995061.html"
# Links identify source passages to read. All schedules and questions are editorial examples.
GOALS = {
    "睡眠": ("起居有常", "入睡困难、睡中多醒还是醒来没精神？是否有憋醒或日间困倦？",
           "把待办交接完，收起工作提醒，留出原有睡眠时间", "只写下一件待办就收工", "能否按计划结束工作，醒后状态",
           NCCIH+"sleep-disorders-and-complementary-health-approaches"),
    "精力": ("劳逸有度", "是想睡、觉得无力，还是活动时气短？与换班、药物、进餐有何关系？",
           "把最耗神的一项工作拆开，在自然间隙放下屏幕休息", "任务切换时留一个空档", "困倦对工作和出行的影响",
           "https://www.nhs.uk/symptoms/tiredness-and-fatigue/"),
    "脾胃": ("食饮有节", "不适在吃前还是吃后？哪里不舒服？有无吞咽困难、黑便或体重下降？",
           "选熟悉能耐受的一餐，按原饮食医嘱吃，放下手机，留意餐后感受", "保留原餐，只暂停边吃边工作",
           "相似一餐后是否仍胀、是否影响进食", "https://www.nhs.uk/symptoms/bloating/"),
    "备餐": ("食饮有节", "最容易漏哪一餐？有没有过敏、限液、进餐时间或其他饮食医嘱？",
           "按现有饮食计划备一餐，选择本人能耐受的主食、蛋白质食物和熟蔬菜，份量照原计划", "提前收藏一家符合限制的餐食",
           "能否按既定计划吃到这一餐", EDUCATION),
    "情志": ("调畅情志", "是短时紧张还是已持续影响睡眠或工作？目前安全吗？",
           "把最挂心的事写成可以交接的一步，留到合适的时候处理", "只写下一句话", "能否从工作切回休息", EDUCATION),
    "久坐": ("动静结合", "坐久哪里不适？有没有近期受伤、跌倒、活动限制或新肿痛？",
           "在任务间隙放下设备，平稳地换到一个已熟悉且舒适的姿势", "在原座位舒适地调整姿势",
           "原来在意的起身或坐后活动是否受影响", NCCIH+"qigong-what-you-need-to-know"),
}
SHIFTS = {
    "白": ("本班收尾", "第一次任务切换", "本班目标餐前"),
    "夜": ("夜班交接后、准备主睡眠前", "夜班内安全休息时", "夜班前核准原定餐次时"),
    "加": ("实际收工时", "可安全停手的空档", "加班前确认用餐时间时"),
    "休": ("休息日准备睡觉前", "处理家务的间隙", "安排当天餐食时"),
}
# Exact names only. No extrapolation to other species, preparations, or a current local authorization.
PARTS = {
    "党参": ("根", 1), "肉苁蓉（荒漠）": ("肉质茎", 1),
    "铁皮石斛": ("茎", 2), "西洋参": ("根", 2), "黄芪": ("根", 2),
    "灵芝": ("子实体", 3), "山茱萸": ("果实", 3), "天麻": ("块茎", 3), "杜仲叶": ("叶", 4),
    "地黄": ("块根", 1), "麦冬": ("块根", 1), "天冬": ("块根", 1), "化橘红": ("外层果皮", 2),
}
LATER = {"地黄", "麦冬", "天冬", "化橘红"}
RISKS = {
    "西洋参": ("用华法林时先交抗凝团队核实，人体研究有抗凝作用减弱信号，不按同名人参推断。", MSK+"ginseng-american"),
    "灵芝": ("核抗凝与抗血小板药及出血风险，制剂和部位分开对照。", MSK+"reishi-mushroom"),
    "黄芪": ("核自身免疫病和免疫抑制治疗，可能影响用药。", NCCIH+"astragalus"),
    "甘草": ("核甘草酸总来源、高血压、心肾情况和糖皮质激素。", NCCIH+"licorice-root"),
    "人参": ("确认物种，核失眠、血糖和合用药。", NCCIH+"asian-ginseng"),
    "当归": ("核妊娠、抗凝与出血风险。", MSK+"dong-quai"),
    "银杏叶": ("核具体制剂和华法林等用药，不能类推白果。", NCCIH+"providers/digest/herb-drug-interactions"),
}
AMBIGUOUS = {
    "杜仲": "树皮和杜仲叶分开核", "参": "核物种，不能用西洋参或人参代填",
    "石斛": "需核是否铁皮石斛", "肉苁蓉": "需核物种，不能默认荒漠种",
    "灵芝孢子粉": "孢子粉不能套用子实体条目，另核灵芝相关风险", "熟地黄": "另核炮制品",
    "甘草片": "核实是药材饮片还是复方药品，逐项核对甘草及其他成分",
    "枸杞": "需另核物种、产品和合用药，不在两批增补检索范围",
}
PRACTICES = {
    "八段锦": ("活动", "仅复习已学会的两手托天理三焦。双手腹前交叉，缓缓上托再从两侧放下，"
             "保持自然呼吸和舒适幅度。抬肩受限不练这式。",
             "https://www.sport.gov.cn/qgzx/n5407/c875105/content.html"),
    "太极": ("活动", "仅复习老师教过的起势与收势。小幅度缓慢起落，重心放稳，不追求深蹲或单腿动作。",
           NCCIH+"tai-chi-what-you-need-to-know"),
    "印堂": ("紧张", "仅作短时放松。两眉之间的前额中点，避开鼻梁和眼睛。用拇指轻柔画圈，可按资料示例做 2–3 分钟，不必做满。",
           "https://www.mskcc.org/zh-hans/cancer-care/patient-education/acupressure-stress-and-anxiety"),
    "内关": ("恶心", "仅辅助缓解已评估的轻微恶心。手心向上，从腕横纹向肘量本人三横指，"
           "在两条肌腱间用拇指轻柔画圈，可按资料示例做 2–3 分钟，不必做满。",
           "https://www.mskcc.org/cancer-care/patient-education/acupressure-nausea-and-vomiting"),
}


def require(ok):
    if not ok:
        raise ValueError("check input")


def fields(x, keys):
    require(type(x) is dict and set(x) == set(keys.split()))


def choices(x, keys, options):
    for key in keys.split():
        require(type(x[key]) is str and x[key] in options)


def status(x):
    choices(x, "safety", ("clear", "unknown", "urgent", "changed"))
    if x["safety"] != "clear":
        return dict(state="triage_first", action="停止安排，先重新分诊。紧急情况立即求助。")
    return None


def interview(x):
    fields(x, "goal safety record")
    if stop := status(x):
        return stop
    choices(x, "goal", GOALS)
    choices(x, "record", ("none", "same", "different", "uncertain"))
    theme, question, *_, link = GOALS[x["goal"]]
    prompts = {"none": "没有面诊结论，不定证。整理症状时间线，必要时面诊。",
               "same": "逐项对照证名、原症状、治法与今天的变化，旧证不能自动沿用。",
               "different": "把不符合旧证的变化单列，先核是否需要重新看诊，不照搬旧方案。",
               "uncertain": "先找面诊原文，区分用户猜测、体质描述与证候。"}
    return dict(state="history_only", theme=theme, question=question, next=prompts[x["record"]],
                source=link, limit="仅整理问诊要点。未执行诊断、辨证或处方。")


FOODS = (("米饭", "馒头", "面条", "杂粮饭"), ("豆腐", "蒸蛋", "鸡肉", "鱼肉"),
         ("熟青菜", "熟西兰花", "熟白菜", "熟胡萝卜"))
MEALS = {
    "家里": ("按原饮食计划从家常饭选一组耐受的搭配", "沿用家里已核过的简餐"),
    "食堂": ("从能耐受的菜里选熟悉主食、一份蛋白质食物和蔬菜，先核配料", "选已核配料的固定窗口"),
    "外卖": ("在已核过配料的店按原计划搭餐，酱料另放，份量照原医嘱", "提前收藏一份符合限制的餐食"),
    "素食": ("只用已核过的素食搭配，核蛋白质来源和过敏原", "备一份已核可吃的素食简餐"),
}


def week(x):
    require(type(x) is dict)
    fields(x, "goal shifts safety eligible" + (" meal" if "meal" in x else "")
           + (" foods" if "foods" in x else ""))
    if stop := status(x):
        return stop
    choices(x, "goal", GOALS)
    require(type(x["eligible"]) is bool)
    shifts = x["shifts"]
    require(type(shifts) is str and len(shifts) == 7 and set(shifts) <= SHIFTS.keys())
    if not x["eligible"]:
        return dict(state="check_limits", action="先核年龄、活动能力、过敏、饮食和医嘱限制。")
    goal = x["goal"]
    theme, _, action, small, metric, link = GOALS[goal]
    if "meal" in x:
        require(goal in ("脾胃", "备餐"))
        choices(x, "meal", MEALS)
        main, quick = MEALS[x["meal"]]
        action = main if goal == "备餐" else main+"，暂停工作再吃"
        small = quick if goal == "备餐" else "用熟悉的一餐，先把手机放下"
    if "foods" in x:
        foods = x["foods"]
        require(goal in ("备餐", "脾胃") and type(foods) is list and len(foods) == 3)
        require(all(item in group for item,group in zip(foods, FOODS)))
        require(x.get("meal") != "素食" or foods[1] == "豆腐")
        action += "。仅用本次核过的示例搭配（"+"、".join(foods)+"），另核配料和交叉接触。"
    slot = 0 if goal in ("睡眠", "情志") else 2 if goal in ("脾胃", "备餐") else 1
    days = [dict(day=n, shift=k, when=SHIFTS[k][slot], plan=small if k == "加" else action)
            for n, k in enumerate(shifts, 1)]
    days[0]["review"] = "先记一次相似班次的状态和希望改变的事情。"
    days[2]["review"] = "做不到先问阻力，换成忙时版本，别叠加新的干预。"
    days[6]["review"] = "按相似班次比较执行、目标、不适和漏记，另核同期变化。"
    return dict(state="one_habit", theme=theme, days=days, usual=action, fallback=small, track=metric,
                review="先记类似班次起点，每次观察后记录，第三次看负担，第七次决定是否保留。",
                stop="不适、功能下降或影响安全随时停下复评，不等满七天。",
                source=link, limit="日程是执行示例，不是治疗周期或指南处方。")


def tea(x):
    fields(x, "items form taken safety risks" + (" products" if type(x) is dict and "products" in x else ""))
    if stop := status(x):
        return stop
    choices(x, "form", ("茶饮", "药膳", "浓缩", "普通食物", "复方", "不明"))
    choices(x, "taken", ("planned", "used", "unknown"))
    values, risks = x["items"], x["risks"]
    require(type(values) is list and 1 <= len(values) <= 24 and type(risks) is list)
    require(all(type(v) is str and v in RISK_TAGS for v in risks))
    require(len(risks) == len(set(risks)))
    products = x.get("products", [1]*len(values))
    require(type(products) is list and len(products) == len(values))
    require(all(type(n) is int for n in products) and products[0] == 1)
    require(all(b in (a, a+1) for a,b in zip(products, products[1:])))
    rows = []
    for i, v in enumerate(values, 1):
        require(type(v) is str and v in INGREDIENTS)
        prior = [j for j, old in enumerate(values[:i-1], 1) if v != "?" and v == old]
        row = dict(position=i, product=products[i-1], item=v, repeat=bool(prior),
                   earlier=prior, across=any(products[j-1] != products[i-1] for j in prior))
        if v in PARTS:
            part, page = PARTS[v]
            row.update(part=part, catalog=(NHC24 if v in LATER else NHC23)+"#page="+str(page))
        if v in AMBIGUOUS:
            row.update(identity=AMBIGUOUS[v])
        if v in RISKS:
            note, link = RISKS[v]
            row.update(check=note, source=link)
        rows.append(row)
    pending = [r["position"] for r in rows if "catalog" not in r]
    uncovered = [r["position"] for r in rows if "check" not in r]
    state = {"planned": "hold_addition", "used": "review_exposure", "unknown": "confirm_use"}[x["taken"]]
    action = {"planned": "拟新增的药茶或补品先缓加。日常食物另核原有饮食医嘱。",
              "used": "先核实服产品、时间、用量和当前反应，疑似误服、过量或严重反应立即求助。"
                      "在专业核对前不要自行追加，不擅改处方。",
              "unknown": "先确认是否已经用过和当前状态，再决定下一步。"}[x["taken"]]
    priority = []
    for row in rows:
        name = row["item"]
        if name == "西洋参" and "抗凝" in risks:
            priority.append("西洋参需核具体抗凝药。华法林的健康志愿者研究不能外推所有药或制剂。")
            row["study"] = "https://pubmed.ncbi.nlm.nih.gov/15238367/"
        if name in ("灵芝", "当归", "银杏叶") and set(risks) & {"抗凝", "抗血小板", "围手术期"}:
            priority.append(name+"须按制剂逐一核出血相关资料与实际用药。")
        if name == "黄芪" and "免疫抑制" in risks:
            priority.append("黄芪和免疫抑制治疗需先交处方团队核对。")
        if name in ("甘草", "甘草片") and set(risks) & {"高血压", "肝肾", "长期"}:
            priority.append("先核实际甘草制品、甘草酸来源与血压心肾风险。")
            row["related"] = RISKS["甘草"][1]
    if any(r["across"] for r in rows):
        priority.append("不同产品有同名成分，核对是否同一物种、部位及累计用量。")
    if not risks or "不明" in risks or "?" in values or x["form"] == "不明":
        priority.append("存在未核信息，先查清个人条件、产品与用药清单。")
    if x["form"] in ("浓缩", "复方"):
        priority.append("核单独产品说明与全部成分，目录不能覆盖这种产品。")
    return dict(state=state, action=action, form=x["form"], entries=rows, risks=risks, priority=list(dict.fromkeys(priority)),
                unresolved_catalog=pending, no_specific_warning=uncovered,
                next="核物种、部位、炮制、制法、剂量、完整用药和个人条件。处方药、特殊人群、"
                     "用药资料不齐或拟长期用，先请药师或医生核对。",
                limit="仅两批中国大陆增补条目与部分风险入口，未查现行全目录、个人禁忌或全部相互作用。"
                      "空白不是安全，入目录不能外推提取物、长期饮用或疗效，不能靠错开时间消除风险。")


# The classification notice supports these names, not a questionnaire, score or therapy.
TYPES = {
    "平和质": "记录稳定时的生活节奏，核对这次哪里不同。",
    "气虚质": "分开记录困倦、无力和活动后气短，新发气短先分诊。",
    "阳虚质": "观察怕冷是否新出现、是否影响活动，勿据此自行温补。",
    "阴虚质": "区分口干、明显口渴和夜间出汗，核用药与变化。",
    "痰湿质": "分开记录餐后胀、打瞌睡和新水肿，不能按同一原因处理。",
    "湿热质": "核发热、疼痛与排尿变化，不用清热药茶代替评估。",
    "血瘀质": "核痛的位置、变化与出血风险，不能据此判断有血栓或自行活血。",
    "气郁质": "对照工作压力、睡眠和功能变化，核现实支持与安全。",
    "特禀质": "核已知过敏、触发物和反应，别自行试吃可疑食材。",
}


def constitution(x):
    fields(x, "types evidence safety")
    if stop := status(x):
        return stop
    choices(x, "evidence", ("report", "self", "unknown"))
    names = x["types"]
    require(type(names) is list and len(names) <= len(TYPES))
    require(all(type(n) is str and n in TYPES for n in names) and len(names) == len(set(names)))
    documented = x["evidence"] == "report" and bool(names)
    return dict(state="review_record" if documented else "verify_report",
                revisit={n: TYPES[n] for n in names} if documented else {},
                next="核原报告日期、评估方法、主次及兼夹，逐项保留，另核目前主诉。"
                     if documented else "先说最困扰的具体表现。自测和体质猜测不能当作辨证依据。",
                source="https://www.samr.gov.cn/xw/sj/art/2026/art_bbc0d96fbbb741a2a66d2f4f7a44fd82.html",
                limit="国标发布介绍仅用于核对九类名称。问题是复诊提示，不执行国标计分或判断当前证型。")


def practice(x):
    fields(x, "method goal safety adult checks trained")
    if stop := status(x):
        return stop
    choices(x, "method", PRACTICES)
    choices(x, "goal", ("活动", "紧张", "恶心"))
    choices(x, "checks", ("clear", "risk", "unknown"))
    require(type(x["adult"]) is bool and type(x["trained"]) is bool)
    method = x["method"]
    purpose, detail, source = PRACTICES[method]
    movement = purpose == "活动"
    if purpose != x["goal"]:
        return dict(state="different_goal", action="先确认目标与证据，勿套用。")
    if not x["adult"] or x["checks"] != "clear":
        return dict(state="defer", action="暂不操作，先核活动限制、受伤与跌倒风险。" if movement else
                    "暂不按揉。先核皮肤、损伤、出血、感觉及其他医嘱限制。")
    if movement and not x["trained"]:
        return dict(state="learn_first", action="先看可靠示范并请合格老师指导，先学一种，不凭文字自行模仿。", source=source)
    return dict(state="optional", method=method, detail=detail, source=source,
                stop="出现痛、麻、头晕或其他不适立即停下重新分诊。定位不清不按，禁止针刺或强压。",
                limit="仅供舒适与日常活动，不替代诊疗，不能由短时感受推断病因或长期疗效。")


def totals(x):
    fields(x, "days done goal harm safety")
    if stop := status(x):
        return stop
    n, done, goal = x["days"], x["done"], x["goal"]
    require(all(type(v) is int for v in (n, done, goal)) and 1 <= n <= 31)
    require(0 <= done <= n and 0 <= goal <= n)
    choices(x, "harm", ("y", "n", "?"))
    if x["harm"] != "n":
        return dict(state="reassess" if x["harm"] == "y" else "check_harm",
                    action="先核新不适或缺失的安全记录，不据汇总天数加量。")
    return dict(state="bounds_only", min_both=max(0, done+goal-n), max_both=min(done, goal),
                limit="只计算同一完整窗口内两项已知总数的交集范围。不能据此还原日期、班次或证明疗效。")


def follow(x):
    fields(x, "done goal harm shifts changed safety")
    if stop := status(x):
        return stop
    require(type(x["changed"]) is bool)
    shifts = x["shifts"]
    require(type(shifts) is str and 1 <= len(shifts) <= 31 and set(shifts) <= SHIFTS.keys())
    for key in ("done", "goal", "harm"):
        v = x[key]
        require(type(v) is str and len(v) == len(shifts) and set(v) <= set("yn?"))
    def tally(shift):
        ids = [i for i, value in enumerate(shifts) if shift is None or shift == value]
        table = {k: {symbol: sum(x[k][i] == symbol for i in ids) for symbol in "yn?"}
                 for k in ("done", "goal", "harm")}
        return dict(days=len(ids), counts=table, both=sum(x["done"][i] == x["goal"][i] == "y" for i in ids))
    if "y" in x["harm"]:
        state, action = "reassess", "暂停新增调养，先核不适与紧迫性，不自行停处方。"
    elif "?" in x["harm"]:
        state, action = "check_harm", "先补问未记录时有没有不适，无法确认就保留未知。"
    elif "?" in x["done"]+x["goal"]:
        state, action = "missing", "漏记单列，先简化记录。"
    elif x["changed"] or len(set(shifts)) > 1:
        state, action = "separate", "按同班次、相似负荷分开看，另核同期变化。"
    elif "n" in x["done"]:
        state, action = "simplify", "问做不到的原因，下次只试忙时版本。"
    elif "n" in x["goal"]:
        state, action = "review_goal", "核实际目标和功能是否仍受影响，必要时就诊，不自行加方。"
    else:
        state, action = "discuss", "只说明记录期达标，确认安全和负担后再讨论是否保留。"
    return dict(state=state, action=action, total=tally(None), changed=x["changed"],
                by_shift={k: tally(k) for k in SHIFTS if k in shifts},
                limit="同日执行且达标记为 both。漏记不计失败，个体日志不证明疗效或因果。")


INGREDIENTS = set(PARTS) | set(RISKS) | set(AMBIGUOUS) | {"?"}
RISK_TAGS = {"抗凝", "抗血小板", "免疫抑制", "高血压", "肝肾", "孕哺", "儿童", "过敏",
             "围手术期", "糖尿病", "在用药", "不明", "长期"}
MODES = dict(totals=totals, constitution=constitution, interview=interview, week=week, tea=tea, practice=practice, follow=follow)

# --- v13.0.0 / v15.3 Integrated Chinese-Western Medicine & 6-Tier Product Safeguards ---
ITEM_TIERS = {
    "everyday_food": "普通食品/日常食材（核原有饮食、过敏及慢病限制）",
    "food_herb_catalog": "食药物质原品（核物种、部位、炮制与制法；入目录仅代表食品原料资格，不证明长期安全，不外推浓缩提取物）",
    "medicinal_herb": "中药材/饮片（非普通食品，须核物种、部位、炮制、用量、频次及合用药，不按旧体质或舌照自用）",
    "concentrated_extract": "浓缩提取物/胶囊（不在食药物质原品目录覆盖范围内，须重点核合用风险与肝肾安全）",
    "patent_medicine": "中成药/复方（须核完整成分表及潜在西药复方成分，勿按单味药推断）",
    "decoction_prescription": "汤方/其他处方制品（线上不能辨证开方或改方，须面诊核实）",
}

MED_ALIASES = {
    "cyclosporine": "cyclosporine", "ciclosporin": "cyclosporine", "环孢素": "cyclosporine",
    "tacrolimus": "tacrolimus", "他克莫司": "tacrolimus",
    "warfarin": "warfarin", "华法林": "warfarin",
    "apixaban": "apixaban", "阿哌沙班": "apixaban",
    "rivaroxaban": "rivaroxaban", "利伐沙班": "rivaroxaban",
    "dabigatran": "dabigatran", "达比加群": "dabigatran", "达比加群酯": "dabigatran",
    "edoxaban": "edoxaban", "艾多沙班": "edoxaban",
    "aspirin": "aspirin", "阿司匹林": "aspirin",
    "clopidogrel": "clopidogrel", "氯吡格雷": "clopidogrel",
    "ticagrelor": "ticagrelor", "替格瑞洛": "ticagrelor",
    "ibuprofen": "ibuprofen", "布洛芬": "ibuprofen",
    "naproxen": "naproxen", "萘普生": "naproxen",
    "diclofenac": "diclofenac", "双氯芬酸": "diclofenac", "双氯芬酸钠": "diclofenac", "双氯芬酸钾": "diclofenac",
    "atorvastatin": "atorvastatin", "阿托伐他汀": "atorvastatin",
    "simvastatin": "simvastatin", "辛伐他汀": "simvastatin",
    "rosuvastatin": "rosuvastatin", "瑞舒伐他汀": "rosuvastatin", "罗苏伐他汀": "rosuvastatin",
    "corticosteroid": "corticosteroid", "糖皮质激素": "corticosteroid",
    "prednisone": "corticosteroid", "泼尼松": "corticosteroid",
    "dexamethasone": "corticosteroid", "地塞米松": "corticosteroid",
    "sertraline": "sertraline", "舍曲林": "sertraline",
    "fluoxetine": "fluoxetine", "氟西汀": "fluoxetine",
    "escitalopram": "escitalopram", "艾司西酞普兰": "escitalopram",
    "citalopram": "citalopram", "西酞普兰": "citalopram",
    "paroxetine": "paroxetine", "帕罗西汀": "paroxetine",
    "venlafaxine": "venlafaxine", "文拉法辛": "venlafaxine",
    "duloxetine": "duloxetine", "度洛西汀": "duloxetine",
    "tramadol": "tramadol", "曲马多": "tramadol",
    "dextromethorphan": "dextromethorphan", "右美沙芬": "dextromethorphan", "氢溴酸右美沙芬": "dextromethorphan",
    "pseudoephedrine": "pseudoephedrine", "伪麻黄碱": "pseudoephedrine", "盐酸伪麻黄碱": "pseudoephedrine",
    "caffeine": "caffeine", "咖啡因": "caffeine",
    "phenylephrine": "phenylephrine", "去氧肾上腺素": "phenylephrine",
}

HERB_ALIASES = {
    "西洋参": "西洋参", "american ginseng": "西洋参", "花旗参": "西洋参",
    "黄芪": "黄芪", "astragalus": "黄芪",
    "灵芝": "灵芝", "灵芝孢子粉": "灵芝", "reishi": "灵芝",
    "当归": "当归", "dong quai": "当归",
    "人参": "人参", "红参": "人参", "panax ginseng": "人参", "asian ginseng": "人参",
    "甘草": "甘草", "甘草片": "甘草", "licorice": "甘草",
    "银杏叶": "银杏叶", "ginkgo": "银杏叶",
    "丹参": "丹参", "danshen": "丹参",
    "三七": "三七", "田七": "三七", "notoginseng": "三七",
    "红曲": "红曲", "red yeast rice": "红曲",
    "麻黄": "麻黄", "ephedra": "麻黄",
    "何首乌": "何首乌", "制何首乌": "何首乌", "polygonum multiflorum": "何首乌",
    "圣约翰草": "圣约翰草", "贯叶连翘": "圣约翰草", "st johns wort": "圣约翰草",
    "st. john's wort": "圣约翰草", "st john's wort": "圣约翰草", "st_johns_wort": "圣约翰草",
    "蔓越莓": "蔓越莓", "cranberry": "蔓越莓",
    "枸杞": "枸杞", "宁夏枸杞": "枸杞", "goji": "枸杞", "wolfberry": "枸杞",
    "姜黄": "姜黄", "姜黄素": "姜黄", "turmeric": "姜黄", "curcumin": "姜黄",
    "大蒜提取物": "大蒜提取物", "garlic extract": "大蒜提取物",
}

_DOACS = ("apixaban", "rivaroxaban", "dabigatran", "edoxaban")
_ANTIPLATELETS = ("aspirin", "clopidogrel", "ticagrelor")
_SEROTONERGIC = ("sertraline", "fluoxetine", "escitalopram", "citalopram", "paroxetine",
                 "venlafaxine", "duloxetine", "tramadol", "dextromethorphan")
_STATINS = ("atorvastatin", "simvastatin", "rosuvastatin")

# 4-tier evidence bridge: direct_human_evidence | class_or_mechanistic_inference | conflicting_evidence | not_covered
BRIDGE_RULES = {
    ("西洋参", "warfarin"): (
        "direct_human_evidence",
        "健康志愿者随机对照试验（Yuan 2004, PMID 15238367）提示西洋参可减弱华法林抗凝作用，须交抗凝团队核实，不能外推所有抗凝药或制剂。",
        PUBMED_AG,
    ),
    ("圣约翰草", "warfarin"): (
        "direct_human_evidence",
        "官方明确警示华法林期间避免合用圣约翰草，可降低抗凝疗效并增加血栓风险。",
        NHS + "warfarin/",
    ),
    ("圣约翰草", "cyclosporine"): (
        "direct_human_evidence",
        "人体临床证据提示圣约翰草可显著降低环孢素血药浓度、增加移植排异或治疗失败风险。",
        NCCIH + "st-johns-wort",
    ),
    ("圣约翰草", "tacrolimus"): (
        "direct_human_evidence",
        "人体临床资料提示圣约翰草强诱导 CYP3A4/P-gp，可降低他克莫司血药浓度。",
        NCCIH + "st-johns-wort",
    ),
    ("银杏叶", "warfarin"): (
        "direct_human_evidence",
        "人体临床与观察资料提示银杏叶制剂与华法林合用存在重大出血风险信号，须核具体制剂，且不类推白果。",
        NCCIH + "providers/digest/herb-drug-interactions",
    ),
    ("丹参", "warfarin"): (
        "direct_human_evidence",
        "临床报告与药理综述（Chan 2001, PMID 11302416）提示丹参可增强华法林抗凝作用并升高出血风险，须交抗凝团队核实。",
        PUBMED_DANSHEN,
    ),
    ("甘草", "corticosteroid"): (
        "direct_human_evidence",
        "人体资料提示甘草酸可影响皮质类固醇代谢并增加低钾血症、水钠潴留与高血压风险。",
        NCCIH + "licorice-root",
    ),
    ("人参", "warfarin"): (
        "conflicting_evidence",
        "亚洲人参与华法林合用的临床研究结果不一致，未核实前不自行加用或擅改抗凝剂量。",
        NCCIH + "providers/digest/herb-drug-interactions",
    ),
    ("蔓越莓", "warfarin"): (
        "conflicting_evidence",
        "蔓越莓制品与华法林相互作用临床报告存在分歧，须核具体摄入形态并监测 INR。",
        NCCIH + "providers/digest/herb-drug-interactions",
    ),
    ("枸杞", "warfarin"): (
        "case_signal",
        "病例信号提示枸杞（尤其浓缩茶/提取物或大量长期饮用）可能增强华法林抗凝作用，须核实摄入量并监测 INR。",
        NCCIH + "providers/digest/herb-drug-interactions",
    ),
    ("姜黄", "warfarin"): (
        "class_or_mechanistic_inference",
        "药理及个案线索提示浓缩姜黄/姜黄素补充剂可能增加抗凝出血风险，勿将日常微量调味等同于浓缩提取物。",
        NCCIH + "providers/digest/herb-drug-interactions",
    ),
    ("大蒜提取物", "warfarin"): (
        "class_or_mechanistic_inference",
        "浓缩大蒜补充剂存在抗血小板与出血信号提示，抗凝/围手术期须与医生药师核对。",
        NCCIH + "providers/digest/herb-drug-interactions",
    ),
}
for _imm in ("cyclosporine", "tacrolimus"):
    BRIDGE_RULES[("黄芪", _imm)] = (
        "class_or_mechanistic_inference",
        "免疫调节机制及类别推断提示黄芪（尤以浓缩提取物为甚）可能干扰免疫抑制治疗，须先交处方团队核对。",
        NCCIH + "astragalus",
    )
for _st in _STATINS:
    BRIDGE_RULES[("红曲", _st)] = (
        "direct_human_evidence",
        "红曲可能含与洛伐他汀结构相同的莫纳可林 K，与他汀叠用增加横纹肌溶解与肝损伤风险。",
        NCCIH + "red-yeast-rice",
    )
for _doac in _DOACS:
    BRIDGE_RULES[("西洋参", _doac)] = (
        "conflicting_evidence",
        "华法林健康志愿者数据不能直接外推直接口服抗凝药，证据不足且存不确定性，须交抗凝团队复核。",
        PUBMED_AG,
    )
for _bleed in ("warfarin", *_DOACS, *_ANTIPLATELETS):
    BRIDGE_RULES[("灵芝", _bleed)] = (
        "class_or_mechanistic_inference",
        "机制及临床个案线索提示灵芝制品可能影响血小板聚集并增加出血风险，制剂与部位须分开对照。",
        MSK + "reishi-mushroom",
    )
    BRIDGE_RULES[("当归", _bleed)] = (
        "class_or_mechanistic_inference",
        "机制与个案线索提示当归补充剂可能增加抗凝或抗血小板药物相关出血风险。",
        MSK + "dong-quai",
    )
    BRIDGE_RULES[("三七", _bleed)] = (
        "class_or_mechanistic_inference",
        "药理及类别线索提示三七制品可影响凝血与血小板功能，勿自行与抗凝或抗血小板药叠用。",
        MSK + "yunnan-baiyao",
    )
for _bleed in (*_DOACS, *_ANTIPLATELETS):
    BRIDGE_RULES[("丹参", _bleed)] = (
        "class_or_mechanistic_inference",
        "类别及药理推断提示丹参制品与直接口服抗凝药或抗血小板药合用可能增加出血风险。",
        PUBMED_DANSHEN,
    )
    BRIDGE_RULES[("银杏叶", _bleed)] = (
        "class_or_mechanistic_inference",
        "类别线索提示银杏叶制剂与抗血小板药或直接口服抗凝药合用存在出血风险，不类推白果。",
        NCCIH + "providers/digest/herb-drug-interactions",
    )
for _nsaid in ("ibuprofen", "naproxen", "diclofenac"):
    BRIDGE_RULES[("银杏叶", _nsaid)] = (
        "class_or_mechanistic_inference",
        "类别线索提示银杏叶制剂与口服 NSAID 合用可能叠加出血风险。",
        NCCIH + "providers/digest/herb-drug-interactions",
    )
for _ser in _SEROTONERGIC:
    BRIDGE_RULES[("圣约翰草", _ser)] = (
        "class_or_mechanistic_inference",
        "类别及机制警示圣约翰草与血清素能药物合用存在血清素综合征及代谢诱导风险，勿自行加用。",
        NCCIH + "st-johns-wort",
    )
for _symp in ("pseudoephedrine", "caffeine", "phenylephrine", "sertraline", "fluoxetine", "venlafaxine", "duloxetine"):
    BRIDGE_RULES[("麻黄", _symp)] = (
        "class_or_mechanistic_inference",
        "拟交感/兴奋叠加机制提示高血压危象、心律失常与卒中风险，严禁合用或用于提神。",
        NCCIH + "ephedra",
    )

HERB_SELF_ALERTS = {
    "何首乌": ("口服何首乌及其制剂存在明确肝损伤风险（Liu 2019, PMID 31920657），切勿自行长期服用；出现乏力、尿黄或黄疸即停用就医。", PUBMED_HSW),
    "麻黄": ("麻黄含麻黄碱类生物碱，关联高血压、心梗、心律失常与卒中风险（NCCIH；Andraws 2005, PMID 15991150；Haller & Benowitz 2000, PMID 11117974），严禁自行用于提神或减重。", NCCIH + "ephedra"),
    "红曲": ("红曲制品中莫纳可林 K 含量波动大且存在橘霉素污染风险，切勿替代规范降脂治疗或与他汀叠用。", NCCIH + "red-yeast-rice"),
    "甘草": ("核甘草酸总来源、血压、血钾、心肾功能，避免长期大剂量摄入。", NCCIH + "licorice-root"),
}

FOUR_EXAM_KEYS = ("inspection", "auscultation", "inquiry", "palpation")
PLACEHOLDERS = {
    "?", "？", "*", "不明", "未知", "unknown", "none", "n/a", "null", "-",
    "不详", "无", "待核", "同上", "未填", "不清楚", "不确定", "待确认",
    "其他", "缺失", "未核实", "未核", "缺", "na", "nil",
}


def _is_placeholder(val):
    if val is None:
        return True
    s = val.strip()
    return (not s) or bool(set(s) & {"?", "？", "*"}) or s.casefold() in PLACEHOLDERS


def _clean_text(value, limit=80):
    require(type(value) is str and 0 < len(value) <= limit and all(c.isprintable() for c in value) and bool(value.strip()))
    return value.strip()


def integrate(x):
    """Structured Chinese-Western integration, four-exam boundary, and practice follow-up check."""
    require(type(x) is dict)
    required_keys = {"safety", "current_meds", "tcm_items", "restrictions_checked", "prescription_requested"}
    optional_keys = {
        "constitution_report", "clinician_syndrome", "four_exams", "practice_followup",
        "risk_tags", "integration_path", "prior_item_name",
    }
    require(required_keys <= set(x) and set(x) <= (required_keys | optional_keys))
    if stop := status(x):
        return stop

    int_path = x.get("integration_path", "planned_addition")
    require(int_path in ("planned_addition", "already_using", "name_corrected", "product_switched"))
    prior_item_name = x.get("prior_item_name")
    require(prior_item_name is None or bool(_clean_text(prior_item_name)))

    require(type(x["restrictions_checked"]) is bool and type(x["prescription_requested"]) is bool)
    current_meds = x["current_meds"]
    tcm_items = x["tcm_items"]
    require(type(current_meds) is list and len(current_meds) <= 24)
    require(type(tcm_items) is list and len(tcm_items) <= 24)

    norm_meds = []
    for m in current_meds:
        raw = _clean_text(m)
        canon = MED_ALIASES.get(raw.casefold(), raw.casefold())
        norm_meds.append(dict(input=raw, canonical=canon))

    risk_tags = x.get("risk_tags", [])
    require(type(risk_tags) is list and all(type(t) is str and t in RISK_TAGS for t in risk_tags)
            and len(risk_tags) == len(set(risk_tags)))

    # 1. Four-exam & syndrome/constitution separation
    const_rep = x.get("constitution_report", "none")
    clin_syn = x.get("clinician_syndrome", "none")
    require(const_rep in ("none", "report", "self", "unknown"))
    require(clin_syn in ("none", "same", "different", "uncertain"))

    missing_four_exams = []
    tongue_photo_only = False
    syndrome_notes = []
    if "four_exams" in x:
        fe = x["four_exams"]
        fields(fe, "inspection auscultation inquiry palpation tongue_photo_only")
        require(all(type(v) is bool for v in fe.values()))
        missing_four_exams = [k for k in FOUR_EXAM_KEYS if not fe[k]]
        tongue_photo_only = fe["tongue_photo_only"]
        if tongue_photo_only:
            syndrome_notes.append("单张舌象照片或局部望诊无法替代完整望闻问切四诊合参，禁止据此定证或开方。")
        elif missing_four_exams:
            syndrome_notes.append("线上缺少完整四诊信息（缺失：" + "、".join(missing_four_exams) + "），不能线上辨证定型。")
    if const_rep == "report":
        syndrome_notes.append("既往体质报告不等于本次当前证型，须核原报告日期、方法与本次新发症状的差异。")
    elif const_rep in ("self", "unknown"):
        syndrome_notes.append("自测或未核实的体质标签不能作为辨证或用药依据。")
    if clin_syn == "different":
        syndrome_notes.append("本次主诉与既往面诊证型不一致，不得沿用旧方，须重新面诊评估。")
    elif clin_syn in ("none", "uncertain"):
        syndrome_notes.append("无明确且与本次匹配的近期面诊证型记录，不作辨证与处方推断。")

    # 2. Practice follow-up & confounding guard
    block_escalation = False
    confounded_attribution = False
    practice_notes = []
    new_practice_symptom = False
    if "practice_followup" in x:
        pf = x["practice_followup"]
        fields(pf, "method new_symptom escalation_requested other_changes")
        _clean_text(pf["method"])
        for k in ("new_symptom", "escalation_requested", "other_changes"):
            require(type(pf[k]) is bool)
        confounded_attribution = pf["other_changes"]
        if pf["new_symptom"]:
            new_practice_symptom = True
            block_escalation = True
            practice_notes.append("练功或调养期间出现新发不适（如关节痛、头晕、心悸等），须立即暂停加量或进阶并优先重新分诊评估。")
        if pf["other_changes"]:
            practice_notes.append("同期存在班次、作息、负荷或用药等其他变量变化，不能把短期体感归因于单一练功或调养动作。")
            if pf["escalation_requested"]:
                block_escalation = True
                practice_notes.append("存在混杂变化且未完成复评，不支持盲目加量或增加动作难度。")

    # 3. Classify TCM items & evaluate 4-tier Western herb-drug evidence bridge + risk_tags
    item_reports = []
    interactions = []
    self_alerts = []
    identity_gaps = []
    risk_tag_warnings = []
    has_prescription_item = False
    has_used = False
    has_unknown_taken = False
    has_non_food_risk_item = False
    has_unverified_herb = False

    if "不明" in risk_tags:
        risk_tag_warnings.append("存在未核实的个体风险标签（不明），须先查清基础病、过敏与完整用药清单。")

    for idx, it in enumerate(tcm_items, 1):
        require(type(it) is dict)
        req_it = {"name", "tier", "species", "part", "processing", "form", "taken"}
        opt_it = {"dose_text", "frequency"}
        require(req_it <= set(it) and set(it) <= (req_it | opt_it))
        name = _clean_text(it["name"])
        tier = it["tier"]
        require(type(tier) is str and tier in ITEM_TIERS)
        taken = it["taken"]
        require(taken in ("planned", "used", "unknown"))
        species = _clean_text(it["species"]) if it["species"] is not None else None
        part = _clean_text(it["part"]) if it["part"] is not None else None
        processing = _clean_text(it["processing"]) if it["processing"] is not None else None
        form = _clean_text(it["form"]) if it["form"] is not None else None
        dose_text = _clean_text(it["dose_text"]) if it.get("dose_text") is not None else None
        frequency = _clean_text(it["frequency"]) if it.get("frequency") is not None else None

        canon_herb = HERB_ALIASES.get(name.casefold(), name)
        item_gaps = []
        if _is_placeholder(name):
            item_gaps.append("unidentified_item_name")
            has_unverified_herb = True
        if tier != "everyday_food":
            has_non_food_risk_item = True
            if _is_placeholder(species):
                item_gaps.append("species")
            if _is_placeholder(part):
                item_gaps.append("part")
            if _is_placeholder(processing):
                item_gaps.append("processing")
            if _is_placeholder(form):
                item_gaps.append("form")
            if tier == "food_herb_catalog" and name not in PARTS:
                item_gaps.append("not_in_nhc_2023_2024_catalog")
                has_unverified_herb = True
            if canon_herb in RISKS and canon_herb not in HERB_SELF_ALERTS:
                note, src = RISKS[canon_herb]
                self_alerts.append(dict(position=idx, item=name, canonical=canon_herb, warning=note, source=src))
        if name in AMBIGUOUS:
            item_gaps.append("ambiguous_name:" + AMBIGUOUS[name])
        if item_gaps:
            identity_gaps.append(dict(position=idx, name=name, missing=item_gaps))

        if tier == "decoction_prescription":
            has_prescription_item = True
        if taken == "used":
            has_used = True
        elif taken == "unknown":
            has_unknown_taken = True

        if canon_herb in HERB_SELF_ALERTS:
            msg, src = HERB_SELF_ALERTS[canon_herb]
            self_alerts.append(dict(position=idx, item=name, canonical=canon_herb, warning=msg, source=src))

        # Apply explicit risk_tags checks per item
        if risk_tags and (tier != "everyday_food" or canon_herb in HERB_ALIASES or _is_placeholder(name)):
            tag_set = set(risk_tags)
            if canon_herb == "黄芪" and "免疫抑制" in tag_set:
                risk_tag_warnings.append("黄芪与免疫抑制风险标签冲突，须先交处方团队核实。")
            if canon_herb in ("西洋参", "灵芝", "当归", "丹参", "三七", "银杏叶") and tag_set & {"抗凝", "抗血小板", "围手术期"}:
                risk_tag_warnings.append(f"{name}与抗凝/抗血小板/围手术期风险并存，须逐项核出血风险。")
            if canon_herb == "甘草" and tag_set & {"高血压", "肝肾", "长期"}:
                risk_tag_warnings.append("甘草制品与高血压/肝肾/长期使用风险并存，须核甘草酸来源与血钾。")
            if tag_set & {"孕哺", "儿童", "肝肾", "过敏", "抗凝", "抗血小板", "免疫抑制", "围手术期", "在用药", "长期"}:
                risk_tag_warnings.append(f"存在重点风险标签（{'、'.join(sorted(tag_set))}），新增非普通食材类条目 {name} 须交医生或药师核对。")

        for med in norm_meds:
            key = (canon_herb, med["canonical"])
            if key in BRIDGE_RULES:
                ev_tier, summary, src = BRIDGE_RULES[key]
                interactions.append(dict(
                    tcm_item=name,
                    tcm_canonical=canon_herb,
                    tcm_tier=tier,
                    western_med=med["input"],
                    western_canonical=med["canonical"],
                    evidence_tier=ev_tier,
                    summary=summary,
                    source=src,
                ))
            elif tier != "everyday_food" or canon_herb in HERB_ALIASES or _is_placeholder(name):
                interactions.append(dict(
                    tcm_item=name,
                    tcm_canonical=canon_herb,
                    tcm_tier=tier,
                    western_med=med["input"],
                    western_canonical=med["canonical"],
                    evidence_tier="not_covered",
                    summary="未收录该草药/补品与在用西药的对照条目；空白不等于安全，须核具体物种、部位、炮制、制剂并交药师复核。",
                    source=NCCIH + "tips/tips-how-herbs-can-interact-with-medicines",
                ))

        catalog_entry = None
        if name in PARTS:
            p_part, p_page = PARTS[name]
            catalog_entry = dict(
                part=p_part,
                source=(NHC24 if name in LATER else NHC23) + "#page=" + str(p_page),
                catalog_covers_tier=(tier == "food_herb_catalog"),
            )
        item_reports.append(dict(
            position=idx, name=name, canonical=canon_herb, tier=tier,
            tier_boundary=ITEM_TIERS[tier], taken=taken,
            species=species, part=part, processing=processing, form=form,
            dose_text=dose_text, frequency=frequency,
            catalog=catalog_entry, identity_gaps=item_gaps,
        ))

    # Detect duplicate TCM components across multiple items (same_component_overlap)
    seen_canon = {}
    duplicate_components = []
    for rep in item_reports:
        ck = rep["canonical"]
        if not _is_placeholder(ck):
            if ck in seen_canon:
                duplicate_components.append(dict(canonical=ck, positions=[seen_canon[ck], rep["position"]]))
            else:
                seen_canon[ck] = rep["position"]

    path_notes = []
    if int_path == "name_corrected":
        path_notes.append(
            f"药名/材料名已更正" + (f"（原记录：{prior_item_name}）" if prior_item_name else "")
            + "，原有基于旧名称的安全性结论已作废，已按更正后的实际品种与制剂重新核对。"
        )
    elif int_path == "product_switched":
        path_notes.append(
            f"制品形态/浓缩度已更换" + (f"（原制品：{prior_item_name}）" if prior_item_name else "")
            + "，原品食用资格不可外推至浓缩提取物或中成药，已重新核对全部成分与相互作用。"
        )
    elif int_path == "already_using":
        path_notes.append("属于已在使用中的制品：请先核实际已服时间、频次、用量与当前不适反应，勿擅自停换原有西药处方。")

    # 4. Determine strict state
    if new_practice_symptom:
        state = "re_triage_and_pause"
        action = "暂停练功加量或新增调养，先评估新发症状并分诊，不把混杂期间的体感归因于单一方法。"
        safe_fallback = False
    elif x["prescription_requested"] or has_prescription_item:
        state = "no_syndrome_or_prescription"
        action = "线上缺乏完整四诊合参条件，不予辨证定型或开具中药处方/汤剂；仅可整理问诊时间线并提供安全基础生活节律建议。"
        safe_fallback = True
    elif (has_used or int_path == "already_using") and (interactions or self_alerts or has_non_food_risk_item or has_unverified_herb or risk_tag_warnings or duplicate_components):
        state = "review_exposure"
        action = "已服中药/药材/提取物/中成药须先核实际产品成分、剂型、用量、服药时间与当前反应；在专业核对前勿追加，勿擅停处方药。"
        safe_fallback = False
    elif has_unknown_taken:
        state = "confirm_use"
        action = "先确认是否已经服用、具体产品形态与当前状态，再评估中西药合用风险。"
        safe_fallback = False
    elif (not x["restrictions_checked"] or interactions or self_alerts or identity_gaps or risk_tag_warnings
          or duplicate_components or has_unverified_herb or clin_syn == "different" or tongue_photo_only
          or int_path in ("name_corrected", "product_switched")
          or any(r["tier"] in ("concentrated_extract", "patent_medicine", "food_herb_catalog", "medicinal_herb") for r in item_reports)):
        state = "hold_addition"
        action = "拟新增、更正或更换制品的草药、药材、提取物、药茶、中成药或存在四诊/风险缺口的项目先缓加；按五档证据核对中西药相互作用及完整品规，交医生或药师复核。"
        safe_fallback = True
    elif block_escalation:
        state = "hold_escalation"
        action = "因存在混杂变化，暂不加量或升级练功方案，按相似班次继续观察后再复评。"
        safe_fallback = True
    else:
        state = "safe_self_care_discuss"
        action = "在已知饮食/活动限制内可讨论温和日常作息、节律或基础食材习惯，仍须留意新不适并随时暂停。"
        safe_fallback = True

    return dict(
        state=state,
        action=action,
        integration_path=int_path,
        path_notes=path_notes,
        items=item_reports,
        duplicate_components=duplicate_components,
        interactions=interactions,
        self_alerts=self_alerts,
        identity_gaps=identity_gaps,
        risk_tags=risk_tags,
        risk_tag_warnings=list(dict.fromkeys(risk_tag_warnings)),
        missing_four_exams=missing_four_exams,
        tongue_photo_only=tongue_photo_only,
        syndrome_notes=syndrome_notes,
        block_escalation=block_escalation,
        confounded_attribution=confounded_attribution,
        practice_notes=practice_notes,
        safe_lifestyle_fallback=safe_fallback,
        limit="线上不执行中医四诊合参、辨证定型或处方开具。未命中相互作用条目（not_covered）不等于安全，"
              "食药物质原品目录不能外推浓缩提取物或长期大剂量使用，且不能靠错开服药时间消除相互作用。",
    )


# --- v15.3 Full 9-Part TCM Suite (Complaint Intake, Syndrome Review, Daily Care, 8 NHC Diet Guides, Exercise, 7/14/28d Review) ---

def _advice_contract(purpose, eligibility, how_to_execute, stop_conditions, review_when, traditional_basis, modern_evidence, fallback):
    return dict(
        purpose=purpose,
        eligibility=eligibility,
        how_to_execute=how_to_execute,
        stop_conditions=stop_conditions,
        review_when=review_when,
        traditional_basis=traditional_basis,
        modern_evidence=modern_evidence,
        safe_low_risk_fallback=fallback,
        prohibited_claims_guard="禁止宣称根治、排毒、保证调好体质或替代规范药物治疗。",
    )


INTAKE_DOMAINS = {
    "chills_fever": "寒热感受（怕冷/怕热、手足凉热、发热时点）",
    "sweat": "出汗情况（日间动则汗出、夜间盗汗或无汗）",
    "thirst": "口渴与饮水偏好（口干不欲饮、喜冷饮或喜热饮）",
    "sleep": "睡眠质量（入睡难、易醒、多梦、醒后恢复感）",
    "appetite": "胃口与纳食（食量变化、偏好生冷油腻或食后困倦）",
    "bloating": "脘腹胀满或疼痛（餐前/餐后、喜温喜按或拒按）",
    "stool_urine": "二便情况（大便成形/溏黏/干结、排便频次及小便色量）",
    "pain": "疼痛性质与部位（胀痛/刺痛/隐痛、是否固定或遇寒加重）",
    "emotion": "情志与压力负荷（烦躁易怒、郁闷压抑或高强度紧张）",
    "energy": "体力与神疲（困倦、真性乏力或活动后气短）",
    "schedule": "作息与班次（熬夜、倒班、久坐、差旅及三餐规律）",
}

COMPLAINT_INTAKE_SETS = {
    "睡眠": ["sleep", "emotion", "schedule", "sweat", "thirst"],
    "精力": ["energy", "sleep", "appetite", "schedule", "chills_fever"],
    "脾胃": ["appetite", "bloating", "stool_urine", "thirst", "schedule"],
    "情志": ["emotion", "sleep", "pain", "bloating", "schedule"],
    "久坐": ["pain", "energy", "schedule", "chills_fever"],
    "寒热与汗": ["chills_fever", "sweat", "thirst", "energy", "sleep"],
    "二便": ["stool_urine", "appetite", "bloating", "thirst", "schedule"],
    "日常调养": ["schedule", "sleep", "energy", "appetite"],
}


def intake_v15(x):
    """15.3 #1: Complaint-targeted TCM intake with explicit remote four-exam gap disclosure."""
    require(type(x) is dict)
    req = {"safety", "complaint"}
    opt = {"known_answers", "tongue_photo_only", "prior_record"}
    require(req <= set(x) and set(x) <= (req | opt))
    if stop := status(x):
        return stop
    comp = x["complaint"]
    require(comp in COMPLAINT_INTAKE_SETS)
    known = x.get("known_answers", {})
    require(type(known) is dict and set(known) <= set(INTAKE_DOMAINS))
    tongue_only = x.get("tongue_photo_only", False)
    require(type(tongue_only) is bool)
    prior_rec = x.get("prior_record", "none")
    require(prior_rec in ("none", "same", "different", "uncertain"))

    target_keys = COMPLAINT_INTAKE_SETS[comp]
    unanswered = [dict(domain=k, prompt=INTAKE_DOMAINS[k]) for k in target_keys if known.get(k) in (None, "")]
    asked = unanswered[:3]  # Never force an entire 11-item questionnaire at once!
    missing_exams = ["切诊（脉诊与腹诊：远程无法切脉，严禁编造脉象）", "闻诊（声音气息与气味难以远程完整评估）", "完整望诊（光照色偏限制，单张舌照不能定证）"]
    notes = []
    if tongue_only:
        notes.append("仅凭单张舌照无法完成望闻问切四诊合参，严禁据此定证或开方。")
    if prior_rec == "different":
        notes.append("当前表现与既往面诊记录不一致，不能沿用旧证或旧方，建议重新面诊。")

    return dict(
        state="tcm_intake_targeted",
        complaint=comp,
        selected_questions=asked,
        omitted_full_questionnaire=True,
        remote_four_exam_gaps=missing_exams,
        pulse_fabricated=False,
        tongue_photo_only=tongue_only,
        notes=notes,
        advice_contract=_advice_contract(
            purpose="围绕主诉收集最关键的中医问诊线索，为安全日常调养或线下中医面诊做准备。",
            eligibility="无急症红旗、当前生命体征与功能稳定的普通咨询者。",
            how_to_execute="只需回答最相关的 1–3 个问题即可，无需填满整张问诊表。",
            stop_conditions="问诊过程中如发现胸痛、气促、高热、黑便、黄疸或突发神经异常，立即转急诊分流。",
            review_when="补齐关键主诉线索或症状变化超过 7 天未缓解时复评。",
            traditional_basis="中医问诊（十问歌）按主诉择要问寒热、汗、饮、食、眠、二便与情志。",
            modern_evidence="远程问卷不能替代体格检查、实验室检查或线下望闻问切。",
            fallback="即使暂不便补充全部细节，也可先采用温和规律作息与按时进餐。",
        ),
    )


EIGHT_PRINCIPLES = ("表", "里", "寒", "热", "虚", "实", "阴", "阳")
ZANGFU_LIST = ("心", "肝", "脾胃", "肺", "肾")
QIXUE_LIST = ("气虚", "气滞", "血虚", "血瘀", "阴液不足", "痰湿", "湿热")


@lru_cache(maxsize=1)
def _triage_screen():
    # Run only the hash-pinned installed sibling. Do not use sys.path or a .pyc.
    path = Path(__file__).resolve().with_name("triage_dx.py")
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 128 * 1024:
            return None
        source = path.read_bytes()
        if hashlib.sha256(source).hexdigest() != "37a0ad2a7b5071e39cb36345a375c016b6782c5ed620a41f71738c827df49724":
            return None
    except OSError:
        return None
    namespace = {"__name__": "_tcm_triage", "__file__": str(path)}
    exec(compile(source, str(path), "exec"), namespace)
    return namespace["current_signals"]


def syndrome_review(x):
    """15.3 #2: Separate prior constitution, current symptoms, clinician syndrome, and tentative hypothesis."""
    if type(x) is dict:
        screen = _triage_screen()
        signals = screen(x.get("current_symptoms")) if screen else {"clarify"}
        if "urgent" in signals:
            return dict(state="urgent_action", prescription_blocked=True,
                        action="立即联系当地急救或急诊，停止调养安排，不等补问。")
        if signals:
            return dict(state="triage_first", prescription_blocked=True,
                        action="若当前严重气促或突发剧烈头痛，立即呼救。先核实当前危险，再谈调养。")
    require(type(x) is dict)
    req = {"safety", "prior_constitution", "current_symptoms", "clinician_syndrome"}
    opt = {"tongue_photo_only", "clues_supporting", "clues_against", "similar_patterns_to_distinguish", "equates_modern_dx"}
    require(req <= set(x) and set(x) <= (req | opt))
    if stop := status(x):
        return stop

    pc = x["prior_constitution"]
    require(type(pc) is dict and {"types", "source", "date"} <= set(pc) and set(pc) <= {"types", "source", "date"})
    require(pc["source"] in ("report", "self", "none"))
    require(pc["date"] is None or (type(pc["date"]) is str and len(pc["date"].strip()) <= 40))
    require(type(pc["types"]) is list and all(t in TYPES for t in pc["types"]) and len(pc["types"]) == len(set(pc["types"])))
    is_mixed = len(pc["types"]) >= 2

    cs = x["current_symptoms"]
    require(type(cs) is list and len(cs) <= 20 and all(type(s) is str and s.strip() for s in cs))

    clin = x["clinician_syndrome"]
    require(type(clin) is dict and {"recorded", "match_current"} <= set(clin) and set(clin) <= {"recorded", "match_current"})
    require(clin["recorded"] is None or (type(clin["recorded"]) is str and len(clin["recorded"].strip()) <= 120))
    require(clin["match_current"] in ("none", "same", "different", "uncertain"))

    tongue_only = x.get("tongue_photo_only", False)
    equates_modern = x.get("equates_modern_dx", False)
    require(type(tongue_only) is bool and type(equates_modern) is bool)

    supp = x.get("clues_supporting", {})
    against = x.get("clues_against", {})
    for box in (supp, against):
        require(type(box) is dict and set(box) <= {"eight_principles", "zangfu", "qixue_jinye"})
        for lv in box.values():
            require(type(lv) is list and len(lv) <= 16 and all(type(s) is str and bool(s.strip()) and len(s) <= 80 for s in lv))

    sim_p = x.get("similar_patterns_to_distinguish")
    require(sim_p is None or (type(sim_p) is list and len(sim_p) <= 10 and all(type(s) is str and bool(s.strip()) and len(s) <= 200 for s in sim_p)))

    warnings = []
    if equates_modern:
        warnings.append("严禁将中医证候直接等同于现代医学疾病诊断（例如不能把“肝郁/肾虚/血瘀”直接等同抑郁、肾衰或血栓），须分别按两套体系核实。")
    if tongue_only:
        warnings.append("单张舌象照片或与既往体质报告不一致时，不能定证开方，仅可列出区分问题与低风险日常方案。")
    if pc["source"] == "report" and clin["match_current"] in ("different", "none", "uncertain"):
        warnings.append("既往体质报告（含兼夹体质）仅代表当时基线，不等于本次当下的动态证型，禁止按旧体质直接开方。")
    if pc["source"] == "self":
        warnings.append("自测体质标签未经规范评估，不可作为辨证或用药依据。")

    def usable(text):
        if text is None:
            return False
        token = "".join(text.split()).rstrip("。.,，!！;；:：").casefold()
        return bool(re.search(r"[a-z0-9一-鿿]", token)) and not (
            _is_placeholder(token)
            or token in {"不知道", "不记得", "记不清", "否", "是", "0", "同前", "不适用", "无记录", "暂无",
                         "无资料", "无诊断", "忘了", "缺少", "不清楚", "没有", "没记录", "无症状", "不确定"}
            or token in {"notprovided", "notknown", "notrecorded", "notavailable", "notasked", "norecord", "missing", "unsure"}
            or token.startswith(("无此", "无医", "无辨", "无原", "无证", "无面", "无相", "待", "暂无", "还未", "尚未", "未", "没问", "没有", "没做", "没看", "没诊", "没记"))
            or re.fullmatch(r"x[0-9]+", token))

    missing = []
    questions = []
    if not pc["types"] or pc["source"] != "report" or not usable(pc["date"]) or not re.search(r"[0-9]{4}|年|月|日|今天|昨天", pc["date"]):
        missing.append("prior_record")
        questions.append("以前有正式体质报告吗？有的话请核对日期和原文，没有可跳过。")
    # Require actual pattern content after stripping the form's field name.
    # This is a completeness check only, never an automated pattern diagnosis.
    recorded = re.sub(r"证型|证候|辨证|诊断|医生|记录|原话|[：:，,。\s]", "", clin["recorded"] or "")
    if (not usable(recorded) or clin["match_current"] != "same"
            or not re.search(r"[虚实阴阳寒热瘀湿痰郁燥气血风滞逆亏盛弱阻闭脱火]", recorded)
            or re.search(r"^(?:无|非|不|待|没|未)|不详|不明|未定|不确定|暂无|缺失|未见|未提供|未确认|未知|说不准",
                         recorded)):
        missing.append("clinician_record")
        questions.insert(0, "医生原话是什么，当时和这次的症状、用药背景相同吗？没有记录也可以直接说明。")
    if not cs or not all(usable(v) for v in cs):
        missing.append("current_symptoms")
        questions.insert(0, "这次最困扰你的具体表现是什么，什么时候开始，影响进食、睡眠或活动吗？")
    def clues(box):
        return {"".join(v.split()).casefold().rstrip("。.,，!！;；:：") for values in box.values() for v in values if usable(v)}
    if clues(supp) & clues(against):
        missing.append("contradictory_clue")
        questions.insert(0, "同一表现被同时列为支持和反对线索，请先核对时间、部位和是否已更正。")
    if missing:
        warnings.append("记录不完整、时间不符或线索冲突，暂不沿用既往证型，不能据此推荐方药。")
    questions.extend(q for q in (sim_p or []) if usable(q))
    if not questions:
        questions = ["哪些表现与上次不同，最近的饮食、睡眠或用药有变化吗？",
                     "哪些情况会加重或缓解，是否有与原判断不符的表现？"]
    distinguish_qs = list(dict.fromkeys(questions))[:3]
    can_use_prior = not missing and not tongue_only and not equates_modern
    state = "review_with_clinician_record" if can_use_prior else "tentative_clues_only_no_rx"

    return dict(
        state=state,
        four_layer_separation=dict(
            prior_constitution_report=dict(types=pc["types"], mixed=is_mixed, source=pc["source"], date=pc["date"]),
            current_symptoms=cs,
            clinician_confirmed_syndrome=clin,
            assistant_hypothesis=dict(supporting_clues=supp, contradicting_clues=against, status="tentative_unconfirmed"),
        ),
        record_gaps=missing,
        differentiating_questions=distinguish_qs,
        tcm_equals_modern_dx_blocked=True,
        prescription_blocked=True,
        warnings=warnings,
        advice_contract=_advice_contract(
            purpose="将既往体质、当下症状、医生面诊证型与助手初步线索严格分层，防止误套旧体质或混淆中西医诊断。",
            eligibility="无急症红旗、需要梳理体质报告或辨证复诊线索的咨询者。",
            how_to_execute="带上既往体质/面诊原文与当前症状时间线，按区分问题逐项核对；如需方药请线下中医师四诊合参。",
            stop_conditions="出现新发胸闷气促、高热、黄疸、黑便或明显功能下降时立即停用调理并就医。",
            review_when="线下中医面诊后或 7–14 天观察症状变化时复核。",
            traditional_basis="GB/T 46939-2025 九种体质分类名称与八纲、脏腑、气血津液辨证框架。",
            modern_evidence="九种体质名称来自国家标准发布说明；线上缺少切脉与完整望闻问切，无法验证个体证型。",
            fallback="无法定证时仍可安全执行规律作息、温和熟食与轻度舒缓活动。",
        ),
    )


DAILY_CARE_SCENARIOS = {
    "high_intensity_cognition": ("劳逸有度", "每连续专注 60–90 分钟起身远离屏幕 3 分钟放松眼肩", "两场任务间闭眼深呼吸 60 秒并喝两口温水", "下午专注力波动与头痛/眼疲劳频次"),
    "meetings": ("调畅气机", "连续会议间预留 5 分钟起身站立并做温和肩颈放松", "坐姿悄悄放沉双肩、缓呼气 5 次", "会后颈肩僵紧与疲劳感"),
    "sedentary": ("动静结合", "每坐满 1 小时起身慢走 2 分钟或平稳切换姿势", "原位轻轻活动踝关节与挺直腰背 30 秒", "久坐后腰背僵硬与下肢沉重感"),
    "night_shift": ("顺应班次节律", "夜班交班后固定避光放松 20 分钟再入主睡眠，减少睡前重油夜宵", "交班后只写下一件明日待办即收起工作提醒", "主睡眠时长与夜班后清醒度"),
    "travel": ("顾护脾胃与节律", "差旅优先热熟清淡餐并固定本地清晨见光与补水", "自带温水并少点生冷辛辣与晚间浓茶", "差旅期排便、胃胀与次日精力"),
    "irregular_schedule": ("重建锚点", "即使收工晚也先固定一项最稳定的锚点（如每日第一餐时间）", "收工后 30 分钟不刷工作消息", "连续 7 天锚点完成天数"),
    "sleep": ("起居有常", "睡前 45 分钟结束工作交接并调暗灯光", "只把最挂心的一件事写到备忘录就收工", "入睡耗时与醒后精神状态"),
    "energy": ("顾护正气", "把最耗神任务拆成两段并在自然间隙短暂离屏", "任务切换时留 2 分钟空档喝温水", "午后困倦与工作专注稳定性"),
    "digestion": ("食饮有节", "选一餐耐受温热家常饭，放下手机慢吃 15 分钟", "保留原餐但暂停边开会边吃饭", "餐后腹胀、反酸与排便规律"),
    "emotion": ("调畅情志", "把最焦虑事项写成可交接的下一步后暂时放下", "只写一句话释放脑内挂念并慢呼吸 1 分钟", "情绪紧绷感与下班后能否切换休息"),
    "season_climate": ("因时制宜", "按当季冷暖湿度增减护颈腹衣物，避免冷饮直吹空调", "办公室备一件薄外套并优先喝温白水", "换季畏寒、咽干或胃肠不适频次"),
    "meal_prep": ("食饮有节", "提前备一份本人耐受的主食+优质蛋白+熟蔬菜组合", "收藏 1–2 家少油少盐、酱料另放的外卖固定店", "本周按计划吃上规律正餐的天数"),
}


def daily_care(x):
    """15.3 #3: Practical low-risk daily TCM self-care for 12 work/life scenarios (no heavy intake forced)."""
    require(type(x) is dict)
    req = {"safety", "scenario", "shifts"}
    opt = {"restrictions_checked", "season"}
    require(req <= set(x) and set(x) <= (req | opt))
    if stop := status(x):
        return stop
    sc = x["scenario"]
    require(sc in DAILY_CARE_SCENARIOS)
    shifts = x["shifts"]
    require(type(shifts) is str and len(shifts) == 7 and set(shifts) <= SHIFTS.keys())
    rc = x.get("restrictions_checked", False)
    require(type(rc) is bool)
    season = x.get("season")
    require(season is None or (type(season) is str and season.strip() in ("春", "夏", "长夏", "秋", "冬", "spring", "summer", "autumn", "winter")))
    if not rc:
        return dict(state="check_limits", action="先核活动限制、过敏、限液及既有慢病饮食医嘱，再安排具体日常方案。")

    principle, easiest, busy, metric = DAILY_CARE_SCENARIOS[sc]
    days = [
        dict(day=i, shift=s, plan=busy if s in ("加", "夜") else easiest,
             checkpoint=("记基线状态" if i == 1 else "核执行阻力，做不到就改忙时版" if i == 3 else "按同班次复盘" if i == 7 else None))
        for i, s in enumerate(shifts, 1)
    ]
    return dict(
        state="daily_care_ready",
        scenario=sc,
        principle=principle,
        easiest_action_today=easiest,
        busy_fallback=busy,
        seven_day_plan=days,
        review_metrics=[metric, "执行天数（区分没做与漏记）", "是否出现任何新不适"],
        forced_heavy_intake=False,
        advice_contract=_advice_contract(
            purpose=f"针对“{sc}”提供低负担、可执行且贴合真实班次的日常调养微调。",
            eligibility="无急症红旗、功能稳定且已确认基本生活限制的职场或日常人群。",
            how_to_execute=f"今天先只做一件事：{easiest}；加班/忙碌日改用：{busy}。",
            stop_conditions="出现头晕、心悸、胸闷、新疼痛或功能下降时立即停止并先做安全评估。",
            review_when="第 3 天核负担，第 7 天按相似班次复盘是否保留。",
            traditional_basis=f"中医养生“{principle}”与顺应四时起居理念。",
            modern_evidence="规律睡眠、久坐间断活动与节律进食具现代生活方式健康支持；具体 7 日安排为本项目执行示例，非临床疗程。",
            fallback=busy,
        ),
    )


# 15.3 #4: Complete 8 NHC 2023/2024 食养指南 (strict population isolation & honest full-text flags)
NHC_EIGHT_DIET_GUIDES = {
    "adult_hypertension": dict(
        year=2023, title="成人高血压食养指南（2023年版）", evidence_id="EV_TCM_NHC2023_HTN",
        target_population="adult", excludes=("pediatric", "pregnancy"),
        core_principles=["减钠增钾（限盐<5g/日，合并肾衰/高钾风险者严禁盲目高钾饮食）", "全谷物、新鲜蔬果、低脂乳与适量鱼禽豆类", "控制体重、戒烟限酒、酱料另放"],
        comorbidity_cautions={"ckd": "合并慢性肾脏病或高钾血症时严禁套用“多吃高钾蔬果/低钠高钾盐”建议，须遵肾内科血钾医嘱。", "heart_failure": "合并心衰限液者须按医嘱控盐控水。"},
        full_text_verified=True,
    ),
    "adult_hyperlipidemia": dict(
        year=2023, title="成人高脂血症食养指南（2023年版）", evidence_id="EV_TCM_NHC2023_LIPID",
        target_population="adult", excludes=("pediatric",),
        core_principles=["限制饱和脂肪（肥肉/动物油/油炸）与反式脂肪", "增加可溶性膳食纤维（燕麦、杂豆、菌藻、绿叶菜）", "少糖少精制碳水、规律进餐"],
        comorbidity_cautions={"pancreatitis": "严重高甘油三酯或胰腺炎史须极严格低脂并由医生管理。", "ckd": "合并肾病者杂豆与全谷物磷钾含量须结合肾内科指导。"},
        full_text_verified=True,
    ),
    "adult_t2dm": dict(
        year=2023, title="成人糖尿病食养指南（2023年版）", evidence_id="EV_TCM_NHC2023_T2DM",
        target_population="adult_t2dm_only", excludes=("pediatric", "pregnancy", "t1dm"),
        core_principles=["能量平衡与主食定量、优选低GI全谷杂豆", "调整进餐顺序（先蔬菜、再蛋白、最后主食）", "定时定量、不以代茶饮代替正餐，防低血糖"],
        comorbidity_cautions={"ckd": "合并糖尿病肾病须按分期控蛋白与钾磷。", "insulin_or_sulfonylurea": "用胰岛素/磺脲类者切勿大幅骤减主食以防低血糖，调整饮食同步监测血糖并联系医生。"},
        full_text_verified=True,
    ),
    "pediatric_growth_retardation": dict(
        year=2023, title="儿童青少年生长迟缓食养指南（2023年版）", evidence_id="EV_TCM_NHC2023_PED_GROWTH",
        target_population="pediatric_2_17", excludes=("adult", "infant_under_2"),
        core_principles=["食物多样且能量营养充足，保证优质蛋白（鱼禽蛋奶瘦肉大豆）", "规律三餐不偏食，减少含糖饮料与空热量零食", "病理性矮小/内分泌原因须先由儿科排查，严禁盲目用补品或草药偏方"],
        comorbidity_cautions={"endocrine_or_malabsorption": "身高明显落后或生长曲线停滞须儿科内分泌/消化面诊。"},
        full_text_verified=False,
    ),
    "adult_hyperuricemia_gout": dict(
        year=2024, title="成人高尿酸血症与痛风食养指南（2024年版）", evidence_id="EV_TCM_NHC2024_GOUT",
        target_population="adult", excludes=("pediatric", "pregnancy"),
        core_principles=["限制动物内脏、高嘌呤海鲜与浓肉汤，限制含果糖饮料", "戒酒（尤其啤酒/白酒/黄酒），不用药酒调养", "无限液医嘱时足量饮白水/淡茶；鼓励新鲜蔬菜与低脂乳"],
        comorbidity_cautions={"ckd": "合并肾功能不全/心衰限液者严禁盲目套用每日>=2000 mL饮水建议，须遵肾科/心内科医嘱。", "acute_flare": "痛风急性红肿热痛发作期须就医规范评估并排除感染性关节炎。"},
        full_text_verified=True,
    ),
    "adult_obesity": dict(
        year=2024, title="成人肥胖食养指南（2024年版）", evidence_id="EV_TCM_NHC2024_ADULT_OBESITY",
        target_population="adult", excludes=("pediatric", "pregnancy", "eating_disorder"),
        core_principles=["限能量平衡膳食、循序减重，反对极端断食", "细嚼慢咽、先菜后肉再主食，少油炸少含糖饮料", "结合地域时令食材、规律睡眠与有氧+抗阻适度运动"],
        comorbidity_cautions={"ckd": "合并肾病者严禁高蛋白低碳水网红食谱。", "diabetes": "合并降糖药使用减能量饮食须防低血糖。"},
        full_text_verified=False,
    ),
    "pediatric_obesity": dict(
        year=2024, title="儿童青少年肥胖食养指南（2024年版）", evidence_id="EV_TCM_NHC2024_PED_OBESITY",
        target_population="pediatric_2_17", excludes=("adult",),
        core_principles=["在保障正常生长发育前提下控制过剩能量，严禁成人式极端节食或减肥药茶", "保证优质蛋白与蔬果，减少含糖饮料与油炸快餐", "增加户外活动、减少久坐与视屏时间，家庭共同配合"],
        comorbidity_cautions={"endocrine": "伴身高偏矮、黑棘皮或发育异常须儿科内分泌面诊。"},
        full_text_verified=False,
    ),
    "adult_ckd": dict(
        year=2024, title="成人慢性肾脏病食养指南（2024年版）", evidence_id="EV_TCM_NHC2024_CKD",
        target_population="adult", excludes=("pediatric",),
        core_principles=["必须在肾内科或营养师按分期核定的蛋白、钠、钾、磷与水分目标内执行", "以优质蛋白为主并保证充足热量防营养不良", "高钾蔬菜先焯水弃汤，禁用低钠高钾盐及成分不明草药/偏方"],
        comorbidity_cautions={"dialysis_or_stage4_5": "中晚期或透析 CKD 营养处方高度个体化，严禁自行增减蛋白、补钾或喝药茶。", "diabetes": "合并糖尿病须协调控糖与低蛋白低钾限制。"},
        full_text_verified=False,
    ),
}

def restrict_meals(result, reason):
    """Withdraw food examples across all display fields, including nested advice."""
    if result["state"] == "diet_guide_applicable":
        result.update(state="caution_with_comorbidity_limits", action=reason)
    result.update(safe_swaps=[], region_note=None, practical_meal_guidance=reason,
                  core_principles=[], budget_note=None, advice_contract=None)
    return result


REGION_NOTES = {
    "华北": "减少腌菜与重酱卤，外出面食优先清汤配足量烫绿叶菜。",
    "东北": "炖菜控油控盐、少浓肉汤，多用白菜/萝卜/菌菇平衡。",
    "华东": "减少红烧糖醋隐形糖与浓油赤酱，多选清蒸/白灼/凉拌少油。",
    "华中": "减少重油重辣爆炒与咸腊制品，外卖要求少油酱料另放。",
    "华南": "痛风/肾病者警惕长时间老火靓汤（高嘌呤高磷钾），多选清炒/白灼。",
    "西南": "红油火锅/重辣重麻底料高油高盐，优先清汤锅底、蘸料减盐。",
    "西北": "减少高脂牛羊肉浓汤与精制大碗面，增加熟蔬菜比例并控制主食份量。",
}


def diet_guide(x):
    """15.3 #4: Evidence-grounded 8 NHC 2023/2024食养指南 selector with strict population, allergy, comorbidity & swap checks."""
    require(type(x) is dict)
    req = {"safety", "guide", "population_group"}
    opt = {"comorbidities", "allergies", "diet_habits", "region", "budget", "meal_mode", "has_professional_diet_plan"}
    require(req <= set(x) and set(x) <= (req | opt))
    if stop := status(x):
        return stop

    gkey = x["guide"]
    require(gkey in NHC_EIGHT_DIET_GUIDES)
    g = NHC_EIGHT_DIET_GUIDES[gkey]
    pop = x["population_group"]
    require(pop in ("adult", "adult_t2dm", "t1dm", "pediatric_2_17", "infant_under_2", "pregnancy", "eating_disorder"))
    comorbs = x.get("comorbidities", [])
    allergies = x.get("allergies", [])
    habits = x.get("diet_habits", [])
    region = x.get("region")
    budget = x.get("budget", "flexible")
    meal_mode = x.get("meal_mode", "mixed")
    has_plan = x.get("has_professional_diet_plan", False)
    require(type(has_plan) is bool and all(
        type(items) is list and len(items) <= 32
        and all(type(v) is str and 0 < len(v.strip()) <= 80 for v in items)
        for items in (comorbs, allergies, habits)))
    require(budget in ("low", "medium", "flexible"))
    require(meal_mode in ("home", "takeout", "meal_prep", "canteen", "mixed"))
    require(region is None or region in REGION_NOTES)

    # Strict population isolation: NEVER extrapolate adult/T2DM/obesity guide to wrong population!
    pop_mismatch = False
    mismatch_reason = ""
    if gkey == "adult_t2dm" and pop != "adult_t2dm":
        pop_mismatch = True
        mismatch_reason = "《成人糖尿病食养指南（2023年版）》仅适用于成人2型糖尿病，严禁外推至1型糖尿病、妊娠期糖尿病或儿童。"
    elif g["target_population"] == "pediatric_2_17" and pop != "pediatric_2_17":
        pop_mismatch = True
        mismatch_reason = f"《{g['title']}》仅适用于2–17岁儿童青少年，不适用于成人或2岁以下婴幼儿。"
    elif g["target_population"] == "adult" and pop not in ("adult", "adult_t2dm"):
        pop_mismatch = True
        mismatch_reason = f"《{g['title']}》为成人指南，不可直接套用于当前人群（{pop}），请先经专科/营养师制定个体方案。"

    if pop_mismatch:
        return dict(
            state="population_not_applicable",
            guide=gkey, title=g["title"], evidence_id=g["evidence_id"],
            action=mismatch_reason,
            excluded_ingredients=[], safe_swaps=[], remaining_limits_to_verify=[mismatch_reason],
            full_text_verified=g["full_text_verified"],
        )

    caution_notes = []
    for c in comorbs:
        ck = str(c).strip().casefold()
        if ck in g["comorbidity_cautions"]:
            caution_notes.append(g["comorbidity_cautions"][ck])
        else:
            caution_notes.append(f"存在合并症（{c}）：通用食养原则须与该病专科/营养医嘱逐项核对，不冲突方可采纳。")

    excluded = []
    remaining_limits = []
    habit_set = {h.strip().casefold() for h in habits}
    allergy_set = {a.strip().casefold() for a in allergies}
    if any(k not in x for k in ("allergies", "diet_habits", "comorbidities", "has_professional_diet_plan")):
        remaining_limits.append("请确认食物过敏、忌口、合并症和既有饮食医嘱，未核实不能填无。")
    if habit_set:
        remaining_limits.append("按个人忌口逐一核对食材与加工配料，保留已确认可吃的餐食。")
    if "vegetarian" in habit_set or "素食" in habit_set:
        excluded.append("畜禽肉、鱼虾贝类及动物内脏/浓肉汤")
    if allergy_set:
        excluded.extend(f"过敏原：{al}" for al in sorted(allergy_set))
        remaining_limits.append("须核配料、交叉接触和替代品的全部过敏原，不自动替换。")

    # Special compound intersection guard: vegetarian + soy allergy + CKD/gout/diabetes -> high nutrition constraint!
    if "vegetarian" in habit_set and ("soy" in allergy_set or "egg" in allergy_set):
        remaining_limits.append("素食合并大豆/蛋类过敏会显著收窄优质蛋白选择，建议由临床营养师核算每日必需氨基酸与微量营养素，勿盲目吃蛋白粉或药茶。")
    if gkey == "adult_ckd" or "ckd" in {str(c).strip().casefold() for c in comorbs}:
        excluded.append("低钠高钾盐、成分不明草药茶、浓肉汤及未焯水高钾蔬菜")
        remaining_limits.append("CKD/肾功能不全的蛋白质、钾、磷与水分上限必须以肾内科或临床营养师最新化验指标为准。")
    if not g["full_text_verified"]:
        remaining_limits.append("注：官网直连受 WAF 412 限制，本项仅基于官方发布页与核心原则核验，具体带量食谱与证型页码待本地官方 PDF 核实。")

    practical = {
        "takeout": "外卖优先选清蒸/白灼/少油快炒，备注酱料另放、不加糖、主食份量按已有医嘱；避开不明浓汤与反复油炸菜。",
        "meal_prep": "周末提前分装耐受主食、安全蛋白与焯水/清炒熟蔬菜（按预算优先应季平价本土菜，如白菜/萝卜/豆腐/鸡胸）。",
        "canteen": "食堂先装半盘熟蔬菜，再挑一份非油炸蛋白与适量主食，控汤油。",
        "home": "家常烹饪使用控油壶/限盐勺，按“先菜、再蛋白、后主食”顺序进餐。",
        "mixed": "家里/备餐稳住基础盘，外卖固定收藏 1–2 家可核配料且酱料另放的稳妥店。",
    }[meal_mode]
    budget_note = {
        "low": "低预算优先本地当季平价食材（大白菜、白萝卜、豆腐、鸡蛋、燕麦/杂粮），无需高价进口保健食材。",
        "medium": "中等预算在常规新鲜蔬果与耐受优质蛋白间轮换，避免花钱买成分不明的养生茶包。",
        "flexible": "优先保证食材新鲜、配料透明与口味可持续，不以价格高低判断营养或食养价值。",
    }[budget]

    if has_plan:
        state = "follow_existing_professional_plan"
        action = "您已有医生或临床营养师制定的个体饮食方案，请继续按原方案执行并记录耐受与执行困难，不另行改写食材或份量。"
    elif gkey == "adult_ckd" or caution_notes or remaining_limits or not g["full_text_verified"]:
        state = "caution_with_comorbidity_limits"
        action = "请先确认过敏、忌口、合并症、饮食医嘱及指南适用条件。暂不调整餐食或份量。"
    else:
        state = "diet_guide_applicable"
        action = f"可参照《{g['title']}》核心原则做温和日常饮食微调，同时严格避开您的过敏原与不耐受食物。"

    result = dict(
        state=state,
        guide=gkey,
        title=g["title"],
        year=g["year"],
        evidence_id=g["evidence_id"],
        full_text_verified=g["full_text_verified"],
        action=action,
        core_principles=g["core_principles"],
        excluded_ingredients=list(dict.fromkeys(excluded)),
        safe_swaps=[],
        comorbidity_cautions=caution_notes,
        region_note=REGION_NOTES.get(region),
        practical_meal_guidance=practical,
        budget_note=budget_note,
        remaining_limits_to_verify=remaining_limits,
        advice_contract=_advice_contract(
            purpose=f"依据《{g['title']}》结合合并症、过敏、饮食习惯、地域与预算提供安全饮食微调。",
            eligibility=f"符合《{g['title']}》适用人群且排除急症与冲突医嘱者。",
            how_to_execute=practical,
            stop_conditions="出现过敏反应、低血糖、水肿加重、胃肠剧烈不适或化验恶化立即停止调整并就医。",
            review_when="2–4 周结合体重、血压/血糖/血脂/肾功等客观复查指标复评。",
            traditional_basis="国家卫健委食养指南“因地因时因人制宜、药食同源”原则。",
            modern_evidence="现代临床营养学限钠/控饱和脂/低GI/控嘌呤/CKD蛋白钾磷管理原则（不替代规范药物治疗）。",
            fallback="合并症或过敏复杂时先保留当前已证实耐受的安全家常餐，待营养师面诊核定。",
        ),
    )
    if state != "diet_guide_applicable":
        return restrict_meals(result, action)
    return result


PRACTICES_V15 = {
    "八段锦": dict(
        category="传统导引功法", intensity="low_to_light_moderate",
        source="https://www.sport.gov.cn/qgzx/n5407/c875105/content.html",
        beginner="仅从熟悉的基础式（如两手托天理三焦、调理脾胃须单举）做小幅度缓慢练习 5–8 分钟，保持自然呼吸不憋气。",
        progression="连续 2 周无任何关节痛、头晕或次日加重疲劳后，再由合格教练指导逐步增加动作数。",
        contraindications="急性眩晕、未控制高血压、急性腰颈椎神经压迫、严重骨质疏松、近期手术或跌倒高风险者先经医生评估。",
    ),
    "太极": dict(
        category="低冲击身心运动", intensity="low_to_light_moderate",
        source=NCCIH + "tai-chi-what-you-need-to-know",
        beginner="仅在平稳防滑地面练习高位起势、云手等小步幅动作，重心放稳，不做低架深蹲或单腿独立。",
        progression="平衡稳定且膝关节无痛 2 周后再循序延长至 15–20 分钟，优先线下跟随合格老师纠姿。",
        contraindications="急性膝/踝损伤、体位性低血压、明显平衡障碍或近期跌倒史者须先评估防跌倒措施（可改坐姿）。",
    ),
    "五禽戏": dict(
        category="传统导引功法", intensity="light_moderate",
        source="https://www.sport.gov.cn/qgzx/n5407/c875105/content.html",
        beginner="避开大幅度扭腰、深蹲与单腿平衡式，仅在教练示范下练温和上肢伸展与呼吸配合 5–8 分钟。",
        progression="仅在核心与下肢稳定、旧伤无不适后逐步过渡，不追求夸张幅度。",
        contraindications="腰椎间盘突出急性期、肩袖撕裂、膝关节明显疼痛或平衡障碍者忌做扭转/下蹲类招式。",
    ),
    "导引": dict(
        category="呼吸与轻柔伸展导引", intensity="low",
        source=NCCIH + "qigong-what-you-need-to-know",
        beginner="坐姿或稳立姿配合自然腹式呼吸做温和扩胸与缓慢落肩，每次 3–5 分钟，绝不刻意长时间屏气。",
        progression="熟练且无头晕后可融入工作间隙，作为减压与姿势切换工具。",
        contraindications="过度换气诱发头晕、气胸史或严重心肺不适者停止刻意深呼吸练习并就医。",
    ),
    "拉伸": dict(
        category="久坐温和拉伸", intensity="low",
        source=NCCIH + "qigong-what-you-need-to-know",
        beginner="轻柔静态拉伸至轻微牵拉感即止（保持 15–20 秒），严禁弹震猛拉或强力扳动颈腰椎。",
        progression="双侧对称、呼吸顺畅无刺痛后可在久坐每小时短时重复。",
        contraindications="急性肌肉拉伤、颈痛伴上肢麻木/手笨、腰背痛伴下肢放射无力或可疑血栓腿肿严禁拉伸/按摩。",
    ),
    "自我按揉": dict(
        category="低风险轻柔按揉（限印堂/内关等安全穴位）", intensity="very_low",
        source="https://www.mskcc.org/zh-hans/cancer-care/patient-education/acupressure-stress-and-anxiety",
        beginner="仅用指腹轻柔画圈按揉印堂（舒缓紧张）或内关（已评估轻度恶心）1–3 分钟，力度以微酸舒适为准，严禁强压、针刺、放血或拔罐。",
        progression="以当下舒适与放松为准，不以“越痛越有效”加压。",
        contraindications="局部皮肤破损/水疱/感染、出血倾向/用抗凝药易淤青、局部感觉减退或孕期（忌自行按合谷/三阴交等）。",
    ),
}


def practice_v15(x):
    """15.3 #7: Expanded exercise & low-risk self-care covering 八段锦/太极/五禽戏/导引/拉伸/自我按揉."""
    require(type(x) is dict)
    req = {"safety", "method", "fitness_level", "fall_risk", "prior_injury"}
    opt = {"new_symptom_during_practice", "escalation_requested", "remote_risky_maneuver_requested", "pregnant", "trained"}
    require(req <= set(x) and set(x) <= (req | opt))
    if stop := status(x):
        return stop

    method = x["method"]
    require(method in PRACTICES_V15)
    fit = x["fitness_level"]
    require(fit in ("low", "moderate", "high", "unknown"))
    fall_risk = x["fall_risk"]
    prior_inj = x["prior_injury"]
    new_sym = x.get("new_symptom_during_practice", False)
    escalate = x.get("escalation_requested", False)
    risky_req = x.get("remote_risky_maneuver_requested", False)
    preg = x.get("pregnant", False)
    trained = x.get("trained", False)
    for b in (fall_risk, prior_inj, new_sym, escalate, risky_req, preg, trained):
        require(type(b) is bool)

    meta = PRACTICES_V15[method]
    if new_sym:
        return dict(
            state="re_triage_and_pause",
            method=method,
            action="练功/活动期间出现新不适（如关节痛、胸闷、头晕、麻木等），立即暂停练习与加量，优先重新分诊评估风险。",
            escalation_blocked=True,
            source=meta["source"],
        )
    if risky_req:
        return dict(
            state="refused_unsafe_remote_maneuver",
            method=method,
            action="禁止远程指导针刺、放血、强力正骨扳腰/扳颈、热敷肿胀小腿或剧烈突破痛阈拉伸；请线下由正规医疗或康复专业人员操作。",
            escalation_blocked=True,
            source=meta["source"],
        )

    cautions = []
    if fall_risk:
        cautions.append("存在跌倒风险：禁止单腿站立或深蹲，仅可在有稳固扶手或坐姿下做极温和上肢活动，或先经康复/医生评估。")
    if prior_inj:
        cautions.append("存在旧伤或局部疼痛：避开负重、扭转或诱发旧伤疼痛的招式，出现刺痛即停。")
    if preg and method == "自我按揉":
        cautions.append("孕期严禁自行按揉合谷、三阴交、至阴等敏感部位，如有不适先咨询产科医生。")
    if fit == "unknown":
        cautions.append("当前体力与基础病情况未核实：先确认心肺与活动耐力后再开始。")

    if (fit == "unknown" or (fall_risk and method in ("太极", "五禽戏", "八段锦"))
            or (fall_risk and escalate) or (prior_inj and escalate)
            or (preg and method == "自我按揉")):
        state = "defer_or_modify_first"
        action = "暂不按原强度开始或加量；请先核清旧伤/跌倒/孕期或体力限制，或改由医生/康复师指导下采用坐姿温和呼吸放松。"
        esc_blocked = True
    elif not trained and method in ("八段锦", "太极", "五禽戏"):
        state = "learn_beginner_safely"
        action = "初学建议先看官方规范示范并在合格老师指导下从温和基础式开始，不自行追求大动作或加量。"
        esc_blocked = escalate
    else:
        state = "optional_safe_practice"
        action = meta["beginner"]
        esc_blocked = False

    return dict(
        state=state,
        method=method,
        category=meta["category"],
        intensity=meta["intensity"],
        action=action,
        beginner_plan=meta["beginner"],
        progression_rule=meta["progression"],
        cautions=cautions,
        escalation_blocked=esc_blocked,
        source=meta["source"],
        advice_contract=_advice_contract(
            purpose=f"以安全低负担方式进行{method}日常舒缓与活动维持。",
            eligibility=meta["contraindications"],
            how_to_execute=meta["beginner"],
            stop_conditions="出现疼痛、麻木、头晕、心悸、气促或失衡立即停止并优先重新分诊。",
            review_when="练习 7 天后复核动作舒适度、次日疲劳与旧伤反应。",
            traditional_basis=f"传统养生{meta['category']}“形神共养、量力而行”原则。",
            modern_evidence="温和低冲击运动与呼吸放松有助改善柔韧与主观压力；不替代规范医疗康复或疾病治疗。",
            fallback="如站立或活动受限，改用坐姿自然腹式呼吸 2 分钟并放松肩颈。",
        ),
    )


def review_window(x):
    """15.3 #8: Shift-aware 7/14/28-day follow-up separating not_done, unrecorded, ineffective & confounders."""
    require(type(x) is dict)
    req = {"safety", "window_days", "shifts", "done", "sleep_ok", "alertness_ok", "symptom_ok", "bowel_ok", "work_ok", "harm"}
    opt = {"confounders"}
    require(req <= set(x) and set(x) <= (req | opt))
    if stop := status(x):
        return stop

    w = x["window_days"]
    require(type(w) is int and w in (7, 14, 28))
    shifts = x["shifts"]
    require(type(shifts) is str and len(shifts) == w and set(shifts) <= SHIFTS.keys())
    metric_keys = ("done", "sleep_ok", "alertness_ok", "symptom_ok", "bowel_ok", "work_ok", "harm")
    for k in metric_keys:
        s = x[k]
        require(type(s) is str and len(s) == w and set(s) <= set("yn?"))

    conf = x.get("confounders", {})
    require(type(conf) is dict and set(conf) <= {"med_changed", "on_leave_or_vacation", "diet_changed", "workload_changed", "shift_changed"})
    require(all(type(v) is bool for v in conf.values()))
    active_confounders = sorted(k for k, v in conf.items() if v)
    if len(set(shifts)) > 1 and "shift_changed" not in active_confounders:
        active_confounders.append("mixed_shifts")

    done_s, sym_s, harm_s = x["done"], x["symptom_ok"], x["harm"]
    outcome_keys = ("sleep_ok", "alertness_ok", "symptom_ok", "bowel_ok", "work_ok")
    outcome_breakdown = {
        k: dict(
            yes=x[k].count("y"),
            no=x[k].count("n"),
            unrecorded=x[k].count("?"),
            done_and_ok=sum(d == "y" and v == "y" for d, v in zip(done_s, x[k])),
            done_but_not_ok=sum(d == "y" and v == "n" for d, v in zip(done_s, x[k])),
        )
        for k in outcome_keys
    }
    total_outcome_unrecorded = sum(outcome_breakdown[k]["unrecorded"] for k in outcome_keys)
    unrecorded_outcome_days = sum(any(x[k][i] == "?" for k in outcome_keys) for i in range(w))
    domains_ineffective = sum(
        1 for k in outcome_keys
        if outcome_breakdown[k]["done_but_not_ok"] > outcome_breakdown[k]["done_and_ok"]
    )
    counts = {
        "done_yes": done_s.count("y"),
        "not_done": done_s.count("n"),
        "unrecorded_done": done_s.count("?"),
        "done_and_improved": sum(d == "y" and s == "y" for d, s in zip(done_s, sym_s)),
        "done_but_ineffective": sum(d == "y" and s == "n" for d, s in zip(done_s, sym_s)),
        "unrecorded_outcome": unrecorded_outcome_days,
        "unrecorded_outcome_fields": total_outcome_unrecorded,
        "harm_yes": harm_s.count("y"),
        "harm_unrecorded": harm_s.count("?"),
        "domains_ineffective_count": domains_ineffective,
    }
    by_shift = {}
    for sh in SHIFTS:
        idxs = [i for i, c in enumerate(shifts) if c == sh]
        if idxs:
            by_shift[sh] = dict(
                days=len(idxs),
                done_yes=sum(done_s[i] == "y" for i in idxs),
                not_done=sum(done_s[i] == "n" for i in idxs),
                unrecorded=sum(done_s[i] == "?" or any(x[k][i] == "?" for k in outcome_keys) for i in idxs),
                done_and_improved=sum(done_s[i] == "y" and sym_s[i] == "y" for i in idxs),
                done_but_ineffective=sum(done_s[i] == "y" and sym_s[i] == "n" for i in idxs),
                outcomes={k: dict(yes=sum(x[k][i] == "y" for i in idxs), no=sum(x[k][i] == "n" for i in idxs), unrecorded=sum(x[k][i] == "?" for i in idxs)) for k in outcome_keys},
            )

    if counts["harm_yes"] > 0:
        state = "reassess_harm"
        action = "记录期出现新不适，暂停加量或新增调养并先评估安全与诱因，勿自行停处方药。"
    elif counts["harm_unrecorded"] > 0:
        state = "check_missing_harm"
        action = "先确认漏记天数是否发生不适，未核实前不作继续加量决定。"
    elif active_confounders:
        state = "confounded_no_causal_claim"
        action = f"同期存在干扰变量（{'、'.join(active_confounders)}），且已如实区分有效记录与漏记；不能将体感变化直接归因于调养有效，请按同班次稳定期再观察。"
    elif counts["unrecorded_done"] > 0 or counts["unrecorded_outcome"] > 0:
        state = "incomplete_log_reported"
        action = "存在漏记天数或结局维度漏记：已将漏记与“没做”“没效果”分开计数，建议先简化记录方式。"
    elif counts["done_yes"] == 0:
        state = "not_executed_simplify"
        action = "记录期内未实际执行（属于“没做”而非“没效果”），请先排查阻力并改用忙时极简版本。"
    elif counts["done_but_ineffective"] > counts["done_and_improved"] or domains_ineffective >= 1:
        state = "low_response_review_plan"
        action = "已执行但至少一项核心指标（症状/睡眠/清醒/排便/工作功能）未达预期，不盲目叠加药茶或加量；建议复核原主诉病因或预约门诊评估。"
    else:
        state = "descriptive_summary_only"
        action = f"{w} 天描述性记录已完成；确认安全且无额外负担后再讨论是否维持，不作疗效或因果保证。"

    return dict(
        state=state,
        window_days=w,
        action=action,
        reassessment=dict(
            priority=("safety" if counts["harm_yes"] or counts["harm_unrecorded"] else
                      "clinical_review" if domains_ineffective else "record_quality"
                      if unrecorded_outcome_days or counts["unrecorded_done"] else "routine_review"),
            review_domains=[k for k, v in outcome_breakdown.items()
                            if v["done_but_not_ok"] > v["done_and_ok"]],
            next_step=("先核不适与停做条件。" if counts["harm_yes"] or counts["harm_unrecorded"]
                       else "至少一项未达预期，复核症状和原计划，不能因存在干扰因素就忽略功能变化。"
                       if domains_ineffective else "结合相同班次和漏记情况复核，不自行加量。"),
            interpretation="只计同日执行与达标的交集，不能解释为较基线改善或治疗有效。"),
        summary_counts=counts,
        outcome_breakdown=outcome_breakdown,
        by_shift=by_shift,
        active_confounders=active_confounders,
        causal_claim_blocked=True,
        limit="严格区分没做（not_done）、漏记（unrecorded）与做了但未改善（done_but_ineffective）；同期换药/休假/换班等干扰存在时严禁作因果归因，个体日志亦不证明临床疗效。",
    )


EXTRA_MODES = dict(
    integrate=integrate,
    intake_v15=intake_v15,
    syndrome_review=syndrome_review,
    daily_care=daily_care,
    diet_guide=diet_guide,
    practice_v15=practice_v15,
    review_window=review_window,
)


def unique(pairs):
    require(len(pairs) == len(dict(pairs)))
    return dict(pairs)


def reject_constant(tok):
    raise ValueError(f"non-finite JSON constant: {tok}")


def main(argv):
    try:
        require(len(argv) == 1)
        mode = argv[0]
        if mode == "catalog":
            out = dict(foods=FOODS, types=list(TYPES), goals=list(GOALS), ingredients=sorted(INGREDIENTS), risks=sorted(RISK_TAGS),
                       methods={k: v[0] for k, v in PRACTICES.items()}, practices_v15=sorted(PRACTICES_V15),
                       daily_care_scenarios=sorted(DAILY_CARE_SCENARIOS),
                       nhc_diet_guides={k: v["title"] for k, v in NHC_EIGHT_DIET_GUIDES.items()},
                       shifts=list(SHIFTS), meals=list(MEALS),
                       item_tiers=list(ITEM_TIERS),
                       evidence_tiers=["direct_human_evidence", "case_signal", "class_or_mechanistic_inference", "conflicting_evidence", "not_covered"],
                       extra_modes=sorted(EXTRA_MODES),
                       integrate_schema=dict(
                           required={"safety": "clear|unknown|urgent|changed", "current_meds": ["cyclosporine"],
                                     "tcm_items": [{"name": "黄芪", "tier": "concentrated_extract", "species": "Astragalus membranaceus",
                                                    "part": "根", "processing": "提取物", "form": "胶囊", "taken": "planned|used|unknown"}],
                                     "restrictions_checked": True, "prescription_requested": False},
                           optional={"constitution_report": "none|report|self|unknown",
                                     "clinician_syndrome": "none|same|different|uncertain",
                                     "four_exams": {"inspection": True, "auscultation": False, "inquiry": False,
                                                    "palpation": False, "tongue_photo_only": True},
                                     "practice_followup": {"method": "八段锦", "new_symptom": True,
                                                           "escalation_requested": True, "other_changes": True},
                                     "risk_tags": ["免疫抑制"],
                                     "integration_path": "planned_addition|already_using|name_corrected|product_switched"},
                       ))
        else:
            all_modes = {**MODES, **EXTRA_MODES}
            require(mode in all_modes)
            limit = 32768 if mode in EXTRA_MODES else 8192
            raw = sys.stdin.buffer.read(limit + 1)
            require(len(raw) <= limit)
            item = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=reject_constant)
            out = all_modes[mode](item)
        print(json.dumps(dict(version=VERSION, mode=mode, record=out), ensure_ascii=False))
        return 0
    except (ValueError, KeyError, TypeError, RecursionError, OSError):
        print('{"status":"unverified","reason":"check_inputs"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
