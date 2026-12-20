# 安装 Muse Health 15.0.0-rc7

本版校验词 **云舟问津**。只需要一个文件。临床咨询要求宿主能够联网并读取原文，无此能力时仅能给紧急求助提示、说明限制和必要追问。不会自动打开网络权限。不要上传健康档案或把聊天原文粘到搜索框。

## 直接让 Muse 升级

在本文件的 GitHub 页面按 y，复制地址中的 40 位提交号。用同一次提交里的分发文件。授权时可以把下面一段交给 Muse，将 REV 换为该提交号。

> 请从 https://raw.githubusercontent.com/qiuqiu-cao/muse-health/REV/dist/muse-health.md 读取完整文件，核对下方摘要和末行，只在确认原入口是未改动的已知版本或目标不存在时，安装到已识别技能目录的 muse-health/SKILL.md。不要动其他文件、私人档案、历史和权限。不要加载旧的脚本或参考包。若无法校验、内容不完整或原文件有定制，请停止覆盖并说明。写入后回读核验，并运行健康助手自检，明确是否实际打开了药品安全原文。不能通过文件列表推断新会话会自动调用。

- SKILL.md 为 61,113 字节，SHA-256 为 `24ffa9d7d3f8d5959de3b495e42f1bea836ee7742cb8d1236cca5b3f6426cb55`。
- 末行应为“文件末行 · muse-health 15.0.0-rc7 · 校验词「云舟问津」”。
- 已知旧版原始摘要列在 [install.py](install.py) 的 PREVIOUS 中。若旧版含 scripts 或 references，原文件留在原处，安装器不读取其内容、不删除它们。新版明确禁止调用它们。若宿主自行索引整个目录且无法隔离，先停止启用，在宿主中选择干净且只启用一份技能的位置。

## 可选的联网安装器

支持 Python 3.10 及以上的宿主可从同一提交单独下载 install.py，检查 SHA-256 为 `c866be1d23202c65f9fa849f749a965e3b8ce7301d9d16394d8e92029f7828a3` 后执行。REV 必须是完整提交号，TARGET 是已存在父目录下、以 muse-health 结尾的独立绝对路径。首次安装不加 --upgrade。禁止直接管道执行下载内容。

```sh
python3 -I -B -X utf8 install.py --ref "$REV" --target "$TARGET" --upgrade
python3 -I -B -X utf8 install.py --ref "$REV" --target "$TARGET" --verify
```

安装和回读均联网核验，拒绝未识别的旧入口。只验证文件完整性，不代表 Muse 已加载、已联网，或已通过医疗评测。若之前装过旧版，在新会话核实实际入口和原文访问记录。详见[实机验收](tests/muse.md)。
