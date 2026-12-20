"""Machine-readable medical evidence ledger and 7-layer runtime status checker (Muse Health 15.0).

Pure Python 3.10+ standard library. Zero network access, zero disk writes.
Strictly separates 5 independent evidence verification states:
  retrieved -> full_text_read -> direct_support -> applicable_to_patient -> professional_reviewed
and 7 independent runtime capability layers:
  script_present -> loadable -> invoked_ok -> full_text_read -> applicable_to_patient -> professional_reviewed -> real_muse_verified.
No layer ever auto-promotes or implies the next layer.
"""
import json
import sys

VERSION = "15.0.0-rc4"
LIMIT_BYTES = 65536

MODULES = ("triage_dx", "pharmacy", "tcm", "lab", "imaging", "governance")
REGIONS = ("CN", "HK", "US", "UK", "INTL")
EVIDENCE_TYPES = (
    "official_guideline",
    "regulatory_safety_notice",
    "drug_label",
    "systematic_review",
    "rct_human",
    "observational_human",
    "case_signal",
    "mechanistic_or_preclinical",
    "traditional_usage",
    "patient_education",
    "standards_notice",
)
SUPPORT_LEVELS = ("direct", "indirect", "conflicting", "insufficient")
UPDATE_STATUSES = ("current", "pending_review", "superseded", "retracted")
STATUS_FLAG_KEYS = (
    "retrieved",
    "full_text_read",
    "direct_support",
    "applicable_to_patient",
    "professional_reviewed",
)
RUNTIME_LAYER_KEYS = (
    "script_present",
    "loadable",
    "invoked_ok",
    "full_text_read",
    "applicable_to_patient",
    "professional_reviewed",
    "real_muse_verified",
)
NON_HUMAN_EFFICACY_TYPES = frozenset({"mechanistic_or_preclinical", "traditional_usage"})


def _rec(
    claim_id, module, population, region, intervention, comparator, outcome,
    evidence_type, url, published_date, version, section, *,
    doi=None, pmid=None, verified_date="2026-12-19", support_level="direct",
    limitations="", conflicts="none", retracted=False, update_status="current",
    retrieved=True, full_text_read=True, direct_support=True,
):
    """Build a canonical static ledger entry.

    applicable_to_patient and professional_reviewed are ALWAYS False in static records:
    they require live patient-context binding and actual licensed clinician sign-off respectively.
    """
    return dict(
        claim_id=claim_id,
        module=module,
        population=population,
        region=region,
        intervention=intervention,
        comparator=comparator,
        outcome=outcome,
        evidence_type=evidence_type,
        url=url,
        published_date=published_date,
        version=version,
        section=section,
        doi=doi,
        pmid=pmid,
        verified_date=verified_date,
        support_level=support_level,
        limitations=limitations,
        conflicts=conflicts,
        retracted=retracted,
        update_status=update_status,
        status_flags=dict(
            retrieved=bool(retrieved),
            full_text_read=bool(full_text_read),
            direct_support=bool(direct_support),
            applicable_to_patient=False,
            professional_reviewed=False,
        ),
    )


NHS = "https://www.nhs.uk/"
NICE = "https://www.nice.org.uk/guidance/"
FDA = "https://www.fda.gov/"
NCCIH = "https://www.nccih.nih.gov/health/"
MSK = "https://www.mskcc.org/cancer-care/integrative-medicine/herbs/"
SPS = "https://sps.nhs.uk/articles/"
NHC_2023_BASE = "https://www.nhc.gov.cn/sps/c100088/202301/f01895a06c5349ef999f25da833c166d/files/"
NHC_2024_PAGE = "https://www.nhc.gov.cn/sps/c100088/202402/9ba512ba8e314a47a181db11d2fa188d.shtml"
NHC_2024_SCOPE = "https://www.nhc.gov.cn/wjw/tia/202409/222f58d319e9448294f7dda6a7b2ac9.shtml"
NHC_2023_CAT = "https://www.nhc.gov.cn/wjw/c100175/202311/59e03b384f9a4d0b9623e19b813f6cc4/files/1734002827682_24428.pdf"
NHC_2024_CAT = "https://www.nhc.gov.cn/sps/c100088/202408/53150d0918ec40899b5293147ec0dd01/files/1743489816870_85520.pdf"

