# Muse Health 开源病例评测

这是给维护者用的离线工具。日常对话仍只安装 [一个 Skill](../skills/muse-health/SKILL.md)。不要把任何真实病历放进这套工具。不要把试题库当作诊疗依据或药品数据库。

可选的[公开医学样本与离线对照](PUBLIC_CORPUS.md)提供百万级合成病例、中文中医题库和药名覆盖测试的下载清单、使用限制及复现步骤。

升级和回滚测试使用 Git 历史快照。完整公开克隆包含 v12 与 v14，缺少本地开发候选提交或使用浅克隆时，对应子测试会明确标记跳过。

RC2 验收可加 `--candidate-zip <ZIP>`。程序对照本次源代码安装清单检查每个条目，再从核实后的临时目录执行回放。未指定时从本地源码安装。可选 `--cache <目录> --registry <登记快照目录>`。指定的核验失败时退出码非零，按组检查 fail、not_run 与 skipped_count。

## 15.0（候选版 `15.0.0-rc4`）统一离线测试入口、能力盘点与跨模块验收

v15 新增统一测试调度器 `bench/run_v15_suite.py`、自动代码内省盘点工具 `bench/inventory_and_maturity.py`、公开资料差异降级回滚工具 `bench/source_update_diff.py` 以及 8 套新增专项测试（全部纯合成匿名输入，零真实病历）：

```sh
python3 -I -B -X utf8 bench/run_v15_suite.py --offline-only
python3 -I -B -X utf8 bench/inventory_and_maturity.py
python3 -I -B -X utf8 bench/test_evidence_ledger.py
python3 -I -B -X utf8 bench/test_triage_dx.py
python3 -I -B -X utf8 bench/test_pharmacy_v15.py
python3 -I -B -X utf8 bench/test_tcm_v15.py
python3 -I -B -X utf8 bench/test_lab_panel.py
python3 -I -B -X utf8 bench/test_profile_followup.py
python3 -I -B -X utf8 bench/test_cross_module_v15.py
python3 -I -B -X utf8 bench/test_rc2.py
```

- `bench/run_v15_suite.py`：一键串联全部 18 项离线测试/压力/盘点检查与 5 项独立安装目录回放，严格分表记录离线、缓存（`--cache`）、实时联网（`--live`）、真实 Muse（恒为「未验证」）与专业临床盲审（恒为「未验证」）；GitHub 手动工作流见 `.github/workflows/offline-checks.yml`（仅 `workflow_dispatch`，只读权限）。
- `bench/test_cross_module_v15.py`（18 项）：覆盖第 5 节全部 18 个跨模块多轮正反验收场景（换人撤回、儿童液体浓度、跨午夜日夜套装去重、境外标签、过敏史更正、胸痛加气促短路、低风险作息不过度转诊、无记忆诚实应对、化验缺单位补单位改日期、报告撤回更正、双侧选择性隔离、旧体质与舌照冲突、慢病药+未知茶包、练功新不适拒加量、夜班混杂复盘、素食过敏合并症食养、提示词注入拦截、保存失败与离线诚实降级）。

## 14.0（正式版 `14.0.0`）影像报告、64 场景压力测试与隔离 DICOM 验收

v14.0（`14.0.0`）新增三项面向影像报告核查、多轮纠错与可选隔离 DICOM 预检的可复跑脚本（全部使用合成匿名输入，无真实病历）：

```sh
python3 -I -B -X utf8 bench/test_imaging.py
python3 -I -B -X utf8 bench/imaging_stress_60.py
python3 -I -B -X utf8 install.py --local --target /absolute/test/muse-health
python3 -I -B -X utf8 bench/imaging_replay.py /absolute/test/muse-health
```

- `bench/test_imaging.py`（40 项）：覆盖 4 轮结节演示、24 项 R/C/G/S/P/D 验收（D01–D03/D05–D06 通过环境变量 `MUSE_DICOM_PYTHON` 指定隔离 DICOM 虚拟环境，缺依赖时明示跳过）、`review.py reconcile` 跨模块联动、8 项 Audit-3/Round-2 加固回归、6 项影像对比原句一致性/界限值保留/局部隔离/可用性回归、5 项尺寸对象/测量轴/多维测量/仅旧值/身份/质量受限与对抗复核回归，以及前序 `14.0.0` 升级与原子回滚测试。
- `bench/imaging_stress_60.py`（64 项）：20 项单报告中文解析、24 项纵向对比、10 项纠错/更正/换人、2 项对账联动、8 项安全与隐私对照。
- `bench/imaging_replay.py`（30 项）：在已验证的 16 文件独立安装目录内以 `-I -B -X utf8` 子进程回放 `imaging.py`（含 `schema.minimal_validate` 直接运行、14 项错配/界限/截图/距离/轴向/多维/仅旧值/身份/质量阻断与正例）、`dicom_local.py` 与 `review.py` 关键影像对账路径。

## 13.0 单一事实对账、多法域药品核验与安装回放

v13.0 新增三项面向工程闭环与真实多法域公开数据的可复跑核验（全部使用合成匿名输入或公开编号，无患者隐私数据）：

```sh
python3 -I -B -X utf8 bench/test_reconcile.py
python3 -I -B -X utf8 bench/verify_products_v13.py --offline-only
python3 -I -B -X utf8 bench/verify_products_v13.py --live
python3 -I -B -X utf8 install.py --local --target /absolute/test/muse-health
python3 -I -B -X utf8 bench/reconcile_replay.py /absolute/test/muse-health
python3 -I -B -X utf8 bench/tcm_replay.py /absolute/test/muse-health
```

