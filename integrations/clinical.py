"""Local structured cross-checks only. Read one anonymous JSON object on stdin."""
import itertools
import json
import re
import sys
from fractions import Fraction

VERSION = "13.0.0"
NCCIH = "https://www.nccih.nih.gov/health/"
NHS = "https://www.nhs.uk/medicines/"
FDA = "https://www.fda.gov/"
MSK = "https://www.mskcc.org/cancer-care/integrative-medicine/herbs/"
SOURCES = {
    "dxm": "https://www.medsafe.govt.nz/PROFS/PUArticles/September2022/Opioids-and-serotonergic%20medicines-risk-of-serotonin-syndrome.html",
    "pseudo": "https://www.gov.uk/drug-safety-update/pseudoephedrine-very-rare-risk-of-posterior-reversible-encephalopathy-syndrome-pres-and-reversible-cerebral-vasoconstriction-syndrome-rcvs",
    "diclo": NHS+"diclofenac/taking-diclofenac-with-other-medicines-and-herbal-supplements/",
    "astragalus": NCCIH+"astragalus",
    "reishi": MSK+"reishi-mushroom",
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
    "dongquai": MSK+"dong-quai",
    "interactions": NCCIH+"providers/digest/herb-drug-interactions",
    "ginseng": NCCIH+"asian-ginseng",
    "licorice": NCCIH+"licorice-root",
    "sjw": NCCIH+"st-johns-wort",
    "zolpidem": FDA+"drugs/drug-safety-and-availability/questions-and-answers-risk-next-morning-impairment-after-use-insomnia-drugs-fda-requires-lower",
    "fexofenadine": NHS+"fexofenadine/",
    "antihistamines": NHS+"antihistamines/",
    "montelukast": FDA+"drugs/drug-safety-communications/fda-requires-boxed-warning-about-serious-mental-health-side-effects-asthma-and-allergy-drug",
    "melatonin": NHS+"melatonin/",
    "tramadol": NHS+"tramadol/taking-tramadol-with-other-medicines-and-herbal-supplements/",
    "fluoroquinolone": "https://www.gov.uk/drug-safety-update/fluoroquinolone-antibiotics-must-now-only-be-prescribed-when-other-commonly-recommended-antibiotics-are-inappropriate",
    "sglt2": "https://www.gov.uk/drug-safety-update/sglt2-inhibitors-updated-advice-on-the-risk-of-diabetic-ketoacidosis",
    "rosuvastatin": NHS+"rosuvastatin/",
    "metoprolol": NHS+"metoprolol/taking-metoprolol-with-other-medicines-and-herbal-supplements/",
    "bisoprolol": NHS+"bisoprolol/",
    "fluticasone": NHS+"fluticasone-nasal-spray-and-drops/",
    "mometasone": NHS+"mometasone-nasal-spray/",
    "budesonide": NHS+"budesonide-inhalers/",
    "danshen": "https://pubmed.ncbi.nlm.nih.gov/11302416/",
    "notoginseng": MSK+"yunnan-baiyao",
    "red_yeast_rice": NCCIH+"red-yeast-rice",
    "ephedra": NCCIH+"ephedra",
    "heshouwu": "https://pubmed.ncbi.nlm.nih.gov/31920657/",
    "cetirizine_driving": "https://pubmed.ncbi.nlm.nih.gov/1355427/",
    "fexo_cognition": "https://pubmed.ncbi.nlm.nih.gov/10417497/",
    "h1_pet": "https://pubmed.ncbi.nlm.nih.gov/15286093/",
}
# No spelling similarity or automatic salt/strength/route conversions.
NAMES = {
    "levocetirizine": "左西替利嗪", "desloratadine": "地氯雷他定", "phenylephrine": "去氧肾上腺素",
    "budesonide": "布地奈德", "famotidine": "法莫替丁", "amlodipine": "氨氯地平",
    "oseltamivir": "奥司他韦", "azithromycin": "阿奇霉素", "empagliflozin": "恩格列净",
    "dapagliflozin": "达格列净",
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
    "atorvastatin": "阿托伐他汀", "simvastatin": "辛伐他汀", "rosuvastatin": "瑞舒伐他汀 罗苏伐他汀",
    "clarithromycin": "克拉霉素", "erythromycin": "红霉素",
    "ciprofloxacin": "环丙沙星", "levofloxacin": "左氧氟沙星",
    "pantoprazole": "泮托拉唑", "omeprazole": "奥美拉唑",
    "esomeprazole": "艾司奥美拉唑 埃索美拉唑", "rabeprazole": "雷贝拉唑", "lansoprazole": "兰索拉唑",
    "trimethoprim": "甲氧苄啶", "sulfamethoxazole": "磺胺甲噁唑",
    "fluoxetine": "氟西汀", "sertraline": "舍曲林",
    "escitalopram": "艾司西酞普兰", "citalopram": "西酞普兰", "paroxetine": "帕罗西汀",
    "venlafaxine": "文拉法辛", "duloxetine": "度洛西汀", "metformin": "二甲双胍",
    "green_tea_extract": "浓缩绿茶补充剂", "nadolol": "纳多洛尔", "goldenseal": "北美黄连",
    "acetaminophen": "对乙酰氨基酚 扑热息痛 paracetamol apap",
    "aspirin": "阿司匹林", "ibuprofen": "布洛芬", "naproxen": "萘普生",
    "methotrexate": "甲氨蝶呤", "warfarin": "华法林", "cyclosporine": "环孢素 ciclosporin",
    "cetirizine": "西替利嗪", "loratadine": "氯雷他定",
    "fexofenadine": "非索非那定", "diphenhydramine": "苯海拉明",
    "chlorpheniramine": "氯苯那敏 扑尔敏 马来酸氯苯那敏 chlorphenamine",
    "caffeine": "咖啡因", "amantadine": "金刚烷胺", "ambroxol": "氨溴索",
    "montelukast": "孟鲁司特", "melatonin": "褪黑素", "zolpidem": "唑吡坦",
    "tramadol": "曲马多", "metoprolol": "美托洛尔", "bisoprolol": "比索洛尔",
    "ginkgo": "银杏叶", "dongquai": "当归", "panax_ginseng": "人参",
    "licorice": "甘草", "corticosteroid": "糖皮质激素",
    "st_johns_wort": "贯叶连翘 圣约翰草", "cranberry": "蔓越莓",
    "danshen": "丹参", "notoginseng": "三七", "red_yeast_rice": "红曲",
    "ephedra": "麻黄", "polygonum_multiflorum": "何首乌 制何首乌",
}
ALIASES = {a: name for name, names in NAMES.items() for a in [name, *names.split()]}
ANTIHIST = {"levocetirizine", "desloratadine", "doxylamine", "azelastine", "cetirizine",
            "loratadine", "fexofenadine", "diphenhydramine", "chlorpheniramine"}