RECORDS = (
    # --- 1. Triage & Primary Care Diagnostic Reasoning (15.1) ---
    _rec(
        "EV_DX_SEPSIS_ADULT", "triage_dx",
        "16岁及以上非孕且非近期妊娠疑似感染成人", "UK",
        "疑似脓毒症危险分层评估（意识改变、呼吸增快、少尿、皮肤花斑）", "常规感染观察", "及时识别需急诊评估的高危感染恶化",
        "official_guideline", NICE + "ng253/chapter/Evaluating-risk",
        "2024", "NICE NG253", "Evaluating risk",
        limitations="不适用于未满16岁儿童及妊娠/产后人群；非中国本地急救流程，需结合当地急救路径。",
    ),
    _rec(
        "EV_DX_FEVER_UNDER5", "triage_dx",
        "5岁以下发热儿童", "UK",
        "儿童发热交通灯分诊与未满3个月发热即时急诊评估", "成人发热阈值套用", "识别需儿科急诊评估的严重感染风险",
        "official_guideline", NICE + "ng143/chapter/Recommendations",
        "2021", "NICE NG143", "Recommendations",
        limitations="仅限5岁以下儿童；严禁套用成人退热或观察阈值。",
    ),
    _rec(
        "EV_DX_CHEST_PAIN_ACS", "triage_dx",
        "新发疑似心源性胸痛成人", "UK",
        "急性胸痛紧急评估与单次正常心电图不能排除急性冠脉综合征规则", "延迟门诊观察", "减少急性冠脉综合征漏诊与延误",
        "official_guideline", NICE + "cg95/chapter/recommendations",
        "2016", "NICE CG95", "Recommendations",
        limitations="老年人、女性及糖尿病患者可表现为非典型上腹压迫、气短或冷汗；不能远程排除心梗。",
    ),
    _rec(
        "EV_DX_NEURO_REFERRAL", "triage_dx",
        "16岁以上疑似神经系统疾病成人（含急性前庭综合征/头痛/无力）", "UK",
        "神经红旗识别、卒中/急性前庭综合征急评与专科转诊边界", "普通头晕/头痛对症观察", "识别卒中及中枢性病变红旗",
        "official_guideline", NICE + "ng127/chapter/Recommendations-for-adults-aged-over-16",
        "2019", "NICE NG127", "Recommendations for adults aged over 16",
        limitations="线上无法完成眼动/神经系统查体，不能远程自测 HINTS 排除后循环卒中。",
    ),
    _rec(
        "EV_DX_NHS_CHEST", "triage_dx", "普通成人胸痛患者", "UK",
        "胸痛红旗识别与急救指征", "无", "及时区分急救胸痛与非紧急胸痛",
        "patient_education", NHS + "symptoms/chest-pain/",
        "2025", "NHS Health A-Z", "When to call 999 / A&E",
        limitations="英国就医路径表述，中国大陆须转换为 120/急诊。",
    ),
    _rec(
        "EV_DX_NHS_DYSPNEA", "triage_dx", "新发或加重气促患者", "UK",
        "呼吸困难红旗分诊与病因梳理", "无", "识别呼吸窘迫、心肺急症与血栓风险",
        "patient_education", NHS + "symptoms/shortness-of-breath/",
        "2025", "NHS Health A-Z", "Urgent symptoms & causes",
        limitations="不能替代血氧、听诊或胸片评估。",
    ),
    _rec(
        "EV_DX_NHS_PALPITATION", "triage_dx", "心悸患者", "UK",
        "心悸伴胸痛/晕厥/气短急评与常见诱因排查", "无", "识别恶性心律失常红旗与药物/代谢诱因",
        "patient_education", NHS + "conditions/heart-palpitations/",
        "2025", "NHS Health A-Z", "When to get emergency help & causes",
        limitations="静息心电图正常不能排除阵发性心律失常。",
    ),
    _rec(
        "EV_DX_NHS_HEADACHE", "triage_dx", "头痛患者", "UK",
        "雷击样头痛、发热颈僵、神经缺损与孕产期头痛红旗分诊", "无", "识别蛛网膜下腔出血、脑膜炎及子痫前期等急症",
        "patient_education", NHS + "conditions/headaches/",
        "2025", "NHS Health A-Z", "When to get immediate help",
        limitations="不能仅凭既往偏头痛史默认本次新形态头痛为良性。",
    ),
    _rec(
        "EV_DX_NHS_VERTIGO", "triage_dx", "眩晕/头晕患者", "UK",
        "位置性诱发与持续性中枢眩晕区分要点", "无", "避免将后循环卒中误当良性耳石症",
        "patient_education", NHS + "conditions/vertigo/",
        "2025", "NHS Health A-Z", "Causes & urgent help",
        limitations="仅作问诊线索，不能远程手法复位确诊。",
    ),
    _rec(
        "EV_DX_NHS_FEVER_ADULT", "triage_dx", "成人发热患者", "UK",
        "成人发热危险信号、免疫抑制/化疗发热急评", "无", "区分普通病毒热与重症感染/粒缺发热",
        "patient_education", NHS + "conditions/fever-in-adults/",
        "2025", "NHS Health A-Z", "High temperature in adults",
        limitations="免疫抑制及老年人严重感染可无高热。",
    ),
    _rec(
        "EV_DX_NHS_COUGH", "triage_dx", "咳嗽患者", "UK",
        "急性/亚急性/慢性咳嗽与咯血/气短/ACEI干咳排查", "无", "区分自限性感染、哮喘、肺炎与药物咳嗽",
        "patient_education", NHS + "conditions/cough/",
        "2025", "NHS Health A-Z", "Causes & when to see a GP",
        limitations="持续超3周、咯血或体重下降需线下影像与查体。",
    ),
    _rec(
        "EV_DX_NHS_SORE_THROAT", "triage_dx", "咽痛患者", "UK",
        "气道梗阻/会厌炎/扁桃体周脓肿红旗与病毒性咽炎区分", "无", "识别流涎吞咽困难等急症并避免滥用抗菌药",
        "patient_education", NHS + "conditions/sore-throat/",
        "2025", "NHS Health A-Z", "Urgent advice & causes",
        limitations="确诊链球菌咽炎需抗原或咽拭子检测，不凭肉眼决定抗菌药。",
    ),
    _rec(
        "EV_DX_NHS_ABDO_PAIN", "triage_dx", "腹痛患者", "UK",
        "急腹症、异位妊娠、消化道出血与胆石/阑尾炎分流", "无", "及时识别需外科或妇产急诊评估的腹痛",
        "patient_education", NHS + "conditions/stomach-ache/",
        "2025", "NHS Health A-Z", "Emergency red flags & causes",
        limitations="腹痛需线下腹部触诊与必要影像/验孕，远程不能排除急腹症。",
    ),
    _rec(
        "EV_DX_NHS_DIARRHOEA_VOMIT", "triage_dx", "恶心、呕吐与腹泻患者", "UK",
        "脱水/血便/呕血/酮症酸中毒红旗与补液原则", "无", "及时识别重度脱水、消化道出血及代谢急症",
        "patient_education", NHS + "conditions/diarrhoea-and-vomiting/",
        "2025", "NHS Health A-Z", "Dehydration & urgent help",
        limitations="婴幼儿、老年人及用 SGLT2 抑制剂者阈值更低。",
    ),
    _rec(
        "EV_DX_NHS_CONSTIPATION", "triage_dx", "便秘患者", "UK",
        "肠梗阻/便血/不明体重下降/阿片或药物致便秘排查", "无", "区分功能性便秘与器质性/药物性病因",
        "patient_education", NHS + "conditions/constipation/",
        "2025", "NHS Health A-Z", "Causes & red flags",
        limitations="新发排便习惯改变伴警讯须面诊检查。",
    ),
    _rec(
        "EV_DX_NHS_BACK_PAIN", "triage_dx", "腰背痛患者", "UK",
        "马尾综合征、主动脉病变、感染/肿瘤红旗筛查", "无", "识别需急诊神经减压的马尾受压信号",
        "patient_education", NHS + "conditions/back-pain/",
        "2025", "NHS Health A-Z", "Urgent symptoms",
        limitations="仅靠问诊不能排除脊髓/马尾压迫，有会阴麻木或排尿障碍立即急诊。",
    ),
    _rec(
        "EV_DX_NHS_JOINT_PAIN", "triage_dx", "关节痛患者", "UK",
        "化脓性关节炎急症与痛风/骨关节炎/类风湿鉴别", "无", "避免把化脓性关节炎误当作旧痛风发作",
        "patient_education", NHS + "conditions/joint-pain/",
        "2025", "NHS Health A-Z", "Urgent symptoms & causes",
        limitations="既往痛风史不能排除本次单关节感染，无发热亦不排除。",
    ),
    _rec(
        "EV_DX_NHS_FATIGUE", "triage_dx", "乏力患者", "UK",
        "贫血、甲减、糖尿病、睡眠呼吸暂停、抑郁与药物原因排查", "无", "结构化鉴别持续乏力并识别心肺/代谢红旗",
        "patient_education", NHS + "symptoms/tiredness-and-fatigue/",
        "2025", "NHS Health A-Z", "Causes & when to get help",
        limitations="不能凭乏力自补铁剂或归因于过劳。",
    ),
    _rec(
        "EV_DX_NHS_INSOMNIA", "triage_dx", "睡眠问题患者", "UK",
        "失眠与阻塞性睡眠呼吸暂停、昼夜节律紊乱及药物/咖啡因排查", "无", "识别打鼾憋醒及白天驾驶安全风险",
        "patient_education", NHS + "conditions/insomnia/",
        "2025", "NHS Health A-Z", "Causes & self-care",
        limitations="伴呼吸暂停目击或日间严重嗜睡须评估睡眠监测与驾驶风险。",
    ),
    _rec(
        "EV_DX_NHS_RASH", "triage_dx", "皮疹/荨麻疹患者", "UK",
        "严重过敏、压之不褪色出血点、重症药疹（SJS/TEN）红旗", "无", "识别危及生命的过敏、脑膜炎球菌疹与重症药疹",
        "patient_education", NHS + "conditions/hives/",
        "2025", "NHS Health A-Z", "Emergency signs & causes",
        limitations="文字或单张照片不足以排除皮肤重症或全身血管炎。",
    ),
    _rec(
        "EV_DX_NHS_UTI", "triage_dx", "泌尿症状患者", "UK",
        "下尿路感染、急性肾盂肾炎、尿潴留与结石分流", "无", "识别发热腰痛或孕期/男性复杂尿路感染需及时面诊",
        "patient_education", NHS + "conditions/urinary-tract-infections-utis/",
        "2025", "NHS Health A-Z", "Symptoms & urgent help",
        limitations="孕妇、儿童、男性及发热腰痛者不按普通单纯膀胱炎自护。",
    ),
    _rec(
        "EV_DX_NHS_OEDEMA", "triage_dx", "水肿患者", "UK",
        "单侧下肢肿（DVT）与双侧水肿（心/肾/肝/CCB药物）区分", "无", "识别深静脉血栓/肺栓塞与急性心衰红旗",
        "patient_education", NHS + "conditions/oedema/",
        "2025", "NHS Health A-Z", "When to get urgent help & causes",
        limitations="单侧新发小腿肿痛不可归因于氨氯地平等药物副作用。",
    ),
    _rec(
        "EV_DX_NHS_WEIGHT_LOSS", "triage_dx", "不明原因体重改变患者", "UK",
        "非刻意体重下降与短期快速体重增加（体液潴留）鉴别", "无", "识别内分泌、肿瘤、消化吸收及心衰水钠潴留线索",
        "patient_education", NHS + "conditions/unintentional-weight-loss/",
        "2025", "NHS Health A-Z", "Causes & when to see a GP",
        limitations="短期数日体重骤增伴气短或踝肿需排查心肾体液潴留。",
    ),

    # --- 2. Professional Pharmacy & Work Alertness (15.2) ---
    _rec(
        "EV_PHARM_APAP_OVERDOSE", "pharmacy",
        "使用含对乙酰氨基酚单方或复方制剂的成人与儿童", "US",
        "核对全部在用/拟用复方中对乙酰氨基酚并计算滚动24小时实服总量", "不核对复方叠加", "预防急性肝损伤与重复过量",
        "regulatory_safety_notice", FDA + "drugs/safe-use-over-counter-pain-relievers-and-fever-reducers/acetaminophen",
        "2024", "FDA Safe Use", "Acetaminophen Safety",
        limitations="具体个人最大日剂量须核本盒当地现行说明书及肝病/饮酒史；本工具不反推剩余可服量。",
    ),
    _rec(
        "EV_PHARM_DRIVE_SEDATION", "pharmacy",
        "需驾驶、操机或高专注作业的用药人群", "US",
        "核查抗组胺药、镇静催眠药、阿片类与复方感冒药对警觉和驾驶的影响", "无", "减少药源性驾驶事故与次日认知损伤",
        "regulatory_safety_notice", FDA + "consumers/consumer-updates/some-medicines-and-driving-dont-mix",
        "2024", "FDA Consumer Update", "Some Medicines and Driving Don't Mix",
        limitations="咖啡因不能抵消镇静药物的驾驶损害；无任何药物可保证绝对不困。",
    ),
    _rec(
        "EV_PHARM_H1_PET_FEXO_CET", "pharmacy",
        "健康成人受试者（过敏性鼻炎药物认知/警觉对比参照）", "INTL",
        "非索非那定 vs 西替利嗪脑 H1 受体占位与精神运动表现对比", "安慰剂/西替利嗪", "PET 脑 H1 占位与主观嗜睡、反应时变化",
        "rct_human", "https://pubmed.ncbi.nlm.nih.gov/15286093/",
        "2004", "J Allergy Clin Immunol", "Tashiro et al. PET H1 occupancy",
        pmid="15286093",
        limitations="健康受试者实验不能等同真实患者零困倦保证，仍须核当地说明书及首次耐受。",
    ),
    _rec(
        "EV_PHARM_H1_COGNITION", "pharmacy",
        "健康成人受试者", "INTL",
        "非索非那定、氯雷他定与异丙嗪双盲认知与精神运动对比", "安慰剂/异丙嗪", "认知与精神运动功能受损程度",
        "rct_human", "https://pubmed.ncbi.nlm.nih.gov/10417497/",
        "1999", "Clin Exp Allergy", "Hindmarch et al. Double-blind RCT",
        pmid="10417497",
        limitations="实验室认知测评不代表个体实际驾驶绝对安全。",
    ),
    _rec(
        "EV_PHARM_CET_DRIVING", "pharmacy",
        "健康成人驾驶受试者", "INTL",
        "氯雷他定与西替利嗪实际道路驾驶及心理测验对比", "安慰剂", "实际道路车道偏移与驾驶表现",
        "rct_human", "https://pubmed.ncbi.nlm.nih.gov/1355427/",
        "1992", "Eur J Clin Pharmacol", "Ramaekers et al. Actual driving study",
        pmid="1355427",
        limitations="单次/短期受试者数据，不能外推到饮酒、缺觉或联合其他镇静药场景。",
    ),
    _rec(
        "EV_PHARM_ZOLPIDEM_NEXTDAY", "pharmacy",
        "使用唑吡坦的成人失眠患者", "US",
        "次晨血药浓度残留损害驾驶与警觉警示", "常规剂量", "次晨驾驶及反应速度受损风险",
        "regulatory_safety_notice", FDA + "drugs/drug-safety-and-availability/questions-and-answers-risk-next-morning-impairment-after-use-insomnia-drugs-fda-requires-lower",
        "2013", "FDA Drug Safety Communication", "Next-morning impairment",
        limitations="即使自觉完全清醒仍可能存在次晨驾驶损伤。",
    ),
    _rec(
        "EV_PHARM_MONTELUKAST_BOXED", "pharmacy",
        "哮喘及过敏性鼻炎拟用孟鲁司特人群", "US",
        "FDA 黑框警示严重神经精神不良反应与轻度过敏性鼻炎慎用", "其他过敏性鼻炎替代治疗", "抑郁、激越、梦魇及自伤等神经精神事件风险",
        "regulatory_safety_notice", FDA + "drugs/drug-safety-communications/fda-requires-boxed-warning-about-serious-mental-health-side-effects-asthma-and-allergy-drug",
        "2020", "FDA Boxed Warning", "Neuropsychiatric events",
        limitations="已长期处方使用者勿自行停药，须由医生评估替代方案。",
    ),
    _rec(
        "EV_PHARM_PSEUDOEPHEDRINE_MHRA", "pharmacy",
        "使用含伪麻黄碱减充血剂人群", "UK",
        "高血压/严重肾病禁忌及罕见 PRES/RCVS 警示", "无", "严重高血压、卒中及 PRES/RCVS 风险",
        "regulatory_safety_notice", "https://www.gov.uk/drug-safety-update/pseudoephedrine-very-rare-risk-of-posterior-reversible-encephalopathy-syndrome-pres-and-reversible-cerebral-vasoconstriction-syndrome-rcvs",
        "2024-02", "MHRA Drug Safety Update", "PRES/RCVS & contraindications",
        limitations="未控制高血压及重度肾病忌用，突发剧烈头痛立即急救。",
    ),
    _rec(
        "EV_PHARM_SSRI_NSAID_GIBLEED", "pharmacy",
        "合用 SSRI 与口服 NSAID 成人", "INTL",
        "SSRI 与口服非甾体抗炎药合用上消化道出血风险", "单用 SSRI 或 NSAID", "上消化道出血风险显著升高",
        "systematic_review", "https://pubmed.ncbi.nlm.nih.gov/36002638/",
        "2022", "Sci Rep", "Alam et al. Meta-analysis",
        doi="10.1038/s41598-022-18654-2", pmid="36002638",
        limitations="具体胃黏膜保护或替代镇痛须由医生/药师核个人病史与说明书。",
    ),
    _rec(
        "EV_PHARM_DOAC_SPS", "pharmacy",
        "使用直接口服抗凝药（DOAC）的成人", "UK",
        "DOAC 与抗血小板/NSAID/CYP3A4-Pgp 强抑制剂或诱导剂合用管理", "无", "出血或抗凝失效风险",
        "official_guideline", SPS + "managing-interactions-with-direct-oral-anticoagulants-doacs/",
        "2024", "NHS SPS", "Managing DOAC interactions",
        limitations="不同 DOAC 肾功能及代谢通路不同，须按具体品种说明书逐一核对。",
    ),
    _rec(
        "EV_PHARM_SGLT2_DKA", "pharmacy",
        "使用 SGLT2 抑制剂（恩格列净/达格列净等）人群", "UK",
        "正常血糖酮症酸中毒警讯与急性病/围手术期暂停评估", "常规续服", "正常血糖 DKA 急症识别",
        "regulatory_safety_notice", "https://www.gov.uk/drug-safety-update/sglt2-inhibitors-updated-advice-on-the-risk-of-diabetic-ketoacidosis",
        "2016", "MHRA Drug Safety Update", "Euglycaemic DKA warning",
        limitations="血糖不高不能排除 DKA；停复药须由医生评估。",
    ),
    _rec(
        "EV_PHARM_NITRATE_PDE5", "pharmacy",
        "使用硝酸酯类（如硝酸甘油）与 PDE5 抑制剂（如西地那非）人群", "UK",
        "硝酸酯类与西地那非严禁合用", "无", "危及生命的严重低血压风险",
        "patient_education", NHS + "medicines/glyceryl-trinitrate-gtn/",
        "2025", "NHS Medicines A-Z", "Taking GTN with other medicines",
        limitations="具体洗脱时间与急救处置须核说明书并交医生/急诊确认。",
    ),
    _rec(
        "EV_PHARM_LOPERAMIDE_NHS", "pharmacy",
        "急性腹泻成人（非血便高热）", "UK",
        "洛哌丁胺用于无感染红旗的短期对症止泻与红旗禁用边界", "补液支持", "对症控制水样便并避免感染性痢疾/肠梗阻误用",
        "patient_education", NHS + "medicines/loperamide/",
        "2025", "NHS Medicines A-Z", "Who can and cannot take loperamide",
        limitations="发热、血便、黏液脓血便或抗生素相关腹泻禁止自行止泻；超量有严重心脏毒性。",
    ),

    # --- 3. TCM, 8 NHC Diet Guides, Herbs & Exercise (15.3) ---
    _rec(
        "EV_TCM_CONSTITUTION_GBT", "tcm",
        "中医体质九类名称核对人群", "CN",
        "九种中医体质国家标准名称核对（平和/气虚/阳虚/阴虚/痰湿/湿热/血瘀/气郁/特禀）", "无", "规范名称核对与既往报告区分",
        "standards_notice", "https://www.samr.gov.cn/xw/sj/art/2026/art_bbc0d96fbbb741a2a66d2f4f7a44fd82.html",
        "2026", "GB/T 46939-2025 发布说明", "九类体质分类名称",
        limitations="仅用于核对九类名称，不提供国标自动计分或线上辨证开方。",
    ),
    _rec(
        "EV_TCM_NHC2023_HTN", "tcm",
        "成人高血压患者（无严重肾病等特殊合并症优先）", "CN",
        "《成人高血压食养指南（2023年版）》限钠平衡膳食与已记录证型食养参考", "常规饮食", "辅助饮食管理与辨证食养边界",
        "official_guideline", NHC_2023_BASE + "1732844468193_68545.pdf#page=5",
        "2023-01", "国家卫健委 2023年版", "总则及第4–5页适用范围与证型表",
        limitations="不替代降压药；合并肾病、限钾或限液时须遵医师/营养师个体医嘱。",
    ),
    _rec(
        "EV_TCM_NHC2023_LIPID", "tcm",
        "成人高脂血症患者（无特殊合并症优先）", "CN",
        "《成人高脂血症食养指南（2023年版）》控饱和脂肪增膳食纤维与证型食养参考", "常规饮食", "辅助血脂饮食管理",
        "official_guideline", NHC_2023_BASE + "1732844468018_41219.pdf#page=21",
        "2023-01", "国家卫健委 2023年版", "第4页适用范围及第21–32页证型表",
        limitations="不替代他汀等规范降脂药；合并急性胰腺炎或肝肾疾病须个体化指导。",
    ),
    _rec(
        "EV_TCM_NHC2023_T2DM", "tcm",
        "成人2型糖尿病患者（不含1型及妊娠期糖尿病）", "CN",
        "《成人糖尿病食养指南（2023年版）》能量平衡、低GI、进餐顺序与证型参考", "常规饮食", "辅助平稳餐后血糖与安全备餐",
        "official_guideline", NHC_2023_BASE + "1732844468278_20318.pdf#page=16",
        "2023-01", "国家卫健委 2023年版", "第4页适用范围及第16页表1.2",
        limitations="仅限成人2型糖尿病，绝不外推至1型糖尿病、妊娠期糖尿病或儿童；严禁自行减停降糖药。",
    ),
    _rec(
        "EV_TCM_NHC2023_PED_GROWTH", "tcm",
        "2–17岁膳食营养相关生长迟缓儿童青少年", "CN",
        "《儿童青少年生长迟缓食养指南（2023年版）》均衡营养、优质蛋白与脾胃调养原则", "常规饮食", "保障生长发育营养摄入",
        "official_guideline", "https://www.nhc.gov.cn/sps/c100088/202301/f01895a06c5349ef999f25da833c166d.shtml",
        "2023-01", "国家卫健委 2023年版", "2023年四项食养指南官方发布页",
        support_level="indirect",
        limitations="官网直连受 WAF 412 限制，本库仅登记适用人群与核心原则；病理性矮小/内分泌疾病须先由儿科排查，不得自行用草药偏方。",
        full_text_read=False, direct_support=False,
    ),
    _rec(
        "EV_TCM_NHC2024_GOUT", "tcm",
        "成人高尿酸血症与痛风患者（无严重肾功能不全等合并症优先）", "CN",
        "《成人高尿酸血症与痛风食养指南（2024年版）》限高嘌呤、戒酒、饮水及证型参考", "常规饮食", "辅助减少痛风发作诱因与饮食管理",
        "official_guideline", NHC_2024_PAGE,
        "2024-02", "国家卫健委 2024年版", "2024年四项食养指南发布页及第4/21页核验范围",
        limitations="合并心衰/肾衰限液者不得机械套用2000 mL饮水建议；痛风急性红肿热痛须就医并排除化脓性关节炎。",
    ),
    _rec(
        "EV_TCM_NHC2024_ADULT_OBESITY", "tcm",
        "成人超重与肥胖人群", "CN",
        "《成人肥胖食养指南（2024年版）》限能量平衡膳食、进餐顺序、分区分季与动静结合", "极端节食", "循序可持续体重管理",
        "official_guideline", NHC_2024_PAGE,
        "2024-02", "国家卫健委 2024年版", "2024年四项食养指南官方发布页",
        support_level="indirect",
        limitations="官网直连受 WAF 412 限制，具体带量食谱与证型页码待本地 PDF 复核；孕产期、进食障碍及继发性肥胖须面诊。",
        full_text_read=False, direct_support=False,
    ),
    _rec(
        "EV_TCM_NHC2024_PED_OBESITY", "tcm",
        "2–17岁超重与肥胖儿童青少年", "CN",
        "《儿童青少年肥胖食养指南（2024年版）》保障生长发育、不极端节食、减含糖饮料与增户外活动", "成人限能量方案", "儿童青少年安全体重管理",
        "official_guideline", NHC_2024_PAGE,
        "2024-02", "国家卫健委 2024年版", "2024年四项食养指南官方发布页",
        support_level="indirect",
        limitations="官网直连受 WAF 412 限制；严禁套用成人减重方案或自行使用减肥茶/中成药，须在儿科/营养指导下执行。",
        full_text_read=False, direct_support=False,
    ),
    _rec(
        "EV_TCM_NHC2024_CKD", "tcm",
        "成人慢性肾脏病（CKD）患者", "CN",
        "《成人慢性肾脏病食养指南（2024年版）》按分期控优质蛋白、低盐、控磷、限钾及能量充足", "普通人群高蛋白/高钾食谱", "减轻肾脏代谢负担并预防高钾血症与营养不良",
        "official_guideline", NHC_2024_PAGE,
        "2024-02", "国家卫健委 2024年版", "2024年四项食养指南官方发布页",
        support_level="indirect",
        limitations="官网直连受 WAF 412 限制；CKD 饮食强依赖肾功能分期、透析状态与血钾/血磷，未经肾内科或营养师核准不得自定蛋白/钾/水量或加用草药。",
        full_text_read=False, direct_support=False,
    ),
    _rec(
        "EV_TCM_NHC_SCOPE_2024", "tcm",
        "使用国家卫健委系列食养指南的人群与基层人员", "CN",
        "食养指南定位为膳食营养与中医食养原则指导，非疾病替代治疗处方", "无", "明确食养适用边界与不外推原则",
        "official_guideline", NHC_2024_SCOPE,
        "2024-09", "国家卫健委政策解读", "食养指南背景与适用范围",
        support_level="indirect",
        limitations="官网直连受 WAF 412 限制；具体疾病合并症仍须专业面诊。",
        full_text_read=False, direct_support=False,
    ),
    _rec(
        "EV_TCM_FOOD_HERB_CATALOG", "tcm",
        "拟用中国大陆食药物质原品的健康成人", "CN",
        "2023/2024 两批增补食药物质目录（物种与可用部位核对）", "浓缩提取物/复方", "核对物种与入食部位边界",
        "official_guideline", NHC_2023_CAT,
        "2023-11", "国家卫健委 2023/2024 增补目录", "品种与部位表",
        limitations="入食药目录仅表示传统食品原料资格，不证明长期大剂量安全、不覆盖浓缩提取物、不豁免药物相互作用。",
    ),
    _rec(
        "EV_TCM_AG_WARFARIN", "tcm",
        "使用华法林的成人受试者", "INTL",
        "西洋参与华法林合用随机对照试验", "安慰剂+华法林", "INR 与华法林抗凝作用减弱",
        "rct_human", "https://pubmed.ncbi.nlm.nih.gov/15238367/",
        "2004", "Ann Intern Med", "Yuan et al. RCT",
        doi="10.7326/0003-4819-141-1-200407060-00011", pmid="15238367",
        limitations="健康志愿者研究，不直接外推 DOAC 或其他参种，但华法林患者须先交抗凝团队核实。",
    ),
    _rec(
        "EV_TCM_DANSHEN_WARFARIN", "tcm",
        "使用华法林并合用丹参制剂的成人", "INTL",
        "丹参增强华法林抗凝作用与出血风险综述", "单用华法林", "抗凝过度及出血风险升高",
        "observational_human", "https://pubmed.ncbi.nlm.nih.gov/11302416/",
        "2001", "Ann Pharmacother", "Chan 2001 Review",
        doi="10.1345/aph.19029", pmid="11302416",
        limitations="多来自病例报告与药代药效研究，不同丹参制剂含量差异大，严禁自行叠用。",
    ),
    _rec(
        "EV_TCM_HESHOUWU_DILI", "tcm",
        "口服何首乌（含制何首乌）或其制剂的成人", "INTL",
        "何首乌相关药物性肝损伤临床特征与风险因素", "无", "急性/严重肝损伤警示与立即停用就医指征",
        "observational_human", "https://pubmed.ncbi.nlm.nih.gov/31920657/",
        "2019", "Front Pharmacol", "Liu et al. 2019",
        doi="10.3389/fphar.2019.01467", pmid="31920657",
        limitations="炮制品亦存在肝损伤报告，出现尿黄/黄疸/肝酶升高须立即停用并就医。",
    ),
    _rec(
        "EV_TCM_BADUANJIN_OFFICIAL", "tcm",
        "无严重活动禁忌的成人健身气功练习者", "CN",
        "国家体育总局健身气功·八段锦动作规范", "无", "温和身体活动与动作安全边界",
        "official_guideline", "https://www.sport.gov.cn/qgzx/n5407/c875105/content.html",
        "2024", "国家体育总局健身气功管理中心", "健身气功项目介绍",
        limitations="仅为日常温和运动参考，不替代骨科/心肺康复处方；新发不适立即停练并重评。",
    ),
    _rec(
        "EV_TCM_QIGONG_TAICHI_NCCIH", "tcm",
        "普通成人（含久坐/平衡与压力管理需求者）", "US",
        "太极与气功（含导引/五禽戏类低冲击身心运动）安全性与证据边界", "常规活动", "平衡、柔韧、日常舒缓与安全注意事项",
        "patient_education", NCCIH + "tai-chi-what-you-need-to-know",
        "2024", "NCCIH", "Tai Chi & Qigong safety and evidence",
        limitations="不替代药物或疾病治疗；跌倒高风险、急性损伤、未控制心血管症状须先经医生评估。",
    ),
    _rec(
        "EV_TCM_ACUPRESSURE_MSK", "tcm",
        "无局部皮肤破损/出血/感觉障碍的成人", "US",
        "轻柔低风险自我按揉（印堂/内关等）作为短时舒缓辅助", "无", "短时放松或已评估轻度恶心的舒适辅助",
        "patient_education", "https://www.mskcc.org/zh-hans/cancer-care/patient-education/acupressure-stress-and-anxiety",
        "2024", "MSK Patient Education", "Acupressure for stress/nausea",
        limitations="仅限轻柔按揉，禁止针刺/强压/放血/拔罐等远程高风险操作；孕妇须核禁忌穴位。",
    ),

    # --- 4. Laboratory Medicine (15.4) ---
    _rec(
        "EV_LAB_CKDEPI_2021", "lab",
        "18岁以上稳态肌酐成人（非急性肾损伤、非极端肌肉量）", "INTL",
        "CKD-EPI 2021 无种族肌酐 eGFR 估算公式", "既往含种族公式", "慢性肾脏病分期评估用 eGFR（mL/min/1.73m²）",
        "observational_human", "https://pubmed.ncbi.nlm.nih.gov/34554658/",
        "2021", "NEJM", "Inker et al. 2021 Table 1 / Equation",
        pmid="34554658",
        limitations="不适用于急性肾损伤（非稳态肌酐）、儿童、孕妇、截肢或极端肌肉量者；不可脱离药物说明书直接替代 Cockcroft-Gault CrCl。",
    ),
    _rec(
        "EV_LAB_COCKCROFT_GAULT", "lab",
        "需按说明书计算肌酐清除率（CrCl）进行药物剂量核对的成人", "INTL",
        "Cockcroft-Gault 肌酐清除率公式（mL/min）", "CKD-EPI eGFR", "遵循传统药盒说明书肾功能调量口径",
        "observational_human", "https://pubmed.ncbi.nlm.nih.gov/1244564/",
        "1976", "Nephron", "Cockcroft & Gault 1976",
        pmid="1244564",
        limitations="受实际体重/理想体重/肥胖调整及肌酐标准化影响；仅在所核说明书明确要求 CrCl 时对照，不与 eGFR 随意互换。",
    ),
    _rec(
        "EV_LAB_HBA1C_IFCC", "lab",
        "血红蛋白代谢正常的糖尿病筛查/监测成人", "INTL",
        "HbA1c NGSP（%）与 IFCC（mmol/mol）主方程换算", "无", "跨单位精确换算（IFCC = 10.929 × (NGSP − 2.15)）",
        "official_guideline", "https://pubmed.ncbi.nlm.nih.gov/14709644/",
        "2004", "Clin Chem", "Hoelzel et al. IFCC Reference System",
        doi="10.1373/clinchem.2003.024802", pmid="14709644",
        limitations="溶血性贫血、缺铁、近期输血、血红蛋白病、晚期 CKD 或妊娠期 HbA1c 可能失真。",
    ),
    _rec(
        "EV_LAB_FRIEDEWALD_LDL", "lab",
        "空腹且甘油三酯 < 4.5 mmol/L（< 400 mg/dL）成人血脂样本", "INTL",
        "Friedewald 估算 LDL-C 与非 HDL-C 核对", "直接测定 LDL-C", "识别高甘油三酯导致估算 LDL-C 失效边界",
        "observational_human", "https://pubmed.ncbi.nlm.nih.gov/4337382/",
        "1972", "Clin Chem", "Friedewald et al. 1972",
        pmid="4337382",
        limitations="甘油三酯 >= 4.5 mmol/L（400 mg/dL）或极低 LDL-C 时 Friedewald 公式失效，须看直接法 LDL-C 与非 HDL-C。",
    ),
    _rec(
        "EV_LAB_CKD_NICE", "lab",
        "疑似或确诊慢性肾脏病成人", "UK",
        "eGFR 与尿白蛋白/肌酐比值（uACR）联合评估及复查确认慢性化", "单次孤立肌酐", "避免凭单次肌酐波动误诊 CKD",
        "official_guideline", NICE + "ng203",
        "2021", "NICE NG203", "Assessment and management of CKD",
        limitations="单次 eGFR 下降须在排除急性因素后复查确认（慢性化需间隔 >= 90 天）。",
    ),
    _rec(
        "EV_LAB_THYROID_BIOTIN", "lab",
        "服用高剂量生物素（维生素 B7/美发美甲补充剂）并查甲功者", "INTL",
        "识别链霉亲和素-生物素免疫检测干扰导致假低 TSH / 假高 FT4", "未询问补充剂直接判读", "防止生物素干扰造成甲功误判（甲亢/甲减误诊）",
        "case_signal", "https://pubmed.ncbi.nlm.nih.gov/36889777/",
        "2023", "PubMed PMID 36889777", "Significant Interference of Biotin in Thyroid Function Tests",
        pmid="36889777",
        limitations="该文聚焦链霉亲和素-生物素平台甲状腺功能检测干扰；具体干扰幅度取决于检测平台、剂量及停用间隔；检验结果与临床表现不符时须告知检验科与医生复核。",
    ),
    _rec(
        "EV_LAB_BLOOD_TESTS_NHS", "lab",
        "普通检验报告解读人群", "UK",
        "检验参考区间、标本/空腹条件与实验室间方法差异说明", "无", "区分参考区间、临床决策阈值与机构危急值",
        "patient_education", NHS + "conditions/blood-tests/",
        "2025", "NHS Health A-Z", "Blood tests overview",
        limitations="不同实验室参考区间与检测方法不可直接混比。",
    ),

    # --- 5. Radiology / Imaging & Governance (15.4 / 15.0) ---
    _rec(
        "EV_IMG_RADIOLOGYINFO", "imaging",
        "阅读影像学文字报告的患者", "US",
        "影像报告分节结构（检查技术、对比、所见、印象、建议）与原句忠实解读", "无", "区分所见、印象、不确定措辞与随访建议",
        "patient_education", "https://www.radiologyinfo.org/en/info/all-about-your-radiology-report",
        "2024", "RSNA/ACR RadiologyInfo", "All About Your Radiology Report",
        limitations="文字报告解读不替代放射科医师原始影像复阅。",
    ),
    _rec(
        "EV_IMG_ACR_RADS", "imaging",
        "附带 BI-RADS / TI-RADS / Lung-RADS 等标准分级的影像报告", "US",
        "按器官、检查模态与检查目的严格隔离 RADS 分级体系", "跨体系换算或非筛查套用", "防止偶发 CT 结节误套 Lung-RADS 或跨体系误换算",
        "official_guideline", "https://www.acr.org/Clinical-Resources/Clinical-Tools-and-Reference/Reporting-and-Data-Systems",
        "2024", "ACR RADS Portal", "BI-RADS / TI-RADS / Lung-RADS scope",
        limitations="中国大陆甲状腺超声常使用 C-TIRADS，与 ACR TI-RADS 不得直接换算。",
    ),
    _rec(
        "EV_IMG_DICOM_PS315", "imaging",
        "本地处理去身份 DICOM 头信息的开发者与授权用户", "INTL",
        "DICOM PS3.15 脱敏与像素烧录文字（Burned-In PHI）边界", "仅删部分标准头标签", "防止误将头检当成彻底匿名并外发隐私影像",
        "standards_notice", "https://dicom.nema.org/medical/dicom/current/output/chtml/part15/chapter_E.html",
        "2025", "DICOM PS3.15", "Annex E Attribute Confidentiality Profiles",
        limitations="本工具仅查部分标准文件头，绝不宣称像素或私有标签已脱敏。",
    ),
    _rec(
        "EV_GOV_WHO_LMM_2024", "governance",
        "医疗多模态人工智能助手设计与评估团队", "INTL",
        "WHO 多模态大模型伦理与治理指南（透明能力边界、隐私、人机监督与持续评估）", "无", "杜绝夸大临床能力、虚构证据或越权替代执业医师",
        "official_guideline", "https://www.who.int/news/item/18-01-2024-who-releases-ai-ethics-and-governance-guidance-for-large-multi-modal-models",
        "2024-01-18", "WHO 2024", "Ethics and governance of LMMs",
        limitations="治理原则框架，不代表对本项目的第三方认证。",
    ),
    _rec(
        "EV_GOV_ORPHADATA", "governance",
        "使用 HPO 表型交集检索罕见病线索的研究与临床辅助场景", "INTL",
        "Orphadata HPO 罕见病表型交集索引（CC BY 4.0）", "无", "仅提供罕见病文献检索线索，不计算概率或确诊",
        "standards_notice", "https://sciences.orphadata.com/phenotypes/",
        "2026", "Orphadata HPO", "Phenotypes index (CC BY 4.0)",
        limitations="零匹配或高命中均不代表排除或确诊，无祖先表型推断。",
    ),
)

