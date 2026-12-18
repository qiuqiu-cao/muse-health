"""Offline, input-limited comparison and reference lookup. No clinical ranking."""
from collections import defaultdict
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

VERSION = "12.0.0"
PIN = "a1746231fc64b0d95e8e3fb238cc1fa9673ae85ac15ec2e82ed1091be9a4337b"
NHS = "https://www.nhs.uk/conditions/"
NICE = "https://www.nice.org.uk/guidance/"
CDC = "https://www.cdc.gov/"
NHC = "https://www.nhc.gov.cn/sps/c100088/202301/f01895a06c5349ef999f25da833c166d/files/"
# Concepts are prompts for chart review. There are no weights, priors or cutoffs.
TOPICS = {
    "神经与视力突变": [
        ("卒中警讯", "突发偏弱 言语异常 突发视力丧失 步态不稳", "先急救，记最后正常时间，即使缓解也不可忽略",
         NHS+"stroke/symptoms/"),
        ("急性眼部危险", "突发视力丧失 剧烈眼痛 视野黑影", "突发看不见或剧烈眼痛立即急诊，另核单眼或双眼及神经征象",
         NHS+"vision-loss/"),
    ],
    "感染后恶化": [
        ("成人疑似脓毒症风险", "疑似感染 意识改变 呼吸增快 少尿 皮肤花斑", "核新发改变与原有功能，先急评。此路径限满16岁、非孕且非近期妊娠者",
         NICE+"ng253/chapter/Evaluating-risk"),
        ("幼儿发热高危征象", "发热 难唤醒 呼吸增快 皮肤花斑", "未满5岁按实际月龄及全身状态核儿科路径，不套成人阈值",
         NICE+"ng143/chapter/Recommendations"),
    ],
    "暴露后突变": [
        ("严重过敏反应", "喉舌肿胀 喘鸣 吞咽困难 近晕厥", "先求助，核暴露时序，不等皮疹出现",
         NHS+"anaphylaxis/"),
        ("消化道出血警讯", "呕血 黑便 近晕厥 冷汗", "核是否仍出血、全身状态和抗凝药，危险时先急救",
         "https://www.nhs.uk/symptoms/vomiting-blood/"),
    ],
    "腰背与神经": [
        ("马尾受压警讯", "腰背痛 会阴麻木 新排尿困难 双腿无力", "核新发大小便或感觉变化，怀疑时立即急诊",
         "https://www.cuh.nhs.uk/patient-information/back-pain/"),
    ],
    "心肺": [
        ("急性冠脉综合征", "胸部压迫 放射痛 冷汗 气短", "发作与活动、时间及复发，不能以单次正常心电图排除",
         NICE+"cg95/chapter/recommendations"),
        ("肺栓塞", "突发气短 吸气胸痛 咯血 单腿肿", "时间关系与血栓风险，需医疗团队按临床可能性评估",
         NHS+"pulmonary-embolism/"),
        ("心力衰竭", "气短 平卧更喘 踝肿 乏力", "夜间憋醒及活动能力，核既往心脏评估", NHS+"heart-failure/"),
        ("哮喘", "气短 喘鸣 夜间咳嗽 症状波动", "诱因与发作间状态，核客观气流检查", NHS+"asthma/"),
    ],
    "疲劳": [
        ("睡眠呼吸暂停", "打鼾 目击呼吸暂停 白天困倦 晨起头痛", "目击记录和睡眠检查，先核驾驶风险", NHS+"sleep-apnoea/"),
        ("缺铁性贫血", "乏力 面色苍白 气短 月经过多", "血常规与失血线索，不能凭乏力补铁", NHS+"iron-deficiency-anaemia/"),
        ("甲状腺功能减退", "乏力 怕冷 体重上升 便秘", "核甲功、采样和干扰项", NHS+"underactive-thyroid-hypothyroidism/"),
        ("糖尿病线索", "乏力 口渴 多尿 体重下降", "确认全天尿量和规范血糖资料，不凭症状分型", NHS+"type-2-diabetes/symptoms/"),
    ],
    "头晕": [
        ("急性前庭综合征需排卒中", "突然起病 持续眩晕 步态不稳 呕吐", "是否本来就持续，不能远程自测眼动排危",
         NICE+"ng127/chapter/Recommendations-for-adults-aged-over-16"),
        ("良性阵发性位置性眩晕", "头位诱发 短暂发作", "分清由动作触发和转头使原有眩晕加重", NHS+"vertigo/"),
        ("体位性血压下降", "站起诱发 近晕厥", "核诱发时序与用药，勿自行诱发", "https://www.nhs.uk/symptoms/dizziness/"),
    ],
    "头痛": [
        ("蛛网膜下腔出血等急症", "瞬间剧痛 呕吐 颈僵", "起始到最痛的时间及意识变化", NHS+"Subarachnoid-haemorrhage/"),
        ("脑膜炎", "发热 畏光 颈僵 意识改变", "不能等到全部表现齐全才求助", NHS+"meningitis/"),
        ("偏头痛", "畏光 恶心 搏动痛 既往相似", "核本次与既往模式是否不同", NHS+"migraine/"),
    ],
    "腹盆腔": [
        ("异位妊娠", "可能妊娠 单侧下腹痛 异常出血 肩尖痛", "未验孕不能视为无妊娠可能", NHS+"ectopic-pregnancy/symptoms/"),
        ("阑尾炎", "脐周起痛 转右下腹 发热 恶心", "核疼痛迁移及持续加重，需查体", NHS+"appendicitis/"),
        ("胆石相关疼痛", "右上腹痛 上腹痛 恶心", "持续时间及黄疸、发热", NHS+"gallstones/"),
        ("泌尿系结石", "腰腹绞痛 腹股沟放射 血尿 恶心", "发热、排尿变化及影像", NHS+"kidney-stones/"),
    ],
    "尿频": [
        ("尿路感染", "尿痛 尿急 尿频 发热", "发热及腰背痛改变就诊紧迫性", NHS+"urinary-tract-infections-utis/"),
        ("糖尿病线索", "口渴 多尿 尿频 体重下降", "多次少量与总量增多分开，核血糖", NHS+"type-2-diabetes/symptoms/"),
        ("泌尿系结石", "腰腹绞痛 血尿 腹股沟放射", "疼痛性质和排尿量", NHS+"kidney-stones/"),
    ],
    "鼻咽": [
        ("过敏性鼻炎", "喷嚏 眼痒 鼻痒 暴露后发作", "离开诱因后是否改善", NHS+"allergic-rhinitis/"),
        ("普通感冒", "喷嚏 咽痛 流涕 咳嗽", "核起病和整体变化", NHS+"common-cold/"),
        ("急性鼻窦炎需评估细菌可能", "持续不改善 好转后加重 面痛 发热", "核病程和严重程度，不凭分泌物颜色用药",
         CDC+"antibiotic-use/hcp/clinical-care/adult-outpatient.html"),
        ("A组链球菌咽炎", "咽痛 发热 吞咽痛", "核年龄和病毒表现，按适用流程决定是否检测",
         CDC+"group-a-strep/hcp/clinical-guidance/strep-throat.html"),
    ],
    "关节": [
        ("感染性关节炎", "突发单关节剧痛 肿胀 发热", "无发热也不直接排除，先评紧迫性", NHS+"septic-arthritis/"),
        ("痛风", "突发单关节剧痛 肿胀 足大趾红痛", "以往发作不能排除本次感染", NHS+"gout/"),
        ("骨关节炎", "活动痛 晨僵短", "运动与静止时疼痛区别", NHS+"osteoarthritis/"),
        ("类风湿关节炎", "晨僵久 小关节 对称 肿胀", "核持续时间、分布及滑膜病变", NHS+"rheumatoid-arthritis/symptoms/"),
    ],
    "用药后变化": [
        ("氨氯地平相关水肿", "正在用氨氯地平 踝肿", "核加药时序，单侧新发不能先归因于药", "https://www.nhs.uk/medicines/amlodipine/"),
        ("雷米普利相关干咳", "正在用雷米普利 干咳", "核开始用药时间，有气道或面唇肿胀先急救",
         "https://www.nhs.uk/medicines/ramipril/side-effects-of-ramipril/"),
        ("心力衰竭", "踝肿 平卧更喘 气短", "复核是否另有心脏原因", NHS+"heart-failure/"),
    ],
}
DANGER = set(("突发偏弱 言语异常 突发视力丧失 剧烈眼痛 视野黑影 呼吸增快 少尿 皮肤花斑 难唤醒 "
              "喉舌肿胀 吞咽困难 呕血 黑便 会阴麻木 新排尿困难 双腿无力 胸部压迫 放射痛 冷汗 气短 平卧更喘 突发气短 吸气胸痛 咯血 单腿肿 近晕厥 "
              "突然起病 持续眩晕 步态不稳 瞬间剧痛 颈僵 意识改变 肩尖痛 异常出血 单侧下腹痛 "
              "转右下腹 腰腹绞痛 血尿 突发单关节剧痛").split())

