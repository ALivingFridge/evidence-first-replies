# Evidence-First Replies

**作者与维护者 · ALivingFridge**

我开发了 Skill 与交付核验工具，独立运行了 180 场实验并完成配对分析。

[English](README.md) · [示例命令](examples/README.md) · [接入 Agent](docs/agent.md) · [实验与复算](research/README.md)

用原始台账、模板或文件清单核对 AI 助手实际交出的文件。可以在终端独立运行，也可以作为 Skill 交给有文件访问能力的 Agent 使用。只读检查使用 Python 标准库。

## 图表和底表一致，为什么还会出错？

打开示例 [PowerPoint](examples/dispatch.pptx)，三个站点的发货量看起来都很正常。把图表缓存、内嵌工作簿和 [原始台账](examples/ledger.csv) 放在一起，就能发现两种错误。

| 站点 | 图表缓存 | 内嵌工作簿 | 原始台账 | 核验结果 |
| --- | ---: | ---: | ---: | --- |
| North | 18 | **12** | 18 | 图上对了，底表仍是旧值 |
| South | 24 | 24 | 24 | 三处一致 |
| West | **19** | **19** | 16 | 图和底表一致，但都与台账不符 |

## 一条命令复现

在 macOS 或 Linux 上使用 Python 3.10 及以上版本。从仓库根目录运行，无需模型、账号、Office 或其他 Python 包。

```sh
python3 -IB scripts/cli.py check examples/check.json --root examples --json
```

预期退出码为 **1**，表示找到了两处预设的差异。图表输出的 `actual` 依次列出缓存与底表，`expect` 来自 CSV。汇总如下。

```json
{"match": 1, "mismatch": 2, "unknown": 0}
```

再试一份正确的文件。下面的命令核对 Excel 中的发货量和公式文本，预期退出码为 0。

```sh
python3 -IB scripts/cli.py check examples/cells.json --root examples
```

## 可以检查什么

| 命令 | 用途 | 对照材料 |
| --- | --- | --- |
| `chart` | 按分类核对 PPT 原生图表和内嵌工作簿 | [CSV 台账](examples/ledger.csv) |
| `form` | 核对 Word、PPT 模板中的替换字段 | [页眉示例](examples/README.md#word) |
| `copies` | 对照原件逐字节核验 ZIP 或目录，可检查多交和漏交 | [文件清单](examples/sources.csv) |
| `check` | 组合检查段落、表格、单元格、文件和回执 | [计划格式](references/checks.md) |
| `probe` | 读取文件结构、存储的文本和内部关联 | [结构探查](examples/README.md#probe) |

计划里的输入路径相对于 `--root`。计划文件本身、HTML 和修复副本的路径相对于当前工作目录。请先核实来源、期间、单位和对应关系。检查通过只覆盖明示项目，无法证明实际渲染、公式重算、事实真实性或外部提交成功。

## 可选安装

直接运行源码即可体验全部只读功能。想长期使用 `efr` 命令，可在仓库根目录安装，安装过程可能需要联网取得构建依赖。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
efr --help
efr check examples/cells.json --root examples
```

[另存修复示例](examples/README.md#repair)需要 lxml。只有明确指定 `--write-new` 才会尝试另存副本。请保留原件。读取结果时，顶层状态描述原件，`recheck` 描述另存副本。JSON 可能包含原文，`--redact` 只对 HTML 生效。

[Agent 接入说明](docs/agent.md)列出了独立 Skill 所需的文件。工具自身不联网，宿主 Agent 对文件的处理取决于自身配置。

## 同一批任务，工具和规则分别带来什么变化？

历史 v3.2 课程实验中，两套模型配置各做 30 道题，每题分别使用三种条件。下表按整题是否通过验收计数。

| 记录的配置 | 原模型 | 工具和用法 | 完整 Skill |
| --- | ---: | ---: | ---: |
| GPT-5.6 Luna Medium | 24/30 | 25/30 | 23/30 |
| GPT-6.2 Astra High | 13/30 | 23/30 | 23/30 |

第二套配置加上完整规则后，相对仅给工具和用法新增通过 3 题，也退步 3 题。第一套配置未表现出稳定提升。共计 180 场，其中 179 场正常结束，1 场超时计入失败。详见[方法、配对结果和限制](research/README.md)。

```sh
python3 -IB research/recount.py
python3 -IB -m unittest discover -s tests -v
```

第一条从[脱敏逐场记录](research/trials.csv)复算统计量。第二条运行软件测试，未安装 lxml 时会跳过 3 项修复测试。

[参与贡献](CONTRIBUTING.md) · [隐私与使用边界](SECURITY.md) · [版本和来源](docs/origin.md) · [MIT 许可](LICENSE)
