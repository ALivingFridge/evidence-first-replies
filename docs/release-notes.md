# Evidence-First Replies v0.1.1

Some presentation templates store hundreds of slide layouts, each with a
separate relationship file. Even a short presentation can exceed the old
512-entry limit. EFR now accepts up to 1,024 entries in a PPTX, including
one inside a delivery ZIP. Other archive budgets are unchanged.

## Check a handoff

```sh
efr probe handoff.zip --text --html review.html
```

The report lists each file and the scope of inspection. For example, a
presentation and an HTML page can produce one **Structure read** and one
**Listed only**. The page remains unchecked. An unsupported nested ZIP or
legacy document is shown separately. Use `--lang zh` for Chinese output.

For directories over budget, EFR reports the count or size and the limit.
The probe JSON retains its existing fields and exit codes. A readable ZIP
directory gets a `coverage` summary and each file gets an `outcome`.
A redacted HTML report contains counts only. See [ZIP coverage](cli.md#zip-coverage).

The historical study, sample input data and chart comparison rules are unchanged.
