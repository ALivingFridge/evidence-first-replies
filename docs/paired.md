# Checking paired results

The synthetic example compares the same six IDs under two conditions. Each side has three passes. Two passes overlap. IDs 002 and 004 switch in opposite directions.

```sh
efr paired --demo --expect paired=6 --expect changed=2
```

From the source root, substitute `python3 -IB scripts/cli.py` for `efr`. The command checks all three packaged CSV fingerprints. [View the offline report](assets/paired.html) for the changed IDs and original line numbers.

| Baseline ↓ | Treatment failed | Treatment passed |
| --- | ---: | ---: |
| Failed | 2 | 1 |
| Passed | 1 | 2 |

## Two files

Run this from the project root. The [treatment table](../examples/treatment.csv) is shuffled.

```sh
efr paired examples/baseline.csv examples/treatment.csv \
  --id task --identity sample --roster examples/roster.csv \
  --outcome passed --expect paired=6 --expect changed=2 --text
```

Both files have three positive results. Task 002 changes from 0 to 1, task 004 from 1 to 0. Changing `--expect changed=2` to `--expect changed=0` produces exit 1.

- Pick a key that identifies a unit in both conditions. Repeat `--id` for composite keys, for example `--id task --id language --id replicate`. Leading zeroes, whitespace and case are significant. Row order is irrelevant.
- Use `--identity` for stable metadata such as a source digest. Every specified attribute must be present, nonempty and equal on each side and in any supplied roster. Equal IDs alone do not prove that content stayed the same.
- Provide a separate `--roster` with one row per planned key to detect omissions on both sides and unplanned records. Filters apply only to observations. Without a roster the scope is the union of observed keys. A target count can catch a shortfall but cannot identify a replaced key.
- Use `--where FIELD=VALUE` for both sides and `--left-where` or `--right-where` for one side. All filters must match exactly. Supply each field at most once per side. Two selections of the same column in one file must use disjoint rows.

## Two groups in one file

Save as `runs.csv`. The sample names stay constant while the row order changes.

```csv
task,sample,arm,passed
001,elm,base,1
002,oak,base,0
002,oak,test,1
001,elm,test,1
```

```sh
efr paired runs.csv --id task --identity sample --outcome passed \
  --left-where arm=base --right-where arm=test --expect gains=1 --text
```

The two selected groups must not overlap when they use the same outcome column. Omit the right file to reuse the left input. Empty file arguments, including an empty `--roster`, and duplicate single-value options are invalid. Quote filenames containing spaces.

## Two columns in one file

Save these synthetic rows as `flags.csv` to try a wide table.

```csv
item,first_run,second_run
001,yes,no
002,no,yes
003,no,no
```

Inspect the two changes locally and write an aggregate HTML report.

```sh
efr paired flags.csv --id item --outcome first_run --right-outcome second_run \
  --positive yes --negative no --missing NA --html flags.html --redact
```

The default positive and negative labels are `1` and `0`. Blank cells and any exact `--missing` markers are unscored. Other unexpected labels are invalid. Markers can be repeated. Specify the same coding and interpretation for both sides before comparing their outcomes.

For two assessors with different label systems, check whether each position received a score. Save this as `scores.csv`.

```csv
task,model,language,first,second
001,local,en,green,yes
002,local,en,amber,NA
```

Save the planned IDs separately as `plan.csv`.

```csv
task,model,language
001,local,en
002,local,en
```

The following command intentionally exits 2. ID 002 has a row but lacks a second assessment. Change `NA` to `no` to check the complete case.

```sh
efr paired scores.csv --id task --id model --id language --roster plan.csv \
  --outcome first --right-outcome second --missing NA --coverage-only
```

Coverage mode checks presence only. Every nonblank value outside the declared missing markers counts as present. It makes no claim about label validity, agreement or accuracy. Only `--expect paired=N` applies in this mode.

## Reading a result

The denominator for binary counts is the number of unambiguous pairs. Every occurrence of a duplicate key on a side is excluded. The other side cannot rescue it. Missing rows, blank IDs, incomplete outcomes, identity conflicts and keys outside the plan all prevent full verification. A blank ID has no assignable key, so even `paired == scope` can coexist with an issue. Inspect the status and issue list.

| Field | Meaning |
| --- | --- |
| `coverage.paired` | In-scope IDs with one usable, aligned row on each side |
| `both_positive`, `both_negative` | Matching labels on both sides |
| `gains`, `losses` | Negative → positive, positive → negative. The positive label may represent an error. |
| `left_positive`, `right_positive` | Both positive plus losses, both positive plus gains |
| `changed` | Gains plus losses |
| `net`, `delta_pp` | Gains minus losses, and 100 times that difference divided by paired count, rounded to two decimals. The rate is null with no pairs. |

Repeat `--expect COUNT=N` to check any of the first five rows above, using `paired` for coverage. A change by itself is a finding. Exit 0 means alignment and any supplied counts checked out. Exit 1 means at least one claim disagrees on a complete comparison. Exit 2 means incomplete data or an invalid request. Partial counts are descriptive only and `verified` is null for **every** claim. Exit 3 indicates that an otherwise successful result could not be saved to HTML.

Use `--json` for all changed IDs, physical line numbers (header is line 1), issues, source fingerprints and filters. A missing row has no line number. Identity conflict lines follow left, right and roster order. Terminal and HTML views show excerpts for long lists. `--redact` removes identifiers and input details **only from HTML**. Even small aggregate counts may be sensitive. Use fresh report names.

Inputs are local, comma-delimited UTF-8 files, optionally with a BOM, with a unique nonempty header. Each file is limited to 16 MiB, 100,000 nonempty data records and 512 columns. The Python CSV field-size limit also applies. Keep inputs stable during the check. This command reads stored labels. Verify scoring rules, eligibility and independence separately.

## 中文速查

同一份长表用 `--left-where` 和 `--right-where` 选两组，同一行的两列用 `--outcome` 和 `--right-outcome`。两份表可以直接写两个文件名。`--id` 可重复指定，例如同时使用题号、模型和语种。用 `--identity` 核对不应变化的样本属性。

```sh
python3 -IB scripts/cli.py paired --demo --lang zh --html pairs.html
```

[中文示例报告](assets/paired.zh-CN.html)标出两边的原表行号。遇到缺行、重号或同号换样，会保留有效部分的统计并标为不完整。只有独立清单 `--roster` 才能找出两边都漏掉的计划编号。两位裁判的标签定义不同时，用 `--coverage-only` 只查有没有评分，并用 `--missing 不适用` 等参数声明未评分标记。真实数据请放在项目目录外，`--redact` 只隐藏 HTML 中的明细。
