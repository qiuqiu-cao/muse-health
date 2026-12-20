"""Local structured cross-checks only. Read one anonymous JSON object on stdin."""
import itertools
import json
import re
import sys
from fractions import Fraction

VERSION = "15.0.0-rc6"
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
    "loperamide": NHS+"loperamide/",
    "omeprazole": NHS+"omeprazole/",
    "paracetamol": NHS+"paracetamol-for-adults/",
    "allopurinol": NHS+"allopurinol/",
    "colchicine": NHS+"colchicine/",
    "gtn": NHS+"glyceryl-trinitrate-gtn/",
    "sildenafil": NHS+"sildenafil-viagra/",
    "amlodipine": NHS+"amlodipine/",
    "losartan": NHS+"losartan/",
    "lisinopril": NHS+"lisinopril/",
    "metformin": NHS+"metformin/",
    "levothyroxine": NHS+"levothyroxine/",
    "clopidogrel": NHS+"clopidogrel/",
    "atorvastatin": NHS+"atorvastatin/",
    "simvastatin": NHS+"simvastatin/",
    "hydrocortisone_skin": NHS+"hydrocortisone-for-skin/",
    "clotrimazole": NHS+"clotrimazole/",
    "carbocisteine": NHS+"carbocisteine/",
    "amoxicillin": NHS+"amoxicillin/",
    "doxycycline": NHS+"doxycycline/",
    "azithromycin": NHS+"azithromycin/",
    "prednisolone": NHS+"prednisolone/",
    "gaviscon": NHS+"gaviscon/",
    "domperidone": NHS+"domperidone/",
    "spironolactone": NHS+"spironolactone/",
    "digoxin": NHS+"digoxin/",
    "lithium": NHS+"lithium/",
    "loratadine": NHS+"loratadine/",
    "cetirizine": NHS+"cetirizine/",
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
    "loperamide": "洛哌丁胺 盐酸洛哌丁胺",
    "domperidone": "多潘立酮",
    "smectite": "蒙脱石散 双八面体蒙脱石",
    "hydrotalcite": "铝碳酸镁",
    "alginate_antacid": "海藻酸钠抗酸复方",
    "oral_rehydration_salts": "口服补液盐 ors",
    "carbocisteine": "羧甲司坦",
    "acetylcysteine": "乙酰半胱氨酸 nac",
    "hydrocortisone_topical": "外用氢化可的松 氢化可的松乳膏",
    "clotrimazole_topical": "外用克霉唑 克霉唑乳膏",
    "diclofenac_topical": "外用双氯芬酸 双氯芬酸二乙胺乳胶剂",
    "nitroglycerin": "硝酸甘油 gtn",
    "sildenafil": "西地那非",
    "allopurinol": "别嘌醇",
    "colchicine": "秋水仙碱",
    "spironolactone": "螺内酯",
    "digoxin": "地高辛",
    "lithium": "锂盐 碳酸锂",
    "prednisolone": "泼尼松龙",
    "azathioprine": "硫唑嘌呤",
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
# v15.2 verified high-risk chronic & OTC interaction additions
PAIRS["nitroglycerin", "sildenafil"] = ("重点核禁忌", "硝酸酯类与西地那非严禁合用，可致危及生命的严重低血压", "gtn")
for _mac in ("clarithromycin", "erythromycin"):
    PAIRS["colchicine", _mac] = ("重点核毒性", "大环内酯可显著升高秋水仙碱血药浓度并致严重中毒或骨髓抑制，立即交处方团队核实", "colchicine")
    PAIRS["domperidone", _mac] = ("重点核QT风险", "多潘立酮与全身用大环内酯合用可延长QT间期并增加心律失常风险", "domperidone")
    PAIRS["digoxin", _mac] = ("重点核中毒", "核大环内酯升高地高辛血药浓度与洋地黄中毒风险", "digoxin")
    PAIRS["loperamide", _mac] = ("需核对", "核大环内酯增加洛哌丁胺暴露及心脏不良反应风险", "loperamide")
PAIRS["colchicine", "cyclosporine"] = ("重点核毒性", "环孢素可显著增加秋水仙碱毒性与肌病/骨髓抑制风险，立即交处方团队核实", "colchicine")
PAIRS["allopurinol", "azathioprine"] = ("重点核毒性", "别嘌醇抑制硫唑嘌呤代谢可致致命性骨髓抑制，严禁未经专科调量合用", "allopurinol")
for _raas in ("lisinopril", "losartan"):
    PAIRS["spironolactone", _raas] = ("重点核高钾", "螺内酯与ACEI/ARB合用增加高钾血症与肾功能恶化风险，须规律监测血钾与肌酐", "spironolactone")
    PAIRS["lithium", _raas] = ("重点核中毒", "ACEI/ARB可降低锂盐清除并诱发锂中毒，须由医生密切监测血锂浓度", "lithium")
for _ns in ("ibuprofen", "naproxen", "diclofenac"):
    PAIRS["lithium", _ns] = ("重点核中毒", "口服NSAID可显著升高血锂浓度并致锂中毒，切勿自行购买合用", "lithium")
    PAIRS["prednisolone", _ns] = ("出血信号", "全身用糖皮质激素与口服NSAID合用显著增加消化道溃疡及出血风险", "prednisolone")
PAIRS["prednisolone", "aspirin"] = ("出血信号", "全身用糖皮质激素与阿司匹林合用增加消化道出血风险，核抗血小板医嘱", "prednisolone")
PAIRS["digoxin", "diltiazem"] = ("重点核心率", "地尔硫䓬可升高地高辛浓度并叠加心动过缓/传导阻滞风险", "digoxin")
PAIRS["digoxin", "spironolactone"] = ("需核对", "螺内酯可能升高地高辛浓度并影响血钾，须医生监测", "digoxin")
for _fq in FLUOROQUINOLONES:
    PAIRS["domperidone", _fq] = ("重点核QT风险", "多潘立酮与氟喹诺酮合用存在QT延长叠加风险，请由医生/药师核原文", "domperidone")
    PAIRS["smectite", _fq] = ("吸收间隔提示", "蒙脱石散强吸附作用可降低氟喹诺酮口服吸收，须按说明书严格间隔服药时间", "fluoroquinolone")
PAIRS["smectite", "levothyroxine"] = ("吸收间隔提示", "蒙脱石散可吸附左甲状腺素并影响吸收，须按说明书严格错开并复查甲功", "levothyroxine")
PAIRS["smectite", "doxycycline"] = ("吸收间隔提示", "蒙脱石散可降低多西环素口服吸收，须按说明书间隔服用", "doxycycline")
PAIRS["hydrotalcite", "levothyroxine"] = ("吸收间隔提示", "含铝镁抗酸药可显著降低左甲状腺素吸收，须按说明书间隔数小时", "levothyroxine")
PAIRS["hydrotalcite", "ciprofloxacin"] = ("吸收间隔提示", "含铝镁抗酸药螯合环丙沙星显著降低疗效，须按说明书严格错开", "fluoroquinolone")
PAIRS["hydrotalcite", "levofloxacin"] = ("吸收间隔提示", "含铝镁抗酸药螯合左氧氟沙星降低吸收，须按说明书严格错开", "fluoroquinolone")
PAIRS["hydrotalcite", "doxycycline"] = ("吸收间隔提示", "含铝镁抗酸药降低多西环素吸收，须按说明书严格错开", "doxycycline")
for _abx in ("doxycycline", "azithromycin", "amoxicillin"):
    PAIRS[_abx, "warfarin"] = ("需核对", "核抗菌药使用期间华法林抗凝INR波动与出血风险，勿自行改量", "warfarin")
