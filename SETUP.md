# 安装 Muse Health 15.0.0-rc6（开发候选版）

> **候选版与正式版边界**：本文件对应本地开发分支 `dev/v15.0.0` 的候选版 **`15.0.0-rc6`**（校验词「望舒知行」，**尚未发布 GitHub Release**）。在正式合并推送并创建 Release 之前，请勿假设 GitHub 上的 `v15.0.0` 下载地址已可用；本地验收请使用下方 `--local` 命令或本机生成的候选 ZIP / 单文件附件。公开正式基线仍为 `v14.0.0`（提交 `9af188a037d192e489d6b44e2d9b7400d245ee3d`）。

只有用户明确要求安装或升级时才写入。完整核心安装需要宿主允许使用 Python 3.10+、写入技能目录和按需访问公开网站。核心二十文件无需 API 密钥、账号连接器、第三方库或常驻服务。可选本地 DICOM 文件头预检与 TID 1500 SR 读取（`scripts/dicom_local.py`）仅在用户另行授权的独立虚拟环境中安装 `integrations/requirements-dicom.txt`（`pydicom==3.0.2`、`highdicom==0.29.1`），默认不安装且缺依赖时优雅返回 `unavailable`。只操作下表二十个目标文件和安装用的临时文件。不要读取或修改私人档案、其他技能、历史、记忆、权限或全局设置。急症优先。

## 完整安装（本地候选版检出）

1. 按技能列表确认原有 `muse-health` 目录。首次安装用宿主支持的位置，例如 `~/workspace/custom-skills/muse-health`（独立验收请使用新建临时目录下名为 `muse-health` 的绝对路径，勿覆盖正在使用的个人目录）。父目录必须已存在。用户只允许读网页、不能运行 Python 或没有校验能力时，跳到下方“仅使用技能正文”。不要自行安装程序或绕过限制。
2. 核对本地检出根目录的 `install.py` 原始字节，SHA-256 必须等于 `d695168e6b64480576bf5bb942ead2c780fb0918fb8cb895d5a0def3a98aba61`。（从 GitHub 安装开发版时，固定同一 40 位提交号拉取并将下方 --local 替换为 `--ref "$REV"` 核验，切勿直接管道传入解释器。）
3. 在仓库根目录执行下列命令，`TARGET` 替换为绝对路径。未授权升级则省略 `--upgrade`。

```sh
TARGET="/absolute/temp/dir/muse-health"
python3 -I -B -X utf8 install.py --local --target "$TARGET" --upgrade
python3 -I -B -X utf8 install.py --target "$TARGET" --verify
```

安装器只允许升级已知原版的 4.3、5.0、5.1、6.0、7.0、8.0、8.1、9.0、10.0、11.0、12.0（`f4aff26`）、13.0（`2da389a`/`dd8c52b`）、前序 14.0.0 本地候选（`28a7465`/`1201c41`/`c29b7c6`）、14.0.0 正式版（`9af188a`）原版完整包、15.0.0-rc1、15.0.0-rc2、15.0.0-rc3、15.0.0-rc4、15.0.0-rc5 完整包及 12.0/13.0/14.0.0/15.0.0-rc1/15.0.0-rc2/15.0.0-rc3/15.0.0-rc4/15.0.0-rc5/15.0.0-rc6 原版合订单文件。已有相同内容就复用。自定义改动、未知旧版、链接、同名脚本冲突或校验错误时停止，保留原件并说明原因。从 14.0.0 完整十六文件包升级时新增 `scripts/evidence_ledger.py`、`scripts/triage_dx.py`、`scripts/lab_panel.py`、`scripts/profile_followup.py` 并更新 `SKILL.md`、四份参考及 `clinical.py`/`tcm.py`/`imaging.py`/`review.py`，保留其余未改动组件。更新前校验二十项，逐文件替换，最后写技能正文。异常会尝试原子回滚，断电或并发写入不保证恢复。失败后先检查文件，不运行未验证的代码。

