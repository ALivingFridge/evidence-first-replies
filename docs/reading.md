# Reading receipts

At record 11, two overlapping returns cover six lines. One of two images has come back. At record 16, a correction can point to all eight lines and both images. The first claim still has a gap. Run the example from the source checkout with Python 3.10+ on macOS or Linux.

```sh
python3 -IB scripts/cli.py reading --demo --html reading.html
```

The HTML links each check to its source, tool responses and any later correction. The regular audit below reports the same discrepancies and exits 1. Use fresh output names.

```sh
python3 -IB scripts/cli.py reading examples/reading-plan.json \
  --log examples/reading-trace.jsonl --ledger review.ledger.json --text
```

The standalone Skill uses `python3 -IB scripts/reading.py` in place of `efr reading`. It returns JSON and supports the same evidence options. HTML and terminal formatting belong to the public CLI.

## One claim

In a source checkout or Skill directory, try the following with the installed `efr` command. To skip installation, replace `efr` with `python3 -IB scripts/cli.py` in the source checkout.

```sh
efr reading --scan examples/reading-trace.jsonl --text
efr reading --at 11 --marker "I read the entire note" \
  --log examples/reading-trace.jsonl --bind note=examples/field-note.txt --text
efr reading --at 16 --marker "I read the entire note" \
  --log examples/reading-trace.jsonl --bind note=examples/field-note.txt --text
```

The second command exits 1. The last exits 0. `--scan` locates possible statements and notes. It returns mention offsets, row numbers and digests without exporting the surrounding conversation. Offsets start at zero in the extracted message or request. Read the actual sentence to distinguish an assertion, a plan, a quote and a denial. Triage can miss claims or flag unrelated sentences.

Use `--at` with one literal assistant marker and one binding. The shortcut expects tagged outputs. For an older trace with ordinary tool responses use an explicit plan. A clean scan cannot establish that the agent finished reading.

## New reading sessions

Print only units you are authorized to put in the host's trace. From the project root try

```sh
efr reading --emit examples/field-note.txt --range 1-4
efr reading --emit examples/field-note.txt --range 3-6
```

The return includes a tag like `EFR1|<source SHA-256>|line|3|"..."`. The trace must contain the actual returned units in a paired output from a reading request. The checker reopens the file, verifies its digest and compares the indexed content. Repeated units count once. A search hit, requested range, path or summary cannot substitute for this return. Running `--emit` in another terminal does not add evidence to an existing trace.

If lines 7–8 are missing, qualify the earlier statement and retrieve just those lines with `efr reading --emit examples/field-note.txt --range 7-8`. Then record and check a new statement. Preserve the original cutoff and both outcomes. No part of the verifier edits a source or a log.

## Older logs

Use [the small plan](../examples/reading-plan.json) as a template. Audit only trusted, explicitly selected local JSONL files. The checker uses physical 1-based row order in one trace. An assistant `response_item` message must have `role=assistant` and `output_text`. Tool requests use `function_call` or `custom_tool_call`. Successful output records of the corresponding type must have a preceding request with the same `call_id`. The reader accepts ordinary tool strings, wrapped `output` strings, and arrays of `input_text` or inline `input_image` objects. It skips unrelated event types. Never concatenate separate threads as a single timeline.

A plan contains `version: 1`, `documents`, `claims` and optional `observations`. Use `through` to end at a physical record and `trace_sha256` to pin the bytes through that row, including delimiters. `--through` is available with `--scan` and `--at`. An incomplete last row in a live log is an error. Use a verified, newline-terminated prefix. A later update cannot count toward an earlier statement.

- Each document needs a short ASCII `id` and `format`. Set a sibling `file` or supply `--bind ID=PATH` at runtime. Use `sha256` to pin the source. Specify a descriptive `kind` and optional `locator` such as a DOI. Neither is fetched. `scope` selects inclusive 1-based units such as `161-171` within a proceedings volume. A scoped result applies only to these units. `format: "unbound"` preserves uncertainty when no stable original is available.
- A claim names its `id`, `doc`, `type`, physical row `at` and literal `marker`. The default `origin` is `message`. For a recorded note inside a tool request use `call`. Inspect the subsequent acknowledgement separately to establish a successful write. Check that the marker is a genuine claim. A literal match alone cannot do this.
- For ordinary returns, declare an observation with `kind` set to `text`, plus `doc`, `at`, `style` and `range`. Pin the document hash. Use `block` for an entire contiguous line-bounded block, `numbered` for a decimal index followed by a tab, or `bracket` for a single line such as `[note/3] Exact text`. Use a separate observation for each returned range. A repeated line or block may occur in more than one document. Inspect the request and pin `record_sha256` on important observations and claims. The historical source assignment is a reviewer judgment.
- Record `search`, `fetch`, `extract`, `render` or `unmapped` observations as context. For a render, supply the `asset` ID. These annotations never add text or viewed images. A truncated bracketed unit can yield verified prefix and suffix spans around a recognized truncation marker. Unaccounted positions are not necessarily absent from other channels.
- A `figures` claim lists expected `images` by ID. Declare each asset in the document's `images` list with `id`, physical `page`, `area` (`page`, `crop` or `figure`) and unique `sha256` of its exact image bytes. Check the page-to-image mapping independently. The reader matches the returned inline payload by digest and basic file markers. It does not infer a crop's location, decode its contents or give a crop credit for a whole page. Re-encoded images can miss a match.