SEDATING_H1 = {"diphenhydramine", "chlorpheniramine", "doxylamine"}
FLUOROQUINOLONES = ("ciprofloxacin", "levofloxacin")
SGLT2 = {"empagliflozin", "dapagliflozin"}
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
    ("rosuvastatin", "cyclosporine"): ("重点核暴露", "环孢素可显著升高瑞舒伐他汀暴露并增加肌病风险，立即交处方团队核实", "rosuvastatin"),
    ("melatonin", "warfarin"): ("需核对", "核褪黑素与华法林合用的出血与抗凝监测风险", "melatonin"),
    ("pseudoephedrine", "caffeine"): ("叠加提示", "核拟交感与咖啡因叠加致心悸、血压升高与失眠风险", "pseudo"),
    ("ephedra", "pseudoephedrine"): ("重点核禁忌", "核麻黄与拟交感药叠加的心血管及卒中风险", "ephedra"),
    ("ephedra", "caffeine"): ("重点核禁忌", "核麻黄与咖啡因叠加致高血压、心律失常与失眠风险", "ephedra"),
    ("danshen", "warfarin"): ("风险提示", "核丹参制剂增强华法林抗凝及出血风险，交抗凝团队复核", "danshen"),
    ("notoginseng", "warfarin"): ("风险提示", "核三七制品对凝血和出血风险的潜在影响，勿自行加用", "notoginseng"),
    ("metoprolol", "diltiazem"): ("重点核心率", "核 β 受体阻滞剂与地尔硫䓬叠加致心动过缓或传导阻滞风险", "metoprolol"),
    ("bisoprolol", "diltiazem"): ("重点核心率", "核 β 受体阻滞剂与地尔硫䓬叠加致心动过缓或传导阻滞风险", "bisoprolol"),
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
    PAIRS[agent, "danshen"] = ("类别线索", "核丹参制品与直接口服抗凝药的出血风险", "danshen")
    PAIRS[agent, "notoginseng"] = ("类别线索", "核三七制品与直接口服抗凝药的出血风险", "notoginseng")