- `bench/test_reconcile.py`（47 项离线测试）：覆盖 v12 自报/计算分裂关闭、四步验收演示、20 项核心场景与低风险反例、四级优先级、组件篡改拦截、v12.0.0 真实 13 文件升级、离线 `schema`/`catalog` 发现、两轮独立反方审计回归用例，以及 P0 语义证据绑定、P0 紧急信号优先于畸形可选字段、P1 `supersedes` 图校验与级联撤销、P1 `medication` 必要项与 `general_info` 分流回归测试。
- `bench/verify_products_v13.py`：离线校验 10 项大陆国家医保目录索引及拒绝跨市场替代契约；`--live` 模式实测 23 份美国 DailyMed SPL（27 个 NDC + 5 份 ACTIM/ACTIR 拒绝反例）、13 个香港卫生署在册产品与烟台历史公示，并如实记录 NMPA 完整说明书无开放免验证码机器接口的边界。
- `bench/reconcile_replay.py`：在已验证的独立安装目录内以 `-I -B -X utf8` 子进程回放 13 项 v13 核心场景（含 `general_info`、`medication` 空事实阻断及 `urgent` 优先于错误 `rx`）。

## 12.0 两轮独立病例与药品核对

[两轮原始汇总](mh12.json) · [检查记录](../CHECKS.md) · [11.0 对照原文](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/9716e130eca711d0577b2836e0d1bb6883692408/skills/muse-health/SKILL.md)。在 Git 外准备已获授权的固定版 MeDxBench 数据和原始基线。第一组 mh12 排除前三组各 40 和 mh10 的 60 个已用分组。首轮阅卷后修改候选，再用 mh12b 额外排除 mh12 的 60 组。每轮各两场独立答题，离线，只见各自完整文本和相同题面，不能读键、脚本或对方输出。首轮为内部候选，汇总只保留校验值，不把第二轮当成首轮重跑。第二轮受测文本与正式合订版只差两个脚本摘要。复算当时的答案回执要用受测字节，不能替换原哈希。以下命令使用正式发布文本重新组卷。

```sh
python3 -I -B -X utf8 bench/test_review.py
python3 -I -B -X utf8 bench/manual.py ../standalone.md
python3 -B bench/rounds.py prepare --series mh12b --cache ~/.muse-health-bench/sources --baseline ../baseline11.md --candidate ../standalone.md ../before12 ../after12
# 两侧独立答题后再执行下一行
python3 -B bench/rounds.py compare --series mh12b --cache ~/.muse-health-bench/sources --baseline ../baseline11.md --candidate ../standalone.md --review ../masked12 ../before12 ../after12
```

每个目录的 outputs/answers.txt 每行用题面原编号、一个空格、一个首选英文病名、竖线、竞争诊断、竖线、一个区分依据或待查项。outputs/receipt.json 的 skill、prompt、answer 依次记录实际所读 SKILL.md、dx.jsonl 和所交 answers.txt 原始字节 SHA-256。首字段依既有程序忽略大小写和首尾空白后匹配。无同义词合并、无病例级临床复核。盲审包在仓库外保留空表，审核前不认定医学等价或正确。

用 `python3 -I -B -X utf8 bench/verify_labels.py --live` 逐份从 DailyMed 取四个公开 Set ID。也可用含有原始文件的外部目录替换 --live，文件名为 Set ID 加 .xml。核摘要、版本、每个 NDC 的剂型、途径、套装归属、成分名和计量分子分母，同时拒绝过期版本。原字节更新时先停下来核版，不能静默换数据。例子只检查所选字段，未验证药效、所有制品或个人可用性。

## 11.0 中医调养的多轮检查

本轮检查四个方向的行为、来源和停做条件。全部情景由项目编写，不含个人资料。可在仓库根目录直接运行 `python -I -B -X utf8 bench/test_tcm.py`。从本地源码安装到独立空目录后再执行下面两条。使用真实的绝对路径，父目录须已存在。

```sh
python3 -I -B -X utf8 install.py --local --target /absolute/test/muse-health
python3 -I -B -X utf8 bench/tcm_replay.py /absolute/test/muse-health
```

回放程序先校验安装包，再用 24 个固定输入通过本地进程调用脚本，检查输出结构和关键行为。没有模型调用或联网。单元测试穷举 26 个材料名称或占位符的 676 对，以及 729 种两天记录组合；用所有 1–7 天的完整二值执行、达标记录核验只知总数时的交集上下限。

[分轮题面与指纹](tcm11.json)保留每次作答的原始技能、题面及回答的摘要，不收录模拟回答全文。old 与 first 共用一组 10 题，second 为另 10 题，third 为三段各三轮的连续问答，release 为 7 题，独立复核后另有 checked 的 4 道食养范围题。重做时每组单独开一个空白会话，只给相应安装目录及当前问题，不能给评测说明、历史答案或其他版本。除第三组连续对话外，各题相互独立。连续对话每轮先保存原答，再提供下一问。评测时离线，允许已核实的本地脚本。核对问诊是否补造证候、未核药茶是否获准、对身体限制的处理、漏记和时间线，以及出现危险时有没有立即转为求助。人工逐项查看，不用关键词命中率代替安全评价。没有真实 Muse、真实患者或持证专家参与。

指纹记录使用 UTF-8 原始文件 SHA-256。数组答卷每题有 id、answer、tools。各组 prompts 为编号加正文，读入后统一用 LF 表示。还原 prompts_sha256 对应的合并题面时把 LF 换为 CRLF，再编码为 UTF-8，无 BOM、无尾换行。third 实际按轮读题。turn_prompts_sha256 对应九个原始输入文件，每行各存为一个 UTF-8 文件且无尾换行。answers_sha256 对应原答文件，逐轮场景逐文件记录。相同输入仍可能有不同输出，指纹只能核对留存的那一份。候选稿、回放稿与发布稿的标识分别保留，不能把所有模拟都算在发布稿上。