BY_ID = {r["claim_id"]: r for r in RECORDS}


def _need(ok, msg="invalid evidence input"):
    if not ok:
        raise ValueError(msg)


def _unique(pairs):
    d = dict(pairs)
    _need(len(d) == len(pairs), "duplicate JSON keys")
    return d


def _reject_constant(tok):
    raise ValueError(f"non-finite JSON constant: {tok}")


def validate_record(rec: dict) -> dict:
    """Strictly audit a single evidence record for truthfulness & zero fabricated auto-promotion."""
    _need(type(rec) is dict, "record must be dict")
    req = {
        "claim_id", "module", "population", "region", "intervention", "comparator",
        "outcome", "evidence_type", "url", "published_date", "version", "section",
        "doi", "pmid", "verified_date", "support_level", "limitations", "conflicts",
        "retracted", "update_status", "status_flags",
    }
    opt = {"outcome_is_human_clinical_efficacy", "product_identity_verified", "product_efficacy_verified", "reviewer_record_id"}
    _need(req <= set(rec) and set(rec) <= (req | opt), "missing or unknown record keys")
    _need(type(rec["claim_id"]) is str and bool(rec["claim_id"].strip()))
    _need(rec["module"] in MODULES)
    _need(rec["region"] in REGIONS)
    _need(rec["evidence_type"] in EVIDENCE_TYPES)
    _need(rec["support_level"] in SUPPORT_LEVELS)
    _need(rec["update_status"] in UPDATE_STATUSES)
    _need(type(rec["retracted"]) is bool)

    flags = rec["status_flags"]
    _need(type(flags) is dict and set(flags) == set(STATUS_FLAG_KEYS))
    _need(all(type(v) is bool for v in flags.values()))

    issues = []
    # 1. URL / version / section provenance check
    if not (type(rec["url"]) is str and rec["url"].startswith("https://")):
        issues.append("invalid_or_missing_https_url")
    if not (type(rec["version"]) is str and rec["version"].strip()) or not (type(rec["section"]) is str and rec["section"].strip()):
        issues.append("missing_version_or_section")

    # 2. Retracted / non-current record cannot claim direct_support or patient applicability
    if rec["retracted"] or rec["update_status"] in ("retracted", "superseded", "pending_review"):
        if flags["direct_support"] or flags["applicable_to_patient"]:
            issues.append("non_current_or_retracted_claimed_active")

    # 3. Strict 5-state non-auto-promotion invariants
    if flags["full_text_read"] and not flags["retrieved"]:
        issues.append("full_text_read_without_retrieved")
    if flags["direct_support"] and not flags["full_text_read"]:
        issues.append("direct_support_without_full_text_read")
    if flags["applicable_to_patient"] and not flags["full_text_read"]:
        issues.append("applicable_without_full_text_read")
    if flags["professional_reviewed"] and not (type(rec.get("reviewer_record_id")) is str and rec["reviewer_record_id"].strip()):
        issues.append("unverified_professional_review_claim")

    # 4. Preclinical / animal / in-vitro / traditional usage MUST NOT be claimed as direct human clinical efficacy
    if rec.get("outcome_is_human_clinical_efficacy", False) and rec["evidence_type"] in NON_HUMAN_EFFICACY_TYPES:
        if flags["direct_support"] or rec["support_level"] == "direct":
            issues.append("preclinical_or_traditional_not_human_efficacy")

    # 5. Product identity verification NEVER implies product efficacy verification
    if rec.get("product_identity_verified") is True and rec.get("product_efficacy_verified") is True:
        if not (flags["full_text_read"] and flags["direct_support"] and rec["evidence_type"] in ("rct_human", "systematic_review", "official_guideline")):
            issues.append("product_identity_conflated_with_efficacy")

    return dict(
        claim_id=rec["claim_id"],
        valid=not issues,
        issues=issues,
        status_flags=dict(flags),
        update_status=rec["update_status"],
        retracted=rec["retracted"],
    )