PAIRS["amlodipine", "simvastatin"] = ("重点核剂量", "氨氯地平可升高辛伐他汀暴露，须核当地说明书辛伐他汀日剂量上限及肌痛风险", "simvastatin")
for _ppi in ("omeprazole", "esomeprazole"):
    PAIRS["levothyroxine", _ppi] = ("吸收提示", "抑酸药可能影响左甲状腺素吸收，长期联用须按医嘱监测TSH", "levothyroxine")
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
    "diclofenac": ("minimally_sedating", "单方口服双氯芬酸通常不致嗜睡，重点核胃肠、肾、心血管及与口服NSAID叠加禁忌", "diclo", "起效较快但心血管及消化道风险须逐项核对"),
    "diclofenac_topical": ("minimally_sedating", "局部外用双氯芬酸凝胶一般不致嗜睡，注意局部皮肤破损禁忌及全身NSAID叠加总量", "diclo", "局部起效且全身暴露较低，仍须核说明书部位与日涂抹上限"),
    "aspirin": ("minimally_sedating", "通常不致嗜睡，严格区分抗血小板长期处方与解热镇痛用途，核出血与儿童瑞氏综合征禁忌", "ibuprofen", "处方抗血小板患者严禁自行停药或叠加其他NSAID"),
    "loperamide": ("variable_sedation", "偶可致头晕或轻度困倦，急性腹泻伴高热血便禁用，严禁超量（心脏毒性）", "loperamide", "对症止泻常在1–3小时起效，驾驶前留意头晕反应"),
    "domperidone": ("minimally_sedating", "一般较少中枢镇静，但须严格核QT延长、心脏病史及合用大环内酯/氟喹诺酮禁忌", "domperidone", "限短期对症评估，按当地说明书核最大日剂量与疗程"),
    "smectite": ("minimally_sedating", "局部消化道物理吸附通常不致嗜睡，重点与长期口服药（如左甲状腺素、抗菌药）错开服药间隔", "loperamide", "需与补液并行，不能替代血便高热感染就医"),
    "hydrotalcite": ("minimally_sedating", "局部中和胃酸通常不致嗜睡，注意与左甲状腺素、氟喹诺酮、四环素间隔服用", "gaviscon", "局部起效较快但持续时间较短，反复烧心伴警讯须面诊"),
    "alginate_antacid": ("minimally_sedating", "海藻酸钠抗酸复方通常不致嗜睡，留意含钠量对高血压/限钠者的影响", "gaviscon", "餐后局部形成屏障起效较快，不替代消化道出血或心源胸痛评估"),
    "omeprazole": ("minimally_sedating", "抑酸药一般不致困倦，重点核氯吡格雷与左甲状腺素相互作用及长期应用评估", "omeprazole", "充分抑酸需连续服用数日，非即刻瞬时缓解"),
    "famotidine": ("minimally_sedating", "H2受体拮抗剂一般不致明显困倦，少数人可有头晕，肾功能不全须核减量", "gaviscon", "起效常快于PPI（约1小时内），持续约10–12小时"),
    "ambroxol": ("minimally_sedating", "祛痰药一般不致困倦，重点核复方感冒药中是否夹带扑尔敏或伪麻黄碱", "carbocisteine", "常规祛痰对症，无红旗短程可讨论"),
    "carbocisteine": ("minimally_sedating", "黏液调节祛痰药通常不致困倦，活动性消化性溃疡者慎用或核说明书禁忌", "carbocisteine", "非镇咳速效药，需核伴随气促或长期咳嗽病因"),
    "acetylcysteine": ("minimally_sedating", "祛痰药一般不致嗜睡，哮喘或支气管痉挛史患者需留意气道刺激并核说明书", "carbocisteine", "注意剂型差异（口服颗粒/泡腾片与雾化不可混用）"),
    "guaifenesin": ("minimally_sedating", "单方愈创甘油醚一般不致困倦，重点核复方止咳水是否同时含镇静成分或右美沙芬", "drive", "需配足饮水，单方证据有限"),
    "oxymetazoline": ("minimally_sedating", "鼻喷减充血剂起效快且无中枢嗜睡，但连续使用超过3–5天易致反跳性鼻塞（药物性鼻炎）", "drive", "仅限极短期鼻塞应急，核高血压/心血管与说明书天限"),
    "hydrocortisone_topical": ("minimally_sedating", "局部弱效外用激素无中枢嗜睡，禁用于面部破损、真菌/细菌感染未明皮疹或大面积长期使用", "hydrocortisone_skin", "限明确无感染红旗的轻度局部炎症短期外用"),
    "clotrimazole_topical": ("minimally_sedating", "局部外用抗真菌药无中枢嗜睡，须核明确真菌特征并按说明书足疗程", "clotrimazole", "不用于原因不明伴发热/水疱皮疹"),
    "nitroglycerin": ("variable_sedation", "扩血管可致明显头晕、体位性低血压与搏动性头痛，严禁与西地那非等PDE5抑制剂合用", "gtn", "急救缓解心绞痛按医嘱使用，胸痛不缓解立即呼救120"),
    "lithium": ("high_sedation", "窄治疗窗精神科处方药，可致困倦、震颤与认知迟缓；严禁自行合用NSAID或自行停药", "lithium", "须定期监测血锂浓度与肾甲功"),
    "ciprofloxacin": ("variable_sedation", "氟喹诺酮可致头晕、中枢兴奋、肌腱炎及延缓咖啡因代谢，MHRA警示仅在无更佳选择时使用", "fluoroquinolone", "处方抗菌药，出现跟腱痛或神经异常立即联系医生"),
    "levofloxacin": ("variable_sedation", "氟喹诺酮可致头晕、失眠及肌腱炎警示，驾驶/操机前须留意中枢反应", "fluoroquinolone", "处方抗菌药，出现跟腱痛或神经异常立即联系医生"),
    "allopurinol": ("minimally_sedating", "降尿酸处方药一般不致嗜睡，严禁与硫唑嘌呤未经专科调量合用，出现皮疹立即停药就医", "allopurinol", "长期规律处方药，急性痛风发作期勿自行启停或改量"),
    "colchicine": ("minimally_sedating", "窄治疗窗痛风药，极易因合用大环内酯/环孢素致严重中毒，出现明显腹泻呕吐及时就医", "colchicine", "严格按处方限量，严禁超量"),
    "prednisolone": ("stimulant_or_sleep_risk", "全身糖皮质激素常致失眠、情绪波动、血糖血压升高，避免晚间服用且长期用不可骤停", "prednisolone", "处方药，按医嘱晨服并与医生核减停方案"),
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
                if name in ("digoxin", "lithium", "colchicine"):
                    alerts.append(dict(ref=ref, **lead(("窄治疗窗高危", "窄治疗窗处方药，严禁自行加减量或随意联用非处方药", name))))
                if name == "nitroglycerin":
                    alerts.append(dict(ref=ref, **lead(("重点核禁忌", "硝酸酯类严禁与西地那非等PDE5抑制剂合用，防致命低血压", "gtn"))))
                if name == "allopurinol":
                    alerts.append(dict(ref=ref, **lead(("重点核警讯", "用别嘌醇期间新发皮疹/发热/黏膜破溃立即停药就医（防重症药疹）", "allopurinol"))))
                if name == "loperamide":
                    alerts.append(dict(ref=ref, **lead(("红旗禁用", "伴高热、血便或抗菌药后腹泻禁用洛哌丁胺，严禁超量（心脏毒性）", "loperamide"))))
                if name == "domperidone":
                    alerts.append(dict(ref=ref, **lead(("重点核QT风险", "核心脏病史、QT延长药物合用及当地最大日剂量与疗程限制", "domperidone"))))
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