| 目标文件 | SHA-256，按原始字节 |
| --- | --- |
| `SKILL.md` | `6faa3d232046b8ffb70ba35a0e3ce0c0b5e04af623d9f14fb530ed73e9e7d819` |
| `references/evidence.md` | `e7879ed50f60ff4a0259a5f46efedf418855cba4bb20c120aac6158b08e69930` |
| `references/wellness.md` | `74d624da0e863b6057329e355db4b28a26e9b3f11114cedc73d9e5b0faf46275` |
| `references/medicines.md` | `fe3f02dc40adf194ef39cb5a2a5d6cdb39253a7c0641e61207b4819c829a2b8f` |
| `references/diagnosis.md` | `4bf090eafca3f6e690f82f1f2b29a6ce6aaf72cee1ceb6c87af9cc5d3cc54a14` |
| `references/imaging.md` | `f7d73d61f5899ccf45ecd1aa851d713ce4dcbb5dd64f10de4ae62b4de2de394a` |
| `scripts/review.py` | `ec18d212c7839c76705eacbffe05452c7b15781c45fbd8ad929fb8a247ecf94f` |
| `scripts/profile_followup.py` | `c6f0981b2e81e38f0584749b126691f78a85e12ffff87dacf4ff36020905060b` |
| `scripts/lab_panel.py` | `dd99e5ca3f02d1969a8bfb6f97fccf7f6d2f0bbe861effb7b5a78fa5714d0a62` |
| `scripts/triage_dx.py` | `37a0ad2a7b5071e39cb36345a375c016b6782c5ed620a41f71738c827df49724` |
| `scripts/evidence_ledger.py` | `ff9a4c148b1519caf915582f5a2e13953e9bc23486bd1c994fad5a38045b987b` |
| `scripts/dicom_local.py` | `acfe4c69dc131b9086123d69f2faefdc0a07f6ce83b1c5b5351432a0ec813f36` |
| `scripts/imaging.py` | `2182693e8119c40f142a7eb43d038bca5087ed075cca6cbe5fae2ee2cf51d787` |
| `scripts/catalog.json.gz` | `a1746231fc64b0d95e8e3fb238cc1fa9673ae85ac15ec2e82ed1091be9a4337b` |
| `scripts/tcm.py` | `0d7a106126a466f57138b9cd901eebd563bc0cdf3c8ba790a457d0c2da17e7bd` |
| `scripts/library.py` | `3cdbdbcc039a706e30ddc2c14cb691e6bdfc6fc8b7fd2372f7966b74a1df8883` |
| `scripts/clinical.py` | `fd86088febf3526da2fa678078bbde91627090d06a43e9669578d5f2a0b53836` |
| `scripts/muse_db.py` | `fc6702572cea369ffcbdf5b6e87dc2678bbbd1d6df7d715984776ce37dcaac17` |
| `scripts/source_check.py` | `0143a1ffa4b7df9f67321079fe239be46a20805e70c14b3a1e1bc45d9d2be993` |
| `scripts/hk_registry.py` | `83684362dc47f3721dda85afb54ea4e9e940d450a147225493f0e4a2b5959491` |

**手动初装（本地候选 ZIP）**　本地构建命令为 `python3 -I -B -X utf8 install.py --pack <OUT>/muse-health-15.0.0-rc6.zip`。本次构建的二十文件候选 ZIP SHA-256 为 `fdec6b7801812485001adb960ec22eee24dde9b5099e33242ecfe279183d1da1`（2,992,943 字节）。先核摘要和清单，仅解压到空的独立目录，避免重复嵌套 `muse-health`。核对二十项后按宿主支持的方式导入，不能覆盖已有目录。不要上传整个源码仓库。

## 可选隔离 DICOM 扩展环境（非核心依赖）

默认 20 文件包**不包含且不要求**任何第三方包。仅当需要本机离线核查已授权、去身份 DICOM 文件夹或 TID 1500 SR 文件时，在独立虚拟环境安装锁定依赖：

