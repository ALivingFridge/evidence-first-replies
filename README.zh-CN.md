# Evidence-First Replies

**PPT 图表写着 19，内嵌 Excel 也写着 19，但原始台账是 16。**

`efr` 读取保存后的文件，按照你指定的台账、模板或清单核对内容。只读核验可以离线完成，无须安装 Office、登录账号或调用模型。

[English](README.md) · [30 秒演示](docs/assets/efr-demo.mp4) · [命令行指南](docs/cli.md) · [接入 Codex](docs/agent.md) · [实验记录](research/README.md)

## 先试一次

在 macOS 或 Linux 上使用 Python 3.10 及以上版本，从源码根目录运行

```sh
python3 -IB scripts/cli.py demo --lang zh
```

如果已经安装命令行工具，在任意目录运行 `efr demo --lang zh` 即可。演示实际读取包内的[演示文稿](examples/dispatch.pptx)、[台账](examples/ledger.csv)和[清单](examples/check.json)。默认不写文件。需要保存报告时，加上 `--html review.html`。

![North 的底表写成了 12，West 的图表和底表都写成了 19。红圈标出与台账不符的三个数值。](docs/assets/report.zh-CN.png)

[打开中文离线报告](docs/assets/report.zh-CN.html) · [English report](docs/assets/report.html) · 从 GitHub 下载后用浏览器打开。

**为什么找到了差异，演示仍然成功？** 演示的目标是检出预先放入的两处差异，检出后退出码为 `0`。正式核验同一份文件时，发现差异返回 `1`。两种模式下，原件的 JSON 状态都保留为 `mismatch`。

## 安装命令行工具

从源码根目录新建一个独立环境。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
efr --version
efr demo --lang zh --html review.html
```

从源码安装可能下载构建工具。已拿到 wheel 时，可按[本地安装说明](docs/cli.md#install-from-a-wheel)离线安装。只读核验无第三方运行依赖。

## 核对自己的文件

假设同一个文件夹有 `report.pptx` 和 `ledger.csv`，台账中 `Site` 是唯一分类，`Units` 是数值。在该文件夹里运行下面这条命令，核对第一页的第一个图表系列。

```sh
efr chart report.pptx ledger.csv Site Units --slide 1 --lang zh --html report.html
```

请先确认口径、单位、期间和分类对应关系。同页有多张图、台账分类重复或要汇总多行时，请查看[核验方法](references/checks.md)。

| 命令 | 用途 |
| --- | --- |
| `chart` | 将 PPT 图表缓存、内嵌工作簿与 CSV 台账逐项对照 |
| `form` | 按模板和字段值核对 Word 或 PPT 段落 |
| `copies` | 对照清单检查目录或 ZIP 内的副本 |
| `check` | 按 JSON 清单核对文字、单元格、表格、图表、回执等 |
| `probe` | 检查文件结构、已存储内容和内部冲突，不核对外部台账 |

交互终端默认显示简明结果。普通命令重定向后仍输出精简 JSON。使用 `--text` 强制显示摘要，`--json` 包含所有一致项。使用 `--html FILE --redact` 只在 HTML 中保留汇总。**终端输出及 JSON 不会脱敏。** 详见[退出码](docs/cli.md#exit-codes)。

## 检查交付包

运行 `efr probe handoff.zip --text --lang zh --html review.html`，逐项查看检查范围。
如果 PDF 标着「仅列出」，EFR 只读到了它的目录信息。要确认它和定稿是否逐字节一致，
可以[用清单核对副本](docs/cli.md#zip-coverage)。正文是否正确仍需另查。

## 可选修复

在激活的虚拟环境中从源码目录执行 `python -m pip install '.[repair]'` 安装 lxml。用内置示例试一次。

```sh
efr demo --lang zh --write-new fixed.pptx --html repair.html
```

只有指定 `--write-new` 才尝试另存。工具拒绝覆盖已有输出，原文件保持不变。写入后会重新读取副本，单独记录 `recheck`。请继续检查实际版式、公式重算和提交状态。[其他示例](examples/README.md) · [隐私边界](SECURITY.md)

## 研究与维护

[180 次历史实验](research/README.md)涉及两套模型配置和三种条件，每个条件分别完成相同的 30 道题。使用完整 Skill 后，一套配置的整题通过数由 13 增至 23，另一套由 24 降至 23。实验早于当前 CLI，无法据此判断本次软件更新的效果。运行 `python3 -IB research/recount.py` 可复算公开数据。

[贡献合成样例](CONTRIBUTING.md) · [更新记录](CHANGELOG.md) · [版本与出处](docs/origin.md) · [MIT 许可](LICENSE)

**作者与维护者 · ALivingFridge**

我开发了 Skill 与核验工具，独立运行了 180 场实验并完成配对分析。