def build_runtime_status(obj: dict) -> dict:
    """Validate and emit the 7-layer runtime status without auto-inferring any higher layer."""
    _need(type(obj) is dict and set(obj) <= set(RUNTIME_LAYER_KEYS))
    status = {}
    for k in RUNTIME_LAYER_KEYS:
        val = obj.get(k, False)
        _need(type(val) is bool, f"{k} must be bool")
        status[k] = val
    contradictions = []
    if status["loadable"] and not status["script_present"]:
        contradictions.append("loadable_without_script_present")
    if status["invoked_ok"] and not status["loadable"]:
        contradictions.append("invoked_without_loadable")
    if status["applicable_to_patient"] and not status["full_text_read"]:
        contradictions.append("applicable_without_full_text_read")
    return dict(
        layers=status,
        consistent=not contradictions,
        contradictions=contradictions,
        limit="七层运行与验证状态严格独立：脚本存在、可加载、调用成功、原文已读、适用于当事人、专业审核、真实 Muse 验证均不自动外推下一层。",
    )


def catalog() -> dict:
    by_module = {}
    by_type = {}
    full_text_count = 0
    pending_full_text = []
    for r in RECORDS:
        by_module[r["module"]] = by_module.get(r["module"], 0) + 1
        by_type[r["evidence_type"]] = by_type.get(r["evidence_type"], 0) + 1
        if r["status_flags"]["full_text_read"]:
            full_text_count += 1
        else:
            pending_full_text.append(r["claim_id"])
    return dict(
        total_records=len(RECORDS),
        by_module=by_module,
        by_evidence_type=by_type,
        full_text_read_count=full_text_count,
        pending_full_text_ids=pending_full_text,
        professional_reviewed_count=sum(1 for r in RECORDS if r["status_flags"]["professional_reviewed"]),
        claim_ids=[r["claim_id"] for r in RECORDS],
        records=list(RECORDS),
        limit="静态证据台账仅记录公开权威来源元数据与核验状态；applicable_to_patient 与 professional_reviewed 默认均为 false，须分别经当次个案核对与持证专业人员独立复核。",
    )


