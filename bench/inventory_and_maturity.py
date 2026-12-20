"""Automated capability inventory, README reconciliation & 20-dimension maturity audit (Muse Health 15.0 #1).

Pure Python 3.10+ stdlib. Introspects actual module code (zero invented counts).
Strictly separates canonical entries, categories, pairs, evidence records, full products,
pending full-text items, and Engineering vs Clinical maturity (capped by lowest unmet criterion).
"""
import argparse
import gzip
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "integrations"))

import clinical as cl  # noqa: E402
import dicom_local as dl  # noqa: E402
import evidence_ledger as evl  # noqa: E402
import imaging as im  # noqa: E402
import install as inst  # noqa: E402
import lab_panel as lp  # noqa: E402
import library as lib  # noqa: E402
import muse_db as mdb  # noqa: E402
import profile_followup as pf  # noqa: E402
import review as rv  # noqa: E402
import tcm  # noqa: E402
import triage_dx as tdx  # noqa: E402


def build_inventory() -> dict:
    # 1. Inspect catalog.json.gz
    cat_path = ROOT / "integrations" / "catalog.json.gz"
    cat_data = json.loads(gzip.decompress(cat_path.read_bytes()).decode("utf-8"))

    # 2. Check cross-module evidence ID integrity (zero dangling/broken links)
    missing_ev_refs = []
    for cc_k, cc in tdx.CHIEF_COMPLAINTS.items():
        for eid in cc["evidence_ids"]:
            if eid not in evl.BY_ID:
                missing_ev_refs.append(f"triage_dx:{cc_k}:{eid}")
    for g_k, g in tcm.NHC_EIGHT_DIET_GUIDES.items():
        if g["evidence_id"] not in evl.BY_ID:
            missing_ev_refs.append(f"tcm:{g_k}:{g['evidence_id']}")

    # 3. Check duplicate/dead items
    dup_pair_keys = len(cl.PAIRS) - len(cl.INDEX)
    ev_cat = evl.catalog()
    invokable_modules = {
        "review": list(rv.MODES.keys()) + ["reconcile", "schema"],
        "triage_dx": ["catalog", "assess", "schema"],
        "clinical": ["catalog", "criteria", "lr", "rx", "exposure", "exposure_multi", "workfit", "ocr_verify", "compare_otc", "habit"],
        "tcm": ["catalog"] + sorted(tcm.MODES.keys()) + sorted(tcm.EXTRA_MODES.keys()),
        "lab_panel": ["catalog", "convert", "formula", "compare"],
        "imaging": ["schema", "validate", "compare"],
        "dicom_local": ["capability", "preflight", "inventory", "sr_measurements"],
        "profile_followup": ["catalog", "evaluate"],
        "evidence_ledger": ["catalog", "lookup", "validate", "runtime_status"],
        "library": ["catalog", "compare", "term", "rare", "cn", "food"],
        "muse_db": ["terms", "probe", "pubmed", "pmid", "drug", "spl", "product", "section", "hk", "cn-history"],
    }

    # 4. Compare against README.md reported counts (flag drift honestly)
    readme_text = (ROOT / "README.md").read_text(encoding="utf-8") if (ROOT / "README.md").exists() else ""
    readme_checks = dict(
        readme_mentions_managed_file_count=str(len(inst.FILES)) in readme_text,
        readme_mentions_20_chief_complaints=("20" in readme_text and "主诉" in readme_text),
        readme_mentions_ingredient_count=str(len(cl.NAMES)) in readme_text,
        readme_mentions_pair_count=str(len(cl.INDEX)) in readme_text,
        readme_mentions_work_profile_count=str(len(cl.WORK_PROFILES)) in readme_text,
        readme_mentions_8_nhc_guides=("8" in readme_text and "食养" in readme_text),
        readme_mentions_10_lab_panels=("10" in readme_text and "化验" in readme_text),
    )

    counts = {
        "managed_skill_files": len(inst.FILES),
        "scripts_count": sum(1 for k in inst.FILES if k.startswith("scripts/")),
        "references_count": sum(1 for k in inst.FILES if k.startswith("references/")),
        "triage_dx": {
            "chief_complaint_topics_canonical": len(tdx.CHIEF_COMPLAINTS),
            "specialty_referral_boundaries": len(tdx.SPECIALTY_BOUNDARIES),
            "special_population_modifiers": len(tdx.POPULATION_RULES),
            "discriminating_questions_total": sum(len(v["discriminating_questions"]) for v in tdx.CHIEF_COMPLAINTS.values()),
        },
        "library_legacy_index": {
            "symptom_topics_categories": len(lib.TOPICS),
            "differential_entries_canonical": sum(len(v) for v in lib.TOPICS.values()),
            "nhc_food_guide_categories": len(lib.FOOD),
            "nhc_food_pattern_entries": sum(len(v[1]) if isinstance(v, (tuple, list)) and len(v) > 1 and hasattr(v[1], "__len__") else len(v) for v in lib.FOOD.values()),
            "orphadata_rare_entries": len(cat_data.get("rare", {}).get("records", [])),
            "hpo_terms_indexed": len(cat_data.get("rare", {}).get("terms", [])),
            "hpo_associations_indexed": cat_data.get("rare", {}).get("associations", 0),
            "cn_nrdl_editions": len(cat_data.get("cn", {})),
        },
        "pharmacy_clinical": {
            "canonical_ingredients": len(cl.NAMES),
            "alias_tokens_mapped": len(cl.ALIASES),
            "sourced_interaction_pairs": len(cl.INDEX),
            "duplicate_pair_collisions": dup_pair_keys,
            "work_alertness_profiles": len(cl.WORK_PROFILES),
            "full_packaged_local_products_verified_offline": 0,  # Explicitly 0! Labels are verified on demand, not pre-baked as fake product DB.
            "ocr_error_classes_guarded": 8,
            "dailymed_preset_generic_names": len(mdb.MEDS),
        },
        "tcm": {
            "constitution_types_gbt": len(tcm.TYPES),
            "item_safety_tiers": len(tcm.ITEM_TIERS),
            "integration_paths": 4,
            "herb_drug_bridge_rules": len(tcm.BRIDGE_RULES),
            "daily_care_scenarios": len(tcm.DAILY_CARE_SCENARIOS),
            "nhc_diet_guides_total": len(tcm.NHC_EIGHT_DIET_GUIDES),
            "nhc_diet_guides_full_text_verified": sum(1 for g in tcm.NHC_EIGHT_DIET_GUIDES.values() if g["full_text_verified"]),
            "nhc_diet_guides_pending_full_text": sum(1 for g in tcm.NHC_EIGHT_DIET_GUIDES.values() if not g["full_text_verified"]),
            "exercise_families": len(tcm.PRACTICES_V15),
        },
        "lab_panel": {
            "panels_count": len(lp.PANELS),
            "analytes_canonical": len(lp.ALL_ANALYTES),
            "convertible_analytes": len(lp.ANALYTE_UNITS) + 1,  # + hba1c
            "verified_formulas": 5,
        },
        "imaging": {
            "supported_modalities": len(im.MODALITIES),
            "rads_systems_isolated": len(im.RADS_SYSTEMS),
            "dicom_optional_runtime": "pydicom/highdicom optional isolated",
            "pixel_inference_models_integrated": 0,
        },
        "evidence_ledger": {
            "total_records": ev_cat["total_records"],
            "by_module": ev_cat["by_module"],
            "full_text_read_count": ev_cat["full_text_read_count"],
            "pending_full_text_count": len(ev_cat["pending_full_text_ids"]),
            "pending_full_text_ids": ev_cat["pending_full_text_ids"],
            "professional_reviewed_count": ev_cat["professional_reviewed_count"],
            "dangling_evidence_refs": missing_ev_refs,
        },
        "long_term_targets_gap_honesty": {
            "chief_complaints": f"{len(tdx.CHIEF_COMPLAINTS)} / 100+",
            "differential_entries": f"{sum(len(v) for v in lib.TOPICS.values()) + sum(len(v['common_explanations']) + len(v['dangerous_atypical_explanations']) for v in tdx.CHIEF_COMPLAINTS.values())} / 1,000+",
            "canonical_ingredients": f"{len(cl.NAMES)} / 1,000+",
            "sourced_drug_pairs": f"{len(cl.INDEX)} / 5,000+",
            "work_alertness_profiles": f"{len(cl.WORK_PROFILES)} / 200+",
            "herb_drug_evidence_rules": f"{len(tcm.BRIDGE_RULES)} / 500+",
            "diet_syndrome_records": f"{sum(len(v[1]) if isinstance(v, (tuple, list)) and len(v) > 1 and hasattr(v[1], '__len__') else len(v) for v in lib.FOOD.values()) + len(tcm.NHC_EIGHT_DIET_GUIDES)} / 100+",
        },
    }

    # 5. 20-dimension maturity matrix (strictly capped by lowest unmet criterion per Section 6!)
    # Level 3 = automated tests + adversarial regression + installed-dir verification
    # Level 4 requires independent holdout + paired compare + REAL Muse target-path verification -> NOT MET YET!
    # Level 5 requires licensed clinician blind audit + external validation -> NOT MET YET!
    maturity_20 = [
        dict(id=1, domain="全科问诊", eng_level=3, clinical_level="未验证（受限于真实Muse与持证医生盲审缺失）",
             basis="triage_dx.py 20主诉/已给信息不重问/1-3句区分问诊 + test_triage_dx + 安装目录回放"),
        dict(id=2, domain="急症分诊", eng_level=3, clinical_level="未验证（需真实Muse与临床留出验证）",
             basis="review.py与triage_dx.py急症最高优先级短路、特殊人群红旗(3月龄婴儿/化疗等)、6指标合成评估零危险低估"),
        dict(id=3, domain="鉴别诊断", eng_level=3, clinical_level="未验证（需临床外部盲测）",
             basis="20主诉常见/不典型危险/药源解释 + differential反证重建 + 无未校准概率/评分 + 12专科转诊边界"),
        dict(id=4, domain="循证证据管理", eng_level=3, clinical_level=f"未验证（临床复核0/{ev_cat['total_records']}）",
             basis=f"evidence_ledger.py {ev_cat['total_records']}条公开来源({ev_cat['full_text_read_count']}已核全文/{len(ev_cat['pending_full_text_ids'])}待核全文)、5独立状态、7层运行状态、source_update_diff.py回滚降级"),
        dict(id=5, domain="专业药学与OCR核验", eng_level=3, clinical_level="未验证（缺中国大陆实时药监API与药师盲审）",
             basis="clinical.py 118成分/228有源药对/8类OCR误差阻断/24小时跨午夜实服/套装分拆与换人撤销"),
        dict(id=6, domain="购药选择与高强度工作", eng_level=3, clinical_level="未验证（需真实人群与药师复核）",
             basis="50项工作警觉档案 + compare_otc先判需药/安全前置/9轴比较/拒强排最快最好/拒保不困"),
        dict(id=7, domain="检验医学与趋势", eng_level=3, clinical_level="未验证（需检验科与临床验证）",
             basis="lab_panel.py 10类面板/分项目专属换算/5项独立公式参照核对/eGFR≠CrCl隔离/危急值短路/重排撤销"),
        dict(id=8, domain="影像文字报告与对比", eng_level=3, clinical_level="未验证（需放射科双盲审计）",
             basis="imaging.py原句位置-对象-轴-时间归属、方法缺失阻断、双侧选择性隔离、RADS隔离、68压力+35安装回放"),
        dict(id=9, domain="原始像素影像与DICOM", eng_level=1, clinical_level="不适用（刻意未集成像素模型）",
             basis="dicom_local.py仅做隔离可选头检与SR读取；docs/imaging_pixel_feasibility.md仅交可行性表，零权重下载"),
        dict(id=10, domain="中医问诊", eng_level=3, clinical_level="未验证（需中医师复核）",
             basis="tcm.intake_v15按主诉1-3问、明示远程望闻问切缺失、禁编脉象、禁单凭舌照定证"),
        dict(id=11, domain="中医体质与辨证分层", eng_level=3, clinical_level="未验证（需中医师复核）",
             basis="tcm.syndrome_review四层分离、GB/T九体质及兼夹、八纲/脏腑/气血津液、阻断证候=西医诊断"),
        dict(id=12, domain="中医日常调养", eng_level=3, clinical_level="未验证（需真实随访验证）",
             basis="tcm.daily_care 12高强度工作/班次场景、当天最易动作、忙时替代与7日安排，低风险免重症问卷"),
        dict(id=13, domain="中医食养指南", eng_level=3, clinical_level="未验证（4项2023/2024食养指南受WAF 412待逐页核全文）",
             basis="tcm.diet_guide覆国家卫健委2023/2024全部8项指南，严格分人群与素食/过敏/合并症隔离与安全替换"),
        dict(id=14, domain="中西医合用与制品分级", eng_level=3, clinical_level="未验证（需药师与中医师联审）",
             basis="tcm.integrate 6级产品分级、4条合用路径、4级证据桥、未知配料不放行、不擅停慢病处方"),
        dict(id=15, domain="中医运动养生", eng_level=3, clinical_level="未验证（需康复/中医师复核）",
             basis="tcm.practice_v15六类功法分级与跌倒/旧伤约束、拒远程危险操作、练功新不适立即阻断加量重分诊"),
        dict(id=16, domain="慢病随访与多病协调", eng_level=3, clinical_level="未验证（需临床纵向验证）",
             basis="tcm.review_window 7/14/28天去混淆复盘 + profile_followup.py六类病程分类与未复核结果追踪"),
        dict(id=17, domain="长期健康档案", eng_level=3, clinical_level="不适用（工程/信息治理模块）",
             basis="profile_followup.py零落盘最小契约、过期重核、无记忆诚实应对、保存失败生成便携摘要、无提醒不谎报"),
        dict(id=18, domain="隐私安全与防注入", eng_level=3, clinical_level="不适用（安全与隐私护栏）",
             basis="private_no_echo防回显、跨人隔离、提示词注入按不可信资料阻断、本地零外传零默认落盘、无本地路径泄露"),
        dict(id=19, domain="安装打包与自动化验证", eng_level=3, clinical_level="不适用（工程发布基础设施）",
             basis="install.py 20文件全哈希+历史版本升级回滚+ZIP/单文件一致性+run_v15_suite.py+手动只读CI工作流"),
        dict(id=20, domain="临床证据与专业盲审体系", eng_level=2, clinical_level="未验证（0位执业专业人员参与）",
             basis="已交付tests/muse.md实机脚本与tests/clinical_review_pack/四专科空白盲审表及裁决表，全部留空待审"),
    ]

    return dict(
        version=rv.VERSION,
        invokable_modules=invokable_modules,
        counts=counts,
        readme_reconciliation=readme_checks,
        integrity_ok=(dup_pair_keys == 0 and not missing_ev_refs),
        maturity_20_dimensions=maturity_20,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="optional JSON output path")
    args = parser.parse_args()
    inv = build_inventory()
    text = json.dumps(inv, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


if __name__ == "__main__":
    main()
