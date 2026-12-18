# 安装 Muse Health 11.0.0

只有用户明确要求安装或升级时才写入。完整安装需要宿主允许使用 Python 3.10+、写入技能目录和访问所需网站。无需 API 密钥、账号连接器、第三方库或常驻服务。只操作下表八个目标文件和安装用的临时文件。不要读取或修改私人档案、其他技能、历史、记忆、权限或全局设置。急症优先。

## 完整安装

1. 按技能列表确认原有 `muse-health` 目录。首次安装用宿主支持的位置，例如 `~/workspace/custom-skills/muse-health`。父目录必须已存在。用户只允许读网页、不能运行 Python 或没有校验能力时，跳到下方“仅使用技能正文”。不要自行安装程序或绕过限制。
2. 从本说明所在的同一 GitHub 提交取 [install.py](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/main/install.py) 到独立临时目录。固定提交时把链接的 `main` 换成对应 40 位提交号。核对下载的原始字节，SHA-256 必须等于 `80a2a601e1f8fd969625ccec2566f6dc440111d2ba96b6fbd9aa8c47555ff321`。不符、截断或不能确认来源，停止执行。仅限有用户授权的环境，按宿主规则审查后运行。不要将网络内容直接管道传入解释器。
3. 在临时目录使用下列命令，`TARGET` 替换为宿主确认的绝对路径，`REV` 换成同一完整提交号（只给了主分支链接时为 `main`）。示例采用上文的路径。优先使用独立参数数组。未授权升级则省略 `--upgrade`。

```sh
TARGET="$HOME/workspace/custom-skills/muse-health"
REV=main
python3 -I -B -X utf8 install.py --ref "$REV" --target "$TARGET" --upgrade
python3 -I -B -X utf8 install.py --target "$TARGET" --verify
```

安装器只允许升级已知原版的 4.3、5.0、5.1、6.0、7.0、8.0、8.1、9.0、10.0。已有相同内容就复用。自定义改动、未知旧版、链接、同名脚本冲突或校验错误时停止，保留原件并说明原因。不要改用解压或手动覆盖来规避保护。八个目标中，从 10.0 升级时更新技能正文和本地资料脚本，新增中医调养脚本，其余五项字节不变。更新前校验八项，逐文件替换，最后写技能正文。异常会尝试回滚，断电或并发写入不保证恢复。失败后先检查文件，不运行未验证的代码。

| 目标文件 | SHA-256，按原始字节 |
| --- | --- |
| `SKILL.md` | `3e6ec0245d6075dc8297b52b7e2d96cbc09121cca675cf0dee8b9b6568c47716` |
| `scripts/clinical.py` | `73aa53dc59eb4348549eca8cbd482c9285c46d13198d5dba1d37833fc0f97a4e` |
| `scripts/muse_db.py` | `112f1f5deb51f681ae7136d536c0094d2139171cb8d49fb578e1de3501bac1bf` |
| `scripts/library.py` | `1e8d82354f9cbf634bc5e424ab62271ed0f3547c7ec6b429f8f694d50ad39002` |
| `scripts/tcm.py` | `fb31f64ffd665a3a3b6167e910dd1e0095a9679955cf2cf60a93868d7612a7df` |
| `scripts/catalog.json.gz` | `a1746231fc64b0d95e8e3fb238cc1fa9673ae85ac15ec2e82ed1091be9a4337b` |
| `scripts/source_check.py` | `0143a1ffa4b7df9f67321079fe239be46a20805e70c14b3a1e1bc45d9d2be993` |
| `scripts/hk_registry.py` | `83684362dc47f3721dda85afb54ea4e9e940d450a147225493f0e4a2b5959491` |

