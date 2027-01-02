# Changelog

## 0.4.0 · 2027-01-02

- Check which versioned lines, page texts and image bytes were returned before a statement or a written note. Keep later evidence separate.
- Record evidence IDs, exact quote anchors, reviewer labels and backlinks from each return to its claims. Show overlaps, truncation, missing ranges and unresolved sources.
- Add a local JSONL scanner, tagged text output, a one-claim shortcut, a private ledger and bilingual offline reports. PDF text extraction is optional.
- Ship a synthetic overlapping-range and late-image example. Real session logs and papers stay outside the distribution.

[Release notes](docs/release-notes.md) · [Reading guide](docs/reading.md)

## 0.3.0 · Local preview included in v0.4.0

- Check a trusted SELECT against typed fixtures and optional read-only DuckDB snapshots. Show a failing case and the result difference.
- Try bounded edits on tests, reserve other cases for independent checks, and re-execute a saved SQL copy. Review externally supplied proposals separately.
- Compare CSV and JSON tables by position and optional unique keys. Separate changed values from row movement, missing rows and extra rows. Restore explicitly authorized CSV cells into a fresh file.
- Include a synthetic shipping example, bilingual reports and a standalone JSON entry point in the Skill. No coursework data, live endpoints or model calls.

## 0.2.0 · Local preview included in v0.4.0

- Compare CSV rows by single or composite IDs with `efr paired` and the standalone Skill. Check stable sample attributes and a separate planned roster.
- Report shared outcomes, gains, losses, changed IDs and source lines. Check declared counts only when the comparison is complete. A separate mode checks coverage without equating different labels.
- Include bilingual offline reports and a six-task synthetic example in place of archived data in distributable demos.
- Reject explicit empty CSV paths and repeated single-value options. A blank roster argument could previously disable checks, and repeated outcome columns could reverse the comparison in development builds.
- Keep the v0.1.1 read-only dependency footprint. Optional Office repair still requires `lxml>=5`.
- Add a release preparation step that removes the build machine's account and group from the Python source archive.

[Paired CSV guide](docs/paired.md)

## 0.1.1 · 2026-12-27

- Read presentations with up to 1,024 internal entries, including in a handoff ZIP. A template can add two entries per slide layout.
- Show every ZIP member in terminal and full HTML reports, including files left unopened. Redacted HTML includes aggregate coverage.
- Report the observed size or entry count and the applicable limit for oversized directories. Preserve the existing probe exit codes.

[0.1.1 release notes](https://github.com/ALivingFridge/evidence-first-replies/blob/v0.1.1/docs/release-notes.md)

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