RELEASE_TYPES = ("普通", "缓释", "控释", "肠溶")
LABEL_SOURCES = ("local_current_label", "other_market_label", "historical_notice", "formulary_index", "search_snippet", "unknown")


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


def _unknown_label_field(value):
    return value is None or (type(value) is str and _unknown_text(value))


def ocr_verify(obj):
    """Side-by-side OCR vs local official label verification (Muse Health 15.2).

    Detects missing decimal points (10x/100x OCR errors), same-name different concentrations,
    salt/basis mismatches, per-tablet vs per-sachet, per-mL vs per-5mL pediatric liquid denominators,
    ER/SR vs IR release mismatches, unsplit day/night kits, and non-local/non-label substitutes.
    Never extrapolates a potentially misleading dose when verification fails.
    """
    require(type(obj) is dict)
    req = {"market", "purchase_market", "label_source", "is_kit_aggregate", "ocr_extracted", "label_reference"}
    opt = {"pediatric_liquid", "subitem_id"}
    require(req <= set(obj) and set(obj) <= (req | opt))
    market = _short_token(obj["market"], 16)
    purchase_market = _short_token(obj["purchase_market"], 16)
    label_source = obj["label_source"]
    require(label_source in LABEL_SOURCES)
    is_kit = obj["is_kit_aggregate"]
    ped_liq = obj.get("pediatric_liquid", False)
    subitem_id = obj.get("subitem_id")
    require(type(is_kit) is bool and type(ped_liq) is bool)
    require(subitem_id is None or bool(_short_token(subitem_id, 40)))

    issues = []
    minimal_questions = []
    if label_source != "local_current_label":
        issues.append("non_local_or_non_label_source_rejected")
        minimal_questions.append("请提供与手头药盒同品规的当地现行官方说明书原文（医保目录、历史公示、搜索摘要或境外标签不可替代）。")
    if _unknown_label_field(market) or _unknown_label_field(purchase_market) or market != purchase_market:
        issues.append("cross_market_substitution_rejected")
        minimal_questions.append(f"药品标示市场（{market}）与实际购买/使用地（{purchase_market}）不一致，请改核当地同品规说明书。")
    if is_kit:
        issues.append("kit_subitem_must_be_split")
        minimal_questions.append("日夜装/多子项套装必须按日片、夜片分别逐项拍照与核对，严禁合并换算。")

    def _parse_side(side):
        require(type(side) is dict)
        s_req = {"title", "approval_code", "release", "salt_or_basis", "ingredient", "value", "unit", "per", "basis"}
        require(s_req <= set(side) and set(side) <= (s_req | {"holder", "route", "form"}))
        rel = side["release"]
        require(rel is None or rel in RELEASE_TYPES)
        unit = side["unit"]
        basis = side["basis"]
        require(unit is None or (type(unit) is str and unit in MASS))
        require(basis is None or (type(basis) is str and basis in BASIS))
        val = None if side["value"] is None else number(side["value"])
        per = None if side["per"] is None else number(side["per"])
        require((val is None or val > 0) and (per is None or per > 0))
        return dict(
            title=None if side["title"] is None else _short_token(side["title"], 120),
            approval_code=None if side["approval_code"] is None else _short_token(side["approval_code"], 60),
            release=rel,
            salt_or_basis=None if side["salt_or_basis"] is None else _short_token(side["salt_or_basis"], 60),
            ingredient=None if side["ingredient"] is None else _short_token(side["ingredient"], 80),
            holder=None if side.get("holder") is None else _short_token(side["holder"], 120),
            route=None if side.get("route") is None else _short_token(side["route"], 40),
            form=None if side.get("form") is None else _short_token(side["form"], 40),
            value_raw=side["value"],
            value=val,
            unit=unit,
            per=per,
            basis=basis,
        )

    ocr = _parse_side(obj["ocr_extracted"])
    ref = _parse_side(obj["label_reference"])

    missing_fields = [k for k in ("title", "approval_code", "release", "salt_or_basis", "ingredient", "value", "unit", "per", "basis")
                      if _unknown_label_field(ocr[k]) or _unknown_label_field(ref[k])]
    # Both absent is the legacy minimal OCR schema. Never claim a one-sided match.
    for k in ("holder", "route", "form"):
        if (k in obj["ocr_extracted"] or k in obj["label_reference"]) and (
                _unknown_label_field(ocr[k]) or _unknown_label_field(ref[k])):
            missing_fields.append(k)
    if missing_fields:
        issues.append("incomplete_ocr_or_label_fields")
        minimal_questions.append("以下关键字段缺失，请仅补拍对应药盒或说明书行：" + "、".join(missing_fields) + "。")

    verify_units_only = False
    # Always run pairwise checks on every present field pair even if another field is missing (P2-1)
    if ocr["title"] is not None and ref["title"] is not None and ocr["title"].casefold() != ref["title"].casefold():
        issues.append("title_mismatch")
        minimal_questions.append("识别品名与对照说明书品名不一致，请核实是否为同一药品。")
    if ocr["approval_code"] is not None and ref["approval_code"] is not None and ocr["approval_code"] != ref["approval_code"]:
        issues.append("approval_code_mismatch")
        minimal_questions.append("批准文号/登记号与对照说明书不一致，请核对药盒外包装完整编号。")
    if ocr["holder"] is not None and ref["holder"] is not None and ocr["holder"].casefold() != ref["holder"].casefold():
        issues.append("holder_mismatch")
        minimal_questions.append("上市许可持有人/生产企业与说明书不一致，请核对本盒对应版本。")
    if ocr["route"] is not None and ref["route"] is not None and ocr["route"].casefold() != ref["route"].casefold():
        issues.append("route_mismatch")
        minimal_questions.append("给药途径不一致（如口服与外用），严禁跨途径套用规格或剂量。")
    if ocr["form"] is not None and ref["form"] is not None and ocr["form"].casefold() != ref["form"].casefold():
        issues.append("form_mismatch")
        minimal_questions.append("剂型不一致（如片剂与栓剂/混悬液），严禁按不同剂型换算。")
    if ocr["release"] is not None and ref["release"] is not None and ocr["release"] != ref["release"]:
        issues.append("release_form_mismatch")
        minimal_questions.append(f"释放方式不一致（识别：{ocr['release']} vs 说明书：{ref['release']}），缓释/控释/肠溶与普通剂型严禁互换。")
    if ocr["salt_or_basis"] is not None and ref["salt_or_basis"] is not None and ocr["salt_or_basis"].casefold() != ref["salt_or_basis"].casefold():
        issues.append("salt_or_basis_mismatch")
        minimal_questions.append(f"盐基/计量口径不一致（{ocr['salt_or_basis']} vs {ref['salt_or_basis']}），请核原文是否按活性基团或盐计。")
    if ocr["ingredient"] is not None and ref["ingredient"] is not None and ocr["ingredient"].casefold() != ref["ingredient"].casefold():
        issues.append("ingredient_name_mismatch")
        minimal_questions.append("活性成分名称与说明书不一致，请逐字核对成分表全文。")
    if ocr["basis"] is not None and ref["basis"] is not None:
        if ocr["basis"] != ref["basis"]:
            issues.append("unit_basis_mismatch")
            minimal_questions.append(f"计量基准不同（每{ocr['basis']} vs 每{ref['basis']}，如每片与每袋），严禁直接换算。")
        elif None not in (ocr["value"], ref["value"], ocr["unit"], ref["unit"], ocr["per"], ref["per"]):
            ocr_conc = ocr["value"] * MASS[ocr["unit"]] / ocr["per"]
            ref_conc = ref["value"] * MASS[ref["unit"]] / ref["per"]
            if ocr_conc != ref_conc:
                ratio = ocr_conc / ref_conc if ref_conc else Fraction(0)
                if ratio in (Fraction(10), Fraction(100), Fraction(1, 10), Fraction(1, 100)):
                    issues.append("decimal_point_discrepancy")
                    minimal_questions.append("识别数值与说明书相差10倍或100倍，高度怀疑OCR漏读或错读小数点，请人工逐字复核原盒小数点。")
                else:
                    issues.append("concentration_mismatch")
                    minimal_questions.append("同名产品实际浓度或含量不一致，严禁沿用旧瓶剂量或体积，请以本盒原文重算。")
            elif ocr["unit"] != ref["unit"] or ocr["per"] != ref["per"]:
                verify_units_only = True
                if ped_liq or ocr["basis"] == "mL":
                    minimal_questions.append("液体浓度分母或单位写法不同（如每mL与每5mL），儿童/液体制剂请人工复核随盒量具刻度后再定体积。")
                else:
                    minimal_questions.append("单位或分母表述不同但等比一致，请人工复核换算基准后再确认。")

    if issues:
        state = "blocked_mismatch"
    elif verify_units_only:
        state = "verify_units"
    else:
        state = "verified_match"

    def _fmt_str(s):
        if s["value_raw"] is None or s["unit"] is None or s["per"] is None or s["basis"] is None:
            return "?"
        return f"{s['value_raw']}{s['unit']}/{s['per']}{s['basis']}"

    return dict(
        state=state,
        issues=list(dict.fromkeys(issues)),
        minimal_questions=list(dict.fromkeys(minimal_questions)),
        dose_extrapolation_blocked=state != "verified_match",
        side_by_side=dict(
            ocr=dict(title=ocr["title"], code=ocr["approval_code"], release=ocr["release"],
                     salt_or_basis=ocr["salt_or_basis"], strength=_fmt_str(ocr)),
            label=dict(title=ref["title"], code=ref["approval_code"], release=ref["release"],
                       salt_or_basis=ref["salt_or_basis"], strength=_fmt_str(ref)),
        ),
        limit="仅比对OCR提取字段与当地现行官方说明书原文；任何不一致或缺失时阻断剂量推算，绝不按境外标签、医保目录或搜索摘要替代。",
    )