# Only for a clinician's already documented pattern in the specified population.
GOUT = ("https://www.jyg.gov.cn/api-gateway/jpaas-web-server/front/document/download?fileName=1.%E6%88%90%E4%BA%BA%E9%AB%98%E5%B0%BF%E9%85%B8%E8%A1%80%E7%97%87%E4%B8%8E%E7%97%9B%E9%A3%8E%E9%A3%9F%E5%85%BB%E6%8C%87%E5%8D%97%EF%BC%882024%E5%B9%B4%E7%89%88%EF%BC%89.pdf&fileUrl=YW5UzzlvCwcM%2FNHHX%2FtT6HJxh%2BLGJ6jBdMK4AHwLqiLHJjcXrAYVtkhOr0HD6KrMQDfLiOqVQmDvn3ohPhB2LQZulOfBiLU012vYZ6mmU7IgNAe0vlXfNazs%2Fdl8D7rSpf0FEJXHkuWfY%2BuFVlDtJV2SH3ITaSRjSif15rVegLk%3D")
FOOD = {
    "成人2型糖尿病": ("1732844468278_20318.pdf", {
        "阴虚热盛证": (16, "口渴和进食变化，另核血糖及当前症状", "按既有饮食医嘱记饮品种类，不自行限水"),
        "气阴两虚证": (16, "乏力、出汗和用餐及血糖的时序，先评低血糖等风险", "在交班前核下一餐和既定用药安排，别靠茶饮代餐"),
        "阴阳两虚证": (16, "乏力、怕冷与功能变化，另评估新发症状", "按原方案提前备餐，记录班次变化，不自行调整降糖药"),
    }),
    "成人高尿酸血症与痛风": (GOUT, {
        "湿浊证": (21, "核当前阶段、饮品与原饮食方案", "记下点单时的含糖饮品，核对医生给的饮水限制"),
        "湿热证": (21, "突发关节红肿热痛先就诊，不能按旧证自行处理", "在稳定期回看聚餐与饮酒情况，不用药酒调养"),
        "痰瘀证": (21, "核间歇期饮食与关节功能变化", "外卖先按原饮食计划选餐，单记浓汤和饮酒情况"),
        "脾肾亏虚证": (21, "先核肾功能相关医嘱、限液和共病", "依原医嘱列出可选外卖，不笼统加水或高蛋白食物"),
    }),
    "成人高血压": ("1732844468193_68545.pdf", {
        "肝火上炎证": (5, "头胀与烦躁的时序", "口味重的一餐改成酱汁另放，另核盐摄入"),
        "痰湿内阻证": (5, "头重与食欲变化", "把常见的大餐改为较易消化的搭配，先核原饮食计划"),
        "瘀血内阻证": (5, "疼痛部位和新旧变化", "新发或异常疼痛先就医，稳定后再讨论日常口味"),
        "阴虚阳亢证": (5, "耳鸣、口干和夜间感觉", "留意是否因口干频繁选含糖饮料，核限液医嘱"),
        "肾精不足证": (5, "睡眠和腰部不适", "提前备一份与饮食医嘱相容的家常饭，不凭证名进补"),
        "气血两虚证": (5, "气短、乏力及餐后反应", "先评估气短原因，核能否把一餐分成较小份"),
        "冲任失调证": (5, "与月经或围绝经期的关系", "对照同班次记录就餐、症状和既有血压记录"),
    }),
    "成人高脂血症": ("1732844468018_41219.pdf", {
        "痰浊内阻型": (21, "身体沉重与白天嗜睡", "核午餐后困倦与夜间睡眠，另记油炸菜出现的餐次"),
        "痰瘀互结型": (24, "沉重感和胸部不适", "胸部不适先评估，稳定后再选替换一项高油菜"),
        "气滞血瘀型": (26, "情绪和胁部胀痛的联系", "观察忙碌时是否仓促进餐，留一餐专心吃"),
        "气虚血瘀型": (28, "不适和活动量的关系", "先排活动相关心肺危险，稳定后讨论备餐"),
        "肝肾阴虚型": (30, "耳鸣、睡眠、腰膝不适", "将晚餐和睡前加餐分开记录，核活动量与原目标"),
        "脾虚湿盛型": (32, "食后腹胀与排便变化", "从熟悉能耐受的一餐开始，只改一个搭配，另记胀感"),
    }),
}


