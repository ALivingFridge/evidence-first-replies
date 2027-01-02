# Using the verifier · 命令行指南

The supported environment is Python 3.10 or later on macOS or Linux. No model, account or Office suite is needed. Source examples below assume the project root. Run `efr COMMAND --help` for the exact flags.

## Install from a wheel

Put the wheel in an empty directory and open a terminal there. This uses the local file without contacting a package index.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index ./evidence_first_replies-0.4.0-py3-none-any.whl
efr --version
efr reading --demo
efr sql --demo
efr paired --demo --expect changed=2
efr demo
efr demo --lang zh --html review.zh-CN.html
```

在 wheel 所在的目录运行上面的命令。激活同一个虚拟环境后可在任意目录使用 `efr`。阅读、SQL、表格、配对和 Office 示例都随 wheel 打包，无需另下示例。需要退出虚拟环境时运行 `deactivate`。

For optional Office repair, use a compatible local lxml installation or, with network access, install the extra from the directory containing the wheel.

```sh
python -m pip install './evidence_first_replies-0.4.0-py3-none-any.whl[repair]'
efr demo --write-new checked.pptx --html checked.html
```

The second command requests a new copy explicitly. The top-level JSON result still describes the original. Look at `recheck` for the separate copy. If a write or recheck fails, inspect any file left behind before doing anything with it.

For the optional DuckDB engine, install `python -m pip install './evidence_first_replies-0.4.0-py3-none-any.whl[duckdb]'` or use a preinstalled compatible DuckDB. The extra may require network access. The SQLite demo works without it. Review [SQL safety and input rules](results.md) before using your own queries.

Optional PDF extraction uses the `pdf` extra. To use a local wheel with package-index access, run `python -m pip install './evidence_first_replies-0.4.0-py3-none-any.whl[pdf]'`. For offline use, supply a compatible local installation or a versioned UTF-8 page export. [Trace and source formats](reading.md)

## Without installing

From the project root, substitute `python3 -IB scripts/cli.py` for `efr`. You can also run `python -m pip install .` inside a dedicated environment for a persistent command. A source install may download build dependencies. Install `'.[repair]'` instead for lxml support.

## Commands and results

| Command | Purpose |
| --- | --- |
| `efr reading --demo` | Check a synthetic reading claim, returned images and a quote with the wrong sign. [Guide](reading.md). |
| `efr sql --demo` | Try a synthetic two-edit repair and inspect the separate checks. |
| `efr diff --demo` | Detect a planted CSV mismatch. A difference exits 1. |
| `efr paired --demo` | Match two shuffled synthetic CSVs to their roster. [Match your own rows](paired.md) with `--id` and `--outcome`. |
| `efr demo` | Read and verify the fixed sample. No files are written by default. |
| `efr demo --html demo.html` | Do the same and save a standalone report. |
| `efr check examples/check.json --root examples --text` | Run a regular check on the same files. Two discrepancies produce exit 1. |
| `efr check examples/cells.json --root examples --json` | Compare the stored number and formula text. Both checks match. |
| `efr chart dispatch.pptx ledger.csv Site Units --slide 1 --root examples` | Check the first series on slide 1, using Site as the category. |
| `efr form letter.docx template.docx fields.json --root examples` | Check mapped fields, including the header. |
| `efr copies packet.zip sources.csv --exact --root examples` | Require an exact inventory and byte matches. |
| `efr probe examples/dispatch.pptx` | Inspect structure and internal chart evidence. This does not consult the CSV. |

The Office demo checks the input hashes, the categories' values, and the expected outcome. Its JSON includes `demo.verified`. An altered sample is an error. Copy the fixtures and use a regular command to explore changes.

- `--text` keeps a short, readable display even when redirecting output. Ordinary terminal checks default to text. Long values and large lists may be shortened for display. Set `NO_COLOR=1` for plain text.
- `--json` includes matching rows and full values. Piped regular checks retain compact JSON without matching rows by default. A piped probe retains its structural JSON. `demo` defaults to text even in a pipe.
- `--lang en` is the default. `--lang zh` or `--lang zh-CN` selects Chinese summaries. Status keys, filenames, evidence values and technical tokens stay intact. Low-level engine scripts keep their original output.
- `--html fresh.html` writes a new offline report. `--redact` reduces **only the HTML** to aggregate results. Even full HTML reports never load external scripts, images or fonts. Inspect your documents and local output before sharing.
- `--root` is the directory containing the plan's inputs. The plan path, probe paths, report and copy paths are relative to the current directory unless absolute. Output parents must already exist. Use new names, no symlink parents or `..`.

### ZIP coverage

From the repository root, compare these checks on the same synthetic file.

```sh
efr probe examples/packet.zip --text
efr copies packet.zip sources.csv --exact --root examples
```

The first command lists `records/ledger.csv` without reading its contents.
The second compares it with the original named in `examples/sources.csv`
and checks the full file list. Both commands exit 0 for this example.

For a ZIP with a readable directory, `probe --json` adds `coverage` to the
file record and `outcome` to each member. The five counts sum to
`member_count` (files only). A directory entry counts toward the archive
limit but has no file contents. The existing `status` records how a member
was handled. For example, an `inspected` document can still fail.

| Outcome | What happened |
| --- | --- |
| `structure_read` | EFR read the Office structure. Check the child findings for conflicts or missing evidence. |
| `listed_only` | Directory metadata only, including for HTML, PDF or CSV. No content or CRC check. |
| `not_supported` | A recognized format outside this probe's scope, such as a nested ZIP or legacy DOC. |
| `unknown` | EFR could not finish reading the file, for example after hitting a budget. |
| `failure` | The file failed a structural check. |

Listed-only files do not change the exit code. Unsupported or unknown
members result in exit 2 unless a structural failure takes priority.
The terminal and full HTML list member names. Redacted HTML reports only
aggregate counts. See [limits](../SECURITY.md) before working with sensitive files.

### Exit codes

For reading, a successful `--scan` just finds candidates. A real audit returns 0 for coverage of the declared scope, 1 for a gap or a conflicting quote, 2 for unresolved inputs or evidence and 3 for any requested output that could not be saved. See the [precedence rules](reading.md#verdicts).

For `sql` and `diff`, see [repair and exit semantics](results.md#exit-and-report-semantics).

| Code | Meaning |
| --- | --- |
| 0 | All requested checks matched, a saved copy passed recheck, or the demo reproduced its expected discrepancies. Probe reports a readable structure. |
| 1 | At least one discrepancy in a regular check, or a structural failure in a probe. |
| 2 | Evidence missing or ambiguous, invalid arguments, or an invalid demo. |
| 3 | A requested HTML report could not be saved after an otherwise successful check. A probe reports 3 whenever its receipt fails. |
| 4 | A requested copy could not be saved or verified. |

For `paired`, changes are observations. A wrong count claim on complete pairs returns 1. Any missing or ambiguous pair takes priority and returns 2. In Office checks a mismatch takes priority over an unknown. A copy failure takes priority over both. For normal checks, inspect `html_issue` even on exit 1, 2 or 4. A structural probe uses `receipt` for HTML status. The JSON output can contain sensitive text.

## 实际核验时如何判断结果

- `sql` 和 `diff` 保留原始判断。请求另存时以 `repair.status` 和复查为准。详见[中文速查](results.md#中文速查)。
- `paired` 核对两组结果。发生变化本身不报错，配对完整但声明不符返回 1，配对不完整返回 2。
- PPT 演示会校验合成样例和预设答案。正常核验请使用 `check`、`chart`、`form` 或 `copies`。请勿把演示成功当成自己的文档已经通过。
- 退出码 0 表示通过或演示符合预期，1 表示发现差异，2 表示证据不足或请求无效，3 表示报告保存失败，4 表示副本写入或复查失败。部分检查既有差异又有待核项，请同时看数量。
- `probe` 查看内部结构，一份 PPT 可以结构完整却与原始台账不符。要逐项核对数据，请另用 `chart` 或 `check`。
- ZIP 里的「仅列出」表示只读了目录，未核验文件内容，单独出现时不改变退出码。「不支持」或「待核验」会返回 2，结构检查失败优先返回 1。脱敏 HTML 仅保留汇总数量。
- 模板版式及其关联文件也占用条目。PPTX 最多 1,024 项，DOCX、XLSX 和内嵌工作簿最多 512 项，外层 ZIP 最多 256 项。超限时请查看具体数值，不能据此判定文档损坏。
- `--lang zh` 用于中文摘要。`--text` 强制简明显示。脚本读取完整结果时请显式使用 `--json`，以状态字段和退出码为准。
- `--html` 参数指定新文件。`--redact` 只限制 HTML 内容，终端、JSON 和修复副本不脱敏。输出路径不要经过软链接或上级目录，请不要把含隐私的输入放入代码仓库。

See [synthetic examples](../examples/README.md), [check plans](../references/checks.md) and [security notes](../SECURITY.md).
