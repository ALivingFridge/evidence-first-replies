# Evidence-First Replies

[Download v0.4.0](https://github.com/ALivingFridge/evidence-first-replies/releases/tag/v0.4.0) · [Release notes](docs/release-notes.md)

A reading log says “I read the entire note.” The first request returned lines 1–4 and the next one returned 3–6. That makes **six distinct lines out of eight**. The last two arrived after the claim. One of them says the groups were never randomized.

`efr` checks saved evidence against a specific claim. For reading, it uses the source version, the actual tool responses and the order of the records. It keeps later corrections visible. For data and files, it can check a query, compare two experiments or trace a chart back to its spreadsheet.

[简体中文](README.zh-CN.md) · [Reading guide](docs/reading.md) · [CLI](docs/cli.md) · [Codex Skill](docs/agent.md)

## Replay the note

Use Python 3.10+ on macOS or Linux. From the source root run

```sh
python3 -IB scripts/cli.py reading --demo --html reading.html
```

Open `reading.html`. Follow the evidence IDs under `C1` back to the returns. At record 11 the text covers 6/8 lines and only 1/2 requested images has arrived. At record 16 both checks have the full set. A deliberately reversed sign in `Q3` still fails.

The synthetic demo exits 0 when it reproduces those findings. A regular audit of the same inputs exits 1. No agent, account or network is needed. A complete return cannot prove that anyone understood it.

[Source note](examples/field-note.txt) · [Audit plan](examples/reading-plan.json) · [Example receipt](docs/assets/reading.html) · [Use your own records](docs/reading.md#one-claim)

## Try the shipping example

A parcel ordered on January 31 and shipped on February 1 belongs in the February shipping report. Filtering by order date drops it.

From the source root on macOS or Linux with Python 3.10+, run

```sh
python3 -IB scripts/cli.py sql --demo
```

The example has a second mistake. It ignores the case of warehouse codes. Changing just the date field still admits the wrong parcel. The combined edit passes three tests and two holdouts. All inputs are synthetic. No model, account or application server is needed.

[Query](examples/shipping.sql) · [Five cases and expected results](examples/shipping.json) · [Offline report](docs/assets/sql.html)

## Install from a local wheel

In a fresh directory containing the wheel, run

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index ./evidence_first_replies-0.4.0-py3-none-any.whl
efr --version
efr sql --demo --write-new shipping-fixed.sql --html shipping.html
```

Inspect the proposed SQL and the before/after checks. The original keeps its mismatch status. A saved repair has `repair.status` equal to `saved` and a separate readback in `repair.recheck`. To see all fields, run `efr sql --demo --json`.

For a real task you supply a trusted SELECT query, small inputs, expected rows and independent checks. EFR can change a qualified date field, preserve string case, require a matching join or adjust a comparison boundary. A new join path or business rule may need a separately written proposal. Compare it with `--candidate`. A finite set of cases can miss other errors.

[Write your first test plan](docs/results.md#author-a-small-test) · [Scope and data handling](SECURITY.md)

## Other checks

| Command | Example and expected behavior |
| --- | --- |
| `efr diff --demo` | A02 has 82 units instead of 28. Exits 1. [Inspect tables by key](docs/results.md#compare-saved-tables). |
| `efr paired --demo` | Both groups pass 3/6. Two tasks switch outcomes. [Paired CSV guide](docs/paired.md). |
| `efr demo` | Finds two planted chart discrepancies. [Office and ZIP examples](examples/README.md). |
| `efr probe handoff.zip --text` | Lists which files were inspected, including any entries left unopened. |

Use `--lang zh` for Chinese summaries, `--text` for readable output in a pipe, and `--html new.html --redact` to save counts only in HTML. Terminal output, JSON and proposed fixes remain private.

SQLite fixtures use the standard library. DuckDB snapshots and Office repair have separate optional dependencies. Read the [installation notes](docs/cli.md) before working on local data.

[Changelog](CHANGELOG.md) · [Source and limits](docs/origin.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

Maintained by ALivingFridge.
