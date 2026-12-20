# Third-Party Notices & Open-Source Adaptation Register (Muse Health 14.0 / 15.0.0-rc2)

本文件记录 Muse Health 14.0 及 15.0.0-rc2 实际核查、获取并适配的开源项目、权威公开来源、固定提交号/发行版、文件 SHA-256、许可证条款、复用方式与修改边界。严格区分“参考流程”“改编复用源代码”“调用隔离安装库”与“未接入/未运行”。

## 0. v15.0.0-rc2 新增公开医学来源与刻意未引入项（2026-12-19 实测核验）

- **新增零第三方依赖核心脚本**：`integrations/evidence_ledger.py`、`triage_dx.py`、`lab_panel.py`、`profile_followup.py` 及 `bench/source_update_diff.py`、`inventory_and_maturity.py`、`run_v15_suite.py` 均为本项目原创纯 Python 3.10+ 标准库实现，未复制第三方闭源/受限题库或未授权代码。
- **公开权威来源（均经实测访问并登记于 `integrations/evidence_ledger.py`，共 65 条）**：
  - 临床与分诊指南：NICE（CG95、NG127、NG143、NG203、NG253 等）、NHS Health A-Z 症状与药物公开页、CDC 临床指导页（均实测 HTTP 200）。
  - 检验公式与干预文献（经 `integrations/muse_db.py pmid` 实测核验 PubMed XML）：CKD-EPI 2021（Inker 等，NEJM 2021，PMID `34554658`）、Cockcroft-Gault（1976，PMID `1244564`）、IFCC-NGSP HbA1c 主方程（Hoelzel 等，2004，PMID `14709644`，DOI `10.1373/clinchem.2003.024802`）、Friedewald LDL（1972，PMID `4337382`）、生物素干扰甲功免疫检测（PMID `36889777`）。
  - 治理与数据标准：WHO 2024 多模态大模型伦理与治理指南（实测 HTTP 200）、BMJ 2024 医疗 AI 生命周期评估参考（`bmj-2024-081554`）、Orphadata HPO（CC BY 4.0，实测 HTTP 200）。
  - 国家卫健委食养指南：2023/2024 全部 8 项指南已登记官方来源；其中 4 项已完成 PDF 逐页核验，另 4 项（儿童青少年生长迟缓、成人肥胖、儿童青少年肥胖、慢性肾脏病）因 `nhc.gov.cn` 返回 HTTP 412 WAF 拦截而诚实标注 `full_text_read=false` 待人工核验全文。
- **刻意未引入项**：任何像素级医学影像推理模型（TorchXRayVision、MONAI、nnU-Net v2、TotalSegmentator、VLM 直看截图等，详见 `docs/imaging_pixel_feasibility.md`）、NMPA 绕过验证码抓取器、任何第三方收费 API 或私密病历接口。

## 1. 上游 Skill 与代码（已实际获取并逐项核查）