def lookup(obj: dict) -> dict:
    _need(type(obj) is dict and set(obj) <= {"claim_ids", "module"})
    cids = obj.get("claim_ids")
    mod = obj.get("module")
    found = []
    missing = []
    _need(not (cids is not None and mod is not None), "specify either claim_ids or module, not both")
    if cids is not None:
        _need(type(cids) is list and len(cids) <= 64 and all(type(x) is str for x in cids))
        for cid in cids:
            if cid in BY_ID:
                found.append(BY_ID[cid])
            else:
                missing.append(cid)
    elif mod is not None:
        _need(mod in MODULES)
        found = [r for r in RECORDS if r["module"] == mod]
    else:
        _need(False, "provide claim_ids or module")
    return dict(
        found=found,
        missing_claim_ids=missing,
        total_found=len(found),
        limit="查到静态证据记录仅代表来源已登记，不自动代表适用于当前患者或已获执业专业人员临床复核。",
    )


def validate(obj: dict) -> dict:
    _need(type(obj) is dict and set(obj) == {"records"})
    recs = obj["records"]
    _need(type(recs) is list and 1 <= len(recs) <= 128)
    results = [validate_record(r) for r in recs]
    failed = [r for r in results if not r["valid"]]
    return dict(
        all_valid=not failed,
        total=len(results),
        passed=len(results) - len(failed),
        failed=len(failed),
        results=results,
    )