def check(ok):
    if not ok:
        raise ValueError("unverified")


def keys(obj, fields):
    check(type(obj) is dict and set(obj) == set(fields.split()))


def items(value, limit):
    check(type(value) is list and len(value) <= limit and all(type(s) is str for s in value))
    check(len(set(value)) == len(value))
    return set(value)


def inventory():
    return dict(topics={k: sorted(set(" ".join(r[1] for r in group).split())) for k, group in TOPICS.items()},
                food={k: list(v[1]) for k, v in FOOD.items()})


def compare(obj):
    keys(obj, "topics yes no conflict")
    topics = items(obj["topics"], 3)
    check(topics and topics <= TOPICS.keys())
    yes, no, conflict = (items(obj[k], 50) for k in ("yes", "no", "conflict"))
    known = set().union(*(set(inventory()["topics"][k]) for k in topics))
    check(yes | no | conflict <= known)
    conflict |= yes & no
    yes, no = yes-conflict, no-conflict
    rows = []
    for topic in obj["topics"]:
        for name, features, question, link in TOPICS[topic]:
            cues = set(features.split())
            rows.append(dict(topic=topic, hypothesis=name, consistent=sorted(cues & yes),
                             denied=sorted(cues & no), unresolved=sorted(cues & conflict),
                             unknown=sorted(cues-yes-no-conflict), check=question, source=link))
    # Distinguish shared clues from those unique within this limited comparison.
    focus = [row for row in rows if row["consistent"]]
    if not focus:
        focus = rows
    shared = set.intersection(*(set(r["consistent"]) for r in focus)) if len(focus) > 1 else set()
    gaps = [v for v in sorted(known-yes-no-conflict)
            if 0 < sum(v in r["unknown"] for r in focus) < len(focus)]
    watch = DANGER | ({"喘鸣"} if "暴露后突变" in topics else set())
    safety = sorted((yes | conflict) & watch)
    return dict(recheck_danger=safety, conflicts=sorted(conflict), shared=sorted(shared),
                separating_gaps=gaps, comparisons=rows,
                limit="危险线索先核实，含冲突项，不能直接按词分诊。按主题原顺序，非诊断排序。未列和否认均不能排除，分歧优先核实。"
                      "危险提示不完整，空集不证明可等。不按匹配数估概率。")