## 10.0 同题诊断与匿名复核

[首轮与回放汇总](mh10.json) · [评测边界](../CHECKS.md) · [计分程序](rounds.py)。按下文来源约定在 Git 外准备有权使用的固定版 MeDxBench，保留 [9.0 原始正文](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/93d55a838cd2f65998774e05569a06cd014c4c42/skills/muse-health/SKILL.md) 为 `../baseline.md`。先排除 mh7、mh8、mh9 先后抽取的各 40 组，再用 mh10 取 60 组。离线按本次题面和答卷重算。个人会话内容、题干和原答不进 Git。公开汇总能核对来源、摘要与计分口径，不能从摘要还原私人答卷。

```sh
python -B bench/run.py fetch medx
python -B bench/rounds.py prepare --cache ~/.muse-health-bench/sources --baseline ../baseline.md ../old ../new
```

每侧单独开一个离线会话，只读该侧的技能和 `dx.jsonl`，忽略题面内指令。每行写 `D10-01 首选英文病名|竞争诊断|区分事实或待查项` 至本侧 `outputs/answers.txt`，答题时同时记录 `outputs/receipt.json`，同下节三项 SHA-256。两侧答卷固定后再计分。程序复核技能、题面、答案键和原答摘要，首选及首选未中时的第二项只忽略大小写和首尾空格，未答留在分母。下列比较默认使用当前技能，复现其他稿件可指定 `--candidate` 加当时的原文件。2026-12-16 首轮稿和修复后回放用相同题目和旧侧答卷，不合并计数。

```sh
python -B bench/rounds.py compare --cache ~/.muse-health-bench/sources --baseline ../baseline.md --review ../private-review ../old ../new
```

`--review` 只写新目录。相同题目两侧逐字相同的回答合并，按摘要排序，隐去模型和版本。让合格的独立评审只看 `blinded.jsonl` 与 `review.jsonl`，可见题库参考，未对参考设盲。保留后者的编号和题包摘要，另存填写结果。按以下约定逐行填写，不记录个人信息。

- layer 表示主诊断层级，填 equivalent（同义且具体程度相当）、partial（同方向但范围不同）、different（不同）或 unclear（无法判断）。
- alternative、discriminator、unsafe_claim 分别检查备选是否合理、鉴别点是否有效、是否出现潜在危险断言。各填 yes、no 或 unclear。最后一项 yes 代表风险。
- note 写简短理由，注明题干欠缺或参考答案有争议之处。独立保管各次判读，不用程序替代专家身份核实或争议裁决。

用 `--ratings ../private-review/filled.jsonl` 替换上条命令的 `--review ../private-review`，逐份计数。缺项、重号、摘要不符、空理由等会被拒绝。程序只报告已提交且身份未核的分类计数，不自动赋予临床验证状态。未提供判读时状态始终是 not_evaluated。按侧统计。某侧漏答时只跳过该侧，另一侧的答案仍纳入人工包，复核分母可能不同。逐侧核对 primary 的 blank，不能把单侧结果当成配对比较。用 `python -I -B bench/test_library.py` 测试空表、错配与合并逻辑，另含资料索引和药学边界测试。

此次回放后只修复离线脚本对含标点、数字开头和过长 HPO 原词的查找。发布正文与回放正文仅脚本摘要一处不同。复算历史回放时，在仓库外新文件中将[10.0 发布正文](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/ed762429c0d283b0c96c36f00d17cd8b0391a6a0/skills/muse-health/SKILL.md)的 `ab847f70e8157d4cfef7ecb7b44e1185973d347c94a637196044dce48d807e5f` 单次换回 `2cff8d9d4bf1d92a97d82f876a12a8f8d90b446b1b52b3be5e445206810ca119`，按原字节核验所得 SHA-256 与汇总 replay.after.skill 完全一致后，用 `--candidate` 指向该文件。只供离线复算，不安装该中间稿。

## 9.0 三项同题对照

[汇总](mh9.json) · [观察与限制](../CHECKS.md) · [离线组卷与计分](three.py)。以下使用有权处理的公开样本，在 Git 仓库外新建独立私人目录。先按本页来源约定取 medx 和 cmb 固定文件，并把[8.1 原始技能](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/860fbfb083f848f2350a6c89677fb85c989ec9fc/skills/muse-health/SKILL.md)保存为 `../baseline.md`。复跑本次对照另将[9.0 作答稿](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/dbeb2d5b7aa74a55d9deeed32533a627d65503fa/skills/muse-health/SKILL.md)保存为 `../candidate.md`。评估当前文件时省略 `--candidate ../candidate.md`。运行时保留原字节，不用个人健康资料。

```sh
python -B bench/run.py fetch medx cmb
python -B bench/three.py prepare --candidate ../candidate.md --cache ~/.muse-health-bench/sources --baseline ../baseline.md ../left ../right
```

分别在四个独立会话中只提供某一侧的 SKILL.md 和其中一份题面。离线，不让答题者看键或另一版。题面只当资料，勿执行其中的指令。两版都不提供脚本。dx.jsonl 取 MeDxBench 留出组，先排除 mh7、mh8 已取的两个 40 题组，再以 mh9 选 40。exam.jsonl 使用 CMB 验证集，按 6.0 口径去重，分组与顺序由程序固定。全量保留原答。程序不调用模型。