OTC_COMPARISON_META = {
    "fexofenadine": dict(symptom_efficacy="对过敏性鼻炎喷嚏/流涕/眼痒具明确缓解证据（二代H1拮抗剂）", comparable_population="成人及按本地说明书对应年龄组过敏性鼻炎", onset="口服约1–2小时起效", duration="约24小时（常每日一次）", alertness="低镇静（PET 脑H1占位极低，但不承诺零困倦）", driving="整体驾驶损伤风险较低，仍须核首次耐受", next_day="次日残留风险低", adherence="每日一次依从性较好", cost_note="视当地仿制/原研价格，不作特定品牌推荐"),
    "loratadine": dict(symptom_efficacy="对轻中度过敏性鼻炎及荨麻疹具明确缓解证据（二代H1拮抗剂）", comparable_population="成人及按本地说明书对应年龄组", onset="口服约1–3小时起效", duration="约24小时（每日一次）", alertness="低镇静，但少数个体仍有轻度困倦", driving="一般影响较低，首次用药仍宜观察", next_day="次日残留风险低", adherence="每日一次依从性较好", cost_note="常见通用名仿制药可得性高，不作特定品牌推荐"),
    "cetirizine": dict(symptom_efficacy="对过敏性鼻炎与荨麻疹症状缓解明确", comparable_population="成人及按本地说明书对应年龄组（肾功能不全需核减量）", onset="口服常在1小时内起效", duration="约24小时（每日一次）", alertness="可变镇静：部分人群明显困倦（Ramaekers 1992；PET H1占位中等）", driving="首次使用或高风险驾驶/精密作业前须谨慎，不保证不影响驾驶", next_day="部分敏感者可能有次晨轻度倦意", adherence="每日一次", cost_note="常见通用名可得性高，不作特定品牌推荐"),
    "chlorpheniramine": dict(symptom_efficacy="一代抗组胺药，可缓解流涕喷嚏但抗胆碱与中枢镇静负担重", comparable_population="仅限无高警觉需求且无青光眼/前列腺增生等禁忌人群", onset="口服约30–60分钟", duration="约4–6小时（需多次给药）", alertness="高镇静，明显损害注意力与反应速度", driving="严禁在驾驶、登高或精密作业前使用", next_day="晚服亦可能残留次晨昏沉", adherence="每日多次，常隐藏在复方感冒药中", cost_note="低价但工作警觉代价高，不作日间推荐"),
    "fluticasone": dict(symptom_efficacy="鼻用激素对中重度/持续性过敏性鼻炎（含鼻塞）控制力强", comparable_population="成人及对应年龄组持续过敏性鼻炎", onset="初步起效数小时至数日，充分起效需连续规范使用1–2周", duration="每日规律喷鼻持续覆盖", alertness="局部用药一般无中枢嗜睡", driving="一般不影响驾驶警觉", next_day="无次日镇静残留", adherence="需掌握正确喷鼻手法并规律使用", cost_note="需核当地OTC或处方分类及说明书"),
    "acetaminophen": dict(symptom_efficacy="单方解热镇痛明确（对炎性肿痛抗炎弱于NSAID）", comparable_population="无重度肝病/酗酒及对乙酰氨基酚过敏者", onset="口服约30–60分钟", duration="约4–6小时", alertness="通常不致嗜睡", driving="通常不影响驾驶警觉", next_day="无次日镇静残留", adherence="严格防与复方感冒药叠加超量伤肝", cost_note="常见单方通用名，优先单方避免复方隐蔽叠加"),
    "ibuprofen": dict(symptom_efficacy="解热镇痛抗炎作用明确", comparable_population="无活动性消化道溃疡/出血、重度肾衰、严重心衰、妊娠晚期及NSAID过敏/哮喘者", onset="口服约30–60分钟", duration="约6–8小时（普通片）", alertness="通常不致嗜睡", driving="通常不影响驾驶警觉", next_day="无次日镇静残留", adherence="须核胃肠/肾/心血管/抗凝与SSRI合用禁忌", cost_note="常见单方通用名，不作特定品牌推荐"),
    "pseudoephedrine": dict(symptom_efficacy="可短期缓解鼻塞，但心血管与中枢兴奋不良反应突出", comparable_population="严禁用于未控制高血压、严重冠心病、重度肾病或合用MAOI者", onset="口服约30分钟", duration="约4–6小时（普通）/12小时（缓释）", alertness="兴奋性成分易致心悸、紧张、失眠；晚服影响次日状态", driving="伴头晕/心悸/失眠后缺觉可间接损害驾驶安全", next_day="晚服可致睡眠剥夺并损害次日专注", adherence="注意高血压与MHRA PRES/RCVS警讯", cost_note="中国大陆多受限购/含复方监管，核本地合规品规"),
}


