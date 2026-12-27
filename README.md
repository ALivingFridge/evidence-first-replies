# Evidence-First Replies

**The slide says 19. So does its embedded spreadsheet. The ledger says 16.**

`efr` compares saved Office files and ZIP deliveries with the records you specify. It reads the stored values offline. You can run it without an Office installation, a model or an account.

[简体中文](README.zh-CN.md) · [30-second demo](docs/assets/efr-demo.mp4) · [CLI guide](docs/cli.md) · [Codex Skill](docs/agent.md) · [Study](research/README.md)

## Try it

From this checkout on macOS or Linux with Python 3.10 or later, run

```sh
python3 -IB scripts/cli.py demo
```

Already installed? Run `efr demo` in any directory. The command reads the [presentation](examples/dispatch.pptx), [CSV](examples/ledger.csv) and [check plan](examples/check.json) bundled with the package. It leaves the inputs untouched. Add `--html review.html` to save the report below.

![Demo result. North has a stale workbook value of 12 instead of 18. Both West values say 19 instead of 16. South matches.](docs/assets/report.png)

[English HTML report](docs/assets/report.html) · [中文 HTML 报告](docs/assets/report.zh-CN.html) · Open either downloaded file locally.

**Why does the demo exit 0?** It checks that the two planted discrepancies were found. Running the regular verifier on those same files exits **1**. The original result remains `mismatch` in both cases.

## Install the command

From the project root, in a new virtual environment

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
efr --version
efr demo --html review.html
```

A source install may fetch build tools. For an offline installation use the [local wheel instructions](docs/cli.md#install-from-a-wheel). Read-only checks need no third-party runtime packages.

## Check your own files

Suppose you have `report.pptx` and `ledger.csv` in the same folder. The CSV has a unique `Site` column and a numeric `Units` column. Check the first chart series on slide 1 by running this in that folder.

```sh
efr chart report.pptx ledger.csv Site Units --slide 1 --html report.html
```

For multiple charts, aggregation, duplicate labels and file layout, see [check recipes](references/checks.md). Choose the source, period, units and matching key yourself.

| Command | What it checks |
| --- | --- |
| `chart` | Saved PowerPoint chart values and embedded cells against a CSV |
| `form` | Word or PowerPoint paragraphs against a template and field values |
| `copies` | Files in a directory or ZIP against a manifest of originals |
| `check` | A plan of targeted checks for text, cells, tables, charts, receipts and more |
| `probe` | Package structure, stored content and internal conflicts, without an external ledger |

Use `--text` for a readable result, `--json` for all rows, or `--lang zh` for Chinese summaries. The default for regular checks is a text summary in a terminal and compact JSON in a pipe. Use `--html FILE --redact` for an aggregate-only report. **Terminal output and JSON remain private.** [Output and exit codes](docs/cli.md#exit-codes)

## Check a ZIP handoff

Run `efr probe handoff.zip --text --html review.html` to see which files EFR
opened. A PDF can appear in the directory as **Listed only**. Use
[`copies` with a manifest](docs/cli.md#zip-coverage) to compare its bytes with
the approved PDF. A matching copy still needs a separate content review.

## Optional repair

Install with `python -m pip install '.[repair]'` for the optional lxml dependency. Run `efr demo --write-new fixed.pptx --html repair.html` to try a repair on the sample. The original stays unchanged. The verifier reads the saved copy back and reports its outcome separately as `recheck`. It refuses existing output paths. [More examples](examples/README.md)

A successful check covers only the specified evidence. Review layout, formula recalculation and submission separately. Read the [privacy guide](SECURITY.md) before working with personal documents.

## Research and maintenance

In one [180-trial study](research/README.md), each of two model configurations attempted the same 30 tasks in three conditions. With the full Skill, the number of passing tasks went from 13 to 23 for one configuration and from 24 to 23 for the other. The study predates this CLI and does not estimate an effect of the current release. Recount the published rows with `python3 -IB research/recount.py`.

[Contribute a synthetic case](CONTRIBUTING.md) · [Release history](CHANGELOG.md) · [Source and scope](docs/origin.md) · [MIT](LICENSE)

**Author and maintainer · ALivingFridge**

I developed the Skill and verification tools, ran the 180 trials and analyzed their paired outcomes.
