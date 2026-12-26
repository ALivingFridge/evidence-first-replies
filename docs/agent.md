# Project-scoped Codex Skill · 项目级安装

The CLI and the Skill are separate. The wheel installs `efr` and a synthetic demo. The Skill provides instructions and the seven original verification modules for a file-capable agent. Installing one does not activate the other.

## Try the Skill in a fresh repository

1. Inspect `SKILL.md`, `references/checks.md` and the Python scripts. Use a disposable project with no private data.
2. Unpack the Skill ZIP into `.agents/skills/` in that project. Check the folder layout below. Leave any existing Skill with the same name alone.
3. Open the project in Codex. Check the source location of the Skill before selecting it. If changes are missing, reopen Codex. See the [official Skill guide](https://learn.chatgpt.com/docs/build-skills) for discovery rules.
4. Put copies of `examples/dispatch.pptx` and `examples/ledger.csv` in the test project. Select the project copy of the Skill explicitly and use the example request below. Confirm which instructions and commands actually ran.

```text
.agents/skills/evidence-first-replies/
├── SKILL.md
├── LICENSE
├── references/checks.md
└── scripts/
    ├── archive_guard.py
    ├── delivery.py
    ├── delivery_patch.py
    ├── ooxml_evidence.py
    ├── ooxml_probe.py
    ├── ooxml_structure.py
    └── quick.py
```

Using the source instead of the ZIP? Copy just the files listed above, preserving their paths. The public CLI adds a presentation layer. The stand-alone Skill still uses its original script outputs, which can include Chinese diagnostics.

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

## 中文安装说明

下载 Skill 包后，在单独的试用仓库里解压到 `.agents/skills/`，确认 `SKILL.md` 位于上面列出的层级，不要额外套一层目录。若已安装同名 Skill，请在选择时核对来源，不覆盖现有目录。复制两份合成样例到试用仓库根目录，明确选择项目级 Skill，再发出上面的只读请求。手工执行独立复核命令时，预期退出码为 1。图表与内嵌表都写 19 的 West 也应判为不符，因为台账是 16。

核验脚本自身不调用模型。宿主 Agent 的文件访问、联网和数据处理策略仍然单独适用。不要分享个人文档、原始对话或未脱敏的输出。