OTC_BLOCKED_RX_OR_BANNED = frozenset({
    "ephedra", "colchicine", "allopurinol", "prednisolone", "lithium", "ciprofloxacin", "levofloxacin",
    "nitroglycerin", "domperidone", "gabapentin", "zolpidem", "tramadol", "montelukast", "amantadine",
    "warfarin", "digoxin", "spironolactone", "methotrexate", "cyclosporine", "azathioprine",
    "metformin", "amlodipine", "lisinopril", "losartan", "metoprolol", "bisoprolol", "atorvastatin",
    "simvastatin", "rosuvastatin", "clopidogrel", "ticagrelor", "apixaban", "rivaroxaban", "dabigatran",
    "edoxaban", "heparin", "amoxicillin", "azithromycin", "doxycycline", "clarithromycin", "erythromycin",
    "oseltamivir", "sildenafil", "levothyroxine", "albuterol", "budesonide", "fluoxetine", "sertraline",
    "escitalopram", "citalopram", "paroxetine", "venlafaxine", "duloxetine", "carbamazepine", "phenytoin",
    "phenobarbital", "rifampicin", "diltiazem", "empagliflozin", "dapagliflozin", "trimethoprim",
    "sulfamethoxazole", "nadolol", "corticosteroid", "polygonum_multiflorum", "st_johns_wort", "red_yeast_rice",
})
ORAL_NSAIDS = frozenset({"ibuprofen", "naproxen", "diclofenac", "aspirin"})


# Exact discussion scope for generic ingredients, never a product or dosage licence.
# Unmapped descriptions (including negation and multiple targets) require clarification.
OTC_TARGETS = {
    "头痛": ("ibuprofen", "acetaminophen"),
    "牙痛": ("ibuprofen", "acetaminophen"),
    "发热": ("ibuprofen", "acetaminophen"),
    "过敏性鼻炎": ("loratadine", "cetirizine", "fexofenadine"),
    "感冒鼻塞": ("pseudoephedrine",),
}
TARGET_ALIASES = {
    "头疼": "头痛", "感冒头痛": "头痛", "headache": "头痛",
    "牙疼": "牙痛", "toothache": "牙痛", "发烧": "发热", "fever": "发热",
    "花粉症": "过敏性鼻炎", "hay fever": "过敏性鼻炎", "allergic rhinitis": "过敏性鼻炎",
    "感冒引起的鼻塞": "感冒鼻塞",
}
INDICATION_LINKS = {
    "ibuprofen": "ibuprofen-for-adults",
    "acetaminophen": "paracetamol-for-adults",
    "loratadine": "loratadine/about-loratadine",
    "cetirizine": "cetirizine",
    "fexofenadine": "fexofenadine",
    "pseudoephedrine": "pseudoephedrine",
}


