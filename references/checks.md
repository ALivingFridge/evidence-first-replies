# Checking an actual delivery against its sources

Use Python 3.10+ and run from the task directory. Set SKILL_DIR to this package. Reading uses the standard library. To create a corrected Office copy, lxml is required. Nothing goes online.

## Shortcuts

```sh
D="$SKILL_DIR/scripts"
python3 -I -B "$D/quick.py" chart draft.pptx data.csv Site Count --slide 2 --where Period=April --write-new corrected.pptx
python3 -I -B "$D/quick.py" form filled.docx template.docx fields.json
python3 -I -B "$D/quick.py" copies handoff.zip sources.csv --exact
python3 -I -B "$D/delivery.py" plan.json --json
```

- chart compares a native PowerPoint series, its embedded cells and the CSV by category label. Use --series N (one-based), --part ppt/charts/chart2.xml for multiple charts on one slide. Use repeated --where Field=Value to filter, --op sum or count for grouped data. The default requires unique keys. Series identity, label and value columns and period must be chosen from the actual requirements. Text statements, titles and other series need separate checks.
- form derives the expected paragraphs from a Word or PowerPoint template with {{key}} fields and a flat JSON object. Order, parts and paragraph positions must be stable. To fill a fresh template, supply its path for both the candidate and template, use --write-new, and check fields outside this pattern separately. For invalid/missing runs use a targeted edit. Avoid using for rearranged content, conditional clauses or legal fields requiring a decision.
- copies compares every listed original to its copy in a directory or ZIP without extraction. CSV header path,source means destination relative to the directory/ZIP and approved original relative to the task root. --exact additionally checks the membership list.

## Flexible checks

For a ZIP, `ooxml_probe.py` reports `coverage` and a separate `outcome`
for each member. Read `office.level` and findings for inspected documents.
Members marked `listed_only` have no content check. Identify skipped or
unreadable files in the handoff, even when the directory check exits 0.

Use a user-supplied plan only within its authorized scope. Otherwise construct the smallest checks from current requirements and authoritative sources. Never validate a number by copying it from the candidate into the expected value. Read local project definitions of dates, units, keys and totals, and preserve IDs as text. Input paths in checks are relative to --root (default cwd). Use the path - to read JSON on stdin. A member inside a ZIP is written as packet.zip!folder/file.txt.

```json
{"checks":[
 {"kind":"text","file":"letter.docx","track":"headers","prefix":"Reference ","expect":{"source":"approved.json","key":"id"}},
 {"kind":"text","file":"slides.pptx","track":"notes","slide":3,"match":"contains","expect":"60 attendees"},
 {"kind":"chart","file":"slides.pptx","slide":2,"series":1,"source":"report.csv","key":"Team","column":"Units","where":{"Month":"05"}},
 {"kind":"cell","file":"totals.xlsx","cell":"Summary!B5","type":"number","expect":{"source":"events.csv","where":{"Status":"closed"},"column":"Count","op":"sum"}},
 {"kind":"cell","file":"totals.xlsx","cell":"Summary!B6","type":"formula","expect":"=SUM(B2:B5)"},
 {"kind":"table","file":"totals.csv","source":"sales.csv","key":"Store","column":"Units","op":"sum"},
 {"kind":"inventory","file":"packet.zip","members":["annex.txt"]},
 {"kind":"copy","file":"packet.zip!annex.txt","source":"originals/annex.txt"},
 {"kind":"exists","file":"summary.md"},
 {"kind":"receipt","file":"build.zip","source":"tests.json","where":{"runtime":"3.12","service":"docs"},"expect":"pass"}
]}
```

- text checks a whole paragraph by default. Select body, headers, footers, footnotes, endnotes, textboxes, slides, notes, or plain (TXT/MD line). Optional part is the full internal XML path, paragraph is one-based within part. Prefix and suffix constrain the exact line surrounding expect. Use contains only for genuine substring requirements. It can match a shorter number inside a longer one.
- expect may also reference {"source":"base.xlsx","cell":"Data!D8"} or one CSV column filtered by where. Unsupported formulas as sources are unknown. A formula check compares literal source, never recalculates. A table check expects an already aggregated numeric CSV with matching key and column headers. No locale conversion or unit conversion is attempted.
- receipt expects a JSON array of records including sha256, result and the chosen where fields. Exactly one receipt must match both file bytes and context. Verify the issuing process separately.
- Provide an explicit --write-new PATH only to create one authorized fresh copy. Supported changes cover ordinary identified paragraphs, numeric Excel constants and unambiguous native chart points. Existing files, missing paragraphs, embedded category disagreements, unclear sources and formulas are not auto-repaired. If already consistent the output is an exact copy. Reopen through another reader and check for unintended side effects. Keep signed originals unchanged.
- Without --json only issues are listed. Exit 0 covers declared checks or the rechecked new copy, 1 a discrepancy, 2 insufficient evidence, 3 an optional HTML failure, 4 no verified new copy. The top-level status and item list refer to the input, recheck to the output. Inspect both. No result certifies other fields, real-world truth, visual appearance or successful submission.
- --html PATH creates a new local report. --redact only includes counts in that HTML. Raw JSON, including paths and stored data, stays private.