| 上游项目与固定提交 | 文件路径 | 上游 SHA-256 | 许可证 | 复用类型 | 本地适配与修改说明 | 联网/写入行为 |
| --- | --- | --- | --- | --- | --- | --- |
| [OpenMed](https://github.com/maziyarpanahi/openmed/tree/d107fec6d7e741b203c2f756bfcf8e2c307a61ca) (`d107fec6…`) | `skills/structuring-radiology-reports/SKILL.md` | `8d3f7ce6fd362e90887f09fd7f7f8b9865d5c2ae39e17ef59cb4ca1c41be970a` | Apache-2.0（`LICENSE` SHA-256 `c71d239d…`） | 参考流程（未引入 OpenMed 模型权重） | 借鉴分节（技术/对比/所见/印象/建议）、原句偏移溯源、侧别绑定、单位与 RADS 控制值域；中文多句否定/不确定词、修订 DAG、`exam_date` 排序与安全短路在 `integrations/imaging.py` 原生重写 | 零联网、零写盘 |
| [OpenMed](https://github.com/maziyarpanahi/openmed/tree/d107fec6d7e741b203c2f756bfcf8e2c307a61ca) (`d107fec6…`) | `skills/extracting-dicom-metadata/SKILL.md` | `98af880320ca169b9de779a4d9d963b74916c1a7a37680e549b3ce4cd9df7cdf` | Apache-2.0 | 参考流程 | 借鉴标准 PHI 字段与自由文本头标签存在性清点，**不回显任何标签值**，不把自由文本直接交给模型 | 零联网、零写盘 |
| [K-Dense scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/157fc7be3a4b6784821be0b58fa19d69b26990e0) (`157fc7be…`) | `skills/pydicom/SKILL.md`、`scripts/_common.py`、`scripts/dicom_inventory.py`、`scripts/transfer_syntax_inspector.py` | `SKILL.md` `e42c3568…`；`_common.py` `58d1f837…`；`dicom_inventory.py` `dc087b39…`；`transfer_syntax_inspector.py` `952e06fc…` | MIT（`LICENSE.md` SHA-256 `09b02a3c…`） | 改编复用源代码（主安全框架） | 复用 `integrations/dicom_local.py` 中的 `--root` 目录越界拦截、拒绝软/硬链接与归档、文件数/字节/深度/超时边界、传输语法与元信息校验、`file_id` 匿名计数及脱敏错误思路；移除写盘/自动匿名改写/像素渲染选项，改为懒加载依赖 | 零联网、零写盘 |
| [NVIDIA medical-AI-skills](https://github.com/NVIDIA-Medtech/medical-AI-skills/tree/08c4e0d91143d4c9c1b7ee100283cc6865528d4e) (`08c4e0d9…`) | `skills/dicom-metadata-extract/scripts/extract_metadata.py`、`skills/dicom-series-preflight/scripts/preflight_series.py` | `extract_metadata.py` `cb9efdaa…`；`preflight_series.py` `e0c7a84a…` | 双许可：源代码 **Apache-2.0**；文档/技能/资产 **CC-BY-4.0**（`LICENSE` SHA-256 `79a6a786…`） | 改编复用源代码思路（交叉验证） | 借鉴标准 PHI 字段子集、`ImageOrientationPatient` 几何法向量判定、`PixelSpacing`/行列/多帧/压缩传输语法检查及 `pass/warn/fail` 分级；**修改**：剥离 `typer`/`nibabel` 强依赖改纯 Python 向量叉乘，彻底移除输出中的 `path`/`StudyInstanceUID`/`SeriesInstanceUID`/`phi_tags` 值，增加多检查隔离、空间法向量排序与不均匀切片间距检测 | 零联网、零写盘 |

> **未引入项与原因**：`NVIDIA dicom-series-to-volume` 需读取像素并写 NIfTI 文件，超出默认报告问答边界；`SimpleITK`、`OHIF`、`3D Slicer`、`MONAI`、`TotalSegmentator`、`NV-Reason-CT`、`NV-Reason-CXR` 属 P2 研究/阅片环境组件，默认未安装、未接入、未声称运行能力。

## 2. 可选隔离环境第三方库（核心 16 文件不强依赖）

仅在用户显式启用 `scripts/dicom_local.py` 时，于独立虚拟环境按 `integrations/requirements-dicom.txt` 安装：

| 包名 | 锁定版本 | 已核许可证 | 用途 | 实际状态 |
| --- | --- | --- | --- | --- |
| `pydicom` | `3.0.2` | MIT | 本地只读 DICOM 文件头解析（含 CVE-2026-32711 修复） | 已在独立测试 venv 安装并实测 D01–D06 |
| `highdicom` | `0.29.1` | MIT | 解析受支持的 TID 1500 `MeasurementReport` 结构化测量 | 已在独立测试 venv 安装并实测 D05 |
| `numpy` | `2.5.5` | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | `highdicom` 依赖 | 独立测试 venv 实测 |
| `pillow` | `12.3.0` | MIT-CMU | `highdicom` 依赖 | 独立测试 venv 实测 |
| `pyjpegls` | `1.5.1` | MIT | `highdicom` 依赖 | 独立测试 venv 实测 |
| `packaging` | `26.4` | Apache-2.0 OR BSD-2-Clause | 运行时依赖 | 独立测试 venv 实测 |
| `typing_extensions` | `4.16.0` | PSF-2.0 | 运行时依赖 | 独立测试 venv 实测 |

## 3. 保留的 13.x 既有开源来源与参考标准

其余既有组件与来源（MeDxAgent、LIRICAL、BioMCP、Pharmacy MCP、MediWise、CARE-Bench、Orphadata/HPO CC BY 4.0、herbal-interaction-data CC BY-SA 4.0）维持 `integrations/README.md` 原有固定提交与许可证约束。新增权威影像参考网页（均于 2026-12-19 实测 HTTP 200）：
- [RadiologyInfo — All About Your Radiology Report](https://www.radiologyinfo.org/en/info/all-about-your-radiology-report)
- [ACR Reporting and Data Systems](https://www.acr.org/Clinical-Resources/Clinical-Tools-and-Reference/Reporting-and-Data-Systems)（[BI-RADS](https://www.acr.org/Clinical-Resources/Clinical-Tools-and-Reference/Reporting-and-Data-Systems/BI-RADS) / [TI-RADS](https://www.acr.org/Clinical-Resources/Clinical-Tools-and-Reference/Reporting-and-Data-Systems/TI-RADS) / [Lung-RADS](https://www.acr.org/Clinical-Resources/Clinical-Tools-and-Reference/Reporting-and-Data-Systems/Lung-RADS)）
- [DICOM PS3.15 Annex E](https://dicom.nema.org/medical/dicom/current/output/chtml/part15/chapter_E.html)
- [RadLex](https://radlex.org/)、[HL7 FHIR R4 DiagnosticReport](https://hl7.org/fhir/R4/diagnosticreport.html)

注：`https://www.rsna.org/practice-tools/data-tools-and-standards/radreport-template-library` 于 2026-12-19 实测返回 HTTP 404，已不作为现行引用；`https://highdicom.readthedocs.io/en/stable/tid1500parsing.html` 遇 HTTP 429 限流，API 签名直接通过本地已安装的 `highdicom 0.29.1` 实测核验。

## NLM RxNorm

This product uses publicly available data from the U.S. National Library of Medicine (NLM), National Institutes of Health, Department of Health and Human Services; NLM is not responsible for the product and does not endorse or recommend this or any other product.

[RxNav terms](https://lhncbc.nlm.nih.gov/RxNav/TermsofService.html) · [RxNorm](https://www.nlm.nih.gov/research/umls/rxnorm/). The offline excerpt contains brand and ingredient identifiers for reference only. No live requests during name checking.
