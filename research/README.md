# When did a file-checking Skill help?

[逐场数据](trials.csv) · [统计脚本](recount.py) · [预期结果](summary.json) · [中文说明](#中文说明)

This is a retrospective analysis of one frozen v3.2 course experiment on
15 December 2026. It supports a statistical recount. It does not include a
live agent runner, the private task workspaces or an independent regrading
of the saved deliverables.

## Design

Each recorded configuration attempted 30 tasks in three conditions.
A was the baseline, B supplied tools and usage guidance, C added the full
Skill instructions. The package was explicitly supplied. Automatic Skill
discovery was outside the experiment. For each configuration, the six possible orderings
appeared five times each. Each condition had one attempt per task. Tasks
covered Office files (8), cross-source checks (6), handoffs (6), code
repairs (4) and recovery from missing inputs or failures (6).

The original study used anonymous output identifiers before joining scores
to conditions. The primary outcome was passing the entire task. Required
outputs had to satisfy the task-specific checks, inputs had to remain intact
and extra files or invalid paths could disqualify the attempt. Tasks with
known gaps required the specified pending record. Textual claims of completion
earned no credit. The scoring process could check selected content and structure,
without establishing visual fidelity, all formulas or successful external delivery.

## Findings

| Recorded configuration | A | B | C | C only vs A | A only vs C | Both passed | Both failed | C − A | Holm p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GPT-5.6 Luna Medium | 24 | 25 | 23 | 2 | 3 | 21 | 4 | −3.33 pp | 1.0000 |
| GPT-6.2 Astra High | 13 | 23 | 23 | 11 | 1 | 12 | 6 | +33.33 pp | 0.0127 |

The two primary C vs A comparisons use the two-sided exact McNemar test,
with Holm correction across configurations. Each denominator is 30 tasks.
The unadjusted p-values are 1 and 0.00634765625. The other contrasts are
exploratory. For GPT-6.2, C gained Q02, Q22 and Q24 over B but lost Q16,
Q17 and Q27. Equal totals can hide different failure modes.

All 180 attempts started. One GPT-5.6 C attempt on Q23 timed out during
a period that included host sleep. The primary analysis retained it as a
failure. Dropping that pair leaves 29 comparisons and a change of −3.45
percentage points. Host effects cannot be separated from agent effects here.

## Recount

```sh
python3 -IB research/recount.py
```

Compare with [summary.json](summary.json). The script rejects incomplete
or duplicate cells and inconsistent task definitions, checks order balance,
then computes paired counts and statistics. Its only input is [trials.csv](trials.csv).

| Field | Meaning |
| --- | --- |
| task, category | Shared synthetic task ID and family |
| model | Short label for the recorded configuration above |
| arm, position | Condition A/B/C and order within that task and configuration |
| ended, passed | Normal completion and whole-task success, each 0 or 1 |
| required, present, correct | Counts of required, present and accepted items |

Model labels reflect local configuration records. They do not independently
authenticate the serving backend. The sample is small and task-specific.
There was no rules-only condition and B included guidance. These comparisons
cannot isolate one instruction, establish general superiority or estimate
the effect of the later packaging work. No claim is made about costs saved.

## 中文说明

这批历史实验比较了原模型、工具加用法、完整 Skill 三种条件。每套配置在每个条件下做同样的 30 题，每题只做一次。工具和规则由实验显式提供，未测自动触发。主要指标按整题验收，不能把每组 47 件交付物当成 47 道独立题。评分先使用匿名编号，再与条件关联。

GPT-6.2 完整组相对原模型有 11 题从失败变为通过，1 题从通过变为失败。相对工具组则各有 3 题改善和退步。GPT-5.6 完整组相对原模型有 2 题改善、3 题退步。第 23 题的完整组超时，与主机休眠时段重叠，主分析按失败计。删除对应配对后剩 29 对，净少通过 1 题。

脚本从脱敏表复算通过数、配对变化、精确检验和两项主要比较的 Holm 校正。原始工作区、对话与交付物未公开，读者可复算统计量，无法用这张表独立重判原始成品。模型名称沿用历史配置记录。只有一批任务，没有单独只给规则的组，结果不能推广到所有模型或所有任务。
