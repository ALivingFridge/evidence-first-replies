# Evidence-First Replies v0.4.0

EFR now checks what evidence was available **when a claim was made**. In the reading demo, two responses each contain four lines. They overlap, so the assistant had six of the eight lines when it said it had read the whole note. The last two arrive later, including the line about the lack of randomization.

This is the first public release since [v0.1.1](https://github.com/ALivingFridge/evidence-first-replies/releases/tag/v0.1.1). It includes the work from v0.2.0 and v0.3.0, both developed as local previews.

## v0.4.0 · Reading receipts and evidence tags

- Compare a claim with versioned lines, page text and image bytes returned earlier in a local Codex trace. Overlapping ranges count once. A rendered image only counts as returned when the expected bytes appear in the trace.
- Follow an evidence ID back to the tool response and a quote ID to the exact passage. Keep later corrections separate. A reviewer labels a passage as support, contradiction or context.
- Use `efr reading --scan` to find possible claims, `--emit` to label new source text, and `--ledger` to save a private audit. A return establishes availability. Understanding and the meaning of a citation still require review.

## v0.3.0 · SQL checks and table comparisons

- Test a trusted SELECT against expected rows. In the shipping example, filtering by order date loses a parcel and folding case admits a different one. The original passes 1 of 5 checks. Two edits pass all 3 tests and 2 held-out cases.
- Try bounded edits or check your own proposal, then reopen and retest a saved copy. Compare CSV or JSON rows by key to distinguish changed values from sorting differences. Only explicitly selected CSV cells can be restored.

## v0.2.0 · Paired experiments

- Match results by sample ID, check the planned roster and flag missing, repeated or inconsistent records before comparing outcomes.
- Inspect gains and losses even when totals agree. In the six-task demo both runs pass 3 of 6 tasks, but one task improves and another regresses.

## Try it locally

Download the wheel from the [GitHub release](https://github.com/ALivingFridge/evidence-first-replies/releases/tag/v0.4.0). On macOS or Linux with Python 3.10 or later, run these commands in a fresh directory containing the wheel.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index ./evidence_first_replies-0.4.0-py3-none-any.whl
efr reading --demo --html reading.html
efr sql --demo
efr paired --demo
```

Open `reading.html` and compare `C1` with `C3`. The demo exits successfully when it catches the planted mistakes. The examples use synthetic data and run offline. Add `--lang zh` for Chinese summaries.

For project-scoped agent use, download `evidence-first-replies-skill-0.4.0.zip`. PDF text extraction, DuckDB checks and Office repair use optional dependencies. Keep real logs and full reports private. `--redact` limits the HTML report only.

[Reading receipts](reading.md) · [SQL and tables](results.md) · [Paired CSVs](paired.md) · [Skill](agent.md) · [中文说明](../README.zh-CN.md)

## Maintainer check

Default tar headers can contain the build account and group. For a trusted build, create the raw sdist in a private scratch directory. From the source root, use this command with two existing directories and a fresh destination.

```sh
python3 -IB tools/normalize_sdist.py private/evidence_first_replies-0.4.0.tar.gz dist/evidence_first_replies-0.4.0.tar.gz
```

Compare member paths and file bytes, check the new headers, then install the normalized sdist in a disposable environment. Only the normalized copy belongs with the release files. This step cannot remove identifiers inside files.