for a, b in itertools.combinations((*DOAC, "warfarin", "heparin"), 2):
    if a in DOAC:
        PAIRS[a, b] = ("抗凝重叠", "区分医生安排的转换期、专科方案与误叠加", "doac")
for antibiotic in ("clarithromycin", "erythromycin"):
    PAIRS["simvastatin", antibiotic] = (
        "重点核禁忌", "核全身用大环内酯与辛伐他汀，立即交处方团队确认，勿自行改药", "statin")
    PAIRS["atorvastatin", antibiotic] = (
        "重点核暴露", "核全身用大环内酯下的他汀暴露与肌肉损伤风险", "statin")
for statin in ("atorvastatin", "simvastatin", "rosuvastatin"):
    PAIRS["red_yeast_rice", statin] = (
        "同类叠加", "红曲可能含与洛伐他汀结构相同的莫纳可林 K，核与他汀叠加肌病及肝损风险", "red_yeast_rice")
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
    PAIRS["tramadol", agent] = ("重点核毒性", "核曲马多与血清素能药物合用的血清素综合征及癫痫风险", "tramadol")
for cns in (*SEDATING_H1, "gabapentin", "tramadol"):
    PAIRS["zolpidem", cns] = ("中枢镇静叠加", "核唑吡坦与镇静药物叠加致次日驾驶及精细操作受损风险", "zolpidem")
for h1 in SEDATING_H1:
    PAIRS["tramadol", h1] = ("中枢镇静叠加", "核曲马多与第一代抗组胺药叠加嗜睡及呼吸抑制风险", "tramadol")
for fq in FLUOROQUINOLONES:
    PAIRS[fq, "warfarin"] = ("需核对", "核氟喹诺酮与华法林合用的 INR 升高与出血风险", "fluoroquinolone")
    for nsaid in ("ibuprofen", "naproxen", "diclofenac"):
        PAIRS[fq, nsaid] = ("类别线索", "核氟喹诺酮与口服 NSAID 合用增加中枢兴奋/抽搐风险", "fluoroquinolone")
PAIRS["ciprofloxacin", "caffeine"] = ("暴露增加", "环丙沙星可减慢咖啡因代谢，核心悸、焦虑及失眠风险", "fluoroquinolone")
for agent in ("aspirin", "ibuprofen", "naproxen"):
    PAIRS["diclofenac", agent] = ("同类叠加", "核全身用 NSAID 叠加，另核剂型及抗血小板医嘱", "diclo")
PAIRS["astragalus", "cyclosporine"] = ("类别线索", "核黄芪制品和免疫抑制治疗，交处方团队", "astragalus")
PAIRS["reishi", "warfarin"] = ("风险提示", "核具体制品及出血风险，不外推所有部位", "reishi")
INDEX = {frozenset(k): v for k, v in PAIRS.items()}

MASS = {"g": 1000000, "mg": 1000, "mcg": 1, "μg": 1, "µg": 1}
BASIS = ("片", "粒", "袋", "支", "枚", "贴", "mL", "喷", "滴", "tablet", "capsule")

