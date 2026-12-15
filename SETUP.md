# 安装 Muse Health 8.1.0

只有用户明确要求安装或升级时才写入。完整安装需要宿主允许使用 Python 3.10+、写入技能目录和访问所需网站。无需 API 密钥、账号连接器、第三方库或常驻服务。只操作下表四个目标文件和安装用的临时文件。不要读取或修改私人档案、其他技能、历史、记忆、权限或全局设置。急症优先。

## 完整安装

1. 按技能列表确认原有 `muse-health` 目录。首次安装用宿主支持的位置，例如 `~/workspace/custom-skills/muse-health`。父目录必须已存在。用户只允许读网页、不能运行 Python 或没有校验能力时，跳到下方“仅使用技能正文”。不要自行安装程序或绕过限制。
2. 从本说明所在的同一 GitHub 提交取 [install.py](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/main/install.py) 到独立临时目录。固定提交时把链接的 `main` 换成对应 40 位提交号。核对下载的原始字节，SHA-256 必须等于 `3ce251288d14e1b424eb488a5fcd094d45df22a0042902723e9b7a819a0638cf`。不符、截断或不能确认来源，停止执行。仅限有用户授权的环境，按宿主规则审查后运行。不要将网络内容直接管道传入解释器。
3. 在临时目录使用下列命令，`TARGET` 替换为宿主确认的绝对路径，`REV` 换成同一完整提交号（只给了主分支链接时为 `main`）。示例采用上文的路径。优先使用独立参数数组。未授权升级则省略 `--upgrade`。

```sh
TARGET="$HOME/workspace/custom-skills/muse-health"
REV=main
python3 -I -B -X utf8 install.py --ref "$REV" --target "$TARGET" --upgrade
python3 -I -B -X utf8 install.py --target "$TARGET" --verify
```

安装器只允许升级已知原版的 4.3、5.0、5.1、6.0、7.0、8.0。已有相同内容就复用。自定义改动、未知旧版、链接、同名脚本冲突或校验错误时停止，保留原件并说明原因。不要改用解压或手动覆盖来规避保护。更新前校验四项，逐文件替换，最后写技能正文。异常会尝试回滚，断电或并发写入不保证恢复。失败后先检查文件，不运行未验证的代码。

| 目标文件 | SHA-256，按原始字节 |
| --- | --- |
| `SKILL.md` | `f438964d7ea78bafcafb38ce4654f0ad47feba4f636323ee76e4d85d6e783810` |
| `scripts/muse_db.py` | `b4c04111a40d1da805a84090964561bbc9e1cd1e7070a6f2541a3b16d698822f` |
| `scripts/source_check.py` | `0143a1ffa4b7df9f67321079fe239be46a20805e70c14b3a1e1bc45d9d2be993` |
| `scripts/hk_registry.py` | `83684362dc47f3721dda85afb54ea4e9e940d450a147225493f0e4a2b5959491` |

**手动初装**　如宿主支持上传技能包，亦可用[四文件 ZIP](https://github.com/qiuqiu-cao/muse-health/releases/download/v8.1.0/muse-health.zip)，SHA-256 为 `43d1f9c74dbb8a945984989f3d8fedaf843c3ad35065c0e1380f5941e7885018`。先核摘要和清单，仅解压到空的独立目录，避免重复嵌套 `muse-health`。核对四项后按宿主支持的方式导入，不能覆盖已有目录。不要上传整个源码仓库。哈希用于校验文件一致性，需信任所选发布来源。

## 仅使用技能正文

只取同一提交的 [SKILL.md](https://raw.githubusercontent.com/qiuqiu-cao/muse-health/main/skills/muse-health/SKILL.md)，核对上表哈希、YAML 头的 `name: muse-health`、中文描述、“何时调用随附的数据库查询”和末行版本校验词。无哈希能力时只在本次对话使用完整文本，注明未验证哈希。只有已授权且支持单文件安装、可核实目标和哈希时才保存为同名文件。更新只限已核实的未改动旧版，例如 5.0 的 SHA-256 为 `a3a10aa263cd157dece453be3880c8d396fe6fac8c815a2e3a33da3e37f81249`，8.0 为 `d5382a3534a31e760bc74a5e7a3525dc08f6e7658ace685ae2e64d966c465d09`。保留其他文件，回读核验。无持久化能力则直接在对话使用。只能看摘要或内容被截断就报告无法完整启用。单文件走原文网页核查，不能报告脚本已接入。

## 验收

- 从目标位置回读技能正文，按末尾要求做“健康助手自检”。保留三行，注明安装方式、回读与注册情况。没有跨对话实际记录，写“自动调用未验证”。
- 用户允许时另做“数据库自检”。完整版核对上表四项后，在实际安装位置执行以下两条。用公开样本，不携带任何用户资料。若仅能用网页，按技能正文测试并明确标记为网页。没有联网授权就报告未验证。

```sh
python3 -I -B -X utf8 "$TARGET/scripts/muse_db.py" probe
python3 -I -B -X utf8 "$TARGET/scripts/muse_db.py" cn-history H42020607
```

逐项报告 PubMed、DailyMed、香港卫生署的实际返回、访问方式和失败原因。两张大陆历史公示单列。连接失败或部分成功也要读取输出，不把任何示例、预期值或其他环境的结果充作本次结果。不根据数据库连通性推断临床能力。
