# SQL and structured results

[中文速查](#中文速查) · [Example SQL](../examples/shipping.sql) · [Test inputs and expected rows](../examples/shipping.json) · [Offline report](assets/sql.html)

## When a normal-looking query is wrong

The warehouse needs parcels **shipped** in February 2025 from bins whose codes start with the exact lowercase prefix `cold-`. The output must contain the parcel ID and units, sorted by ID.

One parcel was ordered on January 31 and shipped on February 1. It disappears from a report filtered by order date. A different parcel is stored in `Cold-a`. Lowercasing that code admits the wrong parcel. A same-month shipment in `cold-a` passes both implementations.

From a checkout, run the first command. With the wheel installed, use the second command from any directory. Use new names for the two output files.

```sh
python3 -IB scripts/cli.py sql --demo
```

```sh
efr sql --demo --write-new shipping-fixed.sql --html shipping-check.html
```

| Predicate changes | Tests passed | Holdouts passed |
| --- | ---: | ---: |
| Original | 1/3 | 0/2 |
| Date field only | 2/3 | Not evaluated |
| Case handling only | 2/3 | Not evaluated |
| Both | 3/3 | 2/2 |

The two holdouts cover month-end shipments and a missing ship date. The demo is pinned to the packaged inputs and tries edits by default. The top-level `status` still describes the original. Check `repair.status` and `repair.recheck` for the saved copy.

## Author a small test

Use reviewed SQL and trusted data in an offline scratch directory. Save this as `stock.sql`. The intended threshold is at least five units.

```sql
SELECT item FROM stock WHERE units > 5 ORDER BY item;
```

Save the following as `stock.json` in the same directory. The first case protects a result that is already correct. The second is a counterexample. A separate set of rows tests the proposed change.

```json
{
  "version": 1,
  "engine": "sqlite",
  "query": "stock.sql",
  "schema": {"stock": {"item": "TEXT", "units": "INTEGER"}},
  "columns": ["item"],
  "key": ["item"],
  "cases": [
    {"name": "outside", "tables": {"stock": [["A",4], ["B",7]]}, "expected": [["B"]]},
    {"name": "edge", "tables": {"stock": [["C",5]]}, "expected": [["C"]]},
    {"name": "combined", "phase": "holdout",
     "tables": {"stock": [["D",6], ["E",5], ["F",2]]}, "expected": [["D"],["E"]]}
  ]
}
```

Run each command separately. The first command exits 1 because C is missing. The second tries changing `>` to `>=` and verifies a new file. The third checks that file independently. The fourth verifies an existing proposal against the original.

```sh
efr sql stock.json --text
efr sql stock.json --search --write-new stock-fixed.sql
efr sql stock.json --query stock-fixed.sql --text
efr sql stock.json --candidate stock-fixed.sql --json
```

The plan refers to a sibling `.sql` file. An explicit `--query` replaces the input for that run. Output files, `--candidate` and `--db` paths are relative to the current working directory unless absolute.

### What counts as evidence

- The author supplies the schema, test inputs and expected rows. EFR cannot determine whether those expectations express the right business rule. It selects a small failing example from those supplied and shows the difference. It does not invent a correct query from a question.
- Input tables use their declared field order. Supported fixture types are `INTEGER`, `REAL`, `TEXT`, `BOOLEAN` and `DATE`. Use ISO dates and JSON null. SQLite uses integer booleans in results. DuckDB returns native booleans. Date results are converted to ISO strings, and exact decimals to strings. Declare decimal fields in `numeric` when comparing numbers.
- `columns` names output positions for comparison. The number and order of projected values matter. SQL aliases are ignored. `key` is an optional list of unique identifying columns. `ignore_order` defaults to false and requires a key when true. `numeric` is a list of value columns, with optional `atol` and `rtol`. Use deterministic ordering, especially with LIMIT.
- Each input must differ. The plan rejects exact duplicate input fingerprints, but cannot certify independent sampling. Test and holdout roles must be set before looking at a proposed repair. The check cannot prevent the author from tailoring cases to a known answer.
- `--search` enumerates single edits, then pairs of non-overlapping edits. Supported edits replace a qualified DATE predicate field, remove LOWER or UPPER from a simple comparison, change LEFT JOIN to INNER JOIN, or toggle a strict comparison boundary. These are hypotheses. All of them can be wrong. At most 32 edit sites or alternatives and 64 candidate queries are considered. Ties at the smallest passing edit count, exhausted budgets and missing evidence prevent a saved fix.
- Only test cases select an edit. Once fixed, the candidate runs again against the test cases and all holdouts. There is no next try after a holdout failure. The original must have at least one failed test, at least one passing case, and no unknowns. A repair needs at least one holdout and must pass every case. `--candidate` checks one supplied SQL file with the same gates. If the original already passes the tests, use `--query` to inspect an alternative separately.
- `--write-new` implies search unless a candidate is supplied. It never overwrites an existing file. EFR reads the new file back, verifies its digest and runs it again. A failed output check may leave an unconfirmed file. Inspect the reported state before use.

### Optional DuckDB holdout

SQLite fixtures use in-memory tables in the standard library. Install the optional `duckdb` extra for DuckDB SQL. No database contents or database engine are bundled. With `"engine": "duckdb"`, a holdout can name a database instead of declaring `tables`.

```json
{"name": "snapshot", "phase": "holdout", "database": "stock_db", "expected": [["D"],["E"]]}
```

For this example, the named database must already contain the intended stock table. Supply the binding explicitly, for example `efr sql stock-duck.json --db stock_db=stock.duckdb --search`. Repeat `--db` for other named snapshots. Use a stable, offline, regular DuckDB file with no active write-ahead log. EFR opens it read-only, checks its file digest before and after and disables external access. Test cases still use independent in-memory tables.

Use a single SELECT or nonrecursive WITH query in the supported subset. The tokenizer is conservative. Unsupported functions, statements, types or unexecutable queries can yield an unknown result. The time and size guards do not make arbitrary SQL safe. See [security and privacy](../SECURITY.md).

## Compare saved tables

From the checkout, compare two CSVs, then restore one field from an authoritative ledger. The first command exits 1. The second creates `restored.csv` and rechecks the copy.

```sh
efr diff examples/expected.csv examples/observed.csv --key item --text
efr diff examples/expected.csv examples/observed.csv --key item --fix-column units --write-new restored.csv
```

The observed row A02 has 82 units. The ledger has 28. This operation copies authorized cells from a trusted source. It does not repair an upstream calculation. Never use it to replace model outputs with answer keys.

To see how a single value change can move multiple rows, save these tables as `before.csv` and `after.csv`.

```csv
item,units
A,7
B,4
C,1
```

```csv
item,units
C,9
A,7
B,4
```

```sh
efr diff before.csv after.csv --key item --json
```

All three positions differ. C changed value, A and B only moved. The result counts each key once in the categories missing, extra, changed, moved only or stationary. A key that moves and changes counts as changed. With no key the comparison is positional. Order differences fail unless `--ignore-order` is given. The diagnostic list is bounded. Totals cover the complete input.

- CSV uses exact UTF-8 values and header order. JSON uses `{"columns":["item","units"],"rows":[["A",7]]}`. A column count such as `"columns":2` generates `c1` and `c2`. Empty rows `[]` can be a valid result. A missing result expressed as top-level `null` cannot pass.
- Repeat `--key` to form a composite key. Keys must be unique, nonblank and present on both sides for cell restoration. Missing keys and extra keys are reported separately. Numeric-looking text such as `001` stays distinct from `1`.
- Use `--numeric units --atol 0.001 --rtol 0` to compare explicit decimal values. The allowed difference is the larger of the absolute tolerance and the relative tolerance times the larger absolute value. Both tolerances default to zero. Keys are never converted to numbers. Prefer decimal strings for high-precision JSON.
- For CSV restoration authorize **exactly** the changed columns with one `--fix-column` per field. Input headers and key sets must match. The output preserves record order and untouched cell values, while CSV quoting, line endings and encoding marks can change. It does not fill missing rows or accept formula-like replacement text.
- Inputs are bounded to 24 MiB per file, 100,000 rows, 512 fields and one million cells per table. SQL is limited to 16 KiB, 32 cases and 10,000 fixture rows per case. JSON and terminal output may contain identifiers and query text. `--redact` applies only to HTML.

## Exit and report semantics

| Exit | Meaning |
| --- | --- |
| 0 | A check matched, or a requested repair passed the required reruns. |
| 1 | Confirmed differences remain. A requested search did not find a verified fix. |
| 2 | Invalid inputs, unverified execution, ambiguous table keys or an unevaluated supplied query. |
| 3 | Could not save an HTML report after an otherwise successful result. |
| 4 | A new file was requested but could not be produced or rechecked. Invalid inputs can fail earlier with exit 2. |

`repair.status` distinguishes `verified` in memory, `saved` after rereading the output, `unchanged` for a passing original, `blocked`, and `unwritten_or_unverified`. Check `repair.attempts`, `repair.regressions` and the original `checks`. A top-level mismatch with exit 0 can mean a verified repair. The original finding remains available.

## 中文速查

先试 `efr sql --demo --lang zh`。没有安装时，在源码根目录把 `efr` 换成 `python3 -IB scripts/cli.py`。示例的业务规则是二月发货、仓位以小写 `cold-` 开头。两处错误分别由跨月和大小写样例暴露。程序仅从测试组挑选改法，在保留样例上失败便停止。默认只展示候选，明确加 `--write-new 新文件.sql` 才另存并从磁盘重读。无法执行的原查询会标为待核验。

自己的 SQL 需要可信的计划、输入和预期结果。用 `--candidate 改稿.sql` 复核另一份改稿，用 `--query 替代.sql` 独立核验替代查询。自行提供的修改与工具自动找到的修改会分别记录。已经看过原题答案后再设计的样例属于回放，不能作为盲测。

表格按 `efr diff 参考.csv 实际.csv --key 编号 --text` 比较。可以重复指定键列。行序默认参与判断。只看按键对齐的内容时加 `--ignore-order`。按参考表恢复数值须逐列授权，保留原件。把标准答案复制进模型输出不能证明模型完成了纠错。