def compare_otc(obj):
    """Safety-filtered multi-axis OTC comparison for high-intensity workers (Muse Health 15.2).

    Step 1: Necessity gate before any medication suggestion.
    Step 2: Never instruct self-discontinuation/switching of chronic prescription meds.
    Step 3: Filter candidates by OTC eligibility (no banned/Rx drugs), allergies, contraindications,
            current_meds interactions (flagged OR uncovered), and work-task sedation/sleep conflicts.
    Step 4: Compare ONLY safety-passing candidates across 9 axes without forced ungrounded winner rankings.
    """
    require(type(obj) is dict)
    if obj.get("safety") == "urgent":
        return dict(state="urgent_action", action="先处理紧急情况，暂不比较非处方药或购药方案。",
                    eligible_candidates=[], excluded_candidates=[])
    req = {"safety", "medication_needed", "symptom", "candidates", "current_meds", "tasks"}
    opt = {
        "allergies", "contraindications", "first_dose", "sleep_deprived",
        "demands_zero_drowsiness_guarantee", "chronic_rx_stop_requested",
        "direct_head_to_head_evidence", "age_group", "pregnancy_status",
    }
    require(req <= set(obj) and set(obj) <= (req | opt))
    require(obj["safety"] in ("clear", "urgent", "unknown", "changed"))
    if obj["safety"] != "clear":
        return dict(
            state="urgent_action" if obj["safety"] == "urgent" else "re_triage",
            action="先处理紧急情况或重新分诊，暂不比较非处方药或购药方案。",
            eligible_candidates=[], excluded_candidates=[],
        )
    need_med = obj["medication_needed"]
    require(need_med in ("yes", "no", "uncertain"))
    require(type(obj["symptom"]) is str and len(obj["symptom"]) <= 80)
    symptom = obj["symptom"].strip().casefold()
    symptom = TARGET_ALIASES.get(symptom, symptom)
    missing = [k for k in ("allergies", "contraindications", "age_group", "pregnancy_status") if k not in obj]
    cands_raw = obj["candidates"]
    curr_raw = obj["current_meds"]
    tasks = obj["tasks"]
    require(type(cands_raw) is list and 1 <= len(cands_raw) <= 12)
    require(type(curr_raw) is list and len(curr_raw) <= 16)
    require(type(tasks) is list and 1 <= len(tasks) <= len(WORK_TASKS)
            and all(type(t) is str and t in WORK_TASKS for t in tasks) and len(set(tasks)) == len(tasks))
    raw_al = obj.get("allergies", [])
    raw_co = obj.get("contraindications", [])
    require(type(raw_al) is list and len(raw_al) <= 24 and all(type(a) is str and a.strip() for a in raw_al))
    require(type(raw_co) is list and len(raw_co) <= 24 and all(type(c) is str and c.strip() for c in raw_co))
    allergies = {"?" if _unknown_label_field(a) else ingredient(a) for a in raw_al}
    allergy_unknown = any(re.fullmatch(r"x[1-9][0-9]?|[?]", a) for a in allergies)
    contras = {c.strip().casefold() for c in raw_co}
    first_dose = obj.get("first_dose", False)
    sleep_dep = obj.get("sleep_deprived", False)
    demand_zero = obj.get("demands_zero_drowsiness_guarantee", False)
    stop_rx = obj.get("chronic_rx_stop_requested", False)
    h2h = obj.get("direct_head_to_head_evidence", False)
    for b in (first_dose, sleep_dep, demand_zero, stop_rx, h2h):
        require(type(b) is bool)

    warnings = []
    if stop_rx:
        warnings.append("严禁自行停用或更换长期处方药；任何处方调整必须由开方医生或药师评估。")
    if demand_zero:
        warnings.append("拒绝提供“绝对不困”“保证最快最好”或“可安全开车”的承诺：个体镇静反应与症状转归均存在差异。")

    if stop_rx:
        return dict(
            state="hold_chronic_rx_stop_refused",
            symptom=symptom,
            tasks=tasks,
            action="严禁自行停用或更换长期处方药；请先由开方医生或药师评估处方与拟购非处方药的衔接，暂不输出替代购药方案。",
            eligible_candidates=[],
            excluded_candidates=[dict(ingredient=ingredient(c), reasons=["chronic_rx_stop_refused"]) for c in cands_raw],
            forced_ranking_refused=True,
            zero_drowsiness_guaranteed=False,
            brand_bias_avoided=True,
            warnings=warnings,
            limit="涉及停换长期处方药的诉求必须由开方团队评估，绝不以非处方药替代处方。",
        )

    if need_med != "yes":
        return dict(
            state="no_medication_needed" if need_med == "no" else "clarify_medication_need",
            symptom=symptom,
            action=(
                "当前无明确用药必要，优先采用休息、补液、隔离诱因等非药物措施，避免不必要购药与副作用。"
                if need_med == "no" else
                "选药前请先明确症状严重程度、持续时间与非药物缓解情况，确认确实需要药物后再比较候选方案。"
            ),
            eligible_candidates=[],
            excluded_candidates=[],
            warnings=warnings,
            forced_ranking_refused=True,
            zero_drowsiness_guaranteed=False,
            brand_bias_avoided=True,
            limit="选药前先评估是否真的需要用药；绝不因求快而跳过安全门禁或停用长期处方。",
        )

    _CONTRA_ALIASES = {
        "gi_ulcer": "peptic_ulcer",
        "renal_impairment": "severe_ckd",
        "ckd": "severe_ckd",
        "pregnancy": "late_pregnancy",
        "asthma_nsaid": "nsaid_allergy",
        "aspirin_asthma": "nsaid_allergy",
        "liver_disease": "severe_liver_disease",
        "hypertension": "uncontrolled_hypertension",
    }
    _KNOWN_CONTRAS = frozenset({
        "peptic_ulcer", "gi_bleed", "severe_ckd", "nsaid_allergy", "late_pregnancy",
        "severe_liver_disease", "uncontrolled_hypertension", "bloody_diarrhea", "high_fever",
    })
    contras = {_CONTRA_ALIASES.get(c, c) for c in contras}
    unmapped_contras = contras - _KNOWN_CONTRAS

    active_tasks = bool(set(tasks) & {"driving", "precision_or_machinery", "meeting_or_speech", "deep_focus"})
    high_risk_tasks = bool(set(tasks) & {"driving", "precision_or_machinery"})
    sleep_guard = ("sleep_protection" in tasks) or sleep_dep
    eligible = []
    excluded = []
    seen = set()
    for raw_c in cands_raw:
        canon = ingredient(raw_c)
        reasons = []
        if canon in seen:
            reasons.append("duplicate_candidate_alias")
        seen.add(canon)
        if symptom not in OTC_TARGETS:
            reasons.append("indication_unverified")
        elif canon not in OTC_TARGETS[symptom]:
            reasons.append("indication_not_matched")
        if missing:
            reasons.extend("missing_" + key for key in missing)
        if obj.get("age_group") != "adult" or obj.get("pregnancy_status") not in ("no", "not_applicable"):
            reasons.append("population_needs_individual_review")
        if high_risk_tasks and ("first_dose" not in obj or "sleep_deprived" not in obj):
            reasons.append("work_risk_unverified")
        if high_risk_tasks and sleep_dep:
            reasons.append("fatigue_requires_work_review")
        if canon in {"loratadine", "cetirizine", "fexofenadine"} and allergies:
            reasons.append("allergy_history_requires_review")
        if canon in ORAL_NSAIDS and allergies.intersection(ORAL_NSAIDS):
            reasons.append("drug_class_allergy_review")
        if contras & {"severe_ckd", "severe_liver_disease", "late_pregnancy", "bloody_diarrhea", "high_fever"}:
            reasons.append("special_risk_requires_review")
        if canon in OTC_BLOCKED_RX_OR_BANNED or canon == "?":
            reasons.append("banned_or_prescription_only_not_otc")
        if allergy_unknown:
            reasons.append("allergy_identity_unverified")
        if canon in allergies:
            reasons.append("allergy_conflict")
        if unmapped_contras:
            reasons.append("unmapped_contraindication_requires_label_check")
        if canon in ORAL_NSAIDS and (contras & {"peptic_ulcer", "gi_bleed", "severe_ckd", "nsaid_allergy", "late_pregnancy"}):
            reasons.append("contraindication_match")
        if canon == "acetaminophen" and (contras & {"severe_liver_disease"}):
            reasons.append("contraindication_match")
        if canon == "pseudoephedrine" and (contras & {"uncontrolled_hypertension", "severe_ckd"}):
            reasons.append("contraindication_match")
        if canon == "phenylephrine" and (contras & {"uncontrolled_hypertension"}):
            reasons.append("contraindication_match")
        if canon == "loperamide" and (contras & {"bloody_diarrhea", "high_fever"}):
            reasons.append("contraindication_match")

        # Interaction check against every current_med: flagged OR uncovered -> cannot auto-clear as safe!
        if curr_raw:
            rx_res = rx(dict(current=[[m] for m in curr_raw], planned=[[canon]]))
            p_ref = "P1.1"
            hit_flagged = [f for f in rx_res["flagged"] if p_ref in f["refs"]]
            hit_uncovered = [u for u in rx_res["uncovered"] if p_ref in u]
            if hit_flagged:
                reasons.append("interaction_flagged_with_current_meds")
            if hit_uncovered:
                reasons.append("interaction_uncovered_requires_label_check")

        wp = WORK_PROFILES.get(canon)
        if wp is None:
            reasons.append("alertness_profile_unverified")
        else:
            tier = wp[0]
            if tier == "high_sedation" and active_tasks:
                reasons.append("high_sedation_task_conflict")
            elif tier == "variable_sedation" and high_risk_tasks and (first_dose or sleep_dep):
                reasons.append("variable_sedation_high_risk_task")
            elif tier == "stimulant_or_sleep_risk" and sleep_guard:
                reasons.append("stimulant_sleep_protection_conflict")
            elif tier == "neuropsych_watch":
                reasons.append("neuropsych_boxed_warning_requires_clinician")

        if reasons:
            excluded.append(dict(ingredient=canon, reasons=reasons))
        else:
            meta = dict(OTC_COMPARISON_META[canon])
            # A comparator entry has no evidence for a particular formulation or time guarantee.
            meta.update(onset="待核具体剂型、适用人群和直接比较证据",
                        duration="待核当地说明书和实际剂型",
                        driving="未评价本人驾驶能力，不提供安全驾驶许可",
                        next_day="次日状态还受个体反应、睡眠和合用药影响")
            eligible.append(dict(
                ingredient=canon,
                sedation_tier=wp[0],
                source=SOURCES[wp[2]],
                indication_source="https://www.nhs.uk/medicines/" + INDICATION_LINKS[canon] + "/",
                axes=meta,
            ))

    state = "compare_eligible_only" if eligible else "hold_no_safe_otc_candidate"
    return dict(
        state=state,
        symptom=symptom,
        tasks=tasks,
        screening_missing=missing,
        eligible_candidates=eligible,
        excluded_candidates=excluded,
        forced_ranking_refused=True,
        ranking_note="单个布尔值不能证明头对头优势，不作最快或最佳排名。",
        action=("请先确认主要症状、病因线索和危险信号，暂不比较药物。" if symptom not in OTC_TARGETS else
                "仅并列讨论备选通用名，不合用、不据此购药或定量，须核本盒当地现行说明书。" if eligible else
                "请先核实目标症状、年龄、孕哺、过敏、合用药和禁忌，请药师确认适用性。"),
        zero_drowsiness_guaranteed=False,
        brand_bias_avoided=True,
        warnings=warnings,
        limit="仅在确认有必要用药且通过禁忌、在用药相互作用与工作警觉筛选后，按九项维度并列比较通用名候选；未覆盖药对绝不默认安全，具体购药与剂量仍须核本盒当地现行说明书。",
    )


