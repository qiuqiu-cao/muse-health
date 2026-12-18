"""Offline TCM self-care prompts for structured review. No diagnosis, prescription or storage."""
import json
import sys

VERSION = "11.0.0"
NCCIH = "https://www.nccih.nih.gov/health/"
MSK = "https://www.mskcc.org/cancer-care/integrative-medicine/herbs/"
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


def unique(pairs):
    require(len(pairs) == len(dict(pairs)))
    return dict(pairs)


def main(argv):
    try:
        require(len(argv) == 1)
        mode = argv[0]
        if mode == "catalog":
            out = dict(foods=FOODS, types=list(TYPES), goals=list(GOALS), ingredients=sorted(INGREDIENTS), risks=sorted(RISK_TAGS),
                       methods={k: v[0] for k, v in PRACTICES.items()}, shifts=list(SHIFTS), meals=list(MEALS))
        else:
            raw = sys.stdin.buffer.read(8193)
            require(len(raw) <= 8192)
            item = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
            out = MODES[mode](item)
        print(json.dumps(dict(version=VERSION, mode=mode, record=out), ensure_ascii=False))
        return 0
    except (ValueError, KeyError, TypeError, RecursionError, OSError):
        print('{"status":"unverified","reason":"check_inputs"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
