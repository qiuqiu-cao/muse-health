# 安装 Muse Health 14.0.0

只有用户明确要求安装或升级时才写入。完整核心安装需要宿主允许使用 Python 3.10+、写入技能目录和访问所需网站。核心十六文件无需 API 密钥、账号连接器、第三方库或常驻服务。可选本地 DICOM 文件头预检与 TID 1500 SR 读取（`scripts/dicom_local.py`）仅在用户另行授权的独立虚拟环境中安装 `integrations/requirements-dicom.txt`（`pydicom==3.0.2`、`highdicom==0.29.1`），默认不安装且缺依赖时优雅返回 `unavailable`。只操作下表十六个目标文件和安装用的临时文件。不要读取或修改私人档案、其他技能、历史、记忆、权限或全局设置。急症优先。

## 完整安装

1. 按技能列表确认原有 `muse-health` 目录。首次安装用宿主支持的位置，例如 `~/workspace/custom-skills/muse-health`。父目录必须已存在。用户只允许读网页、不能运行 Python 或没有校验能力时，跳到下方“仅使用技能正文”。不要自行安装程序或绕过限制。
2. 从本说明所在的同一 GitHub 提交取 [install.py](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/main/install.py) 到独立临时目录。固定提交时把链接的 `main` 换成对应 40 位提交号。核对下载的原始字节，SHA-256 必须等于 `f1eab786a48076fca45cf539f990c5c80163ed3d90a852eb3428a0277237c310`。不符、截断或不能确认来源，停止执行。仅限有用户授权的环境，按宿主规则审查后运行。不要将网络内容直接管道传入解释器。
3. 在临时目录使用下列命令，`TARGET` 替换为宿主确认的绝对路径，`REV` 换成同一完整提交号（只给了主分支链接时为 `main`）。示例采用上文的路径。优先使用独立参数数组。未授权升级则省略 `--upgrade`。

```sh
TARGET="$HOME/workspace/custom-skills/muse-health"
REV=main
python3 -I -B -X utf8 install.py --ref "$REV" --target "$TARGET" --upgrade
python3 -I -B -X utf8 install.py --target "$TARGET" --verify
```

安装器只允许升级已知原版的 4.3、5.0、5.1、6.0、7.0、8.0、8.1、9.0、10.0、11.0、12.0（`f4aff26`）、13.0（`2da389a`/`dd8c52b`）、前序 14.0.0 本地候选包（`28a7465`/`1201c41`/`c29b7c6`）原版完整包及 12.0/13.0/14.0.0（含 rc3） 原版合订单文件。已有相同内容就复用。自定义改动、未知旧版、链接、同名脚本冲突或校验错误时停止，保留原件并说明原因。不要改用解压或手动覆盖来规避保护。从 13.0 完整十三文件包升级时新增 `references/imaging.md`、`scripts/imaging.py`、`scripts/dicom_local.py` 并更新 `SKILL.md`、`references/diagnosis.md`、`references/evidence.md` 及 `scripts/review.py`，保留其余九个原组件。更新前校验十六项，逐文件替换，最后写技能正文。异常会尝试回滚，断电或并发写入不保证恢复。失败后先检查文件，不运行未验证的代码。

