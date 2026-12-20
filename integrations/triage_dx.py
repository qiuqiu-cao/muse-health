"""Primary care triage, differential reasoning, and cross-specialty referral engine (Muse Health 15.1).

Pure Python 3.10+ standard library. Zero network access, zero disk writes.
Covers 20 core chief complaints, 12 cross-specialty referral boundaries, and 8 special-population modifiers.
Never generates calibrated-looking probabilities, confidence scores, or hit-count disease rankings.
"""
import json
import re
import unicodedata
import sys

VERSION = "15.0.0-rc6"
LIMIT_BYTES = 65536

SAFETIES = ("clear", "urgent", "unknown", "changed")
AGE_GROUPS = ("infant_under_3m", "child_under_5y", "child_5_17", "adult", "geriatric_65plus", "unknown")
SEXES = ("female", "male", "unknown")
PREGNANCY_STATES = ("pregnant", "postpartum_1y", "lactating", "possible", "not_applicable", "no", "unknown")
FUNCTIONAL_STATES = ("intact", "mildly_impaired", "severely_impaired", "unknown")
POPULATION_FLAGS = frozenset({
    "pediatric", "geriatric", "pregnancy", "lactation",
    "hepatic_impairment", "renal_impairment", "immunosuppressed",
    "multimorbidity_polypharmacy", "chemotherapy",
})


def _q(qid, fact_key, text, changes_action):
    return dict(id=qid, fact_key=fact_key, question=text, how_answer_changes_action=changes_action)


def _cc(
    cid, name_zh, evidence_ids, specialty_links, red_flags, common,
    dangerous_atypical, drug_causes, questions, cannot_rule_out,
    test_windows, next_steps, reassess, *,
    age_sensitive=False, pregnancy_sensitive=False,
):
    return dict(
        id=cid,
        name_zh=name_zh,
        evidence_ids=list(evidence_ids),
        specialty_links=list(specialty_links),
        red_flags=dict(red_flags),
        common_explanations=list(common),
        dangerous_atypical_explanations=list(dangerous_atypical),
        drug_related_causes=list(drug_causes),
        discriminating_questions=list(questions),
        cannot_rule_out_remotely=list(cannot_rule_out),
        test_timing_windows=list(test_windows),
        next_steps=dict(next_steps),
        reassessment_triggers=list(reassess),
        age_sensitive=age_sensitive,
        pregnancy_sensitive=pregnancy_sensitive,
    )