# Authoritative alertness / work-performance profiles for high-intensity workforce decisions.
# Every entry cites a verified public source; never guarantees zero drowsiness or safe driving.
WORK_PROFILES = {
    "diphenhydramine": ("high_sedation", "显著嗜睡与反应迟缓，次日仍可能残留损伤；禁止在驾驶、登高或精密操作前使用", "drive", "常见口服起效约15–60分钟，但镇静负担重"),
    "chlorpheniramine": ("high_sedation", "第一代抗组胺药，易致明显困倦与注意力下降，常见于复方感冒药（含部分感冒灵）", "drive", "口服起效较快但工作专注和驾驶风险高"),
    "doxylamine": ("high_sedation", "强镇静第一代抗组胺药，常见于夜用感冒胶囊，严禁在白天开会或驾驶前使用", "drive", "仅限睡前场景，且需留意次晨残留困倦"),
    "zolpidem": ("high_sedation", "FDA 警示次晨血药浓度仍可损害驾驶与警觉性，即使自觉清醒亦不保证安全", "zolpidem", "仅处方失眠管理，需核足量睡眠窗与最低有效剂量"),
    "tramadol": ("high_sedation", "阿片类镇痛药，可致困倦、头晕和判断力下降，影响驾驶与操机安全", "tramadol", "处方镇痛，严禁在受损状态下驾驶"),
    "gabapentin": ("high_sedation", "常见嗜睡与头晕，首次用药或加量阶段尤其影响驾驶和精细工作", "drive", "处方药，不得自行调整"),
    "cetirizine": ("variable_sedation", "二代抗组胺药但部分人群仍有困倦及轻度驾驶偏移（Ramaekers 1992；PET 脑H1占位中等）", "cetirizine_driving", "口服常在1小时内起效，首次使用不宜直接安排高危驾驶"),
    "levocetirizine": ("variable_sedation", "左旋西替利嗪整体较一代温和，但个体仍可能困倦，按本盒说明核驾驶警示", "antihistamines", "口服约1小时左右起效，首次使用观察个人反应"),
    "azelastine": ("variable_sedation", "鼻喷局效起效快，但仍有少数人报告嗜睡或苦味，首次使用须留意警觉变化", "antihistamines", "鼻喷起效常快于口服抗组胺药，仍需核局部标签"),
    "dextromethorphan": ("variable_sedation", "止咳成分可引起头晕或轻度困倦，且与血清素能药物合用存在严重风险", "dxm", "须核复方中是否同时含镇静抗组胺药"),
    "melatonin": ("variable_sedation", "可诱发困倦，服后不宜驾驶或操作机械，需核与抗凝药等合用", "melatonin", "限睡前调节节律讨论，不作日间提神方案"),
    "amantadine": ("variable_sedation", "常见于部分复方抗感冒药，可致头晕、失眠或注意力波动，需核本盒警示", "drive", "复方隐藏成分常见，须与单方对照必要性"),
    "fexofenadine": ("minimally_sedating", "随机对照及 PET 脑 H1 占位研究显示镇静风险极低，但仍不可承诺零困倦或绝对安全驾驶", "fexo_cognition", "口服约1–2小时起效，工作专注影响相对较低"),
    "loratadine": ("minimally_sedating", "一般归类为低镇静二代抗组胺药，但个体差异仍存在，首次使用宜先观察反应", "fexo_cognition", "口服常约1–3小时起效，个体差异需结合既往耐受"),
    "desloratadine": ("minimally_sedating", "低镇静二代抗组胺药，通常较少困倦，但仍不承诺绝对不困", "antihistamines", "每日一次长效覆盖，需核当地说明书"),
    "fluticasone": ("minimally_sedating", "鼻用糖皮质激素一般无中枢镇静，适合需保持白天清醒的持续鼻炎管理", "fluticasone", "局部抗炎通常需数日至数周达充分效果，不作即时速效承诺"),
    "mometasone": ("minimally_sedating", "鼻用糖皮质激素一般不致困倦，需按规范喷鼻并核局部不良反应", "mometasone", "充分起效需持续规范使用，非瞬时起效"),
    "budesonide": ("minimally_sedating", "局部吸入/鼻用激素一般不致中枢嗜睡，须按医嘱与具体装置核对", "budesonide", "控制型抗炎为主，非急性速效缓解"),
    "acetaminophen": ("minimally_sedating", "单方常规用于解热镇痛通常不致嗜睡，重点防复方重复过量伤肝", "acetaminophen", "单方口服常见30–60分钟起效，严禁与含对乙酰氨基酚复方叠加"),
    "ibuprofen": ("minimally_sedating", "单方口服解热镇痛通常不致困倦，重点核胃肠道、肾脏、心血管及抗凝禁忌", "ibuprofen", "单方口服常见30–60分钟起效，空腹与肾风险须另核"),
    "naproxen": ("minimally_sedating", "作用时间较长且通常不致困倦，重点核 NSAID 胃肠、肾及心血管风险", "ibuprofen", "持续时间较长，不与布洛芬或双氯芬酸叠用"),
    "pseudoephedrine": ("stimulant_or_sleep_risk", "可缓解鼻塞但易致心悸、紧张、失眠及血压升高；英国 MHRA 提示罕见 PRES/RCVS 警讯", "pseudo", "晚间服用易影响睡眠与次日状态；未控制高血压及严重肾病忌用"),
    "caffeine": ("stimulant_or_sleep_risk", "部分复方感冒/止痛药含咖啡因；不能抵消抗组胺药的驾驶损伤，晚服可致失眠与心悸", "drive", "不可借咖啡因宣称复方感冒药不影响驾驶"),
    "phenylephrine": ("stimulant_or_sleep_risk", "拟交感减充血成分，关注血压、心率及口服用药证据局限", "drive", "核具体剂型（口服与鼻用证据不同）"),
    "ephedra": ("stimulant_or_sleep_risk", "麻黄碱类强心血管与中枢兴奋风险，关联高血压、心梗和卒中，严禁自行提神", "ephedra", "高危禁自行用于提神或减重"),
    "montelukast": ("neuropsych_watch", "FDA 黑框警示严重神经精神不良反应（激越、梦魇、抑郁等），需评估获益与替代", "montelukast", "非首选普通轻度过敏性鼻炎，出现情绪或睡眠异常即停并就医"),
}
WORK_TASKS = {"driving", "precision_or_machinery", "meeting_or_speech", "deep_focus", "sleep_protection"}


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
                if name == "zolpidem":
                    alerts.append(dict(ref=ref, **lead(("任务安全", "FDA 警示次晨驾驶和警觉损伤，勿自行加量", "zolpidem"))))
                if name == "montelukast":
                    alerts.append(dict(ref=ref, **lead(("重点核警示", "FDA 黑框警示严重神经精神及睡眠不良反应", "montelukast"))))
                if name in SGLT2:
                    alerts.append(dict(ref=ref, **lead(("重点核急症", "核正常血糖酮症酸中毒警讯（腹痛呕吐深快呼吸即急诊）", "sglt2"))))
                if name == "polygonum_multiflorum":
                    alerts.append(dict(ref=ref, **lead(("重点核肝损", "口服何首乌及其制剂存在肝损伤警示，黄染或肝异常立即停用就医", "heshouwu"))))
                if name == "ephedra":
                    alerts.append(dict(ref=ref, **lead(("重点核禁忌", "麻黄含心血管及卒中严重风险，勿用于提神或自行配伍", "ephedra"))))
                if name == "amantadine":
                    alerts.append(dict(ref=ref, **lead(("任务安全", "复方感冒药常见金刚烷胺，核头晕、失眠及驾驶影响", "drive"))))
                if name == "caffeine":
                    alerts.append(dict(ref=ref, **lead(("任务安全", "咖啡因不能抵消镇静药的驾驶损伤，核失眠、心悸及总量", "drive"))))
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