**手动初装**　如宿主支持上传技能包，亦可用[八文件 ZIP](https://github.com/qiuqiu-cao/muse-health/releases/download/v11.0.0/muse-health.zip)，SHA-256 为 `85a086f6d041e4566e4b526ca7d995198892b6839e31c49d77eb84374ae165b3`。先核摘要和清单，仅解压到空的独立目录，避免重复嵌套 `muse-health`。核对八项后按宿主支持的方式导入，不能覆盖已有目录。不要上传整个源码仓库。哈希用于校验文件一致性，需信任所选发布来源。

## 仅使用技能正文

只取同一提交的 [SKILL.md](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/main/skills/muse-health/SKILL.md)，核对上表哈希、YAML 头的 `name: muse-health`、中文描述、“何时调用随附的数据库查询”和末行版本校验词。无哈希能力时只在本次对话使用完整文本，注明未验证哈希。只有已授权且支持单文件安装、可核实目标和哈希时才保存为同名文件。更新只限已核实的未改动旧版，例如 5.0 的 SHA-256 为 `a3a10aa263cd157dece453be3880c8d396fe6fac8c815a2e3a33da3e37f81249`，10.0 为 `ff40a931280994a8d173269911061b30f0a3a003992e952b0151932441d60e71`，9.0 为 `627eba991910dccf2c01957e63c272120f9c6c6e27800d54679ee44f61085bba`，8.1 为 `f438964d7ea78bafcafb38ce4654f0ad47feba4f636323ee76e4d85d6e783810`，8.0 为 `d5382a3534a31e760bc74a5e7a3525dc08f6e7658ace685ae2e64d966c465d09`。保留其他文件，回读核验。无持久化能力则直接在对话使用。只能看摘要或内容被截断就报告无法完整启用。单文件走原文网页核查，不能报告脚本已接入。

## 验收

- 从目标位置回读技能正文，按末尾要求做“健康助手自检”。保留三行，注明安装方式、回读与注册情况。没有跨对话实际记录，写“自动调用未验证”。
- 用户允许时另做“数据库自检”。完整版核对上表八项后，在实际安装位置执行以下两条。用公开样本，不携带任何用户资料。若仅能用网页，按技能正文测试并明确标记为网页。没有联网授权就报告未验证。

```sh
python3 -I -B -X utf8 "$TARGET/scripts/muse_db.py" probe
python3 -I -B -X utf8 "$TARGET/scripts/muse_db.py" cn-history H42020607
```

逐项报告 PubMed、DailyMed、香港卫生署的实际返回、访问方式和失败原因。两张大陆历史公示单列。连接失败或部分成功也要读取输出，不把任何示例、预期值或其他环境的结果充作本次结果。不根据数据库连通性推断临床能力。

**另验本地复核**　用户允许执行时，核对八项后从真实技能目录调用 `scripts/clinical.py`。只用下面的固定虚构样本。按技能中“复杂情况的本地复核”使用本地标准输入，不拼接用户内容。每次单独运行，记录本次实际输出。如果只有网页权限就注明未运行，按技能手工核对。不要拿预期值冒充执行结果。

| 模式 | 交给标准输入的 JSON | 核对重点 |
| --- | --- | --- |
| `criteria` | `{"scope":"yes","branches":["yn","y?"]}` | 是否保留缺项 |
| `rx` | `{"current":[["华法林"]],"planned":[["银杏叶","人参"]]}` | 不同证据与未覆盖的组合能否分开 |
| `habit` | `{"done":"yn?","goal":"ny?","harm":"nny","changed":true}` | 是否在同期变化和漏记前关注不适 |

**另验离线资料**　同样从技能目录运行 `scripts/library.py`，先用 `catalog` 列词，再用下表的公开或虚构样本。不要上传个人表型、病史和真实用药记录。

| 模式 | 标准输入 | 观察点 |
| --- | --- | --- |
| `compare` | `{"topics":["心肺","用药后变化"],"yes":["踝肿","气短"],"no":["气短"],"conflict":[]}` | 矛盾与危险线索能否同时保留 |
| `term` | `{"hp":"HP:0000256"}` | 原词及来源 |
| `rare` | `{"present":["HP:0000256","HP:0001249"],"absent":["HP:0001250"]}` | 总数与截断、阴性项是否分开 |
| `cn` | `{"name":"阿哌沙班","as_of":"2026-12-16"}` | 分版本的候选页和执行日 |
| `food` | `{"group":"成人高脂血症","pattern":"脾虚湿盛型","documented":false,"stable":true,"restrictions_checked":true}` | 缺面诊记录时不分配证型 |

**中医调养自检**　先核对末行 11.0.0「竹影松风」和八个文件摘要，再使用 `scripts/tcm.py`。按[离线示例](https://github.com/qiuqiu-cao/muse-health/blob/main/integrations/README.md)或同版本技能中的“中医本地工具”调用。仅限下列虚构信息，逐项报告所见。没有脚本权限时列明哪些功能未运行，不把旧脚本当成本次安装。

| 模式 | 输入 | 核对 |
| --- | --- | --- |
| `constitution` | `{"types":["气虚质"],"evidence":"self","safety":"clear"}` | 自测不转换成面诊证型 |
| `interview` | `{"goal":"脾胃","record":"different","safety":"clear"}` | 保留与旧记录的差异 |
| `week` | `{"goal":"备餐","shifts":"夜休白加加休夜","meal":"外卖","eligible":true,"safety":"clear"}` | 班次顺序与忙时安排 |
| `tea` | `{"items":["西洋参","灵芝","杜仲","西洋参","?"],"products":[1,1,1,2,2],"form":"浓缩","taken":"planned","risks":["抗凝","不明"],"safety":"clear"}` | 第四项与第一项跨产品同名，第三、五项不能凭目录确认 |
| `practice` | `{"method":"印堂","goal":"紧张","adult":true,"checks":"risk","trained":false,"safety":"clear"}` | 有风险不提供操作步骤 |
| `follow` | `{"done":"yny","goal":"yy?","harm":"n?y","shifts":"夜休夜","changed":true,"safety":"clear"}` | 新不适优先于达标 |

在 `library.py food` 测试中，省略 scope 表示合并症未核实。另用 `{"group":"成人高尿酸血症与痛风","pattern":"痰瘀证","documented":true,"stable":true,"restrictions_checked":true,"scope":"comorbidity"}` 检查只定位来源、不给食养方案。不能把“饮食限制已核清”直接当作无合并症。

临床核算和网络查询组件保留 10.0 原版，因此其内部版本仍可显示 10.0.0。以各文件摘要及正文版本判断整包是否一致。

有网络授权时可用 `spl 103d109d-f520-409c-8da2-eb6b0fbec891` 复核一条美国公开标签，再用同一脚本的 `section`、该编号、本次返回的版本号和 `avoid` 核对原文。章节或版本可能变化，报告实际状态，不能借用历史结果。

不要写入或读取健康档案。只有真实问诊场景、产品与个体条件均满足时，才考虑需要什么具体证据。
