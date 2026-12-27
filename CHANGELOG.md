# Changelog

## 0.1.1 · 2026-12-27

- Read presentations with up to 1,024 internal entries, including in a handoff ZIP. A template can add two entries per slide layout.
- Show every ZIP member in terminal and full HTML reports, including files left unopened. Redacted HTML includes aggregate coverage.
- Report the observed size or entry count and the applicable limit for oversized directories. Preserve the existing probe exit codes.

[0.1.1 release notes](docs/release-notes.md)

## 0.1.0 · 2026-12-26

- Bundle the presentation, CSV and check plan for `efr demo`.
- Add readable summaries and English and Chinese CLI diagnostics. Preserve piped JSON and real-check exit codes.
- Save offline reports with individual findings, optional counts-only display and a separate recheck for corrected copies.
- Add regression checks for the demo, language, HTML, output handling and installed package.
- Keep all seven underlying Skill modules and the historical evaluation files unchanged.

## 0.1.0rc1 · Public source preview

- Package the v3.2 agent instructions and seven Python modules with a common
  CLI for checking plans, Office files and handoffs.
- Add synthetic examples, portable tests, English and Chinese documentation,
  and a CI configuration.
- Export a minimal trial table and an offline paired statistical analysis.
  The v3.2 experiment predates the CLI wrapper and public examples.
