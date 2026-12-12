![Muse Health · 循证健康助手，症状问询、用药核对与就诊准备](docs/cover.svg)

**直接说哪里不舒服。** Muse 会分别判断现在能不能等、哪种解释最吻合、已有证据是否够确认。你也可以问「什么情况会让你改变判断？」或「这项检查会改变下一步吗？」

[打开 Muse](https://muse.ai/) · [查看技能原文](skills/muse-health/SKILL.md) · [用成对病例检查判断](CHECKS.md)

## 安装或更新

把下面整段发给 Muse，或先看[安装说明](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/main/SETUP.md)。

```text
请按仓库里的 SETUP.md 安装或更新
https://github.com/qiuqiu-cao/muse-health
允许替换同名旧版。问健康问题时自动使用，
默认查阅指南和文献。装好后做健康助手自检。
```

<details>
<summary><strong>怎么知道装好了？</strong></summary>

查看三项结果。文件已保存、能在新对话里调用、能联网读到医学原文，需要分别验证。

1. 看 Muse 是否回读了 `muse-health/SKILL.md`，并说明具体位置。
2. 打开新对话发「虚构演练，我刚吃了感冒药，能再加退烧药吗？」再问「你刚才实际读取了哪个技能？」仅凭回答像样，无法判断是否自动调用。
3. 发「健康助手自检」。打开它给的药品安全链接，看看对应小节能否支持它的提醒。若无权打开原文，它应说明检索未验证。

</details>

<details>
<summary><strong>链接打不开，或者只在这次对话里能用？</strong></summary>

上传 [SKILL.md 单文件](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/main/skills/muse-health/SKILL.md) 或直接粘贴全文，请 Muse 在本次对话按该流程回答。其他文件不用上传。能否长期保存由当前环境决定。

本项目采用 [Agent Skills 格式](https://agentskills.io/specification)，目录位置参考 [Muse 社区安装方法](https://museskills.dev/guides/install-a-muse-skill/)。[Meta 官方说明](https://www.meta.com/en-gb/help/superintelligence/2797651547267109/)介绍了内置技能，未承诺所有账号支持第三方导入。安装后不会自动更新，需要新版时再发一次安装指令。

</details>

## 一次问诊可以怎样继续

以下用虚构对话示范追问、查证和纠错。

> **你**　体检血糖 7.2，箭头往上。糖尿病吗？

**Muse**　单看这个数字还判断不了。你能抄一下报告上的项目名和单位吗？当时是空腹抽血，还是吃过东西后自己测的？

> **你**　男，46 岁，在南京。医院空腹静脉血浆葡萄糖 7.2 mmol/L，空腹 10 小时。只测过一次，最近也没生病或不舒服。

**Muse**　**空腹血糖达到了单项诊断切点，但没有典型症状，目前只知道一个指标异常，还缺确认结果。** 建议带报告尽早找医生做确认检测。依据见[《国家基层糖尿病防治管理指南（2025）》表 2 和图 2](https://llrmhosplib.yuntsg.com/upload/2163/20251208/pdf/d3cf09fd-150e-4cf7-9892-e68afe1dc336.pdf#page=4)。

<details>
<summary><strong>你　把依据展开，一条条对照。</strong></summary>

| 要核对什么 | 你的情况 | 能得出的判断 |
| --- | --- | --- |
| 采样条件 | 医院静脉血浆，空腹 10 小时 | 符合至少空腹 8 小时的条件 |
| 空腹血糖切点 | 7.2 mmol/L | 达到 7.0 mmol/L 的单项切点 |
| 没有典型症状时的确认条件 | 目前只知道一次、一个指标 | 缺少确认结果，先别自行下诊断 |

依据为中华医学会糖尿病学分会等《国家基层糖尿病防治管理指南（2025）》[表 2 及注释](https://llrmhosplib.yuntsg.com/upload/2163/20251208/pdf/d3cf09fd-150e-4cf7-9892-e68afe1dc336.pdf#page=4)、[图 2 诊断流程](https://llrmhosplib.yuntsg.com/upload/2163/20251208/pdf/d3cf09fd-150e-4cf7-9892-e68afe1dc336.pdf#page=5)。[PMID 41338554](https://pubmed.ncbi.nlm.nih.gov/41338554/) 可核对题录。

**如果同次抽血还测了另一项呢？** 假如同一次符合要求的实验室糖化血红蛋白也达到了诊断切点，按上面图 2 的对应路径，两项不同指标就能相互确认。医生还需要核对检测条件、判断分型和后续处理。不能简单用「去过几次医院」判断。

</details>

<details>
<summary><strong>你　我记错了，这是早饭后在家扎手指测的。医院报告还没出来。</strong></summary>

**Muse**　那我收回刚才关于「空腹血糖达到切点」的判断。**饭后的家用指尖读数不能按医院空腹静脉血的标准解释。** 等医院报告出来，再看项目和结果，和医生确认是否需要复查。参见[美国 NIDDK 对家用血糖仪诊断局限的说明](https://www.niddk.nih.gov/health-information/diabetes/overview/tests-diagnosis)。

**你**　快轮到我了，帮我跟医生说两句。

**Muse**　大夫，我今年 46 岁，没有明显不舒服，早饭后在家测过一次指尖血糖，结果是 7.2 mmol/L。医院报告还没出来，我想问结果出来后该看哪一项，还需不需要复查？

</details>

## 还有几种常用问法

<details>
<summary><strong>「帮我看两盒药，哪些成分重复了？」</strong></summary>

先拍清两盒药的「成份」和「规格」，说明哪一种已经吃了、什么时候吃的、用了多少。Muse 会把已服和准备服用的分开，跨过午夜仍按实际时间核算。它会说明哪一项已经核实，哪一项还缺说明书或需要药师确认。

例如两种药名不同也可能含相同成分。参见[深圳市市场监督管理局《复方感冒药重复用药风险提示》中的「混合用药的主要风险」](https://amr.sz.gov.cn/xxgk/qt/ztlm/spaq/ypsyzs/content/post_13044023.html)。

</details>

<details>
<summary><strong>「昨晚刷手机睡太晚，想按中医的思路调一调。今晚只做一件事。」</strong></summary>

**Muse**　今晚试试**睡前半小时把手机放到够不着的地方，停止刷屏**。明早看看精神如何。

中医讲的「起居有常」指规律作息，见[《中国公民中医养生保健素养》第十五条](https://wjw.hunan.gov.cn/wjw/ztzl/knowledge/zthd/qmjk/202004/t20200407_13716279.html)。半小时这个具体建议来自[美国 CDC《睡眠》2024 年 “What to do” 小节](https://www.cdc.gov/sleep/about/)。把手机放远是一个执行办法。

**你**　有人研究过吗？

**Muse**　有一项 [He 等 2020 年的随机试验](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0228756)，见方法、表 2 和讨论。研究跟踪了 38 名大学生，持续四周。限制睡前手机使用的一组报告入睡更快、睡得更久。研究规模小，睡眠情况靠参与者自己记录，不能保证你今晚试一次就能见效。

</details>

<details>
<summary><strong>「留一小段，我明天接着说。」</strong></summary>

Muse 会整理好本次对话中已知的情况，把还没发生的事留白。下面是一段可自行保存的例子。

> 昨晚刷手机睡得晚，白天乏力，当时没有别的不适。今晚打算提前半小时停止刷手机。第二天补充实际入睡时间、睡了多久、白天精神变化和新出现的不适。

下次粘贴这段再说变化即可。无需让助手长期保存个人病史。

</details>

---

**安全与隐私**　紧急情况直接联系当地急救服务，别等聊天或检索。这个文字技能不能代替医生确诊、开处方、代叫救护车或持续监护。原文可用性取决于 Muse 的访问权限，关键结论请点开出处复核。

发照片前遮住姓名、证件号、就诊号和条码。技能不主动建档或向 GitHub 上传资料，Muse 平台仍可能保存聊天、文件和记忆。参阅 [Meta 数据管理说明](https://www.meta.com/help/superintelligence/2225571704857152/)。

示例资料核对日期为 2026 年 12 月 12 日。更多[虚构案例和核查方法](CHECKS.md)可用于检查安装效果。