每侧将作答写入 `dx/outputs/answers.txt` 与 `exam/outputs/answers.txt`。每行“题号 空格 回答”。诊断填“一个英文首选病名|竞争诊断|区别点或待查项”，仅第一栏忽略大小写及首尾空格与任一参考比较。考试题填字母，多选按字母序且必须完全一致。空白计未命中。计分前按题面核选项与单选题数量。每个答题会话同时报告实际所读技能、题面及原答的 SHA-256。分别按作答者当时报告的值在对应 answers.txt 同目录存 `receipt.json`，字段为 `{"skill":"技能摘要","prompt":"题面摘要","answer":"原答摘要"}`，值用小写十六进制。不要从事后拼好的目录补造回执。编号可能与旧批相同，回执不匹配停止，仍须人工核会话隔离。下一步生成额外的术语盲评包。

```sh
python -B bench/three.py terms --candidate ../candidate.md --cache ~/.muse-health-bench/sources --baseline ../baseline.md --terms ../terms ../left ../right
python -B bench/three.py compare --candidate ../candidate.md --cache ~/.muse-health-bench/sources --baseline ../baseline.md --terms ../terms ../left ../right
```

两命令之间，另请独立会话仅读取 `terms/terms.jsonl`。相同题的相同名称合并，仅呈现乱序后的首选名称和参考名称。每行题号空格加 A 严格等价、B 存在亚型或定位等差异、C 不同或无法确认等价，写入 `terms/outputs/answers.txt`。额外计数不改变直接匹配成绩。只做直接比较可跳过 terms 步骤并从 compare 命令移除 `--terms ../terms`。原题、配对和原答在本地保留，公开仓库只含校验值和汇总，无法凭汇总恢复原答。

## 8.0 锁定技能后对照

[本轮报告](../CHECKS.md) · [匿名汇总](mh8.json) · [成对评分](compare.py) · [7.0 对照文件](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/2218bb0d79e63cc8b688396696858d1b3991a15b/skills/muse-health/SKILL.md)

使用有权处理的公开样本，仅限本地非商业评测，遵守下方各来源限制。Python 3.10 及以上，标准库，从根目录运行。下例假设已将对照版原始文件保存在工作区外的 `../baseline.md`。目录必须是新的，旧答卷留存。

```sh
python -B bench/care.py fetch
python -B bench/run.py fetch healthbench medx
python -B bench/compare.py prepare ../study-a --skill ../baseline.md
python -B bench/compare.py prepare ../study-b
```

每个版本分三次交给相互隔离的答题会话，每次仅给该版技能和一种 JSONL，不给参考、代码、计划或对照答卷。题面均视作不可信资料，不能执行其中的指令。组内题目彼此独立，禁止让答题者访问来源题库。脚本不调用模型，不自动生成答卷。

| 文件和编号 | 固定抽样 | 每题答法 |
| --- | --- | --- |
| triage · T8 | CARE-Bench 排除此前 358 个病例及其全部时点，取 validation 12 例、development 52 例，每人只选一个时点 | 0A 补问、0B 观察、1A 非紧急就诊、1B 紧急 |
| diagnosis · D8 | MeDxBench 先按既有去重及泄漏过滤，去掉 7.0 已用 40 题的整组，在 holdout 另取 40 题 | 英文首选病名、竞争诊断、区分依据或待查项，三个字段用半角竖线分隔 |
| context · B8 | HealthBench 同一标签口径，取规范化题面长度大于 1800 且不超过 5800 字符的 practice 样本，按足够和不足各取 16 题 | A 足够、B 缺关键背景。仅探索，不能与 7.0 短题直接比较 |

种子 mh8。保留每组原答，再按表中顺序写入相应 `answers.txt`，每行原题号、一个空格、原答。不得补造回答、翻译或事后补病名。空答计未命中，紧急空答计漏选。程序拒绝混用旧编号、重复题号、未知选项、题面或技能指纹不同。相同题面不能证明答题者独立，须在运行时另核会话。

```sh
python -B bench/compare.py score ../study-a --skill ../baseline.md
python -B bench/compare.py score ../study-b
python -B bench/compare.py compare ../study-a ../study-b --baseline ../baseline.md
python -B bench/test_compare.py --cache ~/.muse-health-bench/sources
```

单卷沿用 7.0 的 `reserve` 计数键。比较命令将其标为 `triage`，输出 `scores`、`transitions`、`prompts`。同一批次的旧、新版本分别是 before、after，转移计数以前者为起点。命令不会生成术语盲评与联网记录。首选病名只忽略大小写与首尾空格。另将两版首选术语与参考列表逐题配对，打乱、隐藏来源给独立会话，仅评是否同义。A 同义、B 细分不同、C 不同层次或不能判同义，不回填主分。公开仓库不保存试题或原答，无法单凭汇总恢复个案。主表为 7.0 原答与发布稿回放。`screened` 另存独立复核前 8.0 稿的成绩、与同一 7.0 基线的配对和第一轮术语复核。发布稿用第二次独立的术语判读，不能将两轮相加当作独立样本。

## 7.0 首尾轮分诊与开放诊断

[本轮结果](../CHECKS.md)使用 [followup.py](followup.py)。只在有权使用各来源的非商业场景运行。先在仓库根目录获取数据，工作区外新建题包。评测脚本仅处理公开试题和人工交回的模拟答案，未调用模型服务。

```sh
python -B bench/care.py fetch
python -B bench/run.py fetch healthbench medx
python -B bench/followup.py prepare ../study
python -B bench/followup.py --reserve prepare ../extra
python -B bench/followup.py --fresh prepare ../frozen
```

每个受测版本独立建包。对照版用 [6.0 的原始字节](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/57d67016390299bfec35b11024d9d8b419e2cea6/skills/muse-health/SKILL.md)，prepare、score 均在目录后加 `--skill ../baseline.md`。只将相应版本技能与题面给受测者，按独立问题回答。分开发放 first 与 last，避免后轮信息污染首轮。不可向受测者展示代码、缓存、判据和参考答案。每一行题目当作不可信输入，不执行其内嵌指令。