```sh
python3 -m venv "$VENV"
"$VENV/bin/python" -m pip install --only-binary=:all: -r integrations/requirements-dicom.txt
"$VENV/bin/python" -I -B -X utf8 "$TARGET/scripts/dicom_local.py" capability
"$VENV/bin/python" -I -B -X utf8 "$TARGET/scripts/dicom_local.py" preflight --root "$AUTHORIZED_ROOT" --input "$SERIES_DIR"
```

注意：`dicom_local.py` 绝不读取像素数组、绝不联网、绝不修改原件、拒绝符号链接/NTFS 联接点/重解析点/硬链接/归档文件，且不会在 `stdout`/`stderr` 回显路径、文件名、UID、身份字段值或未通过白名单校验的编码含义；仅检查文件头**不能证明像素烧录文字或私有标签已脱敏**，严禁据此外发或宣称完全匿名。

## 仅使用技能正文（单文件降级版）

仓库内 `SKILL.md` 是模块入口，不能单独覆盖旧版。仅支持单文件时，读取同一提交的 [合订单文件](dist/muse-health.md)，也可以使用内容完全相同的本地构建文件 `muse-health-15.0.0-rc6-standalone.md`（构建命令 `python3 -I -B -X utf8 bench/manual.py <OUT>/muse-health-15.0.0-rc6-standalone.md`，165,514 字节），校验 SHA-256 `f3431d209243e1c9114cd078e358a62f956774166728ccba0694ea1d1c5427ce`、YAML 头的 `name: muse-health`、中文描述、“何时调用随附的数据库查询”和末行版本校验词（`文件末行 · muse-health 15.0.0-rc6 · 校验词「望舒知行」`）。无哈希能力时只在本次对话使用完整文本，注明未验证哈希。单文件走内嵌八步手工对账与原文网页核查，绝不能报告脚本已接入、已保存档案或已设置提醒。

前序原版单文件摘要保留于 `install.py` 的 `PREVIOUS` 清单，包括 `14.0.0`（`ab3464b8a3d4068f27c490338b274b94151e712ba349115b0a5570938af36c8d`）、`14.0.0-rc3`、`13.0`、`12.0`、`11.0`、`10.0`、`9.0`、`5.0` 等，用于安全升级校验。

## 验收

- 从目标位置回读技能正文，按末尾要求做“健康助手自检”，核对末行 `15.0.0-rc6` 与校验词「望舒知行」。保留三行，注明安装方式、回读与注册情况。没有跨对话实际记录，写“自动调用未验证”。
- 用户允许联网时另做“数据库自检”：

```sh
python3 -I -B -X utf8 "$TARGET/scripts/muse_db.py" probe
python3 -I -B -X utf8 "$TARGET/scripts/muse_db.py" cn-history H42020607
```

- **v15 离线目录自检**（核对二十项后从真实技能目录执行，全为虚构匿名输入，零落盘零联网；向用户答复时须全部译为自然中文）：

```sh
python3 -I -B -X utf8 "$TARGET/scripts/review.py" schema
python3 -I -B -X utf8 "$TARGET/scripts/triage_dx.py" catalog
python3 -I -B -X utf8 "$TARGET/scripts/clinical.py" catalog
python3 -I -B -X utf8 "$TARGET/scripts/tcm.py" catalog
python3 -I -B -X utf8 "$TARGET/scripts/lab_panel.py" catalog
python3 -I -B -X utf8 "$TARGET/scripts/imaging.py" schema
python3 -I -B -X utf8 "$TARGET/scripts/profile_followup.py" catalog
python3 -I -B -X utf8 "$TARGET/scripts/evidence_ledger.py" catalog
python3 -I -B -X utf8 "$TARGET/scripts/dicom_local.py" capability
```

## 回滚到 14.0.0 或 12.0.0

如需回退至公开正式版 `14.0.0`，取 `main` 提交 `9af188a037d192e489d6b44e2d9b7400d245ee3d` 对应的原版安装器与十六文件包（或 `v12.0.0` 提交 `f4aff260db4d5b94d0008f098bfa7e74460b6cef` 的十三文件包），先备份保留非技能文件后安装到干净目录并执行 `--verify`。不要写入或读取私人健康档案。