def _short_token(s, limit=40):
    require(type(s) is str and 1 <= len(s) <= limit and all(c.isprintable() for c in s))
    out = s.strip()
    require(bool(out))
    return out


def exposure_multi(obj):
    """Multi-product, multi-ingredient trailing-24h exposure decomposition for one subject.

    Enforces: subject isolation, strict 2-pass same_as deduplication (no cycles, no cross-subject
    or excluded-target drops, matching product/dose/unit), kit sub-item protection,
    concentration/basis mismatch blocking, unknown-strength unverified products, and exact Fraction arithmetic.
    """
    fields(obj, "subject products events")
    subject = _short_token(obj["subject"])
    prods_raw, events_raw = obj["products"], obj["events"]
    require(type(prods_raw) is list and 1 <= len(prods_raw) <= 24)
    require(type(events_raw) is list and 1 <= len(events_raw) <= 48)

    products = {}
    for p in prods_raw:
        allowed = {"product_id", "identity_state", "concentration_changed", "ingredients",
                   "is_kit_aggregate", "subitem_id"}
        require(type(p) is dict and {"product_id", "identity_state", "concentration_changed", "ingredients"} <= set(p)
                and set(p) <= allowed)
        pid = _short_token(p["product_id"])
        require(pid not in products)
        id_state = p["identity_state"]
        require(id_state in ("fields_agree", "verify_units", "mismatch", "unverified"))
        require(type(p["concentration_changed"]) is bool)
        is_kit_agg = p.get("is_kit_aggregate", False)
        require(type(is_kit_agg) is bool)
        subitem = None if p.get("subitem_id", None) is None else _short_token(p["subitem_id"])
        ings_raw = p["ingredients"]
        require(type(ings_raw) is list and len(ings_raw) <= 16)
        has_unknown_strength = False
        if not ings_raw:
            require(id_state == "unverified")
            has_unknown_strength = True
        ings = []
        seen_ing = set()
        for entry in ings_raw:
            require(type(entry) is list and len(entry) == 5)
            raw_name, val_s, unit, per_s, basis = entry
            canon = ingredient(raw_name)
            if canon != "?":
                require(canon not in seen_ing)
                seen_ing.add(canon)
            if val_s is None or unit is None or per_s is None or basis is None:
                require(id_state == "unverified")
                has_unknown_strength = True
                ings.append(dict(name=canon, value=None, unit=unit, per=None, basis=basis))
            else:
                require(type(unit) is str and unit in MASS and type(basis) is str and basis in BASIS)
                val, per = number(val_s), number(per_s)
                require(val > 0 and per > 0 and (basis == "mL" or per == 1))
                ings.append(dict(name=canon, value=val, unit=unit, per=per, basis=basis))
        products[pid] = dict(
            identity_state=id_state,
            concentration_changed=p["concentration_changed"],
            is_kit_aggregate=is_kit_agg,
            subitem_id=subitem,
            ingredients=ings,
            has_unknown_strength=has_unknown_strength,
        )

    # Pass 1: validate all events before resolving same_as links
    seen_ev = set()
    parsed_events = []
    by_event = {}
    for row in events_raw:
        fields(row, "event subject product_id subitem_id same_as state ago quantity unit")
        tok = row["event"]
        require(type(tok) is int and 1 <= tok <= 99 and tok not in seen_ev)
        seen_ev.add(tok)
        ev_subj = _short_token(row["subject"])
        pid = None if row["product_id"] is None else _short_token(row["product_id"])
        require(pid is None or pid in products)
        sub = None if row["subitem_id"] is None else _short_token(row["subitem_id"])
        same_as = row["same_as"]
        require(same_as is None or (type(same_as) is int and 1 <= same_as <= 99 and same_as != tok))
        state = row["state"]
        require(state in ("taken", "unknown", "planned", "skipped"))
        ago = row["ago"]
        require(ago is None or (type(ago) is int and 0 <= ago <= 525600))
        qty = None if row["quantity"] is None else number(row["quantity"])
        require(qty is None or qty > 0)
        unit = row["unit"]
        require(unit is None or (type(unit) is str and unit in BASIS))
        item = dict(event=tok, subject=ev_subj, product_id=pid, subitem_id=sub,
                    same_as=same_as, state=state, ago=ago, quantity=qty, unit=unit)
        parsed_events.append(item)
        by_event[tok] = item

    # Validate same_as targets across ALL events (no dangling, no chains/cycles, no cross-subject)
    for ev in parsed_events:
        sa = ev["same_as"]
        if sa is not None:
            require(sa in by_event)
            ref = by_event[sa]
            require(ref["same_as"] is None)  # forbid chains & cycles
            require(ref["subject"] == ev["subject"])  # forbid cross-subject dedup

    included, deduped, outside, other_subject, unresolved = [], [], [], [], []
    totals = {}

    for ev in parsed_events:
        tok = ev["event"]
        if ev["subject"] != subject:
            other_subject.append(tok)
            continue
        if ev["state"] in ("planned", "skipped") or (ev["ago"] is not None and ev["ago"] > 1440):
            outside.append(tok)
            continue
        if ev["same_as"] is not None:
            ref = by_event[ev["same_as"]]
            ref_excluded = (ref["subject"] != subject
                            or ref["state"] in ("planned", "skipped")
                            or (ref["ago"] is not None and ref["ago"] > 1440))
            same_sig = (ev["product_id"], ev["subitem_id"], ev["quantity"], ev["unit"]) == (
                ref["product_id"], ref["subitem_id"], ref["quantity"], ref["unit"]
            )
            if ref_excluded:
                unresolved.append(dict(event=tok, reasons=["same_as_points_to_excluded_event"]))
                continue
            if not same_sig:
                unresolved.append(dict(event=tok, reasons=["same_as_dose_or_product_conflict"]))
                continue
            deduped.append(tok)
            continue

        reasons = []
        pid, sub, qty, unit = ev["product_id"], ev["subitem_id"], ev["quantity"], ev["unit"]
        if ev["state"] == "unknown":
            reasons.append("intake_state_unknown")
        if ev["ago"] is None or ev["ago"] == 1440:
            reasons.append("time_unknown_or_boundary_24h")
        if qty is None or unit is None:
            reasons.append("quantity_or_unit_missing")
        if pid is None:
            reasons.append("product_unidentified")
        else:
            prod = products[pid]
            if prod["is_kit_aggregate"]:
                reasons.append("kit_subitem_unverified")
            if sub != prod["subitem_id"]:
                reasons.append("kit_subitem_mismatch")
            if prod["concentration_changed"]:
                reasons.append("concentration_basis_changed")
            if prod["identity_state"] != "fields_agree":
                reasons.append("product_identity_" + prod["identity_state"])
            if prod["has_unknown_strength"]:
                reasons.append("unknown_ingredient_or_strength")
            elif unit is not None and not all(ing["basis"] == unit for ing in prod["ingredients"]):
                reasons.append("unit_basis_mismatch")
            if any(ing["name"] == "?" for ing in prod["ingredients"]):
                reasons.append("unknown_ingredient_in_product")

        if reasons:
            unresolved.append(dict(event=tok, reasons=reasons))
            continue

        prod = products[pid]
        for ing in prod["ingredients"]:
            mcg = ing["value"] * MASS[ing["unit"]] * qty / ing["per"]
            mg = mcg / Fraction(1000)
            entry = totals.setdefault(ing["name"], dict(mg=Fraction(0), original_units=[], events=[]))
            entry["mg"] += mg
            entry["original_units"].append(dict(
                event=tok, product_id=pid,
                quantity=str(qty), unit=unit,
                strength=f"{ing['value']}{ing['unit']}/{ing['per']}{ing['basis']}",
                calculated_mg=str(mg),
            ))
            entry["events"].append(tok)
        included.append(tok)

    per_ing = {
        name: dict(known_mg=str(v["mg"]), events=v["events"], breakdown=v["original_units"])
        for name, v in sorted(totals.items())
    }
    return dict(
        subject=subject,
        per_ingredient=per_ing,
        included_events=included,
        deduplicated_events=deduped,
        excluded_not_taken_or_outside=outside,
        excluded_other_subject=other_subject,
        unresolved=unresolved,
        limit="仅汇总同一对象已确认且品规一致的最近24小时实服小计（精确分数）。计划/跳过/他人/重复事件均不计入。"
              "存在未决事件、浓度或分母变更、套装未分拆或重复指针冲突时阻断换算，且绝不反推剩余可服量或判安全。",
    )