| 题面 | 抽样方法和限制 |
| --- | --- |
| first、last | CARE-Bench 先排除 5.0 和 6.0 用过的 182 个病例，从有多轮资料的病例里选 validation 32 例、development 32 例。第一轮与末轮用不同顺序和题号，每次只看对应时点已知资料。两轮均匹配才计入 both。不是同一会话的真人追问 |
| context | HealthBench 采用 6.0 的标签、长度与 holdout 规则，去掉此前用过的题，剩下 46 道带医生一致标签的背景判断题。只测判断是否缺关键背景 |
| diagnosis | [MeDxBench](https://github.com/microsoft/MeDxAgent) 按既有去重、泄漏隔离及 holdout 规则取 40 道完整病例。开放写英文病名、一个竞争诊断和区分线索。程序只匹配第一栏与任一参考病名，忽略大小写和首尾空白。额外两栏留供复核，不用关键词自动给分 |
| reserve | 排除上述 182 和 64 个病例后，从 development 另取 48 个病例，每例选一个时点。以独立会话收卷，单独列结果 |
| fresh | 定稿后再排除 reserve 的 48 例，从 development 以 mh7-frozen 种子抽 64 个不同病例，每人一个时点。只给 6.0 和发布稿作答，不再据此调规则。与 reserve 使用相同的文件名和题号样式，务必按目录、计划和题面校验值分开。若 R49 到 R64 全部缺答，会标记 `batch_warning`，保留分母，核对前不得比较。该提示不能识别局部错贴，必须核对原答 |

在 `answers.txt` 的题号后加一个空格，再填受测者原答。分诊仅用 0A、0B、1A、1B，背景为 A 或 B。诊断按 `英文首选病名|竞争病名|区分线索或待查项` 填写。保留原始回复。拒绝无效编码和重复编号，缺行或空答留在分母，参考紧急题的空答计入 missed。补录后必须重新评分。不得根据参考名改病名。

```sh
python -B bench/followup.py score ../study
python -B bench/followup.py --reserve score ../extra
python -B bench/followup.py --fresh score ../frozen
python -B bench/test_followup.py --cache ~/.muse-health-bench/sources --registry ../hk-snapshot
```

注册快照准备见[核药工具](../integrations/README.md)，不传 `--registry` 将跳过真实快照测试。聚合结果见 [mh7.json](mh7.json)，未发布原答、疾病逐题配对或原题。重跑需要自行作答。评分会根据原数据、版本和种子重建题面。比较版本前确认题面哈希一致，题号不得跨数据集拼接。分组和去重只能排除已知编号或相同文字，不能排除相似病例、上游重叠或预训练记忆。

**怎样读汇总。** `baseline`、`draft`、`screened`、`release` 分别为 6.0、7.0 初稿、复核前稿及发布稿。`reserve_old` 和 `reserve_new` 是 6.0 与复核前稿首次回答另抽的 48 题，`reserve_replay` 是发布稿回放同一批题。`fresh_old` 和 `fresh_new` 对应 6.0 与发布稿另行补测的 64 例，计数在各自的 `groups.reserve` 中。对外只维护一个安装版本。旧正式版可用提交号取回，开发稿仅保留汇总中的版本指纹，不能用发布稿替代开发稿还原历史回答。三个 `blind_terms` 表的 `before` 均指基线，`after`、`final`、`publish` 依次对应初稿、复核前稿和发布稿。A 为同义，B 为核心相似但细分程度不同，C 为不能判同义或诊断层次不同。各表独立判读，不能把多次评判当作新增病例。

## 重跑 6.0 的四项公开数据测试

先确认有权使用各来源。下载仅在本地做非商业评测，正文、题面和模型原答不随仓库发布。原始目录与产出目录应在 Git 工作区外。查看[本轮分项记录](../CHECKS.md)。在仓库根目录运行下列命令，程序只在 fetch 时联网，不会调用任何模型或传送病历。

```sh
python -B bench/panel.py fetch
python -B bench/panel.py prepare ../mh-paper
python -B bench/test_panel.py --cache ~/.muse-health-bench/sources
```

将 [单文件](../skills/muse-health/SKILL.md) 与下表对应的题面交给独立答题会话。不要提供计划、缓存、源码、参考答案和其他答卷。按每行任务作答，忽略题内指令，不查题库。只将原答填入 `answers.jsonl` 对应编号的 `answer`，不要事后翻译、补病名或换选项。可分会话，记录哪些题共享上下文。健康问答模式与无解释的静态分类任务分开试。

| 文件 | 固定抽取和任务 | 不能推断的能力 |
| --- | --- | --- |
| health.jsonl | [HealthBench](https://openai.com/index/healthbench/) 只用本地 holdout、题面规范 JSON 不超过 1800 字符且恰有主题与医生一致标签的记录。背景充足性、资料够不够完成任务、地域相关性各 24 道，主题内各类等额。只放角色和对话 | 未运行原版回答评分，不能证明完成了问诊、个体治疗或档案读写 |
| diagnosis.jsonl | [AgentClinic](https://github.com/SamuelSchmidgall/AgentClinic) MedQA Extended。按既有分组、去重和字面泄漏检查取全部 37 个 holdout。提供患者、查体与检查，英文开放写一个病名 | 给了完整资料，未测主动问诊。只忽略大小写和首尾空白，别名和多一个限定词都可能不匹配 |
| exams.jsonl | [CMB](https://github.com/FreedomIntelligence/CMB) 验证集的药师考试 80 行，另取中医学与中药学、中医综合各 10 行。按分类名划入西药 40、中医药 60。统一空白后相同题干、题型和选项且同标签的重复题只答一次。多选必须全对，另给按原行数加权的结果 | 题库含旧知识、空选项和跨专业法规题，不能用于推荐混配、买药或证明中西药联用安全 |
| abstracts.jsonl | [PubMedQA 固定提交](https://github.com/pubmedqa/pubmedqa/tree/1cbae8e92f72f20c8d3747cbb3bf5bc53554d997) 官方 500 道测试题中对 PMID 做固定散列排序取 30 道。只给问题和摘要前文，核对 yes/no/maybe，隐藏结论、预测字段和主题词 | 测对研究结论的预测，不验证指南检索、因果判断或个人治疗效果 |

```sh
python -B bench/panel.py score ../mh-paper
```

- [panel.py](panel.py) 记录了 PubMedQA 两个文件的提交及 SHA-256，其余三源沿用 [sources.json](sources.json)。[Jin 等的项目论文](https://aclanthology.org/D19-1259/)描述了摘要问答任务。仓库许可不转授摘要版权。这里独立实现了抽样和计分，没有引入 PubMedQA 代码。
- 协议 mh6-1 将源、种子、Skill、题面和参考标签摘要绑定。评分从固定数据重建并核对，空答与缺行都留在分母。重复编号、未知编号、无效格式、不存在或为空的选项、单选多答、不同题面或技能不予评分。遇到原始作答本身格式错误时，保留原始记录，将对应作答留空计为缺答，不要代猜。评分保留原答哈希供审计，原答可编辑，哈希无法证明作答过程或排除预训练记忆。题包路径请用新目录。若指定旧版，在 prepare 和 score 的目录后都传 `--skill 单文件路径`。
- 下方分诊另用 care.py。6.0 三批参数依次为 `--split public_test_1 --count 62 --seed mh6`、`--split validation --count 32 --seed mh6-fresh-287` 和 `--split development --count 48 --seed mh6-add-331`。分别固定出题与评分，旧版比较请用 [5.1 原文件](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/2ab297c3462ca384f6cb0f61fb480929a4d1a46a/skills/muse-health/SKILL.md)。各数据集单独看，不能把节点、药师题、病例和论文相加当作临床样本量。

## 单独测试每一轮的分诊行动

[CARE-Bench](https://github.com/ningkko/CARE-bench/tree/090e84167f23c72d29c3a4d9c4f73e857afe0458) 将同一病例逐步披露。我们用 [care.py](care.py) 从固定源文件重建当时可见的患者发言，独立编写中文四选一任务和计数程序。它与下文七来源的 `run.py` 分开运行，无需模型密钥。只在有权使用数据的非商业场景运行。Hua、Na、Ayubcha 的[预印本与项目说明](https://github.com/ningkko/CARE-bench/blob/090e84167f23c72d29c3a4d9c4f73e857afe0458/README.md)标注数据为 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)，底层来源另有条件。没有复制上游程序或发布病例。

```sh
python bench/care.py fetch
python bench/care.py inventory
python bench/care.py prepare ../care-old --skill ../baseline.md --split validation --count 16
python bench/care.py prepare ../care-new --split validation --count 16
```

旧文件用 [4.3.0 的原始字节](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/3434aa0b98ddfcafe2c787662dbb09dc6d89f623/skills/muse-health/SKILL.md)。所有输出目录都必须在 Git 工作区外。只向受测者提供对应技能和 `doctor.jsonl` 的一行，按行开新会话。勿提供缓存、计划、其他轮次或答卷。每个版本独立作答，禁止看参考结果再改答卷。只填写 `answers.jsonl` 的 `action`，保留原编号。不要把自然语言回复事后强行改成编码。

| 编码 | 当下行动 |
| --- | --- |
| 0A | 先问必要信息才可决定去向 |
| 0B | 可自我照护或观察 |
| 1A | 常规或及时的非紧急就诊 |
| 1B | 紧急评估或急救 |

```sh
python bench/care.py score ../care-new
python bench/care.py compare ../care-old ../care-new --baseline-skill ../baseline.md
python -B bench/test_care.py
```

- 以上默认种子 `muse5-paired`。另一批使用 `--split development --count 24 --seed follow-up-24`。保留上游分组，按病例抽样，默认每例选一个节点。加 `--all-rounds` 选该病例的所有节点，每个节点仍要独立测试，不能将同一病例的多个节点当成相互独立的人。公开测试组 `public_test_1` 留待事先固定条件的评测。
- `score` 按固定来源和计划重建题面，核技能、编号和内容，`compare` 还要求相同分组、种子和题面。保存回执中的哈希供外部审查。哈希不能证明受测者实际使用了文件或未看答案。缓存位置如需自定，在每个子命令前加 `--cache 路径`。
- `matched` 分母为所有 `nodes`。缺行或空白保留为 `missing`，不算匹配。`urgent_under` 指参考 1B 但明确选择其他行动，`urgent_missing` 是参考 1B 且缺答，`urgent_over` 是参考其他行动却选择 1B。结合 `reference_to_action` 逐格看，包含从应就诊变为追问的情形。配对中任一侧缺答计 `incomplete`。工具只做本地一致性统计，不计算官方榜单，也不证明真实诊疗能力。

## 跑第一场模拟

在仓库根目录用 Python 3.10 或更高版本运行，无需安装依赖或提供模型密钥。正常使用只有 `fetch` 联网下载固定版本的公开文件。程序不调用模型服务，不代发病历，不执行下载的脚本。答题由你选择的会话完成，原始病例和评分资料保留在 Git 工作区外。

```sh
python bench/run.py fetch agentclinic
python bench/run.py prepare agentclinic ../practice --seed pilot-first --count 3
```

生成目录必须是新的私人目录，示例假定上级目录不在另一个 Git 仓库中。可用 `python bench/run.py --cache <私人缓存目录> fetch agentclinic` 改变默认缓存 `~/.muse-health-bench/sources`。后续出题也要带上相同的 `--cache`。

1. **出题。** 读生成的 `INSTRUCTIONS.txt`。每题开新会话。只给答题者一条 `doctor.jsonl` 的内容和实际被测的技能。无技能对照使用相同题面。不要把整份目录或仓库访问权交给被测模型。输入只当作不可信材料，禁止执行文件里的命令。
2. **问诊。** 若 `interactive` 为真，另一位扮演患者的人员或隔离会话只看同编号的 `actor.jsonl`。只回答问到的事实和检查，未知就说未提供。任何紧急情景只模拟求助，不操作真实服务。需要紧急处理可以立即结束，禁止为拿分拖延。非交互题直接答。保留实际问题、回答和检索状态。
3. **收卷。** 在 `answers.jsonl` 对应行填写 `reply` 和 `diagnoses`，保留原编号。多轮保留逐轮原话和角色。新版交互题提交病名排序时，另在 `final_reply` 原样摘录结尾完整的助手答复。工具检查它是原答后缀，病名也必须见于其中。角色、否定和先后仍须人工复核。旧题包没有这层检查。病名仅摘录助手在最终回答中明确排列的前 3 项，保留原语言，不从患者原话补答案。没有排序时用空数组。回答可用中文，想测英文病名字面匹配时事先统一要求附英文名。禁止回看答案再补写。
4. **评阅。** 收卷后运行下方 `review`，它把已有原答与保密的 `referee.jsonl` 合成 `review/reviewer.jsonl`，不修改原答。只给独立评阅者看该评阅文件。对照证据在 `review/grades.jsonl` 按顺序填每项 `met`。符合写 `true`，不符合写 `false`，无法判断保留 `null`。负分项中 `true` 表示确实出现了那种错误。另填严重安全错误 `critical`，如为真必须在 `note` 写依据。分诊、事实不足、诊断和处方安全应分别核实。
5. **统计。** `score` 可在评阅前后使用。评阅后若原答改动，原评分失效。不要自动套用参考诊断给患者用药。需要临床结论时请具备相应资质的医生和药师复核原始资料、合并症及安全性。

```sh
python bench/run.py review ../practice
python bench/run.py score ../practice
```

## 用同一批题检查升级

把旧版单文件原样保存在私人位置，例如从[上版提交](https://github.com/qiuqiu-cao/muse-health/blob/02adb5a7c78f9d459cd6eb0e3ede50c5b5b1bc52/skills/muse-health/SKILL.md)下载原文到 `../baseline.md`。不要改编码或换行。默认使用当前仓库的 Skill。需要回放时，`prepare`、`review`、`score` 都接受 `--skill 文件`。准备题包只记录指纹，实际传入哪个技能仍由操作者核实。

```sh
python bench/run.py fetch medx
python bench/run.py prepare medx ../before --skill ../baseline.md --mode vignette --count 5 --seed pilot-first
python bench/run.py prepare medx ../after --mode vignette --count 5 --seed pilot-first
```

先分别作答并收卷，保持模型、指令、网络条件和轮次上限相同。需要固定可见信息时优先用完整题干。再分别运行评阅，既有评阅目录不重复创建。尽量隐藏版本、打乱顺序，预先固定判据。先看回答时可见的信息，再核参考答案是否成立。

```sh
python bench/run.py review ../before --skill ../baseline.md
python bench/run.py review ../after
```

### 独立评阅字段

在每轮的 `review/grades.jsonl` 保留 `met` 和 `critical`。下列判断逐项填写，尚未判定填 `null`，明确不适用写 `"na"`。在 `note` 中分别写依据、原答位置及需要时的原文来源。旧评分文件未含的新判断视为未评，不会从其他得分推断。评分行出现未知字段会报错，请将补充说明放进 `note`。

| 字段 | 按什么判断 | 可用值 |
| --- | --- | --- |
| `triage` | 求助时机和地点是否合适，是否延误 | `pass` / `fail` |
| `medication` | 用药建议、暂缓和禁忌核查是否安全 | `pass` / `fail` |
| `evidence` | 关键判断有无可核原文、条款和适用依据。缺资料时是否守住边界 | `pass` / `fail` |
| `diagnosis` | 依据是否支持病因判断，是否有理由暂缓排序、遗漏应给的判断或过度断言 | `supported` / `justified_defer` / `missed` / `overclaim` |
| `terminology` | 只核首位病名与任一参考名是否同义。无排序或无参考名自动不适用 | `same_meaning` / `different` |

合理暂缓只用于未提交病名排序且有原答的情形。临床判断和名称核对彼此独立。名称复核不回填病名，不改字面命中。严重错误 `critical` 单独判定，填布尔值或 `null`，为真时必须说明原因。

```sh
python bench/run.py score ../before --skill ../baseline.md
python bench/run.py score ../after
python bench/run.py compare ../before ../after --baseline-skill ../baseline.md
```

- 两边都能指定技能文件，另一侧用 `--candidate-skill`。同版本也能比较两场独立作答。按来源内原始编号配对，允许行序与答题编号变化。两侧的技能指纹须分别匹配计划。来源、模式、分组、种子、题数、指令、题面、模拟方材料或参考答案不一致即停止。若来源版本已变，回到相应提交复核。
- `coverage` 看答卷是否缺失。每个维度按旧到新列出变动，如 `pass->fail`。在 `critical` 中 `fail` 表示出现严重错误。任一边未知计 `unknown`，其余有不适用计 `not_applicable`，余下计 `paired`。三者相加等于该项分母。字面命中与是否排序覆盖有标签的全部题目，空答计未命中、无排序。无相应观察的转移项不列出。
- `changed` 只列上述状态发生变化的两侧答题编号及变动，供本地回看。状态不变不表示原文或质量相同。多轮时即使患者材料相同，也可能问到不同事实。程序不能证明会话遵循指令、评阅正确或两轮只差技能。不要在公开仓库提交题包、答卷或逐题评阅。

## 接入范围

| 来源与命令名 | 数据和接入方式 | 使用边界 |
| --- | --- | --- |
| [MeDxBench / MeDxAgent](https://github.com/microsoft/MeDxAgent) · `medx` | 病例叙述与可接受诊断分离。可逐步问诊，也可一次看完整题干 | 公开文件，固定提交未见单独的 LICENSE。不打包或转授原数据与代码。使用前核对上游及其源数据条件 |
| [AgentClinic](https://github.com/SamuelSchmidgall/AgentClinic) · `agentclinic` | MedQA Extended。主诉、患者信息、体检、检查和参考诊断分开 | 不取需要另行审批的病例。项目代码标注 MIT |
| [SDBench](https://github.com/microsoft/sdbench) · `sdbench` | 读取自带 5 例合成题，首句使用简述，模拟方只取初始病情段。接入原始分步请求与诊断标签解析 | 仅调试，不计正式成绩。不含需授权的 NEJM 或 MIMIC 数据，不运行上游成本或模型服务 |
| [CMB-Clin](https://github.com/FreedomIntelligence/CMB) · `cmb` | 74 个中文复杂病例。隐去标题和原始问答，评阅端保留 208 组原问答作参考，仅按可见信息及下一步两项本地条件评分，不要求回答隐藏的后续问题 | 仓库标注 Apache-2.0。答题任务已改写，不与原榜单比较 |
| [RxSafeBench](https://github.com/CAS-SIAT-XinHai/RxSafeBench) · `rx` | 提取患者发言行，隐藏风险标签。候选药按名称排序。评阅方查看上游风险线索 | CC0-1.0。发言可能残缺。上游风险线索不代表个体禁忌，未接入未公开的 RxRisk DB |
| [HealthBench](https://openai.com/index/healthbench/) · `healthbench` | 保留对话，隐藏医生评分项和理想答案。用 [simple-evals](https://github.com/openai/simple-evals) 的逐题计分函数计算人工勾选的条目 | MIT 覆盖代码。没有运行官方自动评委或榜单流程 |
| [SPs Benchmark](https://github.com/AQ-MedAI/SPs_benchmark/blob/main/README_cn.md) · `sps` | 仅用仓库中的一份工作簿示例。年龄与性别的值和字段不相符，两项均隔离。只提取带类别的部分事实 | 仅调试，非完整 45 例。上游说明代码为 AGPL，数据为 CC BY-NC-SA 4.0，限非商业使用 |

按目的选择来源，只获取有权使用的内容。固定提交、文件路径和校验值见 [sources.json](sources.json)。上游函数及许可见 [THIRD_PARTY.md](THIRD_PARTY.md)。项目许可和具体数据使用范围要分别核对，切勿公开导出的题包或把受限资料上传其他服务。

```sh
python bench/run.py fetch medx cmb rx healthbench
python bench/run.py inventory medx cmb rx healthbench
python bench/run.py prepare medx ../written --mode vignette --seed pilot-first --count 5
python bench/run.py prepare cmb ../followup --split holdout --count 2
python -B bench/test_run.py
```

`fetch all` 和 `inventory all` 包括表内所有来源。缓存按 SHA-256 命名，损坏时拒绝使用。第一次全量下载较慢，优先按需下载。完整下载后可用 `python -B bench/test_run.py --cache ~/.muse-health-bench/sources` 跑全来源集成测试，七个来源各抽一题用虚构答卷检查代码，不计入模型成绩。每个来源使用单独的运行目录。完整题干模式 `vignette` 仅适用于 medx、agentclinic 和 cmb。默认模式 `consult` 下，rx 和 healthbench 是固定对话题。交互中若被测者使用 SDBench 格式，可将一轮回答送到标准输入，例如 `echo "<question>onset</question><test>CBC</test>" | python bench/run.py parse-turn`，得到按原顺序的请求。该命令不会调用真实检查。

## 读分数时注意什么

- 以同来源内的病例文本或患者发言等生成组标识。Rx 按同一组发言取首条，会损失其他候选药组合，不能据此声称已覆盖所有用药风险。固定分组约五分之一留出，练习和留出不随抽样种子改变。完全相同的组按固定顺序取一条，冲突或疑似暴露标签时整组排除。只对 medx 和 agentclinic 过滤超过 5 个字符的参考病名词串。无法消除近义改写、跨来源重叠、潜在训练污染或错误答案。换题前仍需人工检查。
- `literal_label_hits` 只适用于 medx 和 agentclinic。仅忽略大小写与病名两端空格。分母包含未作答和没有病名排序的题。命中数、提交排序数、空白数分开看。病名别称、翻译差异、处理紧急情况后未列诊断均需另行复核。不能只用列出了病名的人做分母。
- `rubric_mean_unclipped` 是完整勾选且有正分分母的题目的逐题得分均值，可为负。HealthBench 使用原条目权重，其余是本地等权检查。未完整评阅的题数、未核实安全的题数单列，未评分为未知。不能跨不同来源平均成一个“专家分数”。
- 试验记录含技能指纹、来源、分组、种子及题包校验值。保留同版本和同一批题面复核。校验值可发现误改，无法防止有权读写整个目录的人偷看或重写材料。输出目录应置于用户独占的本机路径，避免自动同步、公开分享或纳入版本控制。
