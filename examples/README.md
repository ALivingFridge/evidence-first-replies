# Synthetic walkthrough

Run from the repository root. All files here are synthetic. The PowerPoint
has intentional defects. Work on copies when adapting these recipes.

## Probe

```sh
python3 -IB scripts/cli.py probe examples/dispatch.pptx
python3 -IB scripts/cli.py chart dispatch.pptx ledger.csv Site Units --slide 1 --root examples
```

The structure probe returns 0. The chart check returns 1. North's embedded
cell B2 is stale and West's cache and B4 are both wrong. An Office application
may refresh its cache when opening a file. Test the unchanged bytes first.

## Repair

Run inside a virtual environment. Only the installation step may need a network.

```sh
python -m pip install '.[repair]'
efr check examples/check.json --root examples --write-new checked.pptx --html review.html
```

Use new output names in an existing, writable directory. The original status
stays `mismatch`. A successful copy returns exit 0 with `recheck.status`
equal to `match` for all three points. The output names are relative to the
current directory. The original stays unchanged. Repeating the command with
the same paths will not replace them. Inspect the saved copy before distribution.

中文提示：安装后用上面的命令另存修复。North 的底表从 12 改为 18，West 的图表和底表从 19 改为 16。原件仍保留差异，副本复查应为三项符合。请另行检查版式。

## Word

```sh
python3 -IB scripts/cli.py form letter.docx template.docx fields.json --root examples
```

The Word header contains `Dispatch ND-42`. Its template uses `{{code}}`.
The expected value comes from [fields.json](fields.json). This checks
mapped paragraphs with stable positions, leaving unrelated text outside scope.

## Excel

```sh
python3 -IB scripts/cli.py check examples/cells.json --root examples --json
```

The [plan](cells.json) checks Dispatch!B2 against the North row and verifies
the literal formula in B5. It does not execute or recalculate that formula.

## ZIP

```sh
python3 -IB scripts/cli.py copies packet.zip sources.csv --exact --root examples
```

The [manifest](sources.csv) maps the destination to its approved original.
The member inventory and the byte comparison both pass. Add an unlisted
file to a disposable copy of the ZIP to see the inventory check fail.

## Reading the result

| Exit | Meaning for a plan or shortcut |
| ---: | --- |
| 0 | Checks match, or a requested copy passed recheck |
| 1 | At least one discrepancy |
| 2 | Evidence insufficient or request invalid |
| 3 | HTML could not be written after otherwise successful checks |
| 4 | Requested copy could not be verified |

Inspect `counts` even on exit 1, as other checks may remain unknown.
The separate probe reports structural levels in `files[].level`.
For more options see the [original guide](../references/checks.md).
