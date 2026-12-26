# Evidence-First Replies

**Author and maintainer · ALivingFridge**

I developed the Skill and verification tools, ran the 180 trials and analyzed their paired outcomes.

[简体中文](README.zh-CN.md) · [Check recipes](references/checks.md) · [Agent Skill](SKILL.md) · [180-trial study](research/README.md)

Check an AI agent’s saved files against the records it was supposed to use.
Run the verifier offline from a terminal, or give the [Skill](SKILL.md) to a
file-capable agent. Read-only checks use the Python standard library.

## A chart can agree with its workbook and still be wrong

The example [PowerPoint](examples/dispatch.pptx) contains three sites.
The [dispatch ledger](examples/ledger.csv) is the source of truth.
The verifier reads the saved chart cache and the workbook embedded in the slide.

| Site | Chart cache | Embedded cell | CSV ledger | Result |
| --- | ---: | ---: | ---: | --- |
| North | 18 | **12** | 18 | Workbook differs |
| South | 24 | 24 | 24 | Match |
| West | **19** | **19** | 16 | Both differ from the ledger |

## Try it in one command

From the repository root on macOS or Linux, use Python 3.10 or newer.
No account, model, Office installation or package download is needed.

```sh
python3 -IB scripts/cli.py check examples/check.json --root examples --json
```

Expect **exit 1** for the two planted discrepancies. In a chart item,
`actual` lists the cached value first and the embedded value second.
`expect` comes from the CSV. The summary should contain

```json
{"match": 1, "mismatch": 2, "unknown": 0}
```

For a passing example, run
`python3 -IB scripts/cli.py check examples/cells.json --root examples`.
This checks an Excel constant against the ledger and a formula against its
declared expression. It exits 0.

## What you can check

| Command | Question | Example |
| --- | --- | --- |
| `chart` | Do editable PowerPoint points and embedded cells agree with a CSV? | [Chart plan](examples/check.json) |
| `form` | Did the saved Word or PowerPoint file fill the intended template fields? | [Word header](examples/README.md#word) |
| `copies` | Does a ZIP or folder contain the approved originals byte for byte? | [Manifest](examples/sources.csv) |
| `check` | Do specified paragraphs, cells, tables, file lists and receipts meet the plan? | [Plan reference](references/checks.md) |
| `probe` | Which stored text, parts and relationships can be inspected? | [Structural inspection](examples/README.md#probe) |

A structurally valid file can fail a content check. A pass applies only to
the declared checks. Rendering, formula recalculation, legal review and external
submission require separate evidence. Human-readable diagnostics currently
include Chinese. JSON status keys are in English.

## Install the CLI or use the Skill

For a persistent command, install from your local copy in a virtual environment.
Installation may fetch build dependencies. The wheel contains the CLI and
checking modules. Keep this checkout for examples, the Skill and research files.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
efr --help
efr check examples/cells.json --root examples
```

For agent use, follow [Skill setup](docs/agent.md). To create and recheck a
corrected copy, see [optional repair](examples/README.md#repair). The tools
never initiate a model call. A host agent may have its own data policy.

## Research

In a [paired course experiment](research/README.md), 30 tasks were run once
per condition for each of two model configurations. The table counts tasks
that passed all required checks.

| Recorded configuration | Baseline | Tools + usage guide | Full Skill |
| --- | ---: | ---: | ---: |
| GPT-5.6 Luna Medium | 24/30 | 25/30 | 23/30 |
| GPT-6.2 Astra High | 13/30 | 23/30 | 23/30 |

For the second configuration, the two tool-enabled conditions tied overall
but passed different tasks. The first showed no consistent gain. These results
describe one frozen v3.2 batch. Recompute the counts from [trial rows](research/trials.csv)
with `python3 -IB research/recount.py`.

## Development

Run `python3 -IB -m unittest discover -s tests -v`. Three repair tests need
the optional lxml dependency. See [contributing](CONTRIBUTING.md),
[privacy and limitations](SECURITY.md), [scope and credits](docs/origin.md),
[release history](CHANGELOG.md) and the [MIT license](LICENSE).