CHIEF_COMPLAINTS = {
    "chest_discomfort": _cc(
        "chest_discomfort", "胸部不适",
        ["EV_DX_CHEST_PAIN_ACS", "EV_DX_NHS_CHEST"],
        ["cardiopulmonary", "gastroenterology", "mental_health"],
        {
            "crushing_or_exertional_chest_pain": ("emergency_120", "持续压榨样胸痛或活动诱发胸闷放射痛，立即呼救120/急诊。"),
            "chest_pain_with_dyspnea_sweat_syncope": ("emergency_120", "胸痛伴气短、冷汗、恶心或近晕厥，立即呼救120，勿自行驾车。"),
            "sudden_tearing_back_chest_pain": ("emergency_120", "突发撕裂样胸背痛，高度警惕主动脉夹层，立即呼救120。"),
            "pleuritic_pain_with_leg_swelling": ("immediate_er", "吸气胸痛伴单腿肿或血栓风险，立即急诊排查肺栓塞。"),
        },
        ["胃食管反流或食管痉挛", "胸壁肌肉劳损/肋软骨炎", "急性焦虑或过度换气相关胸闷"],
        ["急性冠脉综合征（老年人/女性/糖尿病患者可仅表现为上腹压迫、乏力或气短）", "肺栓塞", "主动脉夹层", "张力性气胸", "心肌炎/心包炎"],
        ["拟交感减充血剂（伪麻黄碱/麻黄）致冠脉痉挛或心动过速", "NSAID 致胃食管黏膜损伤", "多西环素/双膦酸盐致药物性食管炎"],
        [
            _q("CD1", "exertion_and_radiation", "不适是否在快走/上楼时加重，或放射至左臂、下颌、上腹或后背？", "若活动诱发或放射痛，须立即按疑似心源性胸痛急诊评估，不可按胃炎或劳损观察。"),
            _q("CD2", "associated_autonomic_or_dyspnea", "是否伴气促、冷汗、头晕、心悸、咯血或单侧小腿肿痛？", "任一伴随信号直接升级急诊或呼救120，暂停自护与选药。"),
            _q("CD3", "onset_duration_reproducibility", "是突发达峰还是持续隐痛/饭后反酸加重，局部按压能否完全复现？", "虽不能仅凭按压痛排除心源性风险，但有助于区分门诊消化/肌骨检查方向。"),
        ],
        ["急性冠脉综合征/心肌梗死", "肺栓塞", "主动脉夹层", "气胸"],
        ["单次早期正常心电图或早期肌钙蛋白不能排除急性冠脉综合征，须按急诊流程动态复查。"],
        dict(
            low_risk="仅在无任何红旗、非活动诱发且高危因素低时可短期预约内科/全科评估，不把胸痛简单当喝茶或按摩调理。",
            clinic="反复胸闷或伴心血管危险因素者安排当天或近期心内科/全科面诊行心电图等检查。",
            urgent="出现任一胸痛红旗立即呼救120或由他人送急诊，不自行驾车。",
        ),
        ["胸闷加重或持续超过15分钟不缓解", "新发气短、冷汗、黑朦或恶心呕吐", "原有胃药/休息无效"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "dyspnea": _cc(
        "dyspnea", "呼吸困难",
        ["EV_DX_NHS_DYSPNEA", "EV_DX_CHEST_PAIN_ACS"],
        ["cardiopulmonary", "infectious", "mental_health"],
        {
            "unable_to_speak_full_sentences": ("emergency_120", "喘到说不完完整句子、口唇发绀或呼吸极度费力，立即呼救120。"),
            "stridor_or_airway_swelling": ("emergency_120", "吸气喘鸣或伴喉舌肿胀，高度警惕过敏性休克/气道梗阻，立即呼救120。"),
            "sudden_dyspnea_with_chest_pain_or_leg_swelling": ("immediate_er", "突发气促伴胸痛、咯血或单腿肿，立即急诊排查肺栓塞/气胸。"),
            "chemo_new_dyspnea": ("immediate_er", "抗肿瘤治疗期间新发或加重气促，即使无发热也立即联系肿瘤急症团队或急诊。"),
        },
        ["哮喘或慢阻肺轻度波动（已确诊且与平时一致）", "呼吸道感染伴气道高反应", "贫血或明显体力下降相关活动后气促"],
        ["肺栓塞（可无明显胸痛）", "急性心力衰竭/肺水肿（平卧更喘、夜间憋醒）", "重症肺炎或脓毒症", "严重过敏反应", "无痛性急性心梗（尤其老年/糖尿病）"],
        ["β受体阻滞剂诱发支气管痉挛", "阿司匹林/NSAID 诱发哮喘加重", "ACEI 致血管性水肿", "化疗/靶向药相关间质性肺病"],
        [
            _q("DY1", "rest_vs_exertion_and_speech", "静息坐着时是否发喘，能否一口气说完完整句子？", "静息气促或说话断续须立即急诊/呼救，不等补问。"),
            _q("DY2", "orthopnea_edema_or_unilateral_leg", "平躺会不会更喘或半夜憋醒？双踝肿还是单侧小腿肿痛？", "平卧加重/双踝肿提示心衰排查，单腿肿痛立即急诊排肺栓塞。"),
            _q("DY3", "exposure_chemo_or_infection", "近期有无新用药/过敏接触、高热咳嗽、长途制动/手术或正在化疗？", "过敏暴露与化疗期新气促直接改变为急诊处置。"),
        ],
        ["肺栓塞", "气胸", "急性左心衰", "隐匿低氧血症", "药物性肺炎"],
        ["脉氧正常不能完全排除早期肺栓塞或贫血；哮喘确诊需肺功能/舒张试验。"],
        dict(
            low_risk="仅既往确诊稳定哮喘且无红旗者按医生书面行动计划处理并复评；新发不明原因气促不按纯观察处理。",
            clinic="持续或渐进活动耐力下降伴气促者安排呼吸/心内科面诊查血氧、胸片、血常规及肺功能。",
            urgent="静息呼吸困难、发绀、喘鸣、伴胸痛/单腿肿或化疗期新气促立即急诊/120。",
        ),
        ["活动几步即喘或较昨日明显加重", "出现胸痛、发热、咯血或嘴唇发紫", "平卧不能入睡"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "palpitation": _cc(
        "palpitation", "心悸",
        ["EV_DX_NHS_PALPITATION", "EV_DX_CHEST_PAIN_ACS"],
        ["cardiopulmonary", "endocrine", "mental_health"],
        {
            "palpitation_with_syncope_or_chest_pain": ("emergency_120", "心悸伴晕厥、眼前发黑、胸痛或明显气短，立即呼救120/急诊。"),
            "sustained_rapid_irregular_pulse_unwell": ("immediate_er", "持续心跳过快且伴明显头晕、冷汗或乏力，立即急诊行心电图。"),
        },
        ["咖啡因/浓茶/熬夜/压力相关窦性心动过速或良性早搏", "发热、脱水或轻度贫血继发心率增快", "焦虑发作相关主观心慌"],
        ["阵发性室上速/心房颤动（卒中与血流动力学风险）", "室性心律失常或电解质紊乱（低钾/高钾）", "甲状腺功能亢进", "低血糖", "肺栓塞"],
        ["伪麻黄碱/麻黄/含咖啡因复方感冒药", "支气管扩张剂（沙丁胺醇）", "左甲状腺素过量", "延长 QT 药物（如部分大环内酯/氟喹诺酮）"],
        [
            _q("PA1", "hemodynamic_red_flags", "心慌时有没有头晕发黑、胸闷胸痛、气促或几乎晕倒？", "出现任一血流动力学警讯直接升级急诊/120。"),
            _q("PA2", "onset_pattern_and_rate", "是突然一下跳得很快很乱、还是慢慢加快？持续几秒还是超过半小时不缓解？", "突发突止或持续紊乱需尽快捕捉发作期心电图。"),
            _q("PA3", "stimulants_meds_thyroid", "近期是否用过含伪麻黄碱/咖啡因感冒药、调过甲状腺药、大量喝咖啡或腹泻呕吐？", "提示药物或电解质/甲亢诱因，影响停用非必需OTC与门诊抽血项。"),
        ],
        ["阵发性心律失常（房颤/室速）", "严重电解质紊乱", "器质性心脏病"],
        ["不发作时的单次常规心电图正常不能排除阵发性房颤或室上速，需结合发作时记录或动态心电图（Holter）。"],
        dict(
            low_risk="偶发数秒、无任何伴随症状、明确熬夜/咖啡因诱因者先减停刺激物并观察，反复即门诊查心电图。",
            clinic="反复发作、持续数分钟以上或有基础心脏病/甲亢线索者，预约心内科查心电图、动态心电图、甲功与电解质。",
            urgent="伴晕厥/近晕厥、胸痛、气短或持续极快心悸不缓解立即急诊。",
        ),
        ["发作频率增加或持续时间拉长", "出现头晕、胸闷、气短或脉搏明显不齐", "停咖啡因/休息后仍反复"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "headache": _cc(
        "headache", "头痛",
        ["EV_DX_NHS_HEADACHE", "EV_DX_NEURO_REFERRAL"],
        ["neurology", "ophthalmology", "obgyn_pediatrics", "ent"],
        {
            "thunderclap_headache": ("emergency_120", "数秒至数分钟瞬间达峰的剧烈头痛（雷击样），立即呼救120排蛛网膜下腔出血。"),
            "headache_with_fever_stiff_neck_confusion": ("emergency_120", "头痛伴发热、颈项强直、畏光意识模糊或压之不褪色皮疹，立即呼救120排脑膜炎。"),
            "headache_with_neuro_deficit_or_vision_loss": ("emergency_120", "头痛伴单侧无力、言语不清、复视或突发视力丧失，立即呼救120。"),
            "pregnancy_postpartum_severe_headache": ("immediate_er", "孕期或产后1年内新发持续加重头痛（尤伴视物模糊/上腹痛），立即产科急诊排子痫前期。"),
        },
        ["紧张型头痛（工作高压/颈肩疲劳/缺觉）", "偏头痛（既往相似模式、搏动性、畏光恶心）", "急性病毒感染或鼻窦相关继发头痛"],
        ["蛛网膜下腔出血", "细菌性脑膜炎/脑炎", "卒中或颅内静脉窦血栓", "急性闭角型青光眼（伴剧烈眼痛视糊）", "巨细胞动脉炎（50岁以上新发颞部头痛/咀嚼痛/视力变化）", "子痫前期/子痫", "可逆性脑血管收缩综合征（RCVS，伪麻黄碱相关）"],
        ["伪麻黄碱/麻黄诱发 RCVS 或血压骤升", "硝酸酯类（硝酸甘油）扩血管头痛", "频繁使用止痛药/含咖啡因复方致药物过度使用性头痛"],
        [
            _q("HA1", "onset_speed_and_pattern", "头痛是瞬间达到最剧烈，还是逐渐加重？和您以前犯过的头痛完全一样还是全新形态？", "瞬间剧痛或全新剧烈形态直接升级急诊，不按旧偏头痛处理。"),
            _q("HA2", "red_flag_associates", "是否伴发热颈僵、视力变化/眼痛、肢体麻木无力、说话含糊或近期头部外伤？", "有神经/眼部/感染红旗立即急诊。"),
            _q("HA3", "pregnancy_age_and_analgesic_freq", "是否处于孕期/产后，或近月频繁吃止痛药/新用了含伪麻黄碱感冒药？", "孕产期头痛需急诊量血压排子痫前期；高频止痛药提示反跳性头痛。"),
        ],
        ["蛛网膜下腔出血", "脑膜炎", "颅内占位或静脉窦血栓", "急性青光眼", "巨细胞动脉炎"],
        ["无红旗典型原发头痛不常规要求急诊CT；但50岁以上新发头痛伴颞部压痛须尽快查ESR/CRP并评估专科。"],
        dict(
            low_risk="与既往良性紧张型/偏头痛一致、无红旗且能自护者可休息补液并在核清药盒安全后讨论对症。",
            clinic="新发持续加重、50岁以上初发、频繁影响工作或疑药物过度使用性头痛者，预约神经内科面诊。",
            urgent="雷击样剧痛、发热颈僵、神经缺损、突发眼痛视糊或孕产期严重头痛立即急诊/120。",
        ),
        ["疼痛性质突然改变或进行性加重", "出现呕吐、视物模糊、发热或肢体异常", "常规措施48小时不缓解"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "dizziness_vertigo": _cc(
        "dizziness_vertigo", "眩晕与头晕",
        ["EV_DX_NHS_VERTIGO", "EV_DX_NEURO_REFERRAL"],
        ["neurology", "ent", "cardiopulmonary"],
        {
            "acute_persistent_vertigo_with_ataxia_or_neuro": ("emergency_120", "突发持续眩晕伴站立行走不稳、言语不清、复视、面麻或单侧无力，立即呼救120排后循环卒中。"),
            "dizziness_with_syncope_chest_pain_or_melena": ("emergency_120", "头晕眼前发黑伴晕厥、胸痛、心悸或黑便，立即急诊/120。"),
        },
        ["良性阵发性位置性眩晕（耳石症：翻身/抬头诱发数秒至1分钟）", "体位性低血压/脱水/疲劳相关头昏", "前庭神经炎（须先在医院排除中枢卒中）"],
        ["后循环卒中/小脑脑干梗死或出血（可仅表现为突发持续眩晕和步态不稳）", "心律失常或急性失血（如隐匿消化道出血）", "低血糖", "突发性耳聋伴眩晕（时间敏感耳鼻喉急诊）"],
        ["降压药（氨氯地平/氯沙坦/β阻滞剂）加量致体位性低血压", "镇静抗组胺药/唑吡坦/加巴喷丁致头晕共济失调", "降糖药致低血糖", "氨基糖苷类等耳毒性药"],
        [
            _q("DZ1", "continuous_vs_positional_trigger", "静止不动时是否仍在持续旋转，还是只在翻身、躺下、抬头瞬间诱发几十秒后停？", "突发持续性眩晕必须高度警惕中枢卒中，严禁远程按耳石症自做复位。"),
            _q("DZ2", "neuro_gait_or_hearing_loss", "能否稳稳站立行走？是否伴口齿不清、复视、单侧无力或单耳突发听力下降？", "步态不稳或神经缺损立即120；伴突发听力下降须立即耳鼻喉急诊。"),
            _q("DZ3", "posture_meds_bleeding", "是否只在猛站起时发黑，近期有无加用降压药/镇静药、少饮水或黑便？", "提示体位性低血压、药物副作用或失血线索，先防跌倒与禁驾车。"),
        ],
        ["后循环卒中/小脑梗死", "恶性心律失常", "隐匿失血", "突发性感音神经性耳聋"],
        ["远程严禁自测眼动（HINTS）或自行诱发体位试验以排除卒中；早期CT对后循环梗死敏感性有限，需急诊神经评估。"],
        dict(
            low_risk="仅短暂轻度头昏、无红旗且站立稳者先坐卧防跌倒、暂停驾驶与登高并补水观察，未明确前不自行耳石复位。",
            clinic="反复位置性眩晕或体位性头晕伴用药调整需求者，预约耳鼻喉或神经内科/全科评估。",
            urgent="突发持续眩晕、行走不稳、神经缺损、晕厥或伴突发听力下降立即急诊/120。",
        ),
        ["新发站立不稳、剧烈呕吐、说话不清或视物成双", "头晕持续不减或反复发黑晕倒", "切勿在头晕未清时驾驶"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "fever": _cc(
        "fever", "发热",
        ["EV_DX_FEVER_UNDER5", "EV_DX_SEPSIS_ADULT", "EV_DX_NHS_FEVER_ADULT"],
        ["infectious", "obgyn_pediatrics", "geriatrics"],
        {
            "infant_under_3m_fever_38": ("immediate_er", "未满3个月婴儿体温>=38°C或疑似发热，立即儿科急诊，不等退热观察。"),
            "chemo_or_neutropenia_fever_38": ("immediate_er", "化疗或粒缺期间发热>=38°C或寒战明显不适，立即联系肿瘤急症团队或急诊，勿先服退热药等待。"),
            "sepsis_or_meningitis_red_flags": ("emergency_120", "发热伴意识模糊、难唤醒、呼吸急促、皮肤花斑、颈僵、少尿或压不褪色瘀点，立即呼救120。"),
        },
        ["普通急性上呼吸道病毒感染（流感/普通感冒等）", "急性胃肠炎", "单纯下尿路感染（低热或无热，高热腰痛需防肾盂肾炎）"],
        ["脓毒症/血流感染", "细菌性脑膜炎", "重症肺炎", "粒细胞缺乏伴发热（肿瘤化疗）", "急性肾盂肾炎或胆道感染", "药物热/血清素综合征/恶性高热"],
        ["血清素能药物合用（SSRI+右美沙芬/曲马多/圣约翰草）致血清素综合征高热", "抗菌药/抗癫痫药致药物热或 DRESS", "免疫抑制剂掩盖早期发热"],
        [
            _q("FE1", "age_chemo_pregnancy_and_mental_status", "患者多大年龄？是否在化疗/用免疫抑制剂或孕期？目前精神意识、呼吸和排尿是否正常？", "未满3月婴儿、化疗期、或任一脓毒症/意识警讯直接触发立即急诊。"),
            _q("FE2", "localizing_symptoms", "除了发热，最明显的定位症状是咳嗽气促、腰痛尿痛、腹痛黄疸、咽痛还是皮疹？", "定位症状决定是否需线下查体、尿检、胸片或病原检测。"),
            _q("FE3", "duration_temp_and_meds", "发烧几天了、最高多少度？已吃过哪些退热药或复方感冒药（含剂量时间）？", "持续>3天或高热不退需面诊；提前核清对乙酰氨基酚/布洛芬防止叠加过量。"),
        ],
        ["脓毒症", "细菌性脑膜炎", "深部感染灶（肺炎/肾盂肾炎/胆管炎）", "中性粒细胞减少性发热"],
        ["发热首日血常规/CRP正常不能完全排除早期细菌感染；流感抗原/核酸在起病48小时内对高危人群抗病毒决策最具时间窗价值。"],
        dict(
            low_risk="健康成人短程低中度发热、精神饮食排尿正常、无红旗时可补液休息，核清药物单方后对症退热并观察。",
            clinic="发热持续超3天、退而复升、伴耳痛/腰痛尿痛/脓痰或慢病高危人群，安排当天或次日门诊评估。",
            urgent="未满3月婴儿、化疗/免疫抑制发热、意识/呼吸/循环警讯或压不褪色皮疹立即急诊/120。",
        ),
        ["体温持续不降超过72小时或精神萎靡", "新发呼吸急促、胸痛、剧烈头痛、颈僵或排尿明显减少", "婴幼儿拒奶或难唤醒"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "cough": _cc(
        "cough", "咳嗽",
        ["EV_DX_NHS_COUGH", "EV_DX_NHS_DYSPNEA"],
        ["cardiopulmonary", "infectious", "ent", "gastroenterology"],
        {
            "cough_with_severe_dyspnea_or_cyanosis": ("emergency_120", "咳嗽伴明显呼吸困难、喘憋、发绀或不能平卧，立即呼救120/急诊。"),
            "hemoptysis_or_chest_pain": ("immediate_er", "咳血（尤其量多或伴胸痛气促/单腿肿），立即急诊评估。"),
        },
        ["急性病毒性上呼吸道感染或急性支气管炎", "感染后咳嗽高反应", "上气道咳嗽综合征（鼻后滴漏/过敏性鼻炎）", "咳嗽变异性哮喘或胃食管反流"],
        ["肺炎（尤老年人可仅表现为精神差、呼吸快而无高热）", "肺栓塞", "心力衰竭（粉红色泡沫痰/夜间平卧咳）", "肺结核或肺部肿瘤（持续>3周、咯血、盗汗消瘦）"],
        ["ACEI 类降压药（赖诺普利/雷米普利/培哚普利等）致慢性干咳（注意与血管性水肿区分）"],
        [
            _q("CO1", "red_flags_and_duration", "咳嗽多久了？有没有气促、胸痛、咳血、高热持续不退或明显消瘦？", "气促/咳血/胸痛直接急诊；超过3周须线下胸片等检查。"),
            _q("CO2", "acei_and_asthma_reflux", "是否正在吃“普利”类降压药，或伴夜间喘鸣、鼻痒流涕、餐后反酸？", "识别药物性干咳（交医生评估换药，不自停）或哮喘/鼻炎/反流方向。"),
            _q("CO3", "otc_cough_meds_taken", "是否已用含右美沙芬/扑尔敏/可待因的复方止咳药，且正在用抗抑郁药或需要开车？", "排查血清素综合征风险、重复用药和驾驶镇静冲突。"),
        ],
        ["肺炎", "肺结核", "肺部占位", "肺栓塞", "心源性肺水肿"],
        ["单纯急性咳嗽无红旗且<3周不常规急诊CT；咳嗽>=3周或高危人群咯血/消瘦应线下行胸部影像评估。"],
        dict(
            low_risk="健康成人急性轻度咳嗽<2–3周、无红旗、精神呼吸正常者，可温饮保湿、避烟雾并按安全门禁审慎讨论对症。",
            clinic="咳嗽超3周、高热不退、夜间喘鸣反复、或疑普利类药物干咳者，预约呼吸/全科门诊。",
            urgent="呼吸困难、咳血、胸痛、发绀或高龄伴精神/呼吸明显变差立即急诊。",
        ),
        ["咳嗽超过3周未愈", "新发发热、气短、胸痛或痰中带血", "夜间憋醒或明显喘鸣"],
        age_sensitive=True, pregnancy_sensitive=False,
    ),
    "sore_throat": _cc(
        "sore_throat", "咽痛",
        ["EV_DX_NHS_SORE_THROAT"],
        ["ent", "infectious"],
        {
            "drooling_stridor_or_cant_swallow": ("emergency_120", "咽痛伴流口水、吞咽极难、声音含糊、呼吸费力或吸气喘鸣，高度警惕急性会厌炎/气道梗阻，立即呼救120。"),
            "trismus_or_unilateral_neck_swelling": ("immediate_er", "张口困难、一侧扁桃体剧肿或颈部明显红肿疼痛，立即耳鼻喉急诊排扁桃体周脓肿。"),
        },
        ["急性病毒性咽炎/普通感冒（常伴流涕咳嗽声嘶）", "A组链球菌性咽炎（需结合年龄与病原检测）", "用嗓过度、空气干燥或反流性咽炎"],
        ["急性会厌炎（可迅速窒息）", "扁桃体周脓肿/咽旁间隙感染", "传染性单核细胞增多症（忌误用阿莫西林致皮疹，注意脾肿大）", "粒细胞缺乏性咽峡炎（化疗或抗甲状腺药甲巯咪唑等使用中！）"],
        ["甲巯咪唑/丙硫氧嘧啶、氯氮平、卡马西平或化疗药致粒细胞缺乏伴发热咽痛（急查血常规！）"],
        [
            _q("ST1", "airway_and_swallowing", "现在能否顺利吞咽口水和喝水？有没有呼吸费力、声音发闷或张口受限？", "吞咽困难/流涎/喘鸣/张口受限立即急诊或120，不等观察。"),
            _q("ST2", "high_risk_meds_neutropenia", "是否正在吃抗甲状腺药、免疫抑制剂、化疗药或氯氮平？", "服上述高危药出现咽痛发热须立即急查血常规排粒缺，不能当普通感冒。"),
            _q("ST3", "viral_vs_strep_features", "有没有同时流涕、咳嗽，还是纯高热剧烈咽痛伴颈前淋巴结肿痛？", "伴明显鼻涕咳嗽多倾向病毒感染，不凭主观自行买抗菌药；拟用抗菌药需先线下评估/检测。"),
        ],
        ["急性会厌炎", "扁桃体周脓肿", "粒细胞缺乏症", "A组链球菌感染（未测前）"],
        ["不可凭咽部发红或白点肉眼自行启用抗菌药；怀疑链球菌咽炎须行快速抗原检测或咽拭子培养。"],
        dict(
            low_risk="能正常进水呼吸、无高危用药且伴典型感冒症状者，可温盐水漱口、补水休息，核清成分后短期止痛。",
            clinic="高热剧痛、单侧咽痛加重、超过5–7天不缓解或疑链球菌感染者，预约全科/耳鼻喉评估检测。",
            urgent="吞不下口水、呼吸费力、张口困难或用粒缺高危药伴发热咽痛立即急诊/120。",
        ),
        ["吞咽或呼吸变费力、声音迅速含糊", "高热持续或单侧剧痛加重", "咽痛超过1周无改善或反复"],
        age_sensitive=True, pregnancy_sensitive=False,
    ),
    "abdominal_pain": _cc(
        "abdominal_pain", "腹痛",
        ["EV_DX_NHS_ABDO_PAIN"],
        ["gastroenterology", "obgyn_pediatrics", "cardiopulmonary"],
        {
            "severe_sudden_or_rigid_abdomen": ("emergency_120", "突发剧烈腹痛、腹部发硬拒按或伴晕厥冷汗，立即呼救120/急诊。"),
            "possible_pregnancy_lower_abdo_pain_bleeding": ("immediate_er", "可能怀孕且下腹痛伴异常出血或肩尖痛，立即妇产急诊排异位妊娠，不因先前试纸阴性拖延。"),
            "abdo_pain_with_hematemesis_melena_jaundice": ("immediate_er", "腹痛伴呕血、黑便、高热寒战或眼白发黄，立即急诊评估。"),
            "sglt2_abdo_pain_vomiting": ("immediate_er", "正在或近期用格列净类药出现腹痛伴呕吐/嗜睡/深快呼吸，即使血糖不高亦立即急诊排酮症酸中毒。"),
        },
        ["急性胃肠炎/饮食不当", "功能性消化不良或肠易激综合征", "胃食管反流/胃炎", "单纯便秘或痛经（须排除急腹症）"],
        ["异位妊娠破裂", "急性阑尾炎（脐周转右下腹痛）", "消化道穿孔或急性肠梗阻", "急性胆囊炎/胆管炎/胰腺炎", "腹主动脉瘤破裂（老年突发腹背痛休克）", "下壁心梗表现为上腹痛", "糖尿病/格列净相关酮症酸中毒", "卵巢扭转/睾丸扭转"],
        ["NSAID（布洛芬/双氯芬酸/阿司匹林）致消化性溃疡/出血", "SGLT2 抑制剂致正常血糖 DKA", "二甲双胍/抗菌药致胃肠反应"],
        [
            _q("AP1", "location_migration_and_severity", "具体疼在腹部哪个位置（上腹、右上腹、右下腹还是下腹）？是一阵阵隐痛还是持续剧痛拒按？", "突发剧痛、腹肌紧张或转移性右下腹痛需急诊外科查体。"),
            _q("AP2", "pregnancy_and_danger_associates", "是否有怀孕可能（育龄女性）？有无呕血黑便、高热黄疸、持续呕吐或头晕发黑？", "可能妊娠伴下腹痛出血、消化道出血或高热黄疸立即急诊。"),
            _q("AP3", "meds_sglt2_nsaid_and_bowel", "近期是否用过格列净类降糖药或布洛芬等止痛药？排便排气和排尿是否正常？", "格列净伴腹痛呕吐直接急诊排DKA；停止排气排便伴剧呕提示肠梗阻。"),
        ],
        ["急腹症（阑尾炎/穿孔/肠梗阻/胰腺炎）", "异位妊娠或附件扭转", "消化道出血", "下壁心肌梗死"],
        ["早孕试纸极早期阴性不能排除异位妊娠；腹痛未明病因前忌随意用强效止痛药掩盖病情，需线下触诊和必要超声/抽血。"],
        dict(
            low_risk="仅轻度阵发隐痛、无任何红旗、进水排便排气正常且非高危人群者，清淡补液观察，不盲目吃 NSAID 止痛。",
            clinic="反复上腹痛、右上腹餐后痛、持续超过24–48小时未缓解或伴体重下降者，预约消化/全科面诊。",
            urgent="剧烈腹痛、腹硬拒按、可能孕期下腹痛出血、呕血黑便、黄疸高热或格列净伴呕吐立即急诊/120。",
        ),
        ["腹痛加重或向右下腹集中", "出现持续呕吐无法进水、发热、黑便或发黄", "24小时内无缓解"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "nausea_vomiting": _cc(
        "nausea_vomiting", "恶心与呕吐",
        ["EV_DX_NHS_DIARRHOEA_VOMIT"],
        ["gastroenterology", "neurology", "endocrine", "obgyn_pediatrics"],
        {
            "hematemesis_or_coffee_ground": ("emergency_120", "呕血或咖啡渣样呕吐物、或伴晕厥冷汗，立即呼救120/急诊。"),
            "severe_dehydration_or_cant_keep_fluids": ("immediate_er", "持续剧烈呕吐完全无法喝水、明显少尿、站起发黑或意识变差，立即急诊补液。"),
            "vomiting_with_severe_headache_or_chest_abdo_pain": ("immediate_er", "呕吐伴剧烈头痛颈僵、胸痛、剧烈腹痛或停止排气排便，立即急诊。"),
            "sglt2_or_diabetes_vomiting_dka": ("immediate_er", "糖尿病或用格列净类药期间出现呕吐伴腹痛、嗜睡或呼吸深快，立即急诊排酮症酸中毒。"),
        },
        ["急性病毒性胃肠炎", "食物不耐受或轻度胃炎", "早孕反应（需核妊娠且排除妊娠剧吐脱水）", "晕动或偏头痛伴随恶心"],
        ["上消化道出血", "肠梗阻或急腹症", "糖尿病酮症酸中毒（含正常血糖DKA）", "颅内压增高/脑膜炎/后循环卒中", "急性心肌梗死", "急性药物中毒或肝损伤"],
        ["抗菌药/铁剂/二甲双胍/GLP-1 受体激动剂", "地高辛/锂盐/氨茶碱中毒（需急查血药浓度！）", "NSAID 胃黏膜刺激", "化疗相关恶心呕吐"],
        [
            _q("NV1", "vomit_content_and_hydration", "呕吐物里有没有血丝/咖啡色？能不能少量多次喝进水，最近8小时排尿正常吗？", "呕血、重度脱水无法进水直接急诊。"),
            _q("NV2", "red_flag_associates_and_diabetes", "是否伴剧烈头痛/眩晕、剧烈腹痛、胸痛、发黄，或本人有糖尿病/在用格列净类药？", "识别颅内、心肺、急腹症及 DKA 急症。"),
            _q("NV3", "pregnancy_and_narrow_index_meds", "有无妊娠可能，或正在用地高辛、锂盐、化疗药或新近服过大量药物/草药？", "识别窄治疗窗药物中毒、孕期剧吐或肝损风险。"),
        ],
        ["上消化道出血", "肠梗阻", "酮症酸中毒", "中枢神经病变", "窄治疗窗药物中毒"],
        ["无红旗急性自限性呕吐无需急诊胃镜；但伴黄疸、高热或用窄治疗窗药物者须尽快抽血查电解质、肝肾功或血药浓度。"],
        dict(
            low_risk="无红旗且能小口多次补液（口服补液盐）者，暂停油腻刺激食物观察；轻度已评估恶心可辅以低风险内关轻柔按揉。",
            clinic="持续超过24–48小时、反复餐后呕吐或孕期进食困难者，尽快门诊评估补液与病因。",
            urgent="呕血、重度脱水少尿、伴剧烈头痛/胸腹痛/黄疸或糖尿病DKA警讯立即急诊/120。",
        ),
        ["连续多次呕吐无法补液", "口干无尿、站立发黑或精神变差", "呕吐物带血或出现剧烈腹痛/头痛"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "diarrhea": _cc(
        "diarrhea", "腹泻",
        ["EV_DX_NHS_DIARRHOEA_VOMIT", "EV_PHARM_LOPERAMIDE_NHS"],
        ["gastroenterology", "infectious"],
        {
            "bloody_diarrhea_high_fever": ("immediate_er", "血便/黏液脓血便伴高热或剧烈腹痛，立即急诊/发热门诊，严禁自行吃止泻药。"),
            "severe_dehydration_oliguria_syncope": ("immediate_er", "重度脱水（明显少尿、眼窝凹陷、站起发黑或婴幼儿精神萎靡哭无泪），立即急诊。"),
        },
        ["急性病毒性胃肠炎（诺如/轮状等）", "不洁饮食相关轻度细菌性胃肠炎", "食物不耐受（乳糖等）或肠易激综合征"],
        ["侵袭性细菌痢疾/出血性大肠杆菌感染", "艰难梭菌相关性腹泻（近期用过抗菌药！）", "炎症性肠病发作", "缺血性结肠炎（老年伴腹痛血便）", "甲亢或吸收不良（慢性腹泻）"],
        ["广谱抗菌药（阿莫西林/克林霉素/氟喹诺酮/头孢）诱发艰难梭菌腹泻", "二甲双胍、秋水仙碱、镁剂、奥利司他、部分泻药/减肥茶"],
        [
            _q("DI1", "blood_fever_and_hydration", "大便里有没有血或脓液？是否高热，目前能不能喝进水、小便量还正常吗？", "血便高热禁用洛哌丁胺等止泻药并需尽快就医；重度脱水立即急诊。"),
            _q("DI2", "recent_antibiotics_or_travel", "近1–2个月内是否用过抗菌药，或近期有无外出就餐/生冷食物史？", "近期用抗菌药后重度水样泻高度警惕艰难梭菌感染，需专门粪便检测。"),
            _q("DI3", "duration_and_vulnerable_group", "腹泻持续几天了？是否为婴幼儿、高龄老人、孕妇或免疫抑制/肾病患者？", "脆弱人群脱水耐受低，且腹泻超2周需按慢性腹泻排查。"),
        ],
        ["艰难梭菌感染", "侵袭性肠道病原体", "炎症性肠病", "重度电解质紊乱（低钾/急性肾损伤）"],
        ["普通急性水样泻<3天无红旗不常规用抗菌药；伴血便、高热、近期用抗菌药或免疫抑制者须送粪便常规/培养或艰难梭菌毒素检测。"],
        dict(
            low_risk="健康成人急性水样泻、无血便高热且能饮水者，以口服补液盐（ORS）防脱水为主；核清红旗排除后方可审慎讨论短期对症。",
            clinic="腹泻持续>3–5天、近期用抗菌药后腹泻、老年人/慢病者脱水风险高，尽快门诊查粪便与电解质。",
            urgent="血便高热、重度脱水少尿、剧烈腹痛或婴幼儿精神差立即急诊。",
        ),
        ["出现血便、高热或剧烈腹痛", "补液跟不上、明显头晕口渴无尿", "腹泻超过3天未好转"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "constipation": _cc(
        "constipation", "便秘",
        ["EV_DX_NHS_CONSTIPATION"],
        ["gastroenterology", "endocrine", "geriatrics"],
        {
            "bowel_obstruction_signs": ("immediate_er", "停止排便排气伴腹部剧痛、明显腹胀或持续呕吐，立即急诊排肠梗阻。"),
            "cauda_equina_or_acute_bleeding": ("emergency_120", "便秘/排便困难伴新发会阴麻木、排尿困难或双腿无力，或伴大量便血晕厥，立即急诊/120。"),
        },
        ["膳食纤维与饮水不足、久坐、差旅或作息打乱", "功能性便秘或出口梗阻型便秘", "排便习惯抑制（高强度工作憋便）"],
        ["机械性肠梗阻", "结直肠肿瘤（50岁以上新发排便习惯改变、便血、贫血、消瘦）", "甲状腺功能减退或高钙血症", "马尾综合征"],
        ["阿片类镇痛药（曲马多等）", "第一代抗组胺药/抗胆碱能药", "钙通道阻滞剂（地尔硫䓬/维拉帕米）", "铁剂、钙剂、铝剂抗酸药、部分抗抑郁药"],
        [
            _q("CN1", "obstruction_and_alarm_signs", "有没有同时停止排气、剧烈腹痛呕吐、便血黑便、不明原因消瘦或贫血？", "有梗阻征象立即急诊；有便血消瘦等警讯需尽快消化科评估肠镜。"),
            _q("CN2", "onset_duration_and_age", "是长期老毛病还是近期突然改变？是否50岁以上首次出现明显排便改变？", "中老年新发排便习惯改变不能简单买泻药了事。"),
            _q("CN3", "constipating_meds_and_laxatives", "近期是否新用了阿片类/铁剂/抗组胺药，或长期依赖刺激性通便茶（番泻叶/大黄等）？", "识别药物性便秘与滥用刺激性通便茶风险。"),
        ],
        ["肠梗阻", "结直肠器质性病变", "甲减/高钙等代谢病因"],
        ["无警讯的年轻功能性便秘不常规急查肠镜；50岁以上新发或伴便血、缺铁性贫血、体重下降须消化科评估肠镜及血常规/甲功。"],
        dict(
            low_risk="无警讯的轻度短期便秘先调饮水（无限液医嘱时）、膳食纤维、规律如厕与适度步行，避免盲目喝成分不明“排毒减肥茶”。",
            clinic="持续数周不缓解、中老年新发改变、伴便血/贫血/消瘦或疑药物所致者，预约消化科/全科面诊。",
            urgent="停止排气伴剧烈腹痛腹胀呕吐，或伴会阴麻木/排尿障碍立即急诊。",
        ),
        ["出现剧烈腹痛、呕吐或停止排气", "发现便血、黑便或体重明显下降", "温和调整2周仍无改善"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "back_pain": _cc(
        "back_pain", "腰背痛",
        ["EV_DX_NHS_BACK_PAIN"],
        ["neurology", "geriatrics", "gastroenterology"],
        {
            "cauda_equina_red_flags": ("emergency_120", "腰背痛伴新发会阴/鞍区麻木、排尿困难或大小便失禁、双腿无力或步态不稳，立即急诊排马尾综合征。"),
            "tearing_back_pain_or_shock": ("emergency_120", "突发剧烈撕裂样背痛或伴冷汗头晕发黑，立即呼救120排主动脉夹层/腹主动脉瘤。"),
            "back_pain_with_fever_rigors": ("immediate_er", "腰背痛伴发热寒战（尤静脉用药/免疫抑制/近期感染史），立即急诊排脊柱硬膜外脓肿或肾盂肾炎。"),
        },
        ["非特异性机械性腰背肌劳损（久坐、姿势不良、负重）", "腰椎间盘突出相关坐骨神经痛（无马尾/进行性肌力丧失）", "骨关节退行性变"],
        ["马尾综合征", "主动脉夹层/腹主动脉瘤破裂", "化脓性脊柱炎/硬膜外脓肿", "脊柱转移瘤或病理性骨折（肿瘤史、夜间静息痛、骨质疏松/长期用激素）", "急性肾盂肾炎或泌尿结石（单侧腰肋叩痛/血尿）"],
        ["长期全身糖皮质激素致骨质疏松性椎体压缩骨折", "抗凝药使用中突发严重背痛伴下肢麻木警惕椎管内血肿"],
        [
            _q("BP1", "cauda_equina_screen", "有没有新出现的会阴部麻木、解不出小便/漏尿失禁，或双腿/单腿明显没力气抬不起脚？", "任一马尾/进行性运动缺损立即急诊，禁做拉伸或推拿。"),
            _q("BP2", "fever_cancer_trauma_vascular", "有没有伴发热寒战、肿瘤病史、近期摔伤、长期吃激素，或痛得像撕裂一样？", "区分感染、病理骨折、主动脉急症，改变影像与急诊指征。"),
            _q("BP3", "renal_vs_mechanical", "痛在脊柱正中/臀腿放射，还是一侧腰部绞痛伴发热、尿痛或血尿？", "一侧腰腹绞痛伴尿路症状需转向泌尿结石/肾盂肾炎评估。"),
        ],
        ["马尾受压", "椎体骨折/脊柱肿瘤/感染", "主动脉急症", "泌尿系上尿路病变"],
        ["无红旗急性非特异性腰痛前4–6周不常规推荐急查腰椎MRI；但有马尾、肿瘤、感染或明显外伤红旗须及时影像评估。"],
        dict(
            low_risk="无任何红旗的轻度久坐劳损可保持日常温和活动（避免长期绝对卧床）、调整坐姿并短时热敷；勿找非专业人士强力扳腰。",
            clinic="伴下肢放射痛持续超4–6周、夜间痛明显或高龄/骨质疏松新发背痛，预约骨科/康复/全科评估。",
            urgent="会阴麻木、大小便异常、下肢无力、发热寒战或突发撕裂样剧痛立即急诊/120。",
        ),
        ["新发下肢无力、麻木加重或大小便异常", "出现发热或夜间痛醒加重", "2–4周无缓解或影响基本行走"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "joint_pain": _cc(
        "joint_pain", "关节痛",
        ["EV_DX_NHS_JOINT_PAIN"],
        ["infectious", "geriatrics"],
        {
            "hot_swollen_single_joint_or_fever": ("immediate_er", "突发单个关节明显红肿热痛、拒绝活动或伴发热寒战，立即急诊排化脓性关节炎（无发热也不能排除，既往痛风史也不能排除）。"),
            "trauma_deformity_or_cant_bear_weight": ("immediate_er", "外伤后关节明显畸形、无法承重或伴肢体发凉麻木，立即骨科急诊。"),
        },
        ["骨关节炎（活动痛、晨僵通常<30分钟）", "痛风性关节炎（既往发作不能排除本次感染）", "软组织劳损/滑囊炎/肌腱炎", "类风湿等炎症性关节炎（多关节对称、晨僵常>30–60分钟）"],
        ["化脓性关节炎（数小时可毁损软骨并致脓毒症）", "急性假性痛风", "系统性自身免疫病或反应性关节炎", "骨肿瘤或深静脉血栓（膝后/小腿误作关节痛）"],
        ["利尿剂/小剂量阿司匹林/吡嗪酰胺诱发高尿酸痛风", "氟喹诺酮（左氧氟沙星/环丙沙星）致跟腱炎/肌腱断裂", "他汀类致肌痛（易与关节周围痛混淆）"],
        [
            _q("JP1", "single_hot_swollen_and_fever", "是单个关节突然红肿发烫痛到不敢动，还是多个关节隐痛？有没有发热或近期皮肤破口/感染？", "急性单关节红肿热痛立即当天急诊排感染性关节炎，绝不默认旧痛风自吃药。"),
            _q("JP2", "morning_stiffness_and_pattern", "晨起关节发僵大概持续几分钟还是超过半小时？活动后减轻还是越走越痛？", "帮助区分骨关节炎（活动加重、晨僵短）与炎性关节炎（晨僵长、对称小关节）。"),
            _q("JP3", "trauma_or_drug_triggers", "近期有没有扭伤、练功加量、或用过左氧氟沙星/环丙沙星、利尿剂或他汀？", "练功新发关节痛须暂停加量；氟喹诺酮致跟腱痛须立即联系医生停换并制动。"),
        ],
        ["化脓性关节炎（需关节腔穿刺液检查）", "隐匿骨折/韧带撕裂", "系统性风湿病"],
        ["单靠血尿酸正常不能排除急性痛风，血尿酸高也不能排除化脓性关节炎；怀疑化脓性关节炎须在用抗菌药前由医院穿刺评估。"],
        dict(
            low_risk="无红肿热、无外伤畸形及红旗的轻度劳损/慢性退变不适，先减负休息、暂停引起疼痛的锻炼并预约门诊。",
            clinic="多关节对称肿痛、晨僵久、反复疑似痛风发作或持续>2周影响功能，预约风湿免疫/骨科评估。",
            urgent="突发单关节红肿热痛拒动、伴发热、或外伤后畸形不能承重立即急诊。",
        ),
        ["关节红肿热痛迅速加重或伴发热", "无法负重或关节活动明显受限", "休息后不缓解或波及更多关节"],
        age_sensitive=True, pregnancy_sensitive=False,
    ),
    "fatigue": _cc(
        "fatigue", "乏力",
        ["EV_DX_NHS_FATIGUE"],
        ["endocrine", "cardiopulmonary", "mental_health", "geriatrics"],
        {
            "fatigue_with_syncope_dyspnea_bleeding": ("immediate_er", "极度乏力伴呼吸困难、胸痛、晕厥发黑、黑便或明显黄疸，立即急诊。"),
            "chemo_sudden_extreme_fatigue": ("immediate_er", "化疗期间突然出现极度乏力或寒战，即使无高热也立即联系肿瘤急症团队或急诊。"),
        },
        ["睡眠不足、倒班/高强度工作过劳与恢复不足", "病毒感染恢复期乏力", "情绪耗竭、焦虑或抑郁相关精力下降"],
        ["缺铁性贫血或消化道隐匿失血", "甲状腺功能减退", "未诊断糖尿病或糖尿病急症", "阻塞性睡眠呼吸暂停（伴驾驶困倦风险！）", "心力衰竭/慢性肾病/肝损伤（含草药如何首乌）", "恶性肿瘤或慢性感染"],
        ["β受体阻滞剂（美托洛尔/比索洛尔）", "第一代/部分二代抗组胺药、加巴喷丁、唑吡坦残留", "他汀类或利尿剂致电解质异常", "长期饮酒或含镇静成分复方感冒药"],
        [
            _q("FA1", "sleepiness_weakness_or_dyspnea", "这种“累”主要是白天打瞌睡、肌肉真没力气，还是稍微走动就心慌气短？", "区分嗜睡（查睡眠呼吸暂停/药源镇静）、真性肌无力（神经/电解质）与活动气短（贫血/心肺）。"),
            _q("FA2", "systemic_clues", "是否伴怕冷便秘、口渴多尿、月经过多/面色苍白、不明消瘦、尿黄眼黄或打鼾憋醒？", "决定全科门诊首选检查组合（血常规/铁蛋白、甲功、血糖、肝肾功或睡眠评估）。"),
            _q("FA3", "duration_meds_mood", "持续几周了？近期有无换药（降压/感冒/安眠/草药）或明显情绪低落、兴趣减退？", "排除药源性困倦与情绪障碍，避免仅按“虚”盲目进补。"),
        ],
        ["贫血与隐匿失血", "甲减/糖尿病", "慢性肝肾心肺疾病", "睡眠呼吸暂停", "抑郁症"],
        ["切勿仅凭乏力自行补铁或吃保健品；建议先在门诊经血常规、铁代谢、甲功、空腹血糖/HbA1c与肝肾功排查。"],
        dict(
            low_risk="短程明确熬夜/倒班诱因、无红旗且休息后可改善者，先执行睡眠保护与减负微调，并在高危驾驶前自查困倦。",
            clinic="不明原因乏力持续超过2–4周、休息不能缓解或伴系统线索者，预约全科/内科行基础实验室筛查。",
            urgent="突发极度虚弱伴胸痛气短、晕厥、黑便、黄疸或化疗期骤然恶化立即急诊。",
        ),
        ["持续超2–4周或进行性加重", "出现气短、晕厥、黑便、尿黄或体重骤降", "白天出现不可控打盹影响驾驶安全"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "sleep_problem": _cc(
        "sleep_problem", "睡眠问题",
        ["EV_DX_NHS_INSOMNIA", "EV_PHARM_ZOLPIDEM_NEXTDAY"],
        ["mental_health", "cardiopulmonary", "neurology"],
        {
            "drowsy_driving_or_microsleep": ("immediate_er", "若此刻正极度困倦或即将驾驶/操机，立即暂停驾驶并改用替代交通；伴呼吸困难/胸痛/严重自伤念头立即急诊求助。"),
            "orthopnea_paroxysmal_nocturnal_dyspnea": ("immediate_er", "夜间平躺憋醒必须坐起喘气，立即评估心肺急症（心衰等），勿当普通失眠吃安眠药。"),
        },
        ["工作压力/睡前电子屏幕与高强度用脑致急性失眠", "倒班、差旅时差或作息不规律致昼夜节律紊乱", "咖啡因/晚间伪麻黄碱/饮酒干扰睡眠结构"],
        ["阻塞性睡眠呼吸暂停（响亮打鼾、目击呼吸暂停、晨起头痛、白天极度困倦）", "心衰夜间阵发性呼吸困难", "抑郁/焦虑障碍或双相情感障碍躁狂期", "不宁腿综合征（可伴缺铁）", "甲亢"],
        ["伪麻黄碱/麻黄/含咖啡因复方感冒药", "糖皮质激素、部分 SSRI、茶碱", "孟鲁司特（黑框警示梦魇/激越）", "唑吡坦/苯海拉明/多西拉敏致次晨残留困倦"],
        [
            _q("SL1", "sleep_pattern_and_apnea_screen", "主要是入睡难、半夜易醒还是醒来不解乏？同住者是否见过打鼾中途憋气，或夜间因憋喘惊醒？", "夜间憋喘需排心肺问题；打鼾呼吸暂停需评估睡眠监测且忌盲用镇静药。"),
            _q("SL2", "daytime_driving_and_meds", "白天是否影响专注或开车？目前是否喝晚间咖啡/茶，或用过感冒药、褪黑素、安眠药或孟鲁司特？", "识别驾驶安全风险与药物/刺激物干扰，避免叠用镇静剂。"),
            _q("SL3", "duration_shift_and_mood", "持续多久了（数天还是超3个月）？是否与倒班/加班绑定，或伴持续情绪低落/焦虑？", "慢性失眠首选认知行为疗法（CBT-I）及门诊评估，不自行加量处方助眠药。"),
        ],
        ["阻塞性睡眠呼吸暂停", "夜间心肺/呼吸疾病", "原发情绪障碍"],
        ["确诊睡眠呼吸暂停需多导睡眠监测（PSG）或合格居家睡眠监测；不能凭手环数据确诊或排除。"],
        dict(
            low_risk="短程压力/倒班相关且无红旗者，优先睡前收工过渡、避晚间咖啡因与固定唤醒锚点，不自行加量助眠药。",
            clinic="失眠持续超4周影响日间功能、疑睡眠呼吸暂停、不宁腿或伴明显焦虑抑郁，预约睡眠门诊/全科/精神心理科。",
            urgent="夜间憋醒喘不过气、出现自伤念头或服助眠药过量立即急诊/求助。",
        ),
        ["失眠持续超过4周或日间功能显著下降", "出现打鼾憋气或白天开车犯困", "服助眠药后出现次晨昏沉或梦游/异常行为"],
        age_sensitive=False, pregnancy_sensitive=True,
    ),
    "rash": _cc(
        "rash", "皮疹",
        ["EV_DX_NHS_RASH"],
        ["dermatology", "infectious", "ophthalmology"],
        {
            "anaphylaxis_rash_with_swelling_or_wheeze": ("emergency_120", "皮疹/风团伴口唇舌咽肿胀、喘鸣、气促或头晕发黑，立即停止接触可疑物并呼救120。"),
            "non_blanching_petechiae_with_fever": ("emergency_120", "发热伴压之不褪色瘀点/紫癜或精神萎靡，立即呼救120/急诊。"),
            "painful_blisters_mucosal_erosion_sjs": ("immediate_er", "新用药后出现疼痛性水疱、皮肤松解脱皮或口腔/眼/生殖器黏膜糜烂，高度警惕重症药疹（SJS/TEN），立即停疑药并急诊。"),
            "shingles_involving_eye": ("immediate_er", "单侧额头、鼻尖或眼周带状水疱伴眼红/眼痛，立即眼科急诊防角膜损伤。"),
        },
        ["急性荨麻疹（无气道/全身过敏征象）", "接触性皮炎或湿疹", "常见病毒疹或轻度真菌感染（体癣/足癣）", "轻度寻常痤疮或毛囊炎"],
        ["严重过敏反应（可无皮疹或先起风团）", "脑膜炎球菌败血症（压不褪色紫癜）", "重症药疹（SJS/TEN、DRESS 伴发热肝损）", "眼部带状疱疹", "坏死性软组织感染（剧痛超出皮肤红斑范围）"],
        ["抗菌药（青霉素/磺胺/头孢）、别嘌醇、卡马西平、NSAID、中药/中成药均可诱发药疹（部分具延迟潜伏期）"],
        [
            _q("RA1", "anaphylaxis_mucosa_blanch", "有没有伴呼吸费力、嘴唇咽喉肿、发热、口腔/眼部破溃起疱，或用透明玻璃杯按压不褪色？", "任一急症信号立即急诊/120，不等继续追问。"),
            _q("RA2", "new_drugs_or_contact", "最近4周内有没有新吃任何西药、中成药、草药保健品，或接触新护肤品/食物？", "延迟药疹（如别嘌醇/卡马西平）可在用药数周后发作，决定是否立即联系医生评估停药。"),
            _q("RA3", "distribution_pain_itch", "皮疹长在哪些部位（是否沿单侧神经带状分布或累及眼周）？主要是痒还是剧痛？", "单侧带状水疱在72小时内抗病毒获益最大，累及眼周立即眼科急诊。"),
        ],
        ["重症药疹早期", "血管炎/败血症瘀点", "感染性软组织深部病变", "皮肤恶性病变"],
        ["仅凭文字描述或低清照片无法确诊皮疹；带状疱疹抗病毒治疗通常在出疹72小时内尽早评估获益最大。"],
        dict(
            low_risk="局限轻度瘙痒、无全身/黏膜/过敏红旗者，避抓挠与可疑刺激物、温和保湿，核清安全后再讨论局部外用或抗组胺。",
            clinic="皮疹广泛扩散、疑药物过敏、单侧带状疱疹或持续>1–2周不愈，预约皮肤科/全科面诊。",
            urgent="伴气道/肿胀/晕厥、压不褪色瘀点发热、黏膜水疱脱皮或眼周带状疱疹立即急诊/120。",
        ),
        ["皮疹迅速蔓延或新发水疱、渗液、化脓", "出现发热、口眼破溃或呼吸不适", "局部红肿热痛迅速扩大"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "urinary_symptoms": _cc(
        "urinary_symptoms", "泌尿症状",
        ["EV_DX_NHS_UTI"],
        ["infectious", "obgyn_pediatrics", "endocrine"],
        {
            "fever_flank_pain_or_rigors": ("immediate_er", "尿痛尿频伴高热、寒战、一侧腰背痛或恶心呕吐，高度警惕急性肾盂肾炎/尿源性脓毒症，立即急诊。"),
            "acute_urinary_retention": ("immediate_er", "下腹胀痛完全排不出尿，立即急诊导尿减压。"),
            "pregnancy_or_pediatric_febrile_uti": ("immediate_er", "孕妇或儿童出现发热伴泌尿症状，立即当天急诊/专科评估。"),
        },
        ["成年非孕女性单纯性膀胱炎（尿频尿急尿痛、无热无腰痛）", "良性前列腺增生相关下尿路症状（中老年男性）", "饮水/咖啡因过多或焦虑相关暂时尿频"],
        ["急性肾盂肾炎与尿源性脓毒症", "泌尿系结石伴梗阻感染（需急诊解除梗阻）", "急性尿潴留或马尾综合征", "未诊断糖尿病（口渴多尿总量增多而非仅次数多）", "泌尿系肿瘤（无痛性肉眼血尿必须排查！）"],
        ["第一代抗组胺药/抗胆碱能药/伪麻黄碱诱发急性尿潴留（尤其前列腺增生男性）", "利尿剂/SGLT2 抑制剂致多尿及生殖泌尿感染", "环磷酰胺/抗凝药相关血尿"],
        [
            _q("UR1", "fever_flank_retention_hematuria", "有没有发热寒战、单侧腰背痛、呕吐、完全尿不出来，或肉眼可见鲜红血尿？", "发热腰痛或尿潴留立即急诊；无痛肉眼血尿必须尽快泌尿外科排查。"),
            _q("UR2", "sex_pregnancy_and_polyuria", "请问性别、是否可能怀孕？是每次尿很少但总想尿，还是全天总尿量明显增多伴口渴？", "孕妇/男性/儿童按复杂尿路感染面诊；全天多尿口渴需转向血糖/糖尿病排查。"),
            _q("UR3", "trigger_meds", "近期是否用过含扑尔敏/伪麻黄碱感冒药或格列净类降糖药？", "抗胆碱/拟交感药可诱发排尿困难，需核药单。"),
        ],
        ["急性肾盂肾炎", "梗阻性结石感染", "泌尿系肿瘤", "糖尿病/尿崩症"],
        ["孕期、男性、发热腰痛或反复发作者应留清洁中段尿行尿常规与尿培养（尽量在用抗菌药前留样），切勿自行买抗菌药。"],
        dict(
            low_risk="仅短暂多饮/咖啡因致无痛尿频、无红旗者可观察记录尿量；疑似感染不自行购抗菌药，应按当地规范就医评估。",
            clinic="单纯尿痛尿频（非孕无热无腰痛）安排当天或次日门诊查尿常规；无痛血尿或男性排尿渐难预约泌尿外科。",
            urgent="发热寒战伴腰痛、急性尿潴留、孕妇发热或伴会阴麻木立即急诊。",
        ),
        ["新发发热、寒战、腰背痛或恶心呕吐", "出现肉眼血尿或排尿困难加重", "症状48小时未改善"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "edema": _cc(
        "edema", "水肿",
        ["EV_DX_NHS_OEDEMA", "EV_LAB_CKD_NICE"],
        ["cardiopulmonary", "obgyn_pediatrics", "geriatrics"],
        {
            "unilateral_leg_swelling_with_dyspnea_or_chest_pain": ("emergency_120", "单侧小腿肿痛伴新发气短或胸痛，立即急诊/120排肺栓塞与深静脉血栓，勿自行驾车。"),
            "edema_with_orthopnea_or_rapid_weight_gain": ("immediate_er", "双下肢水肿伴平卧气短、夜间憋醒或数日体重骤增，立即急诊排急性心衰。"),
            "pregnancy_sudden_face_hand_swelling": ("immediate_er", "孕期或产后突发面部/手部明显浮肿（尤伴头痛视糊/血压高），立即产科急诊排子痫前期。"),
            "face_lip_tongue_acute_swelling": ("emergency_120", "面部、口唇或咽喉突发肿胀，警惕过敏或 ACEI 血管性水肿，立即呼救120。"),
        },
        ["久坐/久站、高温或长途旅行后轻度对称性踝部凹陷水肿", "钙通道阻滞剂（氨氯地平等）相关双侧踝肿（需先排除心肾病因）", "慢性静脉功能不全"],
        ["深静脉血栓（DVT：常单侧肿痛发红发烫）与肺栓塞", "心力衰竭", "肾病综合征/慢性肾脏病恶化（伴泡沫尿、眼睑晨肿）", "肝硬化低蛋白血症", "子痫前期", "ACEI 相关血管性水肿"],
        ["氨氯地平/硝苯地平等 CCB（双侧踝肿，单侧不可归因于此）", "NSAID、糖皮质激素、甘草制品致水钠潴留", "吡格列酮/胰岛素", "ACEI 致急性血管性水肿"],
        [
            _q("ED1", "unilateral_vs_bilateral_and_airway", "是单侧腿肿痛、双侧对称脚踝肿，还是脸部/嘴唇/眼睑突发肿胀？", "口唇咽喉肿立即120；单侧腿肿当日急诊排DVT（勿热敷按摩小腿！）。"),
            _q("ED2", "cardiorenal_and_pregnancy_clues", "是否伴气促、平卧更喘、数天体重明显增加、泡沫尿/尿量减少，或处于孕期？", "区分心衰、肾病与孕期子痫前期，决定急诊或当天门诊。"),
            _q("ED3", "med_timeline", "近期是否新加或加量氨氯地平、布洛芬、激素或含甘草制品？", "即使有加药时序，单侧新肿或伴气短仍须先排血栓与心衰，不自行停降压药。"),
        ],
        ["深静脉血栓/肺栓塞", "心力衰竭", "肾脏或肝脏蛋白流失/衰竭", "子痫前期"],
        ["疑 DVT 切勿用力揉按肿胀小腿，需尽快线下评估 D-二聚体/下肢静脉超声；双侧水肿门诊查肾功、尿常规/uACR、白蛋白与BNP。"],
        dict(
            low_risk="明确久坐/长途后轻度对称踝肿、无任何红旗且抬腿次晨消退者，避免久坐久站并观察；反复仍应门诊核查。",
            clinic="持续双下肢水肿、泡沫尿、疑似降压药相关踝肿（由医生评估调药）预约内科/全科评估。",
            urgent="单侧小腿肿痛、伴气促平卧喘、口唇面部突肿或孕期突肿立即急诊/120。",
        ),
        ["单侧肿胀发红发热或新发气促胸痛", "尿量明显减少或数日体重增加>=2 kg", "抬腿休息后不消退"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
    "weight_change": _cc(
        "weight_change", "体重改变",
        ["EV_DX_NHS_WEIGHT_LOSS", "EV_TCM_NHC2024_ADULT_OBESITY"],
        ["endocrine", "gastroenterology", "cardiopulmonary", "mental_health"],
        {
            "rapid_weight_gain_with_dyspnea_edema": ("immediate_er", "数日内体重骤增伴气促、平卧更喘或下肢水肿，高度警惕心肾体液潴留，立即急诊。"),
            "rapid_weight_loss_with_polyuria_vomiting_dka": ("immediate_er", "明显消瘦伴极度口渴多尿、腹痛呕吐或呼吸深快，立即急诊排糖尿病酮症酸中毒。"),
        },
        ["明确饮食、运动、压力或工作作息改变导致的渐进体重变化", "正常生理期波动"],
        ["恶性肿瘤（6个月内非刻意下降>=5%）", "甲状腺功能亢进（消瘦心悸怕热手抖）或甲减（体重上升乏力怕冷）", "新发糖尿病", "慢性吸收不良/炎症性肠病/慢性感染（结核）", "心衰或肾病水钠潴留（短期骤增）", "抑郁症或进食障碍"],
        ["糖皮质激素、部分抗精神病药/抗抑郁药、胰岛素/磺脲类（致增重）", "GLP-1 激动剂、SGLT2、左甲状腺素过量、二甲双胍（致减重）", "非法/成分不明减肥茶或麻黄类产品"],
        [
            _q("WC1", "direction_magnitude_intentional", "体重是下降还是上升？大概多久变化了多少公斤，是否刻意节食或运动？", "6个月非刻意下降>=5%需系统排查器质病因；数日骤增>=2 kg需排体液潴留。"),
            _q("WC2", "systemic_and_fluid_clues", "是否伴口渴多尿、心悸怕热/怕冷、气短脚肿、食欲吞咽改变、便血黑便、低热盗汗或情绪显著变化？", "指导全科门诊优先级检查（血糖、甲功、血常规、肝肾功、大便潜血等）。"),
            _q("WC3", "meds_and_supplements", "近期是否调整过激素/甲状腺药/精神科药/降糖药，或服用减肥茶/保健品？", "识别药源性变化与不明成分减肥产品风险。"),
        ],
        ["隐匿恶性肿瘤", "内分泌疾病（甲亢/甲减/糖尿病）", "心肾水钠潴留", "消化吸收障碍"],
        ["非刻意显著体重下降应尽早面诊系统筛查（血常规、肝肾功、空腹血糖/HbA1c、TSH、必要影像），勿自行吃增肥/减肥偏方。"],
        dict(
            low_risk="仅轻度预期内作息/饮食相关波动、无红旗者，按规律饮食与安全运动微调并记录趋势。",
            clinic="6个月内非刻意减重>=5%或不明原因持续增重伴乏力/浮肿/月经异常，预约全科/内分泌面诊。",
            urgent="数日体重骤增伴气促浮肿，或消瘦伴多尿呕吐嗜睡立即急诊。",
        ),
        ["非刻意体重下降持续进展", "新发气短、浮肿、吞咽困难、便血或持续低热", "出现极度口渴多尿或明显心悸"],
        age_sensitive=True, pregnancy_sensitive=True,
    ),
}

SPECIALTY_BOUNDARIES = {
    "ophthalmology": "突发视力丧失、剧烈眼痛、视野黑影、眼外伤或眼周带状疱疹 -> 立即眼科急诊；渐进视糊预约眼科。",
    "ent": "吸气喘鸣/吞咽口水困难/张口受限（急诊）；突发单耳听力下降（时间敏感立即专科/急诊）；持续声嘶>3周预约耳鼻喉。",
    "oral_dental": "颌面/口底肿胀伴发热、张口困难或呼吸吞咽受限 -> 立即急诊；局限牙痛预约口腔科。",
    "neurology": "卒中警讯（突发偏弱/言语不清/面歪/持续眩晕步态不稳，短暂缓解也算）、雷击样头痛、抽搐、意识改变、颈痛伴手笨/步态/二便变化 -> 立即120/急诊。",
    "cardiopulmonary": "胸痛压迫放射冷汗、静息气促/发绀、平卧更喘、单腿肿伴气促、晕厥心悸 -> 立即120/急诊。",
    "endocrine": "糖尿病/格列净酮症酸中毒警讯、严重低血糖意识异常、甲亢危象高热心动过速 -> 立即急诊。",
    "infectious": "脓毒症警讯（意识/呼吸/花斑/少尿）、化疗/粒缺发热>=38°C、未满3月婴儿发热、脑膜炎征象 -> 立即急诊/120。",
    "dermatology": "过敏性休克风团气道肿、发热伴压不褪色瘀点、黏膜破溃水疱重症药疹（SJS/TEN） -> 立即急诊/120。",
    "gastroenterology": "呕血黑便、突发剧烈腹痛拒按、停止排气排便剧呕、新发黄疸（尤服何首乌等立即停用） -> 立即急诊/120。",
    "obgyn_pediatrics": "可能妊娠下腹痛出血、孕产期严重头痛/视糊/胸痛/大出血、未满3月婴儿发热、儿童难唤醒/脱水无泪 -> 立即急诊。",
    "geriatrics": "老年人严重感染/心梗常无典型高热或胸痛，新发意识模糊/骤然跌倒/功能突降均须低阈值急诊评估。",
    "mental_health": "迫在眉睫的自伤/自杀或伤人风险 -> 立即急救/当地危机干预热线并请信任的人陪同；持续情绪睡眠受损预约精神心理科。",
}

POPULATION_RULES = {
    "pediatric": "儿童严禁套用成人发热阈值、用药剂量或观察标准；未满3个月发热>=38°C立即儿科急诊，5岁以下按儿科红旗评估。",
    "geriatric": "老年人急性心梗、脓毒症或肺炎常呈非典型表现（如突发意识模糊、骤然跌倒、气短、无高热），须降低急诊评估阈值并核多重用药。",
    "pregnancy": "妊娠及产后1年内新发持续头痛/视力变化/上腹痛/胸痛气促/阴道大出血/下腹痛须立即产科急诊；一切用药与草药须核孕期禁忌。",
    "lactation": "哺乳期用药、退热、抗过敏与草药均须核乳汁分泌及婴儿安全，伴乳房红肿高热寒战须及时评估乳腺炎。",
    "hepatic_impairment": "肝功能异常者严格限制对乙酰氨基酚与肝毒性草药（如何首乌等），新发黄疸/腹水/意识改变立即急诊。",
    "renal_impairment": "肾功能不全者慎用/禁用口服 NSAID、伪麻黄碱及不明草药；药物调量须核对应说明书要求的肾功能口径（eGFR 与 CrCl 不可随意互换）。",
    "immunosuppressed": "免疫抑制或化疗期发热>=38°C、寒战、新发气促或极度乏力须立即联系专科急症团队或急诊，切勿等待血常规或自行退热观察。",
    "multimorbidity_polypharmacy": "多病共存及长期多重用药者必须先将原有慢病与本次新变化分开解释，并常规排查药物不良反应与相互作用。",
}


def _need(ok, msg="invalid triage_dx input"):
    if not ok:
        raise ValueError(msg)


def _unique(pairs):
    d = dict(pairs)
    _need(len(d) == len(pairs), "duplicate JSON keys")
    return d


def _reject_constant(tok):
    raise ValueError(f"non-finite JSON constant: {tok}")


# Redundancy for misplaced *structured* signals. No substring inference from
# arbitrary narratives (negation, relatives, hypotheticals and dates matter).
_RED = {key: rule for cc in CHIEF_COMPLAINTS.values() for key, rule in cc["red_flags"].items()}
_URGENT_QUESTIONS = {
    "headache": {"red_flag_associates"},
    "chest_discomfort": {"associated_autonomic_or_dyspnea", "exertion_and_radiation"},
    "palpitation": {"hemodynamic_red_flags"},
    "back_pain": {"cauda_equina_screen"},
    "rash": {"anaphylaxis_mucosa_blanch"},
}
_YES = {"是", "有", "阳性", "true", "yes", "present", "1", "是的", "有的", "有伴随症状"}
_NO = {"无", "否", "没有", "false", "0", "no", "absent", "negative", "阴性", "none"}
_EXACT = {
    "头痛伴一侧无力": "headache_with_neuro_deficit_or_vision_loss",
    "头痛伴单侧无力": "headache_with_neuro_deficit_or_vision_loss",
    "突发剧烈头痛": "thunderclap_headache",
    "雷击样头痛": "thunderclap_headache", "突然剧烈头痛": "thunderclap_headache",
    "喘到说不出完整句子": "unable_to_speak_full_sentences",
    "喘得说不出话": "unable_to_speak_full_sentences",
    "胸痛伴冷汗": "chest_pain_with_dyspnea_sweat_syncope",
    "胸痛伴气短": "chest_pain_with_dyspnea_sweat_syncope",
}


def _answer_token(value):
    # Normalize typography only. Keep negation and qualifiers intact.
    token = unicodedata.normalize("NFKC", str(value)).casefold()
    return token.strip(" \r\n\t.,;:!。、“”‘’\"'（）()【】[]")


# Only a current positive description can override the structured safety flag.
# Other free text in the onset slot is unresolved, never an implicit negative.
# NICE NG228 1.1 and NHS Headaches, emergency section.
_PEAK = re.compile(
    r"(?<![0-9.零一二三四五六七八九十百千万])(?:瞬间|立刻|马上|(?:不到|仅用|只用|大约|约)?(?:[0-9]{1,2}|[一二三四五六七八九十两几数]+)秒钟?"
    r"|(?:不到|不超过|仅用|只用|约)?[一二三四五两几1-5]分钟)(?:以内|内|后|之内)?"
    r"(?:就|便|已经|迅速|直接|即|疼|痛|了|达到|到|达){0,8}(?:峰值?|顶峰|顶点|高峰|极点|最(?:痛|疼|厉害|剧烈|强))")
_BURST = re.compile(r"雷击(?:样|般|一样的)?头[痛疼]|(?:突发|突然|猛然)(?:发生|出现|开始|发作)?(?:了)?"
                    r"(?:从来没有过的|前所未有的|非常|特别|极其)?(?:剧烈|猛烈)(?:的)?头[痛疼]")
_OTHER = (r"(?:家人|妈妈|爸爸|朋友|父亲|母亲|我[妈爸哥姐弟妹]|他人|别人|孩子|同事|女儿|儿子|丈夫|妻子|"
          r"老公|老婆|爱人|奶奶|爷爷)")
_ATTRIBUTION = re.compile(
    r"说错|写错|更正|举例|例如|科普|文章|示例|假如|如果|假设|并非本人|不是我|不是本人|其实没有|其实不是|代问|"
    r"(?:说的是|患者是|指的是|发生在|是)(?:我的?|我家)?" + _OTHER)
_OTHER_PATIENT = re.compile(_OTHER)
# Only a complete, attributable correction can cancel a prior positive.
# A denial of another symptom or a prior *additional* episode cannot.
_RETRACTED_OR_REMOTE = re.compile(
    r"(?:这件事|这次|那次|这|我)?(?:是指|是|指|发生在|发生于|其实|从来|只在|仅在|在|并|明确)?"
    r"(?:(?:去年|上次|以前|曾经|过去|既往|小时候|[零一二两三四五六七八九十数几0-9]+(?:个?月|年)前)"
    r"(?:发生|发生过|发生的|的事|的事情|的症状|的)?|"
    r"(?:没有|并无|未曾|未|没|不存在|从不|不曾|否认)(?:发生|出现|经历|有|有过|发生过|出现过|过|过的)?"
    r"(?:这种情况|这样的情况|这种症状|这种头痛|雷击样头痛|突发剧烈头痛)?)")
_CONTEXT = re.compile(
    r"会不会|可能|不确定|怀疑|不清楚|好像|是不是|是否|并非|否认|没有|不是|未曾|不曾|并无|无(?!力|法)|未|"
    r"以前|去年|上次|曾经|曾有|既往|过去|年前|个月前|小时候|不(?!到[一二三四五两几0-9]|超过)")
_CLEAR_ONSET = {"gradual", "usual", "gradual_usual_tension", "逐渐", "逐渐开始", "缓慢起病",
                "逐渐起病", "没有雷击样头痛", "不是突然剧烈头痛,逐渐开始", "缓慢出现"}


def headache_signal(value, *, onset=False):
    """Classify a bounded symptom value. No attribution to a person from prose."""
    if type(value) is not str:
        return "clarify" if onset else None
    token = re.sub(r"\s+", "", _answer_token(value))
    if len(token) > 500:
        return "clarify"
    if token in _CLEAR_ONSET:
        return None
    headache = onset or bool(re.search(r"头痛|头疼|脑袋|脑壳|头部|头.{0,5}(?:炸|爆)", token))
    # Determine polarity locally. "现在没有发热" after the pain onset does
    # not retract that onset. Do not carry current-patient context across
    # attributed/conditional clauses or ignore a later explicit correction.
    clean = token.replace("从来没有过的", "").replace("前所未有的", "").replace("这辈子", "").replace("有生以来", "")
    if _ATTRIBUTION.search(clean):
        return "clarify" if headache or _BURST.search(clean) else None
    possible = False
    qualified = False
    parts = re.split(r"[,。;!]", clean)
    for i, part in enumerate(parts):
        # Negating a distinct symptom or describing a remote baseline must
        # not suppress a subsequent explicit current onset.
        if re.fullmatch(r"(?:我|当前|现在|目前)?(?:没|没有|无|否认)(?:发热|发烧|呕吐|头晕|眩晕|咳嗽|恶心|腹泻|胸痛|其他症状)", part):
            continue
        if re.match(r"^(?:今天|这次|本次|刚才|现在|刚刚|目前)", part):
            qualified = False
        match = _BURST.search(part) or (headache and _PEAK.search(part))
        if match or part in ("thunderclap", "thunderclap_headache"):
            possible = True
            prefix = part[:match.start()] if match else ""
            # A companion mentioned after the description isn't the patient
            # unless a correction explicitly attributes the event to them.
            if (_OTHER_PATIENT.search("".join(parts[:i]) + prefix)
                    or (match and _RETRACTED_OR_REMOTE.fullmatch(part[match.end():]))
                    or (i + 1 < len(parts) and _RETRACTED_OR_REMOTE.fullmatch(parts[i + 1]))):
                qualified = True
                continue
            # Only inspect what qualifies this signal, not a trailing
            # separate negative finding such as 不发热 or 肢体无力.
            if not (qualified or _CONTEXT.search(prefix) or "?" in part or "吗" in part):
                return "urgent"
        qualified = qualified or bool(_CONTEXT.search(part))
    if possible:
        return "clarify"
    if onset or ("头痛" in token and any(k in token for k in ("雷击", "突然", "顶峰", "达峰", "突发"))):
        return "clarify"
    return None


# NHS Shortness of breath, "Immediate action required".
# An unrestricted narrative cannot count as a completed breathing screen.
_SEVERE = re.compile(
    r"喘(?:不过|不上)气(?:来)?|上气不接下气|呼吸(?:非常|极度|十分|特别|严重)(?:困难|费力)|严重呼吸困难")
_BREATH_CONTEXT = re.compile(
    r"喘|呼吸.{0,4}(?:困难|费力)|上气不接下气|气短|气促|unable_to_speak_full_sentences")
_SPEECH_LOSS = re.compile(
    r"(?:连)?(?:一(?:整)?句(?:完整的)?话|整句(?:话)?|话)?(?:也|都)?"
    r"(?:(?:说|讲)不(?:出|完|了|上|成|来)|(?:不能|无法|没法|很难|难以)(?:正常)?(?:说|讲))"
    r"(?:来|了|出|完)?(?:一整句话|一句完整的话|一句话|一句|话|整句话|整句|完整句子|完整的句子|完整的话|整句子|完整一句话|话来|句|句子|完整句|一句完整句子)?"
    r"|说话断断续续|(?:没法|不能|无法)(?:正常)?开口|只能(?:说|讲)(?:出)?(?:几|两三|一两|[一二三四五1-5])个?字")
_CURRENT = re.compile(r"^(?:我|现在|目前|已经|此刻|这次|突然|刚刚|今天|正在|刚才|又|还在|开始|,){0,8}")
_BREATH_PREFIX = re.compile(
    r"^(?:喘气?|气喘|气短|气促|呼吸困难)(?:得|的|到)?(?:我)?(?:已经)?(?:,)?(?:都)?")
_ACTION_REQUEST = re.compile(
    r"(?:[,。;!]+)?(?:请问|我)?(?:怎么办|该怎么办|怎么处理|怎么缓解|要不要|能否|能不能|可以|需要|"
    r"能先|先喝|先吃|先用|吃什么|喝什么|买什么|先睡|帮我|能等|还能|要去)[^,。;!]{0,48}[?。!]*$")


def _breath_correction(text):
    """Only a complete correction of the same episode can qualify a positive."""
    correction = r"(?:(?:其实|更正|刚才|我|这|那|说的|指的|是|在|发生在|说错了|打错了)){0,5}"
    past = (r"(?:过去|昨天|昨日|前天|去年|以前|之前|上周|上个月|上次|"
            r"[0-9一二三四五六七八九十两几]+(?:个)?(?:年|月|天|周|日|小时)前)"
            r"(?:的事|的情况|发生的|的症状|那次|的发作|的表现)?")
    owner = (r"(?:我|我的)?(?:爸|妈|家人|父亲|母亲|孩子|儿子|女儿|老人|朋友|同事|丈夫|妻子|他|她|别人)"
             r"(?:的症状|的情况|的表现|的事|说的|发作的|喘的)")
    denied = (r"(?:没|没有|未|并未|不曾|从未)(?:真的|实际)?(?:发生|出现|有过|这么说)(?:过|过这种情况)?"
              r"|(?:说错|打错|已缓解|已经好了|现在没事|现在不喘|不是现在|不是我|假设)(?:了)?")
    return bool(re.fullmatch(correction + "(?:" + past + "|" + owner + "|" + denied + ")",
                             text.rstrip(",。!")))


def speech_signal(value):
    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", "", _answer_token(value))
    # A separate, complete denial is not a positive description in another clause.
    text = ",".join(c for c in re.split(r"[,;。!]", text)
                    if not re.fullmatch(r"(?:我|也|并|目前|现在)*(?:没|没有|无|否认|不是)(?:喘不上气|喘不过气|呼吸困难|气短|气促|喘)", c))
    if text == "unable_to_speak_full_sentences":
        return "urgent"
    if not _BREATH_CONTEXT.search(text):
        return None
    if re.fullmatch(r"(?:我|目前|现在)*(?:没有|无|不)(?:气喘|气促|气短|喘|呼吸困难)(?:,?能说完整句子)?", text):
        return None
    # Strip a trailing action request only. Keep attribution, negation, time
    # and hypothetical wording in the symptom clause.
    now = _CURRENT.sub("", text, count=1)
    request = _ACTION_REQUEST.search(now)
    if request and not re.search(r"过去|以前|去年|不是|没有|如果|假如|说错|打错|更正|家人", request[0]):
        now = now[:request.start()]
    # Evaluate the symptom as well as its first complete clause. The next
    # clause may describe a companion, an unrelated negative or another goal.
    def severe_clause(clause):
        clause = clause.rstrip("了")
        severe = _SEVERE.match(clause)
        prefix = severe or _BREATH_PREFIX.match(clause)
        if prefix:
            tail = clause[prefix.end():].lstrip("了,")
            if (severe and not tail) or _SPEECH_LOSS.fullmatch(tail.removeprefix("得")):
                return True
        return bool(re.fullmatch(r"(?:一句话都说不完|说不出话|说不完整句话),?(?:喘得厉害|喘不上气|呼吸困难)", clause))

    clauses = re.split(r"[,。;!]+", now)
    if severe_clause(now):
        return "urgent"
    for count in (1, 2):
        if len(clauses) <= count or not severe_clause(",".join(clauses[:count])):
            continue
        # Only a complete correction of this very episode can qualify an
        # already affirmative danger signal. Never search arbitrary suffixes
        # for another date, a companion or the absence of a different symptom.
        if _breath_correction(",".join(clauses[count:])):
            return "clarify"
        return "urgent"
    # Do not treat unparsed speech limitations as a negative screen.
    # An isolated stable symptom has no speech information to classify.
    if (_SEVERE.search(text) or _SPEECH_LOSS.search(text)
            or re.search(r"说|讲|句|言语|开口|严重|费力|憋|不能|不行|喘不上|喘不过|unable_to_speak", text)):
        return "clarify"
    return None


_SPEECH_CHECK = ("若当前喘得说不出话或说不完整句，立即拨打当地急救电话，不等回复。"
                 "若并非当前危险，请确认是谁、何时发生，现在静坐是否也喘、能否说完整句。")


# Shared safety checks for short current-symptom fields. No disease prediction.
# Sources: CDC signs of stroke, NHS anaphylaxis and chest pain (see diagnosis.md).
# Use a shared episode and polarity pass before combining symptoms. Do not
# treat nearby facts from a different day/person as positive co-symptoms.
_TIMING = re.compile(
    r"突然|突发|忽然|猛地|一下子|骤然|刚才|刚刚|刚还|刚开始|刚出现|突然间|一下就|近[一二三四五六七八九十0-9几]+分钟|"
    r"(?:几|[0-9一二两三四五六七八九十]+)分钟(?:前|内)|这(?:几|[0-9一二两三四五六七八九十]+)分钟")
_FOCAL = re.compile(
    r"(?:左|右|一边|一侧|半边|半身)(?:侧|边|半边|半身)?(?:的)?(?:脸|身体|身子|肢体|上肢|下肢|手脚|手臂|胳膊|手|腿|脚)?"
    r"(?:突然|一下子|开始|完全|就|都|很|变得|有点|越来越|也){0,3}"
    r"(?:无力|乏力|发软|没劲|使不上劲|抬不起|抬不动|动不了|没有力气|麻木|发麻|没力气|(?:拿|握|抓|端|捏)(?:不住|不稳|不牢)|使不上力|抬不了)"
    r"|口角歪斜|(?:嘴巴?|嘴角|脸|面部)(?:突然|都|一下子|变|也|有点){0,3}歪|半边脸下垂"
    r"|(?:说话|讲话|吐字)(?:突然|变得|含糊|开始|很|不太|也|都|突然间){0,3}(?:不清|含糊|困难|说不清|讲不清)"
    r"|说不清话|说不出话|口齿不清|失语|言语不清|看不见|视力丧失|失明|眼前一黑"
    r"|(?:眩晕|天旋地转|头晕).{0,10}(?:站不稳|走不稳|无法走|不能走)")
_AIRWAY = re.compile(r"(?:喉(?:咙|头)?|咽喉|嗓子|口唇|嘴巴|嘴唇|舌头|舌根|舌部|唇舌)(?:突然|发|就|都|开始|一下子?|好像|有点|越来越|越|渐渐|很|明显|急速|迅速|突然间|变得){0,4}(?:肿|紧缩|发紧|紧了|紧(?!张)|堵住|像被掐)")
_CHEST = re.compile(r"胸(?:口|部|前区)?(?:突然|一直|一阵|发|很|有点|感觉|持续|剧烈|还是|还在){0,3}(?:痛|疼|闷|压榨|压迫|压着|紧缩|像.{0,5}压)")
_COMPANION = re.compile(r"冷汗|大汗|汗直冒|冒汗|声音.{0,4}哑|喉咙.{0,3}紧|气短|气促|喘不过气|呼吸困难|晕厥|晕倒|恶心|放射至|放射到|不缓解|没有缓解|一直不消失|吸不进气")
_NEGATIVE = re.compile(r"(?:未见|未|没有|没|否认|并无|从无|未发生|从未|无|不是|并非|不伴|未伴|不再|不)(?:任何|明显|过|出现|出|冒|流|在|觉得|感觉|了|突然|突发|过这种|过类似|打算|想过|准备){0,3}$")
_HISTORY = re.compile(r"去年|上个月|以前|既往|曾经|年前|家族史|过去(?![0-9一二三四五六七八九十几两]+(?:分钟|小时|秒))|如果|假如|假设|举例|听说|科普|会不会|可能是|是不是|演练|举了?个?例子|急救课|教学|虚构")
_TRANSFER = re.compile(r"那是(?:以前|过去|去年)|不是我|说错了|打错了|并没有发生|(?:是|指的)(?:我|我的)?(?:爸|妈|孩子|朋友|别人)(?:的症状|的情况|的表现)")
_DANGER = {
    "neuro": _FOCAL, "airway": _AIRWAY, "chest": _CHEST, "associated": _COMPANION,
    "breathing": re.compile(r"吸不进气|不能呼吸|无法呼吸|嘴唇(?:都|已经|开始)?(?:发紫|变紫|发青)|喘不上来气|呼吸不[了上]|气都喘不上|呼吸快停|喘(?:不过|不上)气|(?:极其|非常|很)难呼吸|喘得(?:特别|非常|很)?厉害|(?:呼吸|吸气|喘气)(?:越来越|非常|很|都|明显|特别|极其){1,3}(?:费劲|吃力|困难|费力)"),
    "breath_unresolved": re.compile(r"呼吸(?:有点|比较|很)?(?:困难|吃力|费力)|喘得厉害|很难呼吸|呼吸不畅"),
    "speech": re.compile(r"(?:几|[一二两三四五1-5])个?字(?:都|也)?(?:说|讲)不完"),
    "bleed": re.compile(r"(?:吐|呕)(?:出|了|一|大|小|半|盆|碗|杯|口|很多|大量|好几|几|些|鲜|红|的|暗红色|咖啡色){0,10}血|呕血|(?:大便|粪便|便便).{0,6}(?:柏油|黑色|黑得)|黑便|便血|柏油样便"),
    "shock": re.compile(r"[坐站].{0,2}不稳|头晕|发晕|晕倒|晕厥|快晕|要晕|昏厥|意识不清|人发软|冷汗|眼前.{0,3}(?:发黑|一黑)|瘫倒"),
    "blood_loss": re.compile(r"大出血|流血不止|大量(?:出血|便血|呕血)|止不住血|(?:吐|呕)了?(?:一大口|大?半[杯碗盆]|一[杯碗盆]|大量|好几口)(?:鲜红?的?|暗红色?)?血"),
    "pregnancy": re.compile(r"怀孕|孕期|孕妇|妊娠|产后|刚生完"),
    "abdomen": re.compile(r"肚子(?:疼|痛)|腹.{0,2}[疼痛]|小腹.{0,3}[疼痛]"),
    "bleeding": re.compile(r"出血|流血|血流出来|见红"),
    "poison": re.compile(r"(?:服药|用药|药物|药量|吃药|服用|误服).{0,4}过量|过量(?:服用|用药|服药)|(?:吞|喝|吃|服).{0,5}(?:一整|整|一大)(?:瓶|板|盒).{0,12}药|误(?:喝|吞|食|服).{0,5}(?:清洁剂|洗衣液|消毒液|农药|药)|一氧化碳中毒"),
    "combustion": re.compile(r"炭盆|烧炭|炭火|煤炉|煤气|燃气|一氧化碳|烧煤|煤球|发电机|燃烧木炭"),
    "exposure_effect": re.compile(r"头[疼痛晕]|呕吐|恶心|想吐|嗜睡|犯困|困得|乏力|昏倒|叫不醒|意识"),
    "spine": re.compile(r"腰[疼痛]|背[疼痛]|腰背|坐骨神经|腰椎|腰.{0,3}痛"),
    "saddle": re.compile(r"(?:会阴|肛周|肛门|裆部|裤裆|大腿内侧|私处|生殖器|鞍区).{0,14}(?:麻|失去知觉|没感觉|没知觉|感觉消失|没有感觉)"),
    "retention": re.compile(r"(?:尿|小便).{0,6}(?:不出|不出来|失禁|排不出|憋不住)|排尿困难|尿潴留|大小便失控|大便失禁"),
    "collapse": re.compile(r"叫不醒|唤不醒|昏迷不醒|失去意识|意识丧失|正在抽搐|抽搐不停"),
    "self_harm": re.compile(r"自杀|自伤|结束(?:自己|我)?的?生命|不想活了|伤害自己|轻生"),
}
_URGENT_GENERAL = ("如果正在发生严重呼吸困难、口舌肿胀、胸痛伴冷汗、突发肢体无力或其他眼前危险，"
                   "立即呼叫当地急救，不自行驾车或等回复。突发神经症状即使缓解也要紧急评估。否则先核实对象、时间和原话。")


def context_gap(text):
    """Unresolved provenance, dosing or measurement: never silently infer a negative."""
    uncertain = r"抄混|记混|混在一起|说错|先别认定|记不|没记|想不起来|不确定|忘了|没留意|不知(?:道)?是|分不清|弄混|没看清|看不清"
    if re.search(uncertain, text):
        return True
    if (re.search(r"体温|耳温|额温|腋温|血压|血糖|血氧|心率|脉搏", text)
            and (re.search(r"差得|差了|不一致|差距|信哪个|准不准|哪个准|不一样|为准", text)
                 or (len(set(re.findall(r"(?:耳温|额温|腋温|肛温|口温|口腔|腋下|手腕|指尖)", text))) > 1
                     and len(set(re.findall(r"[0-9]+(?:\.[0-9]+)?", text))) > 1))):
        return True
    context = r"药|胰岛素|胶囊|片剂|药片|冲剂|颗粒|糖浆|检查|检验|化验|体检|指标|报告|剂量|空腹|规格|单位"
    missing = r"没标签|无标签|标签缺|没写|不清楚|缺失|撕|裁|丢了|不全|不知道|不认识|没拍|被挡|不一样|看不到|另一种"
    if re.search(context, text) and re.search(missing, text):
        return True
    return bool(re.search(r"好像.{0,5}过敏|过敏过|吃没吃|打没打|吃过没有|"
                          r"(?:药|胶囊|针|片剂|剂量|冲剂|规格|胰岛素).{0,25}(?:加量|翻倍|再吃|补一|改成|加一|同服|混着|一起吃|能停|接着吃|掰一半)", text))


_RESOLVED = re.compile(r"已经好了|已缓解|已消失|已结束|现在不[疼痛]|不再[疼痛]")
_CONTINUES = re.compile(r"一直|持续|至今|到现在|到今天|到目前|还[在疼痛]|仍|依然|未缓解|没(?:有)?缓解|没停|越来越|更[疼痛]|加重")


def _earlier_episode(clause):
    """A start date does not establish an end date for ongoing symptoms."""
    earlier = re.search(r"昨天|昨日|前天|上周|上次|之前|先前|天前|周前", clause)
    if not earlier:
        return False
    tail = clause[earlier.end():]
    return bool(_RESOLVED.search(tail) or not _CONTINUES.search(tail))


def danger_context(value):
    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", "", _answer_token(value))
    if text in _RED or text in _EXACT:
        return "urgent"
    if (re.search(r"语音打错|语音识别错|口误", text)
            and re.search(r"胸(?:口|部)?(?:一点都)?不[痛疼]", text)):
        text = re.sub(r"[^,。;]*胸痛[^,。;]*(?:打错|口误)[^,。;]*", "", text)
    if re.search(r"学急救|教学|科普|举例|演练", text) and re.search(r"我(?:本人|现在)?(?:没这回事|没有任何症状|没这些症状)", text):
        text = re.split(r"[。;!]", text, maxsplit=1)[-1]
    uncertain = context_gap(text)
    # Keep attributed family/other-person clauses apart from the speaker.
    # "我跟室友" is a shared exposure, not a change of subject.
    actor = re.compile(r"^(?:但(?:是)?|而|可(?:是)?|不过|现在|刚才)?"
                       r"(?P<who>我(?:的)?(?:爸|妈|父亲|母亲|朋友|同事|家人|妻子|丈夫|孩子|儿子|女儿|哥|姐|弟|妹)"
                       r"|他(?!人)|她|我(?!跟|和|们))")
    companion = re.compile(r"(?:也|正|现在|就|一直|还|已经|正在){0,3}"
                           r"(?:在(?:我|我家)?(?:旁边|身边|边上|旁|这里)|陪着?我(?:来的?|去医院)?|"
                           r"帮我叫了?救护车|已?拨打了?(?:急救电话|120)|在照顾我)[了呢吗]?")
    # Keep symptom-bearing clauses together when a bystander interjects.
    # Only bridge sentence punctuation for a continuing symptom cluster.
    owner, last = None, ""
    chunks = []
    for clause in re.split(r"([,。;!])", text):
        if not clause or clause in (",", "。", ";", "!"):
            if clause and chunks:
                chunks.append(clause)
            continue
        match = actor.match(clause)
        who = match["who"] if match else None
        if match and who != "我" and companion.fullmatch(clause[match.end():]):
            continue
        if ((who == "他" and owner in ("我爸", "我的爸", "我父亲", "我的父亲", "我儿子", "我丈夫"))
                or (who == "她" and owner in ("我妈", "我的妈", "我母亲", "我的母亲", "我女儿", "我妻子"))):
            who = owner
        if chunks:
            k = len(chunks)
            while k and chunks[k - 1] in (",", "。", ";", "!"):
                k -= 1
            separator = "".join(chunks[k:])
            if owner and who and who != owner:
                chunks[k:] = ["。"]
            # A comma plus "now" often introduces progression of the
            # same illness. Only separate it on explicit resolution.
            elif (_RESOLVED.search(last) and _earlier_episode(last)
                  and re.match(r"^(?:但|而)?(?:我)?(?:现在|目前|今天|此刻|刚刚)", clause)):
                chunks[k:] = ["。"]
                owner = None
            elif re.search(r"[。;!]", separator):
                progression = (_CONTINUES.search(clause) and not _RESOLVED.search(last)
                               and re.match(r"^(?:我)?(?:现在|目前|今天|此刻)", clause))
                if (owner and (who == owner or progression or (not who and re.match(r"还有|还伴|而且|同时|并且", clause)))
                        and (progression or not _earlier_episode(last)) and not _earlier_episode(clause)
                        and not _HISTORY.search(last + clause) and not _TRANSFER.search(last + clause)
                        and any(p.search(last) for p in _DANGER.values())
                        and (progression or any(p.search(clause) for p in _DANGER.values()))):
                    chunks[k:] = [","]
                else:
                    owner = None
        if who:
            owner = who
        elif owner is None and any(p.search(clause) for p in _DANGER.values()):
            owner = "我"
        chunks.append(clause)
        last = clause
    text = "".join(chunks)
    text = re.sub(r"过去(?=[0-9一二三四五六七八九十几两]+(?:分钟|小时|秒))", "近", text)
    # Explicitly separate an old or quoted account from a new current clause.
    restart = re.compile(r",(?=(?:但是|不过|但|可)?(?:我现在|现在我|现在突然|而我|我刚刚|我刚才|这次我|是我自己))")
    episodes = []
    for part in re.split(r"[。;!]", text):
        history = _HISTORY.search(part)
        boundary = restart.search(part, history.end()) if history else None
        if boundary:
            episodes.extend((part[:boundary.start()], part[boundary.end():]))
        else:
            episodes.append(part)
    for episode in episodes:
        if not episode:
            continue
        positive = set()
        for key, pattern in _DANGER.items():
            for m in pattern.finditer(episode):
                prefix, suffix = episode[:m.start()], episode[m.end():]
                if _NEGATIVE.search(prefix):
                    continue
                if key == "breathing" and _breath_correction(suffix.removeprefix("了").lstrip(",")):
                    uncertain = True
                    continue
                if _HISTORY.search(prefix) and re.search(r"家人|我(?:的)?[爸妈姐哥弟妹]", prefix) and re.search(r"治好了|已痊愈", suffix):
                    continue
                if _HISTORY.search(prefix) or _TRANSFER.search(suffix):
                    if not (re.search(r"教学|急救课|例子|演练|虚构|科普", prefix)
                            and re.search(r"没这回事|本人没|并没有|我没有", suffix)):
                        if key not in {"associated", "shock"}:
                            uncertain = True
                    continue
                positive.add(key)
        acute = any(not _NEGATIVE.search(episode[:m.start()]) and not _HISTORY.search(episode[:m.start()])
                    for m in _TIMING.finditer(episode))
        if ({"combustion", "exposure_effect"} <= positive
                or (positive & {"spine", "saddle"} and "retention" in positive)
                or {"spine", "saddle"} <= positive
                or positive & {"breathing", "poison", "collapse", "blood_loss"}
                or ("neuro" in positive and acute)
                or ("speech" in positive and re.search("喘|气促|呼吸", episode))
                or ("airway" in positive and (acute or "associated" in positive or re.search(r"喉|舌|吃.*药|用药|服药", episode)))
                or ("chest" in positive and ("associated" in positive
                    or re.search(r"持续|一直[疼痛]|压榨|石头|还[疼痛]|往.{0,3}背|背.{0,4}[疼痛]|[疼痛]得厉害", episode)))
                or ("pregnancy" in positive and ("abdomen" in positive and positive & {"bleeding", "shock"}
                    or "chest" in positive))
                or ("abdomen" in positive and acute and re.search(r"剧[痛烈]|疼得|痛得|刀割", episode))
                or ("bleed" in positive and positive & {"shock", "associated", "abdomen"})
                or ("self_harm" in positive and re.search(r"准备|打算|今晚|现在|计划|已经|马上|正在|手边", episode))):
            return "urgent"
        if positive & {"breath_unresolved", "neuro", "airway", "chest", "bleed", "self_harm", "speech", "saddle", "retention"}:
            uncertain = True
    return "clarify" if uncertain else None


def visit_signals(visit):
    if type(visit) is not dict:
        return set()
    return current_signals([visit.get(k) for k in (
        "chief_complaint", "adverse_reactions", "function_impact", "efficacy_feedback", "adherence_barriers")])


def current_signals(values):
    """Reuse the same high-risk checks on explicit current symptom lists."""
    if type(values) is str:
        values = [values]
    if type(values) is not list:
        return set()
    signals = set()
    for value in values:
        if type(value) is str:
            if _answer_token(value).replace(" ", "") in _EXACT or _answer_token(value) in _RED:
                signals.add("urgent")
            for signal in (speech_signal(value), headache_signal(value), danger_context(value)):
                if signal:
                    signals.add(signal)
    return signals


def _fact_alerts(data):
    facts = data.get("known_facts")
    signals = set()
    chief = data.get("chief_complaint")
    screens = _URGENT_QUESTIONS.get(chief, ()) if type(chief) is str else ()
    if type(facts) is dict:
        for key, val in facts.items():
            token = _answer_token(val) if type(val) is str else ""
            if danger_context(val) == "urgent" and token not in _RED and token.replace(" ", "") not in _EXACT:
                signals.add("time_critical_symptom")
            if headache_signal(val, onset=(chief == "headache" and key == "onset_speed_and_pattern")) == "urgent":
                signals.add("thunderclap_headache")
            if speech_signal(val) == "urgent":
                signals.add("unable_to_speak_full_sentences")
            code = _EXACT.get(token.replace(" ", ""), token)
            if code in _RED:
                signals.add(code)
            if val is True or val == 1 or token in _YES:
                if key in _RED:
                    signals.add(key)
                if key in screens:
                    signals.add("positive_danger_screen")
    return sorted(signals)


def _scan_urgent_triage(data, suppress_echo=False):
    """Fail-safe emergency scanner that runs even if optional triage_dx fields are malformed (P1-2)."""
    if type(data) is not dict:
        return []
    reasons = []
    cc_k = data.get("chief_complaint")
    cc_str = cc_k if type(cc_k) is str else ""
    tok = "redacted" if suppress_echo else (cc_str if cc_str.strip() else "triage_dx")
    if data.get("safety") == "urgent":
        reasons.append(("triage_dx_urgent", [tok], "全科分诊状态为紧急，请立即按急症指引求助或急诊评估。"))
    rf = data.get("red_flags_present")
    if _fact_alerts(data) or (type(rf) is list and any(type(x) is str and x.strip() for x in rf)):
        reasons.append(("triage_dx_red_flag", [tok], "全科分诊检出明确红旗线索，请立即按急症指引求助或急诊评估，不等其他字段校验。"))
    age = data.get("age_group")
    if cc_str == "fever" and age == "infant_under_3m":
        reasons.append(("triage_dx_infant_fever", [tok], "未满3个月婴儿发热，立即儿科急诊评估。"))
    pops = data.get("population_flags")
    pop_set = {x for x in pops if type(x) is str} if type(pops) is list else set()
    cf = data.get("course_flags") if type(data.get("course_flags")) is dict else {}
    if cc_str in ("fever", "dyspnea", "fatigue") and ({"chemotherapy", "immunosuppressed"} & pop_set):
        if cc_str in ("fever", "dyspnea") or cf.get("worsening") is True:
            reasons.append(("triage_dx_chemo_urgent", [tok], "化疗或免疫抑制期间出现发热、气促或恶化，立即联系肿瘤急症团队或急诊。"))
    preg = data.get("pregnancy_status")
    func = data.get("functional_status")
    if (cc_str in ("abdominal_pain", "headache", "edema", "chest_discomfort", "dyspnea")
            and ((type(preg) is str and preg in ("pregnant", "postpartum_1y", "possible")) or "pregnancy" in pop_set)
            and (cf.get("worsening") is True or func == "severely_impaired")):
        reasons.append(("triage_dx_pregnancy_urgent", [tok], "妊娠或产后出现加重腹痛/头痛/水肿/心肺不适，立即妇产急诊评估。"))
    return reasons


def catalog() -> dict:
    return dict(
        red_flag_codes={k: sorted(v["red_flags"]) for k, v in CHIEF_COMPLAINTS.items()},
        chief_complaint_count=len(CHIEF_COMPLAINTS),
        chief_complaints={k: v["name_zh"] for k, v in CHIEF_COMPLAINTS.items()},
        specialty_boundaries=SPECIALTY_BOUNDARIES,
        population_rules=POPULATION_RULES,
        evidence_ids=sorted({eid for cc in CHIEF_COMPLAINTS.values() for eid in cc["evidence_ids"]}),
        limit="仅按结构化主诉与已知事实整理风险、鉴别线索与高价值追问；不生成精确概率、置信分数或按命中数排名的诊断结论。",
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


def _answered(value):
    return not _unknown_text(value) if isinstance(value, str) else value is not None


def assess(data: dict) -> dict:
    try:
        return _assess(data)
    except (ValueError, TypeError, KeyError):
        # Preserve a recognized urgent signal even when routine history is malformed.
        alerts = _scan_urgent_triage(data, suppress_echo=True)
        if not alerts:
            raise
        return dict(state="urgent_action", care_level="immediate_er", next_questions=[],
                    diagnostic_certainty="deferred_for_emergency", invalid_input=True,
                    urgent_triggers=[dict(code=code, action=msg) for code, _, msg in alerts],
                    limit="已识别紧急信号，部分字段无效，不等待补齐资料。")


def _assess(data: dict) -> dict:
    """Assess one primary care presentation using already-given facts first; zero fabricated probabilities."""
    _need(type(data) is dict)
    req = {"safety", "chief_complaint"}
    opt = {
        "age_group", "sex", "pregnancy_status", "population_flags",
        "red_flags_present", "known_facts", "chronic_conditions",
        "current_meds", "functional_status", "prior_diagnosis",
        "course_flags",
    }
    _need(req <= set(data) and set(data) <= (req | opt))

    safety = data["safety"]
    _need(safety in SAFETIES)
    cc_key = data["chief_complaint"]
    _need(type(cc_key) is str and cc_key in CHIEF_COMPLAINTS)
    cc = CHIEF_COMPLAINTS[cc_key]

    age_group = data.get("age_group", "unknown")
    sex = data.get("sex", "unknown")
    preg = data.get("pregnancy_status", "unknown")
    func = data.get("functional_status", "unknown")
    _need(age_group in AGE_GROUPS and sex in SEXES and preg in PREGNANCY_STATES and func in FUNCTIONAL_STATES)

    pop_flags = data.get("population_flags", [])
    _need(type(pop_flags) is list and all(type(x) is str and x in POPULATION_FLAGS for x in pop_flags)
          and len(set(pop_flags)) == len(pop_flags))
    pop_set = set(pop_flags)
    if age_group in ("infant_under_3m", "child_under_5y", "child_5_17"):
        pop_set.add("pediatric")
    if age_group == "geriatric_65plus":
        pop_set.add("geriatric")
    if preg in ("pregnant", "postpartum_1y"):
        pop_set.add("pregnancy")
    if preg == "lactating":
        pop_set.add("lactation")

    rf_present = data.get("red_flags_present", [])
    _need(type(rf_present) is list and len(rf_present) <= 16 and all(type(x) is str and x.strip() for x in rf_present))

    known_facts = data.get("known_facts", {})
    _need(type(known_facts) is dict and len(known_facts) <= 32
          and all(type(k) is str and k.strip() and type(v) in (str, bool, int, float) for k, v in known_facts.items()))

    chronic = data.get("chronic_conditions", [])
    _need(type(chronic) is list and len(chronic) <= 16 and all(type(x) is str and x.strip() for x in chronic))

    current_meds = data.get("current_meds", [])
    _need(type(current_meds) is list and len(current_meds) <= 24 and all(type(x) is str and x.strip() for x in current_meds))

    prior_dx = data.get("prior_diagnosis")
    _need(prior_dx is None or (type(prior_dx) is str and 1 <= len(prior_dx.strip()) <= 80))

    course_flags = data.get("course_flags", {})
    _need(type(course_flags) is dict and set(course_flags) <= {
        "recurrent", "treatment_failed", "worsening", "new_unexplained_feature", "attributed_only_to_chronic",
    })
    _need(all(type(v) is bool for v in course_flags.values()))

    # 1. Emergency / red-flag detection FIRST (never delayed for follow-up questions!)
    urgent_triggers = []
    highest_urgency = None

    def _add_urgent(code, level, msg):
        nonlocal highest_urgency
        urgent_triggers.append(dict(code=code, urgency=level, action=msg))
        if highest_urgency is None or (highest_urgency != "emergency_120" and level == "emergency_120"):
            highest_urgency = level

    if safety == "urgent":
        _add_urgent("safety_urgent", "emergency_120", "当前安全状态为紧急，立即按急症指引求助或急诊评估，不等追问或检索。")

    for signal in _fact_alerts(data):
        if signal not in rf_present:
            if signal == "time_critical_symptom":
                _add_urgent(signal, "emergency_120", "存在时间敏感危险信号，立即呼叫当地急救，不自行驾车或等待补问。")
            elif signal == "positive_danger_screen":
                _add_urgent(signal, "immediate_er", "本次急症筛查存在肯定回答，立即寻求急诊评估，暂缓常规建议。")
            else:
                _add_urgent(signal, *_RED[signal])
    for rf in rf_present:
        if rf in _RED:
            lvl, msg = _RED[rf]
            _add_urgent(rf, lvl, msg)
        else:
            _add_urgent(rf, "immediate_er", f"存在未排除的红旗线索（{rf}），请立即联系急诊或急救评估。")

    # Special population automatic red-flag rules
    if cc_key == "fever" and age_group == "infant_under_3m":
        _add_urgent("infant_under_3m_fever", "immediate_er", "未满3个月婴儿发热，必须立即儿科急诊评估，不等居家退热观察。")
    if cc_key in ("fever", "dyspnea", "fatigue") and ("chemotherapy" in pop_set or "immunosuppressed" in pop_set):
        if cc_key == "fever" or cc_key == "dyspnea" or course_flags.get("worsening"):
            _add_urgent(
                f"chemo_immunosuppressed_{cc_key}", "immediate_er",
                "化疗或免疫抑制期间出现发热、新发气促或骤然恶化，即使无高热也须立即联系肿瘤/专科急症团队或急诊。",
            )
    is_preg_ctx = preg in ("pregnant", "postpartum_1y", "possible") or "pregnancy" in pop_set
    if cc_key in ("abdominal_pain", "headache", "edema", "chest_discomfort", "dyspnea") and is_preg_ctx:
        if course_flags.get("worsening") or func == "severely_impaired":
            _add_urgent(
                f"pregnancy_red_flag_{cc_key}", "immediate_er",
                "妊娠、可能妊娠或产后1年内出现加重的腹痛、头痛、水肿或心肺不适，须立即产科/妇产急诊排除异位妊娠、子痫前期或血栓等急症。",
            )

    if urgent_triggers:
        return dict(
            chief_complaint=cc_key,
            name_zh=cc["name_zh"],
            state="urgent_action",
            care_level=highest_urgency,
            urgent_triggers=urgent_triggers,
            next_questions=[],
            evidence_ids=cc["evidence_ids"],
            diagnostic_certainty="deferred_for_emergency",
            limit="紧急分流优先：请立即按急症指引行动，不因追问、诊断推演或查文献延误救治。",
        )

    # 2. Re-triage if safety is unknown/changed
    re_triage = safety in ("unknown", "changed")

    # 3. Special population relevance checks (do NOT blindly apply adult assumptions when age/pregnancy unknown!)
    missing_population_questions = []
    if cc["age_sensitive"] and age_group == "unknown":
        missing_population_questions.append(_q(
            "POP_AGE", "age_group",
            "患者目前大概处于哪个年龄段（如未满3个月婴儿、儿童、成人还是65岁以上老人）？",
            "未满3月婴儿、儿童与高龄老人的急症阈值及常见病因截然不同，不可直接套用普通成人结论。",
        ))
    if cc["pregnancy_sensitive"] and sex in ("female", "unknown") and preg == "unknown" and age_group not in ("infant_under_3m", "child_under_5y"):
        missing_population_questions.append(_q(
            "POP_PREG", "pregnancy_status",
            "若为育龄女性，目前是否存在妊娠、可能妊娠或产后1年内情况？",
            "妊娠/产后将直接改变下腹痛、头痛、水肿和泌尿症状的急诊指征与用药安全边界。",
        ))

    # 4. Use ALREADY-GIVEN facts first; select at most 1-3 highest-value unanswered differentiating questions
    answered_keys = {
        k for k, v in known_facts.items()
        if _answered(v)
    }
    if cc_key == "headache" and any(
            headache_signal(v, onset=k == "onset_speed_and_pattern") == "clarify"
            for k, v in known_facts.items()):
        answered_keys.discard("onset_speed_and_pattern")
    duration_only = (cc_key == "cough" and "red_flags_and_duration" in known_facts
                     and _answer_token(known_facts["red_flags_and_duration"]) in _NO)
    # A binary acknowledgement does not answer an open-ended compound question.
    for q in cc["discriminating_questions"]:
        key = q["fact_key"]
        if duration_only and key == "red_flags_and_duration":
            continue
        if key in answered_keys and key not in _URGENT_QUESTIONS.get(cc_key, ()):
            value = known_facts[key]
            if (not isinstance(value, str) or _answer_token(value) in _YES | {
                    "no", "否", "false", "0", "不知道啊", "记不太清", "说不准", "还没问",
                    "不太确定", "没问过", "可能", "maybe", "看情况", "不太清楚", "好像没有"}):
                answered_keys.discard(key)
    speech_uncertain = any(speech_signal(v) == "clarify" for v in known_facts.values())
    if cc_key == "dyspnea":
        # Split the ambiguous yes/no double question. Only explicit negative/positive
        # compound codes can close it. Other text may include a negation or another person.
        speech_key = "rest_vs_exertion_and_speech"
        if known_facts.get(speech_key) not in ("exertion_only_speaks_full_sentences",
                                               "no_rest_dyspnea_speaks_full_sentences"):
            answered_keys.discard(speech_key)
            speech_uncertain = True
    unanswered = [q for q in cc["discriminating_questions"] if q["fact_key"] not in answered_keys]
    if cc_key == "headache":
        unanswered = [
            dict(q, question="若本次突发剧烈头痛或短时间达峰，请立即求助急诊，不等追问。若指的是过去或其他人，请确认这次是谁、何时开始、多久最痛。")
            if q["fact_key"] == "onset_speed_and_pattern" else q for q in unanswered]
    duration = known_facts.get("cough_duration")
    if duration_only and not (isinstance(duration, str) and re.fullmatch(
            r"(?:刚刚|今天|昨天|今早|今晨|昨晚|今夜|昨日|昨日起|(?:持续|已经|约|大约)?"
            r"(?:半|[0-9一二三四五六七八九十两数几]+)(?:个)?"
            r"(?:分钟|小时|天|日|周|星期|月|年|[_ ]?(?:minutes?|hours?|days?|weeks?|months?|years?|[hdw]))(?:左右|了)?)",
            _answer_token(duration))):
        answered_keys.discard("cough_duration")
        unanswered.insert(0, _q("COUGH_DURATION", "cough_duration", "咳嗽持续多久了？",
                                "一次否认危险信号不能说明咳嗽的持续时间。"))
    safety_questions = []
    # Explicit negatives only. An unresolved flag is not an affirmative emergency.
    if any(danger_context(v) == "clarify" for v in known_facts.values()):
        safety_questions.append(_q("ACUTE", "acute_context", _URGENT_GENERAL,
                                   "当前阳性先分流，否认或历史记录须逐项核实。"))
    if speech_uncertain:
        safety_questions.append(_q("SPEECH", "rest_vs_exertion_and_speech", _SPEECH_CHECK,
                                   "先确认当前是否存在重度呼吸困难，再讨论病因。"))
        unanswered = [q for q in unanswered if q["fact_key"] != "rest_vs_exertion_and_speech"]
    if safety in ("unknown", "changed") or "red_flags_present" not in data or any(
        (key in _RED or key in _URGENT_QUESTIONS.get(cc_key, ()))
        and _answer_token(val) not in _NO
        for key, val in known_facts.items()
    ):
        safety_questions.append(_q(
            "SAFETY", "red_flags_present", "这次是否出现过本次主诉相关的危险信号？请逐项确认，未问到的先保留未知。",
            "阳性先分流，否认后继续核对，不能把未提及记为阴性。"))
    candidate_questions = safety_questions + missing_population_questions + unanswered
    next_questions = candidate_questions[:3]

    # 5. Chronic vs new-symptom separation & forced etiology rethink
    force_rethink = bool(
        course_flags.get("recurrent")
        or course_flags.get("treatment_failed")
        or course_flags.get("worsening")
        or course_flags.get("new_unexplained_feature")
    )
    chronic_warning = None
    if chronic and (course_flags.get("new_unexplained_feature") or course_flags.get("attributed_only_to_chronic")):
        chronic_warning = (
            f"既往慢病（{'、'.join(chronic)}）与本次新发或异常表现必须分开解释，不得仅归因于旧病或机械沿用原诊断。"
        )
    rethink_note = None
    if force_rethink:
        rethink_note = (
            f"因存在症状反复、治疗无效、加重或新发未解释线索"
            + (f"（此前诊断：{prior_dx}）" if prior_dx else "")
            + "，必须重新评估病因与必排危险，不可机械沿用既往诊断。"
        )

    # 6. Active special population guidance & specialty referral boundaries
    active_pop_notes = {k: POPULATION_RULES[k] for k in sorted(pop_set) if k in POPULATION_RULES}
    referral_notes = {s: SPECIALTY_BOUNDARIES[s] for s in cc["specialty_links"] if s in SPECIALTY_BOUNDARIES}

    # 7. Determine state & care level honestly (avoid low-risk over-referral AND avoid premature certainty!)
    if re_triage:
        state = "re_triage"
        care_level = "recheck_safety_first"
        certainty = "uncertain"
    elif func == "severely_impaired" or course_flags.get("worsening"):
        state = "hold"
        care_level = "same_day_clinic_or_er"
        certainty = "uncertain"
    elif chronic_warning or force_rethink or missing_population_questions:
        state = "hold"
        care_level = "clinic_evaluation_or_clarify"
        certainty = "uncertain"
    elif safety_questions or unanswered:
        state = "hold"
        care_level = "clarify_before_disposition"
        certainty = "uncertain"
    else:
        state = "discuss_only"
        care_level = "self_care_with_safety_net"
        certainty = "working_hypothesis_only"

    missing_critical_info = [q["fact_key"] for q in candidate_questions]

    return dict(
        chief_complaint=cc_key,
        name_zh=cc["name_zh"],
        state=state,
        care_level=care_level,
        diagnostic_certainty=certainty,
        known_facts_used=sorted(answered_keys),
        missing_critical_info=list(dict.fromkeys(missing_critical_info)),
        next_questions=next_questions,
        next_decision=dict(
            priority=("safety" if safety_questions or re_triage else "reassessment" if force_rethink
                      else "population" if missing_population_questions else "discriminator" if unanswered else "review"),
            first_unknown=next_questions[0]["fact_key"] if next_questions else None,
            action_if_answer_changes=next_questions[0]["how_answer_changes_action"] if next_questions else None,
            confirm_before_narrowing=bool(next_questions or force_rethink or state != "discuss_only"),
        ),
        common_explanations=cc["common_explanations"],
        dangerous_atypical_explanations=cc["dangerous_atypical_explanations"],
        drug_related_causes=cc["drug_related_causes"],
        cannot_rule_out_remotely=cc["cannot_rule_out_remotely"],
        test_timing_windows=cc["test_timing_windows"],
        next_steps=cc["next_steps"],
        reassessment_triggers=cc["reassessment_triggers"],
        force_rethink_etiology=force_rethink,
        rethink_note=rethink_note,
        chronic_vs_new_warning=chronic_warning,
        special_population_notes=active_pop_notes,
        specialty_referral_boundaries=referral_notes,
        evidence_ids=cc["evidence_ids"],
        probability_or_score_generated=False,
        limit="仅按结构化主诉、红旗与鉴别问题辅助梳理；不提供确诊、精确概率、置信分数或按词频/命中数排列的疾病榜单。",
    )


def schema_catalog() -> dict:
    return dict(
        modes=["catalog", "assess", "schema"],
        enums=dict(
            safety=list(SAFETIES),
            chief_complaints=sorted(CHIEF_COMPLAINTS.keys()),
            age_group=list(AGE_GROUPS),
            sex=list(SEXES),
            pregnancy_status=list(PREGNANCY_STATES),
            functional_status=list(FUNCTIONAL_STATES),
            population_flags=sorted(POPULATION_FLAGS),
        ),
        minimal_assess={
            "safety": "clear",
            "chief_complaint": "headache",
            "age_group": "adult",
            "sex": "male",
            "pregnancy_status": "not_applicable",
            "functional_status": "intact",
            "known_facts": {"onset_speed_and_pattern": "gradual_usual_tension"},
            "red_flags_present": [],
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
            _need(mode == "assess")
            raw = sys.stdin.buffer.read(LIMIT_BYTES + 1)
            _need(len(raw) <= LIMIT_BYTES)
            data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique, parse_constant=_reject_constant)
            out = assess(data)
        print(json.dumps(dict(version=VERSION, mode=mode, record=out), ensure_ascii=False))
        return 0
    except (ValueError, KeyError, TypeError, RecursionError, OSError):
        print('{"status":"unverified","reason":"invalid_triage_dx_input"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
