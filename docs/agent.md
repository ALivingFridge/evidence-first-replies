# Project-scoped Codex Skill · 项目级安装

The CLI and the Skill are separate. The wheel installs `efr` and synthetic demos. The Skill provides instructions and local verification scripts for a file-capable agent. Installing one does not activate the other.

## Try the Skill in a fresh repository

1. Inspect `SKILL.md`, `references/checks.md` and the Python scripts. Use a disposable project with no private data.
2. Unpack the Skill ZIP into `.agents/skills/` in that project. Check the folder layout below. Leave any existing Skill with the same name alone.
3. Open the project in Codex. Check the source location of the Skill before selecting it. If changes are missing, reopen Codex. See the [official Skill guide](https://learn.chatgpt.com/docs/build-skills) for discovery rules.
4. Put copies of `examples/dispatch.pptx` and `examples/ledger.csv` in the test project. Select the project copy of the Skill explicitly and use the example request below. Confirm which instructions and commands actually ran.

```text
.agents/skills/evidence-first-replies/
├── SKILL.md
├── LICENSE
├── SECURITY.md
├── references/checks.md
├── docs/reading.md
├── examples/
│   ├── field-note.txt
│   ├── panels.json
│   ├── reading-plan.json
│   ├── reading-trace.jsonl
│   ├── baseline.csv
│   ├── treatment.csv
│   ├── roster.csv
│   ├── shipping.json
│   ├── shipping.sql
│   ├── observed.csv
│   └── expected.csv
└── scripts/
    ├── archive_guard.py
    ├── delivery.py
    ├── delivery_patch.py
    ├── ooxml_evidence.py
    ├── ooxml_probe.py
    ├── ooxml_structure.py
    ├── paired.py
    ├── quick.py
    ├── reading.py
    ├── reading_audit.py
    ├── reading_log.py
    ├── reading_sources.py
    ├── result_io.py
    ├── results.py
    ├── sql_checks.py
    ├── sql_edits.py
    ├── sql_engine.py
    └── table_diff.py
```

Using the source instead of the ZIP? Copy just the files listed above, preserving their paths. The public CLI adds a presentation layer. The stand-alone Skill still uses its original script outputs, which can include Chinese diagnostics.

## Check a reading claim

From the Skill directory run `python3 -IB scripts/reading.py --demo`. The standalone command returns JSON. It reads a bundled, synthetic trace. With a real record, limit the investigation to the authorized log and sources. [Reading protocol](reading.md)

## Example request

> Use $evidence-first-replies to check slide 1 of dispatch.pptx against ledger.csv. Match Site to Units. List the chart value, embedded workbook value and CSV value for every site. Read only. Preserve both inputs.

> 请用 $evidence-first-replies 核对 dispatch.pptx 第 1 页。以 ledger.csv 为准，按 Site 对应 Units。逐项列出图表、内嵌工作簿和台账的值。只读，保留两份原件。

## Verify independently

From that test project's root, use the standalone script to reproduce the result.

```sh
SKILL_DIR="$PWD/.agents/skills/evidence-first-replies"
python3 -IB "$SKILL_DIR/scripts/quick.py" chart dispatch.pptx ledger.csv Site Units --slide 1 --json
```

Expect exit 1. North is 18/12/18, South is 24/24/24 and West is 19/19/16. The order is chart, embedded cell, then CSV. Compare the agent's response with those results. A successful local command does not prove that an agent loaded the Skill.

The same Skill ZIP includes the paired checker. Run this separate example from the same shell.

```sh
python3 -IB "$SKILL_DIR/scripts/paired.py" --demo --expect changed=2
```

Expect JSON, exit 0, six paired IDs and two passes shared by the two conditions. For terminal summaries and HTML, use the [CLI](paired.md).

From the same shell, run `python3 -IB "$SKILL_DIR/scripts/results.py" sql --demo`. The JSON separates the original four failures from five passing rechecks. Use `diff --demo` instead of `sql --demo` for a planted CSV mismatch (expected exit 1).

## 中文安装说明

下载 Skill 包后，在单独的试用仓库里解压到 `.agents/skills/`，确认 `SKILL.md` 位于上面列出的层级，不要额外套一层目录。若已安装同名 Skill，请在选择时核对来源，不覆盖现有目录。复制两份合成样例到试用仓库根目录，明确选择项目级 Skill，再发出上面的只读请求。手工执行独立复核命令时，预期退出码为 1。图表与内嵌表都写 19 的 West 也应判为不符，因为台账是 16。

核验脚本自身不调用模型。宿主 Agent 的文件访问、联网和数据处理策略仍然单独适用。不要分享个人文档、原始对话或未脱敏的输出。