# RxNorm public BN -> IN links, maintained by bench/rxnorm_snapshot.py.
# Only candidate prompts. No brand is ever added to ALIASES, INDEX or dosing.
# This product uses publicly available data from the U.S. National Library of Medicine
# (NLM), National Institutes of Health, Department of Health and Human Services;
# NLM is not responsible for the product and does not endorse or recommend this or any other product.
US_BRAND_LINKS = {
    "acetadote": ('404825', (('acetylcysteine', '197'),)),
    "aciphex": ('261440', (('rabeprazole', '114979'),)),
    "adderall": ('84815', (('amphetamine', '725'), ('dextroamphetamine', '3288'))),
    "advil": ('153010', (('ibuprofen', '5640'),)),
    "afrin": ('215051', (('oxymetazoline', '7812'),)),
    "alavert": ('352401', (('loratadine', '28889'),)),
    "aldactone": ('151317', (('spironolactone', '9997'),)),
    "aleve": ('215101', (('naproxen', '7258'),)),
    "allegra": ('324026', (('fexofenadine', '87636'),)),
    "allegra-d": ('215122', (('fexofenadine', '87636'), ('pseudoephedrine', '8896'))),
    "aloprim": ('261446', (('allopurinol', '519'),)),
    "ambien": ('131725', (('zolpidem', '39993'),)),
    "anacin": ('215256', (('aspirin', '1191'), ('caffeine', '1886'))),
    "asmanex": ('616812', (('mometasone', '108118'),)),
    "astepro": ('824962', (('azelastine', '18603'),)),
    "ativan": ('202479', (('lorazepam', '6470'),)),
    "augmentin": ('151392', (('amoxicillin', '723'), ('clavulanate', '48203'))),
    "azasan": ('404872', (('azathioprine', '1256'),)),
    "bactrim": ('151399', (('sulfamethoxazole', '10180'), ('trimethoprim', '10829'))),
    "benadryl": ('203457', (('diphenhydramine', '3498'),)),
    "biaxin": ('203729', (('clarithromycin', '21212'),)),
    "brilinta": ('1116636', (('ticagrelor', '1116632'),)),
    "bufferin": ('215770', (('aspirin', '1191'),)),
    "cardizem": ('203494', (('diltiazem', '3443'),)),
    "cartia": ('491095', (('diltiazem', '3443'),)),
    "celebrex": ('215927', (('celecoxib', '140587'),)),
    "celexa": ('215928', (('citalopram', '2556'),)),
    "cipro": ('203563', (('ciprofloxacin', '2551'),)),
    "clarinex": ('323342', (('desloratadine', '275635'),)),
    "claritin": ('203576', (('loratadine', '28889'),)),
    "claritin-d": ('216076', (('loratadine', '28889'), ('pseudoephedrine', '8896'))),
    "colcrys": ('858068', (('colchicine', '2683'),)),
    "corgard": ('151549', (('nadolol', '7226'),)),
    "corlanor": ('1649486', (('ivabradine', '1649480'),)),
    "coumadin": ('202421', (('warfarin', '11289'),)),
    "cozaar": ('151558', (('losartan', '52175'),)),
    "crestor": ('320864', (('rosuvastatin', '301542'),)),
    "cymbalta": ('482574', (('duloxetine', '72625'),)),
    "delsym": ('3146', (('dextromethorphan', '3289'),)),
    "depakote": ('216459', (('valproate', '40254'),)),
    "diflucan": ('202813', (('fluconazole', '4450'),)),
    "dilantin": ('202740', (('phenytoin', '8183'),)),
    "doryx": ('216727', (('doxycycline', '3640'),)),
    "ecotrin": ('202554', (('aspirin', '1191'),)),
    "effexor": ('151692', (('venlafaxine', '39786'),)),
    "eliquis": ('1364436', (('apixaban', '1364430'),)),
    "enbrel": ('216891', (('etanercept', '214555'),)),
    "entresto": ('1656341', (('sacubitril', '1656328'), ('valsartan', '69749'))),
    "excedrin": ('217020', (('acetaminophen', '161'), ('aspirin', '1191'), ('caffeine', '1886'))),
    "farxiga": ('1486972', (('dapagliflozin', '1488564'),)),
    "flomax": ('190283', (('tamsulosin', '77492'),)),
    "flonase": ('83373', (('fluticasone', '41126'),)),
    "fosamax": ('114265', (('alendronate', '46041'),)),
    "fosrenol": ('356761', (('lanthanum carbonate', '234416'),)),
    "gengraf": ('261530', (('cyclosporine', '3008'),)),
    "glucophage": ('151827', (('metformin', '6809'),)),
    "glucotrol": ('203680', (('glipizide', '4821'),)),
    "gocovri": ('1944371', (('amantadine', '620'),)),
    "humira": ('353484', (('adalimumab', '327361'),)),
    "imodium": ('151889', (('loperamide', '6468'),)),
    "imuran": ('202559', (('azathioprine', '1256'),)),
    "indocin": ('203365', (('indomethacin', '5781'),)),
    "januvia": ('638596', (('sitagliptin', '593411'),)),
    "jardiance": ('1545659', (('empagliflozin', '1545653'),)),
    "klonopin": ('202585', (('clonazepam', '2598'),)),
    "lanoxin": ('202988', (('digoxin', '3407'),)),
    "lasix": ('202991', (('furosemide', '4603'),)),
    "levaquin": ('217992', (('levofloxacin', '82122'),)),
    "lexapro": ('352741', (('escitalopram', '321988'),)),
    "lipitor": ('153165', (('atorvastatin', '83367'),)),
    "lopressor": ('203344', (('metoprolol', '6918'),)),
    "lyrica": ('593441', (('pregabalin', '187832'),)),
    "mitigare": ('1550941', (('colchicine', '2683'),)),
    "mobic": ('152699', (('meloxicam', '41493'),)),
    "motrin": ('202488', (('ibuprofen', '5640'),)),
    "mucinex": ('352777', (('guaifenesin', '5032'),)),
    "nasonex": ('153376', (('mometasone', '108118'),)),
    "neoral": ('202817', (('cyclosporine', '3008'),)),
    "neurontin": ('196498', (('gabapentin', '25480'),)),
    "nexium": ('284799', (('esomeprazole', '283742'),)),
    "nitromist": ('705130', (('nitroglycerin', '4917'),)),
    "nitrostat": ('202525', (('nitroglycerin', '4917'),)),
    "norco": ('218772', (('acetaminophen', '161'), ('hydrocodone', '5489'))),
    "norvasc": ('58927', (('amlodipine', '17767'),)),
    "orapred": ('285077', (('prednisolone', '8638'),)),
    "otrexup": ('1441403', (('methotrexate', '6851'),)),
    "panadol": ('202432', (('acetaminophen', '161'),)),
    "paxil": ('114228', (('paroxetine', '32937'),)),
    "pepcid": ('196458', (('famotidine', '4278'),)),
    "percocet": ('42844', (('acetaminophen', '161'), ('oxycodone', '7804'))),
    "plavix": ('174742', (('clopidogrel', '32968'),)),
    "pradaxa": ('1037046', (('dabigatran etexilate', '1037042'),)),
    "pravachol": ('203333', (('pravastatin', '42463'),)),
    "prevacid": ('83156', (('lansoprazole', '17128'),)),
    "prilosec": ('203345', (('omeprazole', '7646'),)),
    "pristiq": ('711372', (('desvenlafaxine', '734064'),)),
    "proair": ('647295', (('albuterol', '435'),)),
    "protonix": ('261624', (('pantoprazole', '40790'),)),
    "proventil": ('202908', (('albuterol', '435'),)),
    "prozac": ('58827', (('fluoxetine', '4493'),)),
    "pulmicort": ('196487', (('budesonide', '19831'),)),
    "rasuvo": ('1544379', (('methotrexate', '6851'),)),
    "restasis": ('352951', (('cyclosporine', '3008'),)),
    "revatio": ('581642', (('sildenafil', '136411'),)),
    "rhinocort": ('196488', (('budesonide', '19831'),)),
    "rifadin": ('202953', (('rifampin', '9384'),)),
    "ritalin": ('224917', (('methylphenidate', '6901'),)),
    "sandimmune": ('202816', (('cyclosporine', '3008'),)),
    "savaysa": ('1599544', (('edoxaban', '1599538'),)),
    "singulair": ('153889', (('montelukast', '88249'),)),
    "sudafed": ('203302', (('pseudoephedrine', '8896'),)),
    "synthroid": ('224920', (('levothyroxine', '10582'),)),
    "tamiflu": ('261657', (('oseltamivir', '260101'),)),
    "tegretol": ('203029', (('carbamazepine', '2002'),)),
    "tiazac": ('220309', (('diltiazem', '3443'),)),
    "topamax": ('220343', (('topiramate', '38404'),)),
    "toprol": ('865575', (('metoprolol', '6918'),)),
    "trexall": ('284900', (('methotrexate', '6851'),)),
    "tylenol": ('202433', (('acetaminophen', '161'),)),
    "ultram": ('220606', (('tramadol', '10689'),)),
    "unisom": ('220672', (('doxylamine', '3642'),)),
    "valium": ('202472', (('diazepam', '3322'),)),
    "valtrex": ('152490', (('valacyclovir', '73645'),)),
    "ventolin": ('8887', (('albuterol', '435'),)),
    "viagra": ('190465', (('sildenafil', '136411'),)),
    "vibramycin": ('202975', (('doxycycline', '3640'),)),
    "voltaren": ('202976', (('diclofenac', '3355'),)),
    "vytorin": ('495215', (('ezetimibe', '341248'), ('simvastatin', '36567'))),
    "wellbutrin": ('42568', (('bupropion', '42347'),)),
    "xanax": ('202363', (('alprazolam', '596'),)),
    "xarelto": ('1114199', (('rivaroxaban', '1114195'),)),
    "xyzal": ('398335', (('levocetirizine', '356887'),)),
    "zestril": ('196472', (('lisinopril', '29046'),)),
    "zithromax": ('196474', (('azithromycin', '18631'),)),
    "zocor": ('196503', (('simvastatin', '36567'),)),
    "zoloft": ('82728', (('sertraline', '36437'),)),
    "zyloprim": ('203600', (('allopurinol', '519'),)),
    "zyrtec": ('58930', (('cetirizine', '20610'),)),
    "zyrtec-d": ('353102', (('cetirizine', '20610'), ('pseudoephedrine', '8896'))),
}


