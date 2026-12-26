# Evidence-First Replies v0.1.0

Run `efr demo` from an empty folder. The bundled presentation contains two discrepancies. One is easy to miss because both the chart and the workbook agree on the wrong number.

### What changed

- A self-checking offline demo ships in the wheel.
- Human-readable terminal summaries, English diagnostics and a Chinese display option are available through `efr`.
- Offline reports show chart, workbook and ledger values side by side. A separate result identifies a verified copy. Redacted reports show aggregate counts.
- Read-only checks use the Python standard library. Copy repair is optional and needs lxml.
- Source, wheel and Skill installation are documented separately.

### Compatibility

Use `--json` when consuming all rows programmatically. Normal checks still emit compact JSON when piped. Interactive terminals now default to a summary. A demo success confirms detection of the planted errors. A regular check of the same presentation still exits 1.

The original Skill modules and the historical 180-trial dataset have not changed. Office rendering and formula recalculation remain outside the verifier's scope.
