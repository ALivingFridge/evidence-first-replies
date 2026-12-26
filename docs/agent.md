# Using the Skill · 接入 Agent

An agent that supports directory-based Skills needs a folder named
`evidence-first-replies` with [SKILL.md](../SKILL.md),
[references/checks.md](../references/checks.md) and the seven v3.2 Python
modules under [scripts](../scripts). The new cli.py wrapper is optional.
Keep these relative paths together. Inspect the instructions before allowing
a host to load them. Use the host's project-scoped Skill location and avoid
replacing an existing installation. Installing the wheel alone does not
register a Skill.

使用独立 Skill 包时，保留目录名和内部相对路径。先在新的测试项目中启用，避免覆盖日常版本。安装 Python 包只提供命令行入口。请在宿主中另行确认 Skill 是否被识别、此次任务是否真的调用，以及结果是否与文件相符。

## Example request

> Use Evidence-First Replies to check slide 1 of dispatch.pptx against
> ledger.csv, matching Site to Units. Report the saved chart and workbook
> values separately. Preserve the original. Do not write files.

> 请用 Evidence-First Replies 核对 dispatch.pptx 第 1 页。以 ledger.csv 为准，按 Site 对应 Units。分别列出图表缓存与内嵌工作簿的值。只读，保留原件。

## Independent check

Copy the two synthetic files to a disposable task folder. From that folder,
with SKILL_DIR set to the absolute path of the unpacked Skill, run

```sh
python3 -IB "$SKILL_DIR/scripts/quick.py" chart dispatch.pptx ledger.csv Site Units --slide 1 --json
```

Expect a discrepancy at North and West and a match at South. Compare the
agent's response against this result. A successful script invocation alone
cannot establish that the host loaded the instructions. Never share private
documents or unredacted output without authorization.