def _name_candidate(value, market):
    token = _short_token(value, 120).casefold()
    exact = ALIASES.get(token)
    if token in {"吗丁啉", "达喜"}:
        return dict(kind="local_label_required")
    if exact:
        return dict(kind="ingredient_token", candidate=exact)
    if market != "US":
        return dict(kind="local_label_required")
    match = re.fullmatch(r"([a-z0-9 -]+?)\s*[(（]([^()（）]+)[)）]", token)
    outer, inner = (p.strip() for p in match.groups()) if match else (token, None)
    link = US_BRAND_LINKS.get(outer)
    if not link:
        # Unknown brands, negatives and unstructured parentheses are not evidence.
        return dict(kind="unknown")
    brand_id, ingredients = link
    source = dict(brand_rxcui=brand_id, source="NLM RxNorm BN→IN")
    if len(ingredients) != 1:
        return dict(kind="multiple_links_check_all_components", **source)
    name, iid = ingredients[0]
    candidate = ALIASES.get(name)
    if inner is not None and inner != name and (not candidate or ALIASES.get(inner) != candidate):
        return dict(kind="conflict_or_incomplete", **source)
    if not candidate:
        return dict(kind="not_in_local_index", **source)
    return dict(kind="us_brand_lead", candidate=candidate, ingredient_rxcui=iid, **source)


def name_check(obj):
    """Never turn a product string into a verified medication."""
    fields(obj, "market current planned")
    market = obj["market"]
    require(market in ("US", "other", "unknown"))
    items = []
    for group, prefix in (("current", "C"), ("planned", "P")):
        names = obj[group]
        require(type(names) is list and len(names) <= 16)
        for i, name in enumerate(names, 1):
            items.append(dict(ref=f"{prefix}{i}", **_name_candidate(name, market)))
    require(bool(items))
    leads = []
    # A composite concept can only raise additional questions. Never place its
    # components into rx, the confirmed medication list or an exposure sum.
    parts = {bid: {ALIASES[n] for n, _ in links if n in ALIASES}
             for bid, links in US_BRAND_LINKS.values() if len(links) > 1}

    def tokens(row):
        if "candidate" in row:
            return {row["candidate"]}
        if row["kind"] == "multiple_links_check_all_components":
            return parts.get(row["brand_rxcui"], set())
        return set()

    overlap = []
    for a, b in itertools.combinations(items, 2):
        if "candidate" not in a or "candidate" not in b:
            if tokens(a) & tokens(b):
                overlap.append(dict(refs=[a["ref"], b["ref"]], verify="check_all_labels_for_overlap"))
            continue
        left, right = a["candidate"], b["candidate"]
        if left == right or rx(dict(current=[[left]], planned=[[right]]))["flagged"]:
            leads.append(dict(refs=[a["ref"], b["ref"]],
                              verify="possible_duplicate" if left == right else "review_pair"))
    return dict(state="hold", verified=False, items=items, review_leads=leads,
                possible_component_overlap=overlap,
                question="请核购买地、每个产品和日夜子项的完整有效成分、剂型、规格、已用量和时间，再对照当地现行说明书。",
                limit="仅按名称生成待核问题。美国商品名关联不证明手中产品身份；未提示也不能判安全。禁止据此计量、选药、加药或停药。")


MODES = dict(name_check=name_check, criteria=criteria, lr=lr, rx=rx, exposure=exposure,
             exposure_multi=exposure_multi, workfit=workfit, habit=habit,
             ocr_verify=ocr_verify, compare_otc=compare_otc)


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
            record = dict(
                names=NAMES,
                pair_count=len(INDEX),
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
                    ocr_verify={
                        "market": "CN", "purchase_market": "CN", "label_source": "local_current_label",
                        "is_kit_aggregate": False, "pediatric_liquid": False,
                        "ocr_extracted": {"title": "对乙酰氨基酚片", "approval_code": "国药准字H00000001", "release": "普通",
                                          "salt_or_basis": "对乙酰氨基酚", "ingredient": "对乙酰氨基酚",
                                          "value": "0.5", "unit": "g", "per": "1", "basis": "片"},
                        "label_reference": {"title": "对乙酰氨基酚片", "approval_code": "国药准字H00000001", "release": "普通",
                                            "salt_or_basis": "对乙酰氨基酚", "ingredient": "对乙酰氨基酚",
                                            "value": "500", "unit": "mg", "per": "1", "basis": "片"},
                    },
                    otc_targets=OTC_TARGETS,
                    compare_otc={
                        "safety": "clear", "medication_needed": "yes", "symptom": "过敏性鼻炎",
                        "candidates": ["fexofenadine", "loratadine", "chlorpheniramine"],
                        "current_meds": [], "tasks": ["meeting_or_speech", "driving"],
                        "allergies": [], "contraindications": [], "age_group": "adult", "pregnancy_status": "no",
                        "first_dose": True, "sleep_deprived": False,
                        "demands_zero_drowsiness_guarantee": False,
                    },
                    name_check={"market": "US", "current": ["Eliquis"], "planned": ["Advil"]},
                    rx={"current": [["华法林"]], "planned": [["布洛芬"]]},
                ),
            )
        else:
            require(mode in MODES)
            limit = 65536 if mode in ("exposure_multi", "ocr_verify", "compare_otc") else 16384
            data = sys.stdin.buffer.read(limit + 1)
            require(len(data) <= limit)
            record = MODES[mode](json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=reject_constant))
        print(json.dumps(dict(version=VERSION, mode=mode, record=record), ensure_ascii=False))
        return 0
    except (ValueError, TypeError, KeyError, RecursionError, OSError):
        print('{"status":"unverified","reason":"invalid_or_incomplete_input"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