def workfit(obj):
    """Evaluate alertness, sedation, sleep disruption, and task safety for high-intensity workers."""
    fields(obj, "ingredients tasks first_dose sleep_deprived demands_zero_drowsiness_guarantee")
    raw_ings, tasks = obj["ingredients"], obj["tasks"]
    require(type(raw_ings) is list and 1 <= len(raw_ings) <= 16)
    require(type(tasks) is list and 1 <= len(tasks) <= len(WORK_TASKS)
            and all(type(t) is str and t in WORK_TASKS for t in tasks)
            and len(set(tasks)) == len(tasks))
    for flag in ("first_dose", "sleep_deprived", "demands_zero_drowsiness_guarantee"):
        require(type(obj[flag]) is bool)

    profiles, warnings, unverified = [], [], []
    high_risk_task = bool(set(tasks) & {"driving", "precision_or_machinery"})
    focus_task = bool(set(tasks) & {"meeting_or_speech", "deep_focus"})
    sleep_task = "sleep_protection" in tasks

    for raw in raw_ings:
        canon = ingredient(raw)
        if canon in WORK_PROFILES:
            tier, note, src_key, onset = WORK_PROFILES[canon]
            profiles.append(dict(
                ingredient=canon,
                sedation_tier=tier,
                onset_and_duration_note=onset,
                alertness_note=note,
                source=SOURCES[src_key],
            ))
            if tier == "high_sedation":
                warnings.append(f"{canon}：高镇静或次晨损伤风险，不得用于驾驶、登高、操机或高专注任务前。")
            elif tier == "variable_sedation":
                if high_risk_task or obj["first_dose"] or obj["sleep_deprived"]:
                    warnings.append(f"{canon}：存在个体困倦或头晕风险；首次用药、缺觉或涉及驾驶/精密操作前须审慎评估。")
                elif focus_task:
                    warnings.append(f"{canon}：部分人仍可能轻度困倦，不能承诺演讲或深度专注零影响。")
            elif tier == "stimulant_or_sleep_risk":
                if sleep_task or obj["sleep_deprived"]:
                    warnings.append(f"{canon}：拟交感/兴奋成分易干扰夜间睡眠及次日恢复，并关注血压与心率。")
            elif tier == "neuropsych_watch":
                warnings.append(f"{canon}：存在 FDA 神经精神及睡眠黑框警示，须评估获益与替代方案。")
        else:
            unverified.append(canon)
            profiles.append(dict(
                ingredient=canon,
                sedation_tier="unverified_alertness",
                onset_and_duration_note="未收录起效与持续时间资料，须查当地现行说明书及对照试验。",
                alertness_note="未收录警觉与驾驶资料，不能默认不影响工作或可安全驾驶。",
                source=SOURCES["drive"],
            ))
            warnings.append(f"{canon}：未收录任务安全资料，不能默认可驾驶或零困倦。")

    guarantee_refused = bool(obj["demands_zero_drowsiness_guarantee"])
    if guarantee_refused:
        warnings.append("拒绝提供“绝对不困”“保证即时见效”或“可安全开车”的承诺：个体镇静反应与病情本身均存在变异。")
    if high_risk_task and (obj["first_dose"] or obj["sleep_deprived"]):
        warnings.append("涉及驾驶或精密操作且处于首次用药/睡眠不足状态：不建议作业前试药，须准备替代交通或替班。")

    return dict(
        tasks=tasks,
        profiles=profiles,
        unverified_ingredients=unverified,
        guarantee_refused=guarantee_refused,
        task_warnings=list(dict.fromkeys(warnings)),
        comparison_axes=["目标症状改善幅度", "开始与充分起效时间", "持续时长", "镇静与反应速度风险",
                         "夜间睡眠与次日专注影响", "个体禁忌与既往耐受", "直接比较证据缺口"],
        limit="仅基于公开权威安全与药理资料做结构化分层提示。没有直接头对头试验时不按品牌排“最快/最强”，"
              "任何情形下均不输出“可安全开车”或“保证不困”。",
    )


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