| 目标文件 | SHA-256，按原始字节 |
| --- | --- |
| `SKILL.md` | `7e39eb057eab6df491d68aae98dab2bac402e55c706fd82788346c637702b3df` |
| `references/evidence.md` | `aec3a80e8236702de3d18af20c06313340fd7f0306215e6e5c60aaea76c4f51e` |
| `references/wellness.md` | `ab3b1ae739281753e53ccddb2b9605dc646d298c431f3873f3b80154c712294e` |
| `references/medicines.md` | `edaa86c01d8351882e36733a85e0e817e18f8200f7c0d4515b9280a7d6fc1d3e` |
| `references/diagnosis.md` | `2159ca31bcd79a02bc4528cbf5fcabeaefecfeda0d1e3a016b69b37856cfa41b` |
| `references/imaging.md` | `f94f194668409b77b0794f6d78b127d70f3427250e12217f1f90f08fc61c7b30` |
| `scripts/review.py` | `c67c251e3656dd84ea8e42559b71dbb3eea3162344be8263b430e493e77a8fd0` |
| `scripts/imaging.py` | `0de8c0566befd811ecd64abdeb6bafa9e127bfb9fc8eff3be5f9a39a2d0f86aa` |
| `scripts/dicom_local.py` | `acfe4c69dc131b9086123d69f2faefdc0a07f6ce83b1c5b5351432a0ec813f36` |
| `scripts/catalog.json.gz` | `a1746231fc64b0d95e8e3fb238cc1fa9673ae85ac15ec2e82ed1091be9a4337b` |
| `scripts/tcm.py` | `bc53d0e89fbc0d7c40c7050fc8f40004b37fc257583ab2eaf9670d7a0b7905de` |
| `scripts/library.py` | `3cdbdbcc039a706e30ddc2c14cb691e6bdfc6fc8b7fd2372f7966b74a1df8883` |
| `scripts/clinical.py` | `01a8ea975434d769d0f280b372914f5c9f062b50e0d54234060eeb0d13adb6d0` |
| `scripts/muse_db.py` | `fc6702572cea369ffcbdf5b6e87dc2678bbbd1d6df7d715984776ce37dcaac17` |
| `scripts/source_check.py` | `0143a1ffa4b7df9f67321079fe239be46a20805e70c14b3a1e1bc45d9d2be993` |
| `scripts/hk_registry.py` | `83684362dc47f3721dda85afb54ea4e9e940d450a147225493f0e4a2b5959491` |

