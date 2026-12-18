# 工具接入与核验

[完整版安装](../SETUP.md)包括技能入口、四份按需资料、三个公开来源查询文件、四个离线脚本和一份压缩索引。只用 Python 3.10+ 标准库。无需 MCP 或常驻服务。无脚本权限可按单文件手工核算并用网页核查原文。下文的 MCP 和离线快照命令仅供维护者另行选择。

## 12.0 诊断、检查与药品

[复核工具](review.py)只读标准输入。安全状态由使用者判断，不能检测真实危险。每次用 `python3 -I -B -X utf8 scripts/review.py` 后跟一个模式，单个 UTF-8 JSON 不超过 16 KiB。格式拒绝或状态未知均不能推断安全。表内为人工核对项目。

| 模式 | 输入和解释 | 边界 |
| --- | --- | --- |
| [case](../skills/muse-health/references/diagnosis.md#可选本地复核) | 同序号比较事实与每个候选的预期。保留支持、反证、未知、作废和冲突。逐个复核危险候选 | 不自动填入病史、不生成概率，临床预期本身可能错误 |
| lab | 九项可比条件全核后才输出原单位差值 | 不能确认标本、识别危急值或判疗效 |
| [product](../skills/muse-health/references/medicines.md#两次核验) | 独立抄录实物及本地原文。成分次序可变，分母或单位变化单独复核 | 仅部分编号格式和质量单位。不能核真伪、有效期或确认两份记录确实独立 |
| decision | 检查身份、证据、必要性、个体、暴露、合用和任务是否核清 | 人填状态，不自动授权购买、给药或驾驶 |

美国标签按 `muse_db.py product <Set ID> <版本>` 逐产品对照，保留父套装和各子项、NDC、途径、剂型、UNII、计量依据与原分子分母。只提取 ACTIB，限部分单位和结构。ACTIM、ACTIR、带定量辅料及无法确认归属的记录需手核。仅比对少数已知途径和剂型的编码与显示名，需回到原页核其余字段。若缺产品、字段不支持、来源未核实，回同版原页手核。不得由合并索引反推个人用药。示例见[四份标签核对](../bench/verify_labels.py)。[证据模块](../skills/muse-health/references/evidence.md)列出查询和章节参数。

检索词均可进入本地核对，词表扩大不代表每对药物都有研究。盐型别名仅供筛查疑似重叠。新增线索来源包括 [Medsafe](https://www.medsafe.govt.nz/PROFS/PUArticles/September2022/Opioids-and-serotonergic%20medicines-risk-of-serotonin-syndrome.html)、[NHS](https://www.nhs.uk/medicines/diclofenac/taking-diclofenac-with-other-medicines-and-herbal-supplements/)、[NCCIH](https://www.nccih.nih.gov/health/st-johns-wort)和 [MSK](https://www.mskcc.org/cancer-care/integrative-medicine/herbs/reishi-mushroom)。使用前按具体产品、给药途径和人群重核。

## 中医调养

使用 `python3 -I -B -X utf8 scripts/tcm.py` 后跟模式。只在技能内以本机标准输入传匿名结构。无输入的 `catalog` 列出取值。[示例](../SETUP.md#验收)和[全部字段](../skills/muse-health/references/wellness.md#中医本地工具)可直接用于虚构演练。每次最多 8 KiB，拒绝重复字段、未知取值和超长输入。命令退出码 2 表示未核实。没有联网、缓存、记忆、提醒或自动写档。不要把本人资料放进代码、命令行或 GitHub。

**所有入口先由对话做安全判断。** safety 由调用者根据当轮事实填写，工具不会从症状文本识别风险。紧急时不要等脚本。资料来源是人工整理的检索线索，网址本身不表示已现场核实。结构化字段无法验证诊断、症状或用户自述是否真实。

| 模式 | 能做什么 | 需要额外核对 |
| --- | --- | --- |
| `interview` | 按睡眠、精力、情志、脾胃、久坐、备餐提出一个方向，区分面诊记录状态 | 问题是整理病史的示例。结合当前表现、用药和时间线，只问决策需要的部分 |
| `constitution` | 对已有报告中 9 类名称保留兼夹，自测只提示核实来源 | 依据[市场监管总局对 GB/T 46939—2025 的介绍](https://www.samr.gov.cn/xw/sj/art/2026/art_bbc0d96fbbb741a2a66d2f4f7a44fd82.html)核名称。未实现国标问卷和评分。复盘提示由项目编写 |
| `week` | 按七个班次各安排一次同一目标。选填家里、外卖、食堂、素食场景和已确认耐受的三项食物 | 传统思路见[中医养生保健素养](https://www.haishu.gov.cn/art/2024/4/22/art_1229790084_58995061.html)。计划是生活安排。工具无法检测隐含过敏原或判定膳食是否完整 |
| `tea` | 每批 1–24 项，按原序核名称与目录部位。可按产品顺序分组。earlier 指较早同名位置，across 指涉及之前的其他产品 | 同名不一定同制剂。按产品分开核对配方，异名、表外与不明项另查。优先项只用于提醒，不能据空列表判定安全 |
| `practice` | 八段锦与太极复习、印堂与内关按揉各限对应场景。风险未明不提供操作步骤 | 先核成年、运动或局部条件。新手要有指导。示例不能当作个体运动处方 |
| `follow`、`totals` | 前者按班次统计 1–31 条逐日记录。后者只用同一窗口已知总数，重合下界为两项之和减总天数与零的较大者，上界为两项较小者 | 无法还原逐日数据。安全情况不明时先补问。中途换药、调班和缺失要保留，不把达标解释为疗效 |

### 目录、合用和功法的来源

- [国家卫健委 2023 年增补表](https://www.nhc.gov.cn/wjw/c100175/202311/59e03b384f9a4d0b9623e19b813f6cc4/files/1734002827682_24428.pdf) 9 项和 [2024 年增补表](https://www.nhc.gov.cn/sps/c100088/202408/53150d0918ec40899b5293147ec0dd01/files/1743489816870_85520.pdf) 4 项仅用于按名查原页及部位。还要核实公告当下效力、地区、物种、炮制、使用限制及标签。没有把整个目录、处方或药品数据库装进来。
- 西洋参与华法林要区分[健康志愿者随机研究](https://pubmed.ncbi.nlm.nih.gov/15238367/)和[临床资料中的警示](https://www.mskcc.org/cancer-care/integrative-medicine/herbs/ginseng-american)，不能把不同方向的风险合并成一个确定结论。另查 [灵芝](https://www.mskcc.org/cancer-care/integrative-medicine/herbs/reishi-mushroom)、[黄芪](https://www.nccih.nih.gov/health/astragalus)、[当归](https://www.mskcc.org/cancer-care/integrative-medicine/herbs/dong-quai)、[甘草](https://www.nccih.nih.gov/health/licorice-root)、[人参](https://www.nccih.nih.gov/health/asian-ginseng)和[银杏叶相关合用资料](https://www.nccih.nih.gov/health/providers/digest/herb-drug-interactions)。这些风险入口与食物增补表各有适用范围。
- [国家体育总局八段锦动作资料](https://www.sport.gov.cn/qgzx/n5407/c875105/content.html)、[太极拳练习要领](https://www.sport.gov.cn/n20001280/n20001265/n20066978/c20285704/content.html)、[NCCIH 太极](https://www.nccih.nih.gov/health/tai-chi-what-you-need-to-know)与[气功](https://www.nccih.nih.gov/health/qigong-what-you-need-to-know)。动作回顾与完整训练的效果分开看。按揉定位和局部停用条件参阅 MSK 患教的[印堂](https://www.mskcc.org/zh-hans/cancer-care/patient-education/acupressure-stress-and-anxiety)与[内关](https://www.mskcc.org/cancer-care/patient-education/acupressure-nausea-and-vomiting)，不能从患教材料推出长期效果。

## 离线资料

在已验证的安装目录下，以 `python3 -I -B -X utf8 scripts/library.py` 加一个模式名调用。先运行 `catalog` 看可用词表，其他模式从本地标准输入读一个不超过 8 KiB 的 JSON，见[五个虚构示例](../SETUP.md#验收)。不要向外传输个人特征、家系、药单或完整查询。脚本和数据只读，不发请求。所有输出都是核查入口，实际使用要回到文中来源。失败返回 2 和 unverified。

| 模式 | 内容 | 解释 |
| --- | --- | --- |
| `compare` | 心肺、疲劳、头晕、头痛、腹盆腔、尿频、鼻咽、关节、用药后变化、神经与视力突变、感染后恶化、暴露后突变、腰背与神经，39 行可重复出现同一病种 | 每行有来源及追问。只使用所选 1–3 个主题的词。阳性与否认重叠归冲突。shared 和 separating_gaps 在有吻合线索的行之间比较，没有吻合则对照全部行。recheck_danger 只提醒回看，未列的仍须独立分诊 |
| `term`、`rare` | 8,758 个 HPO 词条和 116,664 条源关联，4,357 个 ORPHA 编号，包含亚型或分类 | 按英文片段或单个编号核原词。含特殊符号、数字开头或超长的原词需完整输入。2–10 项明确存在表型取交集，另列最多 10 项明确未见的原标注。源标为排除或同一对有矛盾频率时不作阳性命中。按编号仅示前十，无祖先推断或概率模型，不能反推患病率 |
| `cn` | 国家医保局 [2025 版通知](https://www.nhsa.gov.cn/art/2025/12/7/art_53_18971.html)和 [2026 版通知](https://www.nhsa.gov.cn/art/2026/11/14/art_104_23384.html)，分别自 2026 和 2027 年 1 月 1 日执行 | 用短词哈希交集定位 PDF 物理页，最多十页。可能跨行、匹配备注、误报和遗漏。须从原件复核剂型、限制、当地执行及过渡期，不能当批准文号或说明书 |
| `food` | 国家卫健委 [成人高血压食养指南](https://www.nhc.gov.cn/sps/c100088/202301/f01895a06c5349ef999f25da833c166d/files/1732844468193_68545.pdf)（7 证，第 5 页起）、[成人高脂血症食养指南](https://www.nhc.gov.cn/sps/c100088/202301/f01895a06c5349ef999f25da833c166d/files/1732844468018_41219.pdf)（6 型，第 21、24、26、28、30、32 页）、[成人糖尿病食养指南](https://www.nhc.gov.cn/sps/c100088/202301/f01895a06c5349ef999f25da833c166d/files/1732844468278_20318.pdf#page=16)（限成人 2 型，3 证，表 1.2）及[成人高尿酸血症与痛风食养指南 2024 年版](https://www.jyg.gov.cn/api-gateway/jpaas-web-server/front/document/download?fileName=1.%E6%88%90%E4%BA%BA%E9%AB%98%E5%B0%BF%E9%85%B8%E8%A1%80%E7%97%87%E4%B8%8E%E7%97%9B%E9%A3%8E%E9%A3%9F%E5%85%BB%E6%8C%87%E5%8D%97%EF%BC%882024%E5%B9%B4%E7%89%88%EF%BC%89.pdf&fileUrl=YW5UzzlvCwcM%2FNHHX%2FtT6HJxh%2BLGJ6jBdMK4AHwLqiLHJjcXrAYVtkhOr0HD6KrMQDfLiOqVQmDvn3ohPhB2LQZulOfBiLU012vYZ6mmU7IgNAe0vlXfNazs%2Fdl8D7rSpf0FEJXHkuWfY%2BuFVlDtJV2SH3ITaSRjSif15rVegLk%3D#page=21)（4 证，嘉峪关市政府托管 PDF 表 2.2） | 页数按 PDF 物理页。先核各前言第 4 页、原证型、紧迫性和饮食限制。scope 未提供、unknown 或 comorbidity 只查表。尤其注意痛风合并肾功能不全者。guided 只复核专业人员已定方案。uncomplicated 仅限确认无相关合并症且符合人群者，才显示日常复盘示例。这是本项目采取的保守限制。示例由本项目编写，不能当作指南处方、个体证候判定或疗效证明 |

**重建与归属**　脚本内核对 `catalog.json.gz` 的 SHA-256 后才解压。用[构建程序](../bench/build_index.py)顶部提供的原始网址和 SHA-256 准备 `orpha.xml`、`nh25.pdf`、`nh26.pdf`。在仓库外单独存放，使用带 UTF-8 支持的 pdftotext 和 Python，从源码根目录执行 `python -B bench/build_index.py ../raw ../catalog-check.gz`。只向新文件写入。国家医保目录仅保留检索定位信息及来源，不附 PDF 正文。原站变更可能无法重获同版；工具版本可能影响结果，须重核页数和匹配点。

Orphanet © 2026 · [Orphadata Product 4](https://sciences.orphadata.com/phenotypes/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。基于 2026-06-23 版，提取 ORPHA 编号、英文名称、分类与表型关联，保留原频率标签，省略其他字段，未获机构背书。This product uses the Human Phenotype Ontology (terms embedded in Orphadata, 2026-06-23). [Human Phenotype Ontology Consortium](https://hpo.jax.org/) · [Gargano 等，2024](https://doi.org/10.1093/nar/gkad1005)。

## 在本机复核诊断条件、药单与调养记录

只用已验证的 [clinical.py](clinical.py)。不读用户文件，不联网，不写缓存。使用前确认宿主能安全传递匿名结构化输入，工具本身不能保证宿主不记录对话或进程。只传最少的条件编码、成分及没有用户标识的相对量。禁止把病例或用药单写入 GitHub、命令行和日志。遇到紧急情况先求助，禁止等计算。安装目录下用 `python3 -I -B -X utf8 scripts/clinical.py 模式名`，从标准输入传单个 UTF-8 JSON，结束输入。源码目录把前缀换成 `integrations/`。只用固定样例测试。

| 模式 | 作用 | 结果边界 |
| --- | --- | --- |
| `criteria` | 每条路径是必需条件的集合，多条路径为任选其一，冲突单列 | 需先核权威标准与人群，按顺序对回每个条件。无法验证输入有没有漏项，不能确诊 |
| `lr` | 单次似然比更新，按上下界返回精确分数及百分数，依据[牛津 CEBM](https://www.cebm.ox.ac.uk/resources/ebm-tools/likelihood-ratios) | 仅接受小数形式的正值字符串，非独立证据不连乘。上下界是输入情景，不是统计置信区间 |
| `rx`、`catalog` | 列出在用、拟用、同盒和跨产品的成分对，提示重复、值得核的组合与未覆盖项。catalog 无需标准输入 | 只含 78 个成分、类别或食物索引项及 144 个指定组合，另有重复和抗组胺药类规则。覆盖有限。无剂型、剂量、肝肾功能或处方审核能力 |
| `exposure` | 按单一已核成分汇总最近 24 小时的已确认输入，恰好在边界与时间不清的另列 | 相同事件只用一次，保留原单位核算。输入必须已核为每单位毫克及实际单位数。不能推算可以补服多少 |
| `habit` | 统计 1–31 天的执行、达标和不适，分别保留缺失 | 不适先处理。单人前后记录与同期变化不能识别因果效应 |

完整输入示例见 [SKILL.md 中的本地复核](../skills/muse-health/references/evidence.md#复杂情况的本地复核)。下表仅示范虚构计算。

```json
{"pre":["0.1","0.2"],"ratio":["2","3"]}
```

`lr` 对应范围为 2/11 到 3/7。输出精确分数供独立复算。拒绝倒序、百分数误填、零值、重复字段及意外字段。每次只收一个不超过 16 KiB 的对象，返回码 2 表示未验证。不拆分药单来规避 32 项上限，避免漏掉跨组组合。本轮新增证据入口核查于 2026 年 12 月 16 日，使用时重新核对适用地区、产品和最新原文。程序输出的链接仅供定位，没有自动读取条文。

用 `python3 -I -B -X utf8 bench/test_clinical.py` 复跑离线测试。测试检查逻辑组合、数值方向、重复与未知项、输入界限、漏记和计分行为。

**多药核对**　`check_together` 将涉及至少两组提示的成分和对应位置列在一起。核对具体制剂、剂量、人群、用药时间与出血等叠加风险。144 对中含类别推得的线索和重复来源，不能按数量当成独立证据、自动禁忌或完整知识库。重点入口有英国 SPS 的[口服抗凝药](https://sps.nhs.uk/articles/managing-interactions-with-direct-oral-anticoagulants-doacs/)、[大环内酯与他汀](https://sps.nhs.uk/articles/managing-interactions-between-macrolides-and-statins/)、[氯吡格雷与抑酸药](https://sps.nhs.uk/articles/using-clopidogrel-with-proton-pump-inhibitors-ppis/)、[甲氨蝶呤](https://www.sps.nhs.uk/articles/managing-interactions-with-methotrexate/)，[NHS 舍曲林](https://www.nhs.uk/medicines/sertraline/)、[SSRI 与 NSAID 系统综述](https://pubmed.ncbi.nlm.nih.gov/36002638/)和 [NCCIH 草药合用资料](https://www.nccih.nih.gov/health/tips/tips-how-herbs-can-interact-with-medicines)。

## 从技能目录查公开来源

`spl` 确认产品后，`section` 依次加 Set ID、版本号和章节键，重新获取同一份 [DailyMed 公开 XML](https://dailymed.nlm.nih.gov/dailymed/webservices-help/v2/spls_setid_api.cfm)。`terms` 列出章节键和 [FDA 分节编码](https://www.fda.gov/industry/structured-product-labeling-resources/section-headings-loinc)。仅取指定 LOINC 章节及子段文字，每节上限 3,500 字符。截断返回 partial，缺节返回 empty，编号、版本或编码体系不符则未核实。表格、图片和其他位置的警示仍须核原页。

以下命令在已核验的安装目录执行。在源码检出目录复跑时，路径前缀 `scripts/` 换成 `integrations/`。返回 JSON，成功退出码为 0，其他情况也要读取每项状态。不要把患者资料、处方、原始聊天或私人编号作为参数。参数可能被本机记录，外部网站可看到请求内容。

```sh
python3 -I -B -X utf8 scripts/muse_db.py terms
python3 -I -B -X utf8 scripts/muse_db.py probe
python3 -I -B -X utf8 scripts/muse_db.py pubmed cetirizine driving
python3 -I -B -X utf8 scripts/muse_db.py pmid 35585198
python3 -I -B -X utf8 scripts/muse_db.py drug metformin
python3 -I -B -X utf8 scripts/muse_db.py spl 103d109d-f520-409c-8da2-eb6b0fbec891
python3 -I -B -X utf8 scripts/muse_db.py hk HK-46805 HK-69192
python3 -I -B -X utf8 scripts/muse_db.py cn-history H42020607
```

- `terms` 离线列出当前可用的通用词。按 [NCBI ESearch](https://www.ncbi.nlm.nih.gov/sites/books/NBK25499/) 以 AND 组合 1–8 个预设词，按相关性取前五个 PMID。两次 NCBI 请求间至少停一秒，单次、低频使用，注意[共享 IP 的请求限制](https://www.ncbi.nlm.nih.gov/books/NBK25497/?report=printable)。候选需逐一用 `pmid` 核实，再看适用原文。
- [DailyMed SPLs](https://dailymed.nlm.nih.gov/dailymed/webservices-help/v2/spls_api.cfm) 按一个预设通用名搜美国标签，最多返回第一页五条。用 `spl` 核具体 Set ID，不根据首位、相似名称或标签数量推荐产品。搜不到预设词或目标产品可再查官网。
- `hk` 在内存读取整份香港登记 XML，按一至两个注册号精确核对。`cn-history` 在内存读取[长岛综合试验区人民医院](https://www.yantai.gov.cn/art/2025/5/27/art_74173_3263943.html)及[莱州市驿道中心卫生院](https://www.yantai.gov.cn/art/2025/3/19/art_84368_3243649.html)的两张历史表，文号由 H、Z、S、B、J 之一加八位数字组成。程序检查传输声明的字节数（若有）、表格闭合、表头与已核历史行数。表格变更时先核实来源，不能把截断当成未命中。两者下载时均不传入待查产品编号，不写磁盘缓存。大陆公示仅提供 2025 年当地的品名、厂家线索，不含全国注册库，不能认定现行批准状态。
- `probe` 单独测试三种公开编号，逐项核标识并报告。历史表和主题检索另测。`partial` 要报缺口，`empty` 表示本次无匹配，`unverified` 则该项未核到。接口失效可用经许可的官方网页。没有任何一个状态能确认诊断或合用安全。

在源码根目录用 `python3 -I -B -X utf8 bench/test_database.py` 做离线测试。用 `python3 -I -B -X utf8 install.py --pack ../muse-health.zip` 在不存在的目标文件处复建发布包。使用原始字节和 LF 换行。只核十三个文件，不带测试、病例、开发工具或私人数据。

## 8.0 逐条核查出处

查到候选后，再用浏览器打开原文。大陆产品可按批准文号访问国家政务服务平台的[国产药品查询](https://app.gjzwfw.gov.cn/jmopen/webapp/html5/datasearchgcyp/index.html)和[进口药品查询](https://app.gjzwfw.gov.cn/jmopen/webapp/html5/datasearchjkyp/index.html)。需要验证码时停在入口，核对包装和完整说明书。说明书标示与可核项目参见[相关管理规定第 11、15、18 条](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2023/art_b1a64fa4b9314ecabadf3c6662b70c48.html)。草药可从 [MSK 专业版条目](https://www.mskcc.org/cancer-care/integrative-medicine/herbs/dong-quai)追查学名、合用证据类型和原研究。

若维护者需要用同一编号核查来源，可选用 [source_check.py](source_check.py)。每次只向官方站点发送一个公开编号，无需密钥，返回来源地址、请求时间、响应字节数、SHA-256 与元数据，不写文件。切勿用病历号或任何私人标识测试。网络及终端可能留下访问记录。不要批量运行。

```sh
python -B integrations/source_check.py pmid 35585198
python -B integrations/source_check.py spl 103d109d-f520-409c-8da2-eb6b0fbec891
```

- [NCBI EFetch](https://www.ncbi.nlm.nih.gov/books/NBK25499/?report=printable) 读取一条期刊题录并核 PMID。核对题名、DOI、出版类型和 [CommentsCorrections](https://dtd.nlm.nih.gov/ncbi/pubmed/doc/out/250101/el-CommentsCorrections.html)。有关联记录时须读其类型及影响。勘误不能直接判为撤稿，未见标记也不保证从未更正。不开全文、不推断论文支持什么。
- [DailyMed SPL](https://dailymed.nlm.nih.gov/dailymed/webservices-help/v2/spls_setid_api.cfm) 核对美国标签 Set ID，提取版本、生效字段、整份标签中观察到的结构化活性成分名及章节索引。同名可能有多种产品和包装，必须再读具体产品的标签和警示。不能用于确认大陆药品、个体用法、相互作用或能否驾驶。
- 输入只接受单个 PMID 或小写 Set ID，目标站点固定。遇到重定向、解析失败或标识不符时停止，转人工核官方原文。安装单文件不会执行此脚本。

## 7.0 的可选香港产品登记核对

[香港政府开放数据](https://data.gov.hk/en-data/dataset/hk-dh-dh_do-hk-dh-do-pharmaceutical-product)提供[产品登记 XML](https://www.drugoffice.gov.hk/eps/psi/DrugList.xml)。[hk_registry.py](hk_registry.py) 先下载整份公开文件到仓库之外，记录实际获取时间、来源、大小、更新日期和 SHA-256。之后的查询完全在本机进行。不会把注册号或用药情况发送给外部服务，命令行参数与终端历史可能留在本机。只用公开注册号测试。

```sh
python -B integrations/hk_registry.py fetch ../hk-snapshot
python -B integrations/hk_registry.py check ../hk-snapshot HK-58956 HK-59832
python -B integrations/hk_registry.py audit ../hk-snapshot
```

示例为两个互不相关的公开登记号，只演示输入格式。变更数据请另取新目录。查单个产品时只填一个注册号。程序核验文件与收据、展示登记名称、持有人与成分。两件产品另列不区分大小写的相同成分文字。未识别的号、重复号或缺失登记字段会中止核对。不能自动识别所有通用名、盐型或同类风险，不能判定合用安全、处方资格、现售状态或购买建议。登记资料与实物不符时请药师核对。

audit 按固定散列顺序从含两至六种成分的产品中选 24 对，三组分别有零个、一个、多个同名成分。用逐项交叉核对的结果与集合交集作比较。这是程序一致性检查，没有评价药物相互作用。源表随时更新，重跑时先比对快照摘要。宿主无脚本权限时只走[公开查询](https://www.drugoffice.gov.hk/eps/do/en/healthcare_providers/search_drug_database.html)。中国大陆另查[国家药监局](https://datasearch.nmpa.gov.cn/)和具体说明书。

## 问诊、药学与记录各自负责什么

| 参考项目和版本 | 实际使用方式 | 不做什么 |
| --- | --- | --- |
| [MeDxAgent](https://github.com/microsoft/MeDxAgent/blob/a1187e184cf1b74d8d2949ac8d071ff2c5036419/src/agents/doctor_q_diff_agent.py) 与 [临床推理 Skill](https://github.com/FreedomIntelligence/OpenClaw-Medical-Skills/blob/b1f9b6e3306f8d870e23b2023057bf730090036f/skills/clinical-diagnostic-reasoning/SKILL.md) | 独立编写单会话流程，找能区分候选解释的一问，核反例，收到新信息后重排。MeDxBench 仍可在评测端使用 | 不运行远程多智能体，不声称多人会诊或已校准的概率 |
| [LIRICAL](https://github.com/TheJacksonLaboratory/LIRICAL/tree/202a06b966f3db7215a1a5c0f3894a3436633f9e) | 解读用户提供的表型排序报告，重新核对实际表现、阴性和未查项 | 没有内置罕见病引擎，不上传基因文件或按排名确诊 |
| [BioMCP 0.9.3](https://github.com/genomoncology/biomcp/tree/5641de7d7b79b53872f8599dbb4dba22e611dcaf) | 可选只读 MCP 工具 `search` 和 `get` 查询候选文章和标识符，再核原文 | 题录不能单独证明疗效。核对[各数据源的许可和适用限制](https://github.com/genomoncology/biomcp/blob/561d3fe06d9dff5485f13a82a4108371f6fdfe88/docs/reference/source-licensing.md) |
| [Pharmacy MCP 1.0.0a1](https://github.com/u9401066/pharmacy-mcp/tree/605a0681a4b938b95fdbcee3e19ac09ab98b15cc) | 可选 `query_pharmacy` 限 RxNorm、DailyMed。看来源、身份和标签索引，再看完整成分和地区 | 预发布工具，没有接通中国大陆说明书库，不根据首条结果推荐购买。未开启病历或库存查询 |
| [MediWise](https://github.com/JuneYaooo/mediwise-health-suite/blob/3ec5443232d791e5a5116640f63ecbc3132e1119/mediwise-health-tracker/SKILL.md) | 按用户授权接收导出的可读记录，区分开药、提醒、实服、预约、就诊和反馈 | 不直接读写其他程序的 SQLite，不默认持久化 |
| [CARE-Bench](../bench/README.md) | 下载固定数据到私有缓存，离线拆题、核答、比较版本 | 不在真实问诊时读题库 |

### 可选的本机连接测试

只供有本地 Python 环境的维护者使用。需要 Python 3.11+、可信环境中已安装的 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)（本次用 1.30.0）和指定的本地服务器。按上表锁定的发布版本或提交安装，BioMCP 采用上游 `biomcp-cli`，Pharmacy 采用上游 `pharmacy-mcp`。两者均可单独测试。程序不下载或安装软件。只传自己已核实的可执行文件路径，参数会启动本地程序。

```sh
python integrations/check_mcp.py --bio /path/to/biomcp --pharmacy /path/to/pharmacy-mcp
```

脚本只通过 stdio 在临时工作目录运行。BioMCP 发送固定英文文献主题并独立查一个固定 PMID。Pharmacy 查询固定通用名 acetaminophen。请求只为探测连接，不以两个文献请求间存在关联为前提。只向控制台打印计数、状态及列明的测试标识，服务端可能输出自己的日志。临时目录不构成安全沙箱。勿输入个人病历、凭据或任意程序路径。

通过时只证明返回了可辨认的题录或带来源的候选项。检索不完整、警告及部分返回需单独检查。药学只返回部分来源或有错误时状态为部分成功且进程返回非零。即使两个来源都返回，也不代表核过某盒药的说明书。不要把该协议测试当作临床工具。

### 草药线索核对

[herbal-interaction-data](https://github.com/tapirro/herbal-interaction-data/tree/d0cf7250b71fbf830dad39e893c2b0bab1339e89) 由 tapirro 发布，仓库标注 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。[本地索引工具](../bench/herbs.py) 不分发数据。首次只下载固定版本到本机，之后按完整学名离线筛选，保留原始来源提示及重复行数。若再发布衍生数据，遵守署名、变更说明和相同方式共享等条件。

```sh
python bench/herbs.py fetch
python bench/herbs.py inventory
python bench/herbs.py lookup "Panax ginseng"
```

不返回上游的严重度、处置建议或推测机制。输出是未核实资料。一个药物类别可包含不同药，同一学名也可能对应不同部位、配方和提取物。只有读过相应原文、能核实具体产品和使用条件后才可判断证据能支持哪一句。可参考 [NCCIH 对草药相互作用证据局限的说明](https://www.nccih.nih.gov/health/providers/digest/herb-drug-interactions)。
