# Evidence-First Replies

[下载 v0.4.0](https://github.com/ALivingFridge/evidence-first-replies/releases/tag/v0.4.0) · [更新说明](docs/release-notes.md)

助手说“读完了整份记录”。第一次工具返回第 1–4 行，第二次返回第 3–6 行。去掉重叠，它当时拿到了 **6 行，原文有 8 行**。最后两行稍后才返回，其中一行写着两组没有随机分配。

`efr` 让你从一句话查到当时可见的材料。它可以核对阅读范围、图像和短引文，也能检查 SQL、实验结果和 Office 文件。

[English](README.md) · [阅读核验](docs/reading.md#中文速查) · [SQL 和表格](docs/results.md#中文速查) · [命令行](docs/cli.md) · [项目级 Skill](docs/agent.md)

## 重放这段记录

在源码根目录运行。需要 macOS 或 Linux、Python 3.10 及以上版本。

```sh
python3 -IB scripts/cli.py reading --demo --lang zh --html reading.html
```

打开 `reading.html`，从 `C1` 下方的证据编号跳回工具返回。记录第 11 行时，文本覆盖 6/8，指定的两张图只返回了一张。到第 16 行，正文和图都已补齐。`Q3` 的引文把负号写成了正号，仍然无法通过核对。

内置演示复现了预设差异就退出 0。用普通模式检查同一组材料会退出 1。材料已返回只能说明当时有机会看到，无法证明理解。

[原文](examples/field-note.txt) · [核验清单](examples/reading-plan.json) · [中文报告](docs/assets/reading.zh-CN.html)

## 修复发货报表里的两个错误

1 月 31 日下单、2 月 1 日发货的包裹应该计入二月。原查询按下单日期筛选，漏掉了它。

在源码根目录运行这行命令。需要 macOS 或 Linux、Python 3.10 及以上版本，无需安装或联网。

```sh
python3 -IB scripts/cli.py sql --demo --lang zh
```

样例还藏着一个错误。仓位编号要求以小写 `cold-` 开头，原查询把 `Cold-a` 也算了进去。只改日期会留下这个问题。两处一起修改后，3 个测试和 2 个保留样例全部通过。

[原查询](examples/shipping.sql) · [五个样例和预期结果](examples/shipping.json) · [中文离线报告](docs/assets/sql.zh-CN.html)

## 用安装包试用

将 wheel 放在一个新目录，在那里运行下面的命令。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index ./evidence_first_replies-0.4.0-py3-none-any.whl
efr --version
efr sql --demo --lang zh --write-new shipping-fixed.sql --html shipping.html
```

命令另存并重读 `shipping-fixed.sql`，原件保持不变。顶层 `status` 记录原始差异，`repair.status` 为 `saved` 才表示副本已保存并通过复查。运行 `efr sql --demo --json` 查看机器可读结果。

实际使用要准备可信的查询、样例表、预期行和独立复查条件。自动修改只限日期列、大小写处理、左连接和比较边界。涉及业务含义或新增表关系时，用 `--candidate` 复查另写的方案。所有结论都受测试覆盖范围限制。

[编写第一个计划](docs/results.md#author-a-small-test) · [隐私与使用范围](SECURITY.md)

## 其他核验

| 命令 | 可以观察到的结果 |
| --- | --- |
| `efr diff --demo --lang zh` | A02 的实际值是 82，参考值为 28，返回 1。[按键对齐示例](docs/results.md#compare-saved-tables) |
| `efr paired --demo --lang zh` | 两边都是 3/6，但有两项变化。[配对说明](docs/paired.md) |
| `efr demo --lang zh` | 找出图表里的两处预设错误。[Office 示例](examples/README.md) |
| `efr probe handoff.zip --lang zh --text` | 区分查看过内容的文件和仅列出文件名的条目 |

`--redact` 只隐藏 HTML 报告中的明细。终端输出、JSON、SQL 和修复副本仍可能包含私人信息。SQLite 示例只用标准库。核验 DuckDB 数据库和另存 Office 修复副本各有独立的可选依赖。

[变更记录](CHANGELOG.md) · [来源与范围](docs/origin.md) · [MIT 许可](LICENSE)

维护者为 ALivingFridge。
