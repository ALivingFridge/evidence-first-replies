# Evidence-First Replies

Verify a saved presentation, workbook, document or ZIP against explicit source records. Run checks offline on macOS or Linux with Python 3.10 or newer.

## Try a real file check

```sh
efr demo
efr demo --html review.html
efr demo --lang zh
```

The demo reads a small presentation and a CSV bundled with the wheel. North has a stale embedded cell. For West the chart and its workbook both say 19 while the ledger says 16. The demo exits 0 when it finds both planted errors.

For your own editable chart and CSV, choose the key, numeric column and slide.

```sh
efr chart report.pptx ledger.csv Site Units --slide 1
efr probe handoff.zip --text
efr --help
```

ZIP reports distinguish Office files whose structure was read from members
that were only listed, unsupported or unreadable. Use `efr copies` with a
manifest for byte comparisons.

Use `--json` for full machine-readable results and `--text` to force a terminal summary. Regular checks exit 1 for a mismatch and 2 when evidence is missing or ambiguous. The optional `repair` extra enables explicit, new-file-only repairs. Review private files locally. `--redact` limits HTML only.

The CLI does not run a model, render Office documents, recalculate spreadsheets or confirm external submissions. The separate Skill and research data are available in the [project repository](https://github.com/ALivingFridge/evidence-first-replies).

Maintained by ALivingFridge. MIT license.