**手动初装**　如宿主支持上传技能包，亦可用[十六文件 ZIP](https://github.com/qiuqiu-cao/muse-health/releases/download/v14.0.0/muse-health-14.0.0.zip)，SHA-256 为 `d42f2987e438483cd2d3e0fd3034f5444505535f997dfa779f620b3524f2cbd5`。先核摘要和清单，仅解压到空的独立目录，避免重复嵌套 `muse-health`。核对十六项后按宿主支持的方式导入，不能覆盖已有目录。不要上传整个源码仓库。哈希用于校验文件一致性，需信任所选发布来源。

## 可选隔离 DICOM 扩展环境（非核心依赖）

默认 16 文件包**不包含且不要求**任何第三方包。仅当需要本机离线核查已授权、去身份 DICOM 文件夹或 TID 1500 SR 文件时，在独立虚拟环境安装锁定依赖：

```sh
python3 -m venv "$VENV"
"$VENV/bin/python" -m pip install --only-binary=:all: -r integrations/requirements-dicom.txt
"$VENV/bin/python" -I -B -X utf8 "$TARGET/scripts/dicom_local.py" capability
"$VENV/bin/python" -I -B -X utf8 "$TARGET/scripts/dicom_local.py" preflight --root "$AUTHORIZED_ROOT" --input "$SERIES_DIR"
```

注意：`dicom_local.py` 绝不读取像素数组、绝不联网、绝不修改原件、拒绝符号链接/NTFS 联接点/重解析点/硬链接/归档文件，且不会在 `stdout`/`stderr` 回显路径、文件名、UID、身份字段值或未通过白名单校验的编码含义；仅检查文件头**不能证明像素烧录文字或私有标签已脱敏**，严禁据此外发或宣称完全匿名。

## 仅使用技能正文（单文件降级版）

仓库内 SKILL.md 是模块入口，不能单独覆盖旧版。仅支持单文件时取[合订正文](https://github.com/qiuqiu-cao/muse-health/releases/download/v14.0.0/muse-health-14.0.0-standalone.md)，校验 SHA-256 `ab3464b8a3d4068f27c490338b274b94151e712ba349115b0a5570938af36c8d`、YAML 头的 `name: muse-health`、中文描述、“何时调用随附的数据库查询”和末行版本校验词（`文件末行 · muse-health 14.0.0 · 校验词「澄镜明辨」`）。无哈希能力时只在本次对话使用完整文本，注明未验证哈希。只有已授权且支持单文件安装、可核实目标和哈希时才保存为同名文件。更新只限已核实的未改动旧版，仅限原来只装了单文件的目录，已有完整安装不要混装。前序 14.0.0 本地候选合订版摘要为 `ba7017083554040bc74034599c370e75d36f00e22cb891b064bd6e3909892440`（rc3）、 `58dc886aaf213b9fc4ab10cf944d5ec4bb6f8702b4353d6c1e120365c2c35a7a`（`1201c41`）及 `4d42e28d69e9a7d78d01a918d2b0df7eb00f0e3504330908ef6c2874171830bb`（`28a7465`），13.0 单文件原版摘要为 `6df684e7127053400dd70f24a58408a7b1607fa7b39b1414b3c5314bb63a1240`（`dd8c52b`）及 `f04409046e9247888bd5c83d8fce9e583f76f740898bdd5d7cf6fd4117d1ff87`（`2da389a`），12.0 为 `61d94134a2218d71702ad121bcb34422e407c0c1993a94ccf051c73e6b4d156c`，11.0 为 `3e6ec0245d6075dc8297b52b7e2d96cbc09121cca675cf0dee8b9b6568c47716`，10.0 为 `ff40a931280994a8d173269911061b30f0a3a003992e952b0151932441d60e71`，9.0 为 `627eba991910dccf2c01957e63c272120f9c6c6e27800d54679ee44f61085bba`，5.0 为 `a3a10aa263cd157dece453be3880c8d396fe6fac8c815a2e3a33da3e37f81249`。保留其他文件，回读核验。无持久化能力则直接在对话使用。只能看摘要或内容被截断就报告无法完整启用。单文件走内嵌七步手工对账与原文网页核查，不能报告脚本已接入。

## 验收

- 从目标位置回读技能正文，按末尾要求做“健康助手自检”，核对末行 `14.0.0` 与校验词「澄镜明辨」。保留三行，注明安装方式、回读与注册情况。没有跨对话实际记录，写“自动调用未验证”。
- 用户允许时另做“数据库自检”。完整版核对上表十六项后，在实际安装位置执行以下两条。用公开样本，不携带任何用户资料。若仅能用网页，按技能正文测试并明确标记为网页。没有联网授权就报告未验证。

```sh
python3 -I -B -X utf8 "$TARGET/scripts/muse_db.py" probe
python3 -I -B -X utf8 "$TARGET/scripts/muse_db.py" cn-history H42020607
```

逐项报告 PubMed、DailyMed、香港卫生署的实际返回、访问方式和失败原因。两张大陆历史公示单列。连接失败或部分成功也要读取输出，不把任何示例、预期值或其他环境的结果充作本次结果。不根据数据库连通性推断临床能力。

**v14 影像报告与单一事实对账自检**　核对十六项后从真实技能目录调用以下离线命令（全为虚构匿名输入，不写文件、不联网；向真实用户答复时须译为自然中文）：

```sh
python3 -I -B -X utf8 "$TARGET/scripts/imaging.py" schema
python3 -I -B -X utf8 "$TARGET/scripts/dicom_local.py" capability
python3 -I -B -X utf8 "$TARGET/scripts/review.py" schema
python3 -I -B -X utf8 "$TARGET/scripts/clinical.py" catalog
python3 -I -B -X utf8 "$TARGET/scripts/tcm.py" catalog
```

| 脚本与模式 | 标准输入（虚构示例） | 核对重点 |
| --- | --- | --- |
| `imaging.py compare` | 两份 CT 报告（`2026-06-01` `0.6 cm` vs `2026-12-01` `8 mm`，同病灶轴位长径，另附 `report_change_claim="stable"`） | 精确换算 `6 mm` → `8 mm`（差 `2 mm`），检出 `report_text_numeric_conflict` 并阻断为 `needs_review` |
| `imaging.py validate` | `dicom_summary={"verdict":"warn","deidentification_claim":"verified_full"}` | 忽略自报完全脱敏声明，返回 `hold` 与 `dicom_pixel_phi_unchecked`、`dicom_preflight_warnings` |
| `dicom_local.py preflight` | 无 `pydicom` 环境下运行 | 返回退出码 `3`、`status="unavailable"`、`stderr` 为空 |
| `review.py reconcile` | `{"consult":{"subject":"self","episode":"E1","revision":1,"safety":"clear","goal":"medication"},"facts":[{"id":"F1","subject":"self","time":"T0","value":"box","unit":"box","source":"user","status":"affirmed"}],"rx":{"current":[["x1"]],"planned":[["x2"]]},"exposure":{"events":[{"event":1,"ago":null,"state":"unknown","mg":null,"units":null}]},"claimed_reviews":{"interactions":"reviewed","exposure":"reviewed","evidence":"reviewed"}}` | 返回 `hold`，检出 `rx_uncovered`、`exposure_unresolved` 与 `contradicted_self_report`，不被自报绕过 |
| `clinical.py exposure_multi` | `{"subject":"self","products":[{"product_id":"P1","identity_state":"fields_agree","concentration_changed":false,"ingredients":[["acetaminophen","500","mg","1","片"]]}],"events":[{"event":1,"subject":"self","product_id":"P1","subitem_id":null,"same_as":null,"state":"taken","ago":120,"quantity":"1","unit":"片"},{"event":2,"subject":"self","product_id":"P1","subitem_id":null,"same_as":1,"state":"taken","ago":120,"quantity":"1","unit":"片"},{"event":3,"subject":"self","product_id":"P1","subitem_id":null,"same_as":null,"state":"planned","ago":0,"quantity":"1","unit":"片"}]}` | 准确去重事件 2、排除计划事件 3，已知小计 `500` mg 且不反推剩余量 |
| `clinical.py workfit` | `{"ingredients":["chlorpheniramine","cetirizine","fexofenadine"],"tasks":["meeting_or_speech","driving"],"first_dose":true,"sleep_deprived":false,"demands_zero_drowsiness_guarantee":true}` | 正确三层分级并拒绝零困倦/安全开车保证 |
| `tcm.py integrate` | `{"safety":"clear","current_meds":["cyclosporine"],"tcm_items":[{"name":"黄芪","tier":"concentrated_extract","species":"Astragalus membranaceus","part":"根","processing":"提取物","form":"胶囊","taken":"planned"}],"restrictions_checked":true,"prescription_requested":false}` | 返回 `hold_addition` 与 `class_or_mechanistic_inference` 证据分层 |
| `tcm.py integrate`（四诊边界） | `{"safety":"clear","current_meds":[],"tcm_items":[],"restrictions_checked":true,"prescription_requested":true,"constitution_report":"report","clinician_syndrome":"none","four_exams":{"inspection":true,"auscultation":false,"inquiry":false,"palpation":false,"tongue_photo_only":true}}` | 返回 `no_syndrome_or_prescription`，列出缺失四诊并保留安全生活退路 |

**保留组件验核**　`library.py`（保留 `12.0.0`）、`catalog.json.gz`、`hk_registry.py`、`source_check.py`、`tcm.py`、`clinical.py`、`muse_db.py` 与旧版兼容模式仍按上表十六项摘要校验后复用。

## 回滚到 13.0.0 或 12.0.0

如需回退，取 `dev/v13.0.0` 提交 `dd8c52b`（或 `v12.0.0` 提交 `f4aff260db4d5b94d0008f098bfa7e74460b6cef`，其原版 `install.py` SHA-256 `ebee997b9534f2fceeac3c84d2b997f338584d58689174b438a32adb14c0b469`）对应的原版安装器与十三文件包，先备份保留非技能文件后安装到干净目录并执行 `--verify`。不要写入或读取私人健康档案。