def schema_catalog() -> dict:
    return dict(
        modes=["catalog", "lookup", "validate", "runtime_status", "schema"],
        enums=dict(
            modules=list(MODULES),
            regions=list(REGIONS),
            evidence_types=list(EVIDENCE_TYPES),
            support_levels=list(SUPPORT_LEVELS),
            update_statuses=list(UPDATE_STATUSES),
            status_flag_keys=list(STATUS_FLAG_KEYS),
            runtime_layer_keys=list(RUNTIME_LAYER_KEYS),
        ),
        minimal_lookup={"claim_ids": ["EV_DX_CHEST_PAIN_ACS"]},
        minimal_runtime_status={
            "script_present": True, "loadable": True, "invoked_ok": True,
            "full_text_read": False, "applicable_to_patient": False,
            "professional_reviewed": False, "real_muse_verified": False,
        },
    )


def main(argv):
    try:
        _need(len(argv) == 1)
        mode = argv[0]
        if mode == "catalog":
            out = catalog()
        elif mode == "schema":
            out = schema_catalog()
        else:
            _need(mode in ("lookup", "validate", "runtime_status"))
            raw = sys.stdin.buffer.read(LIMIT_BYTES + 1)
            _need(len(raw) <= LIMIT_BYTES)
            data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique, parse_constant=_reject_constant)
            if mode == "lookup":
                out = lookup(data)
            elif mode == "validate":
                out = validate(data)
            else:
                out = build_runtime_status(data)
        print(json.dumps(dict(version=VERSION, mode=mode, record=out), ensure_ascii=False))
        return 0
    except (ValueError, KeyError, TypeError, RecursionError, OSError):
        print('{"status":"unverified","reason":"invalid_evidence_input"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