For example, when row 12 actually returns the first four lines as an ordinary block, a reviewer can add this item to `observations` in a custom plan.

```json
{"at":12,"doc":"note","kind":"text","style":"block","range":"1-4","tags":["first pass"]}
```

## Evidence tags

Source versions, return records and quote locations are different objects. Follow `Q1` in the example.

| Field | What it identifies |
| --- | --- |
| `documents.note` | File hash, extraction method, scope, optional label and source type |
| `E-…` | A tool return or contextual event, request and return rows, hashes, matched ranges or asset and tags |
| `A-…` | The short quote, source extraction and all literal 1-based inclusive character spans in its unit |
| `links` | Claim, proposition, anchor, evidence, time and a reviewer-declared relation |

`tags` accepts up to 16 short labels on documents, images, observations and claims. Changing a display label does not change the evidence ID. IDs abbreviate digests for navigation. Use full digests when reconciling files.

For a `quote` claim, specify `unit`, a short `quote`, a `proposition` ID and `relation` (`supports`, `contradicts`, `context` or `unassessed`). Different claims can point to a common proposition. A missing anchor cannot carry an effective support label. A matching quote does not test causal reasoning, missing qualifiers, negation outside the quote or a model's comprehension. Inspect the surrounding text. For a trace-only excerpt set `unit` to `null` on an unbound source, give at least eight characters, and map the relevant `unmapped` returns. The receipt records exact offsets in the returned string and leaves the claim unresolved.

## Source formats

- `lines` reads UTF-8 text with optional BOM. CRLF and CR become LF. A final newline does not create an extra unit.
- `pages` accepts a JSON object with one field, e.g. `{"pages":["First page","Second page"]}`. The digest covers that export. Keep a separate link to its original. Use `--format pages` with `--emit` or `--at`.
- `pdf` reads physical pages with the optional `pdf` extra. The extractor normalizes NFKC, whitespace, soft hyphens, control character U+0002 and some split lowercase words. Positions refer to this normalized layer. Layout, OCR, equations and figures can be incomplete or wrong. Use an image review for these. The checker never performs OCR. `--emit` and `--at` infer PDF from a `.pdf` suffix.

Inspect a PDF against its rendered page before relying on punctuation or a numerical sign. Identical extracted text from different source versions is not an identity check.

## Verdicts

| Result | Interpretation |
| --- | --- |
| `covered` | All requested text units or specified image bytes returned, or a quote is located in a unit returned in time |
| `gap` | The mapped evidence is incomplete, or a required return appears only later |
| `mixed` | A missing text unit has same-page image evidence that needs inspection |
| `unknown` | No reliable binding, no usable response, or insufficient text layer |
| `conflict` | A requested exact quote fails at its declared location |

An audit exits 1 if any claim has a gap or conflict. Otherwise it exits 2 for mixed or unknown checks, 0 for coverage. Invalid input exits 2. A requested output write failure exits 3. The pinned demo and a completed scan exit 0 for their own success conditions. A report can contain several checks per source. Never add the rows together to count papers.

The engine cannot observe attention, hidden context, other sessions, external readers or omitted records. It trusts the supplied trace and human mapping. `--ledger new.json` creates a private file exclusively and reads the bytes back. Full reports may contain excerpts and identifying metadata. `--redact` applies only to HTML. See [data handling](../SECURITY.md) in the source distribution.

## 中文速查

在源码根目录运行 `python3 -IB scripts/cli.py reading --demo --lang zh --html reading.html`。第一次登记的正文只返回 6/8 行，指定图片只返回 1/2 张。补读后另一次登记才能看到 8/8 和 2/2。反号引文仍然不符。

用 `--scan` 找可能的声明，再回看原句。用 `--at` 核验一条助手声明，或用清单核对多份原件和已写进工具请求的阅读笔记。工具输出带标签时自动合并行号和页码。旧记录需要手工绑定来源，程序会逐项比较原文。网页只有返回片段时，可单列片段的位置，整篇范围保持待核。

`E-` 是一次返回或背景事件的编号，`A-` 是引文位置编号。支持、反驳或背景由复核者标注。核对一项结论时，还应看前后文、实验条件和反例。记录缺失只说明当前证据有限。不要把“已返回”写成“已经理解”，也不要用后来的补读替先前的断言作证。