def food(obj):
    check(type(obj) is dict)
    keys(obj, "group pattern documented stable restrictions_checked" + (" scope" if "scope" in obj else ""))
    scope = obj.get("scope", "unknown")
    check(scope in ("unknown", "uncomplicated", "guided", "comorbidity"))
    group, name = obj["group"], obj["pattern"]
    check(group in FOOD and type(name) is str)
    for key in ("documented", "stable", "restrictions_checked"):
        check(type(obj[key]) is bool)
    if not obj["stable"]:
        return dict(state="triage_first")
    if not obj["documented"] or not name:
        return dict(state="no_pattern_assignment", next="只按一般生活目标安排，不按证候开方。")
    filename, patterns = FOOD[group]
    if name not in patterns:
        return dict(state="not_covered", next="核对面诊原名与对应指南适用对象。")
    page, revisit, idea = patterns[name]
    link = filename if filename == GOUT else NHC+filename
    population = {
        "成人高尿酸血症与痛风": "先核肾功能不全等合并症。指南主要面向无此类合并症者。",
        "成人2型糖尿病": "本入口仅适用成人2型糖尿病，不外推到1型、妊娠期或其他类型。",
    }.get(group, "先核与饮食相关的合并症和限制。")
    result = dict(group=group, recorded=name, source=link+"#page="+str(page),
                  population=population+"有相关合并症时，须由医师或营养专业人员指导个体方案。",
                  scope=scope, scope_source=link+"#page=4",
                  revisit=revisit, limit="核原指南人群和面诊记录。行动建议为日常安排举例，非原文处方或疗效。")
    if not obj["restrictions_checked"]:
        return dict(state="verify_restrictions", **result)
    if scope in ("unknown", "comorbidity"):
        return dict(state="reference_only", next="仅核原表。先核合并症及是否已有专业人员指导的方案。", **result)
    if scope == "guided":
        return dict(state="existing_plan", next="只按已有专业方案核执行与反应，不另给食材或份量。", **result)
    return dict(state="review_only", everyday_example=idea, **result)

def sha(b):
    return hashlib.sha256(b).hexdigest()


def load():
    path = Path(__file__).resolve().with_name("catalog.json.gz")
    check(path.is_file() and not path.is_symlink() and path.stat().st_size <= 4_000_000)
    data = path.read_bytes()
    check(sha(data) == PIN)
    return json.loads(gzip.decompress(data))