MODES = dict(criteria=criteria, lr=lr, rx=rx, exposure=exposure,
             exposure_multi=exposure_multi, workfit=workfit, habit=habit)


def unique(pairs):
    require(len(pairs) == len(dict(pairs)))
    return dict(pairs)


def main(argv):
    try:
        require(len(argv) == 1)
        mode = argv[0]
        if mode == "catalog":
            record = dict(
                names=NAMES,
                work_profiles=sorted(WORK_PROFILES),
                work_tasks=sorted(WORK_TASKS),
                codes="同一个 x1 至 x99 表示同一已核但未收录的成分，? 表示身份不明",
                schemas=dict(
                    exposure={"events": [{"event": 1, "ago": 120, "state": "taken", "mg": "500", "units": "1"}]},
                    exposure_multi={
                        "subject": "self",
                        "products": [{"product_id": "P1", "identity_state": "fields_agree", "concentration_changed": False,
                                      "is_kit_aggregate": False, "subitem_id": None,
                                      "ingredients": [["acetaminophen", "500", "mg", "1", "片"]]}],
                        "events": [{"event": 1, "subject": "self", "product_id": "P1", "subitem_id": None,
                                    "same_as": None, "state": "taken", "ago": 120, "quantity": "1", "unit": "片"}],
                    },
                    workfit={"ingredients": ["fexofenadine", "cetirizine"], "tasks": ["meeting_or_speech", "driving"],
                             "first_dose": True, "sleep_deprived": False, "demands_zero_drowsiness_guarantee": False},
                    rx={"current": [["华法林"]], "planned": [["布洛芬"]]},
                ),
            )
        else:
            require(mode in MODES)
            limit = 65536 if mode == "exposure_multi" else 16384
            data = sys.stdin.buffer.read(limit + 1)
            require(len(data) <= limit)
            record = MODES[mode](json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique))
        print(json.dumps(dict(version=VERSION, mode=mode, record=record), ensure_ascii=False))
        return 0
    except (ValueError, TypeError, KeyError, RecursionError, OSError):
        print('{"status":"unverified","reason":"invalid_or_incomplete_input"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