def term(obj, data):
    if "hp" in obj:
        keys(obj, "hp")
        hp = obj["hp"]
        check(type(hp) is str and re.fullmatch(r"HP:[0-9]{7}", hp))
        return dict(total=int(hp in data["terms"]), hp=hp, english=data["terms"].get(hp),
                    credit=data["credit"], limit="仅索引内的原词。没有记录不能判定编号无效。")
    keys(obj, "english")
    name = obj["english"]
    check(type(name) is str and 1 <= len(name) <= 128)
    names = data["terms"]
    needle = name.casefold()
    if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9 ,()-]{2,70}", name):
        found = [hp for hp in names if needle in names[hp].casefold()]
    else:
        # Preserve punctuation, numbers and long terms exactly as in the pinned source.
        found = [hp for hp, value in names.items() if needle == value.casefold()]
        check(found)
    found.sort(key=lambda hp: (names[hp].casefold() != name.casefold(), hp))
    return dict(total=len(found), first_20={hp: names[hp] for hp in found[:20]},
                credit=data["credit"], limit="仅英文词串。核原始表型含义，不自动选第一个。")


def rare(obj, data):
    keys(obj, "present absent")
    yes, no = items(obj["present"], 10), items(obj["absent"], 10)
    check(len(yes) >= 2 and not yes & no and yes | no <= data["terms"].keys())
    matches = []
    for code, (name, kind, entries) in data["records"].items():
        found = defaultdict(set)
        for hp, index in entries:
            if hp in yes or hp in no:
                found[hp].add(data["frequencies"][index])
        # Source exclusions and inconsistent duplicate frequencies never count as matches.
        if not all(len(found[hp]) == 1 and not next(iter(found[hp])).startswith("Excluded")
                   for hp in yes):
            continue
        matches.append(dict(orpha=code, name=name, category=kind,
                            present={hp: sorted(found[hp]) for hp in sorted(yes)},
                            absent_review={hp: sorted(found[hp]) for hp in sorted(no)},
                            record="https://www.orpha.net/en/disease/detail/"+code))
    matches.sort(key=lambda r: int(r["orpha"]))
    return dict(total=len(matches), first_10=matches[:10], credit=data["credit"],
                terms={hp: data["terms"][hp] for hp in sorted(yes | no)},
                source=data["source"], date=data["date"],
                limit="仅按已明确存在的 HPO 编号求交集，按 ORPHA 数字顺序。无祖先推断。"
                      "否认项单列对照，空表表示无对应标注。标注频率不能反推个人风险。"
                      "零匹配也可能是编码、冲突或缺资料。不能确诊、排除或改变就医时机。")


def formulary(obj, data):
    keys(obj, "name as_of")
    text = "".join(unicodedata.normalize("NFKC", obj["name"]).casefold().split())
    check(re.fullmatch(r"[a-z0-9\u3400-\u9fff]{2,48}", text))
    check(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", obj["as_of"]))
    day = date.fromisoformat(obj["as_of"])
    n = min(len(text), 3)
    tokens = {sha(text[i:i+n].encode())[:16] for i in range(len(text)-n+1)}
    results = {}
    for year, entry in data.items():
        candidates = set.intersection(*(set(entry["grams"].get(token, [])) for token in tokens))
        start = date.fromisoformat(entry["start"])
        later = any(start < date.fromisoformat(x["start"]) <= day for x in data.values())
        phase = "尚未执行" if day < start else "已有后版" if later else "已到执行日，另核最新政策"
        results[year] = dict(start=entry["start"], phase=phase, total_pages=len(candidates),
                             first_10_pages=sorted(candidates)[:10], notice=entry["notice"],
                             source=entry["source"], sha256=entry["sha256"])
    return dict(editions=results,
                limit="仅国家基本医保目录两版 PDF 物理页的短词片段交集。可能跨行、见于备注或漏匹配。"
                      "必须回原页核全名、剂型、适用限制、过渡期和当地执行。不能认定报销、注册、在售或用法。")


def unique(pairs):
    check(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def execute(mode, obj):
    if mode == "compare":
        return compare(obj)
    if mode == "food":
        return food(obj)
    if mode == "term":
        return term(obj, load()["rare"])
    if mode == "rare":
        return rare(obj, load()["rare"])
    if mode == "cn":
        return formulary(obj, load()["cn"])
    raise ValueError("unsupported mode")


def main(argv):
    try:
        check(len(argv) == 1)
        mode = argv[0]
        if mode == "catalog":
            result = inventory()
        else:
            raw = sys.stdin.buffer.read(8193)
            check(len(raw) <= 8192)
            result = execute(mode, json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique))
        print(json.dumps(dict(version=VERSION, mode=mode, record=result), ensure_ascii=False))
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, EOFError, RecursionError):
        print('{"status":"unverified","reason":"invalid_input_or_unverified_catalog"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
