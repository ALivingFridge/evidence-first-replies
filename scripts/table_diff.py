"""Compare ordered records, then explain differences by a separately declared key."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from io import StringIO
from pathlib import Path
import re

if __package__:
    from . import result_io as files
else:
    import result_io as files

require = files.require
LIMIT = 24
DEMO = {"expected.csv": "15fa0da96665548279bb550065819d83bcdd2b5fb6481624d2416409a064a086", "observed.csv": "91a12845b49e95358f37f63803b8a94c84054ae1e669bc8340203f2391e86de9"}


@dataclass(frozen=True)
class Table:
    columns: tuple
    rows: list

    def __post_init__(self):
        files.names(self.columns)
        files.safe_rows(self.rows, len(self.columns))


def load(data, suffix):
    if suffix.lower() == ".json":
        obj = files.parse_json(data)
        require(obj is not None, "Missing result. JSON null is different from a table with zero rows.")
        files.check_fields(obj, ("columns", "rows"))
        fields = obj["columns"]
        if type(fields) is int:
            require(1 <= fields <= 512, "Invalid column count.")
            fields = [f"c{i + 1}" for i in range(fields)]
        return Table(files.names(fields), obj["rows"])
    require(suffix.lower() == ".csv", "Use .csv or .json inputs.")
    try:
        reader = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        cols = files.names(next(reader, []))
        require(len(cols) <= 512, "Too many columns.")
        rows = []
        for row in reader:
            if not row:
                continue
            require(len(row) == len(cols), f"Row width mismatch near line {reader.line_num}.")
            rows.append(row)
            require(len(rows) <= files.MAX_ROWS and len(rows) * len(cols) <= files.MAX_CELLS,
                    "Table exceeds row or cell limit.")
        return Table(cols, rows)
    except (UnicodeError, csv.Error) as exc:
        raise files.Invalid("Malformed UTF-8 CSV.") from exc


def number(value):
    require(type(value) in (int, float, str), "Expected a number in a numeric column.")
    token = str(value)
    require(len(token) <= 128 and re.fullmatch(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", token),
            "Invalid numeric literal.")
    try:
        result = Decimal(token)
    except InvalidOperation as exc:
        raise files.Invalid("Invalid decimal value.") from exc
    require(result.is_finite() and abs(result.adjusted()) <= 308 and abs(result.as_tuple().exponent) <= 440,
            "Number outside supported range.")
    return result


@dataclass(frozen=True)
class Policy:
    keys: tuple = ()
    ignore_order: bool = False
    numeric: tuple = ()
    atol: str = "0"
    rtol: str = "0"

    def __post_init__(self):
        files.names(self.keys, True)
        files.names(self.numeric, True)
        require(type(self.ignore_order) is bool and (not self.ignore_order or self.keys),
                "Ignoring order requires a unique key.")
        require(not set(self.keys).intersection(self.numeric), "Keys cannot be numeric comparison fields.")
        a, b = number(self.atol), number(self.rtol)
        require(a >= 0 and 0 <= b < 1, "Require atol >= 0 and 0 <= rtol < 1.")
        require(bool(self.numeric) or (a == b == 0), "Declare numeric columns for tolerances.")

    def spec(self):
        return dict(keys=self.keys, ordered=not self.ignore_order, numeric=self.numeric,
                    abs_tol=str(self.atol), rel_tol=str(self.rtol))


def comparable(table, policy):
    """Do not apply normalization or tolerance to identifiers."""
    require(set(policy.keys + policy.numeric) <= set(table.columns), "Key or numeric column missing.")
    numeric = [table.columns.index(k) for k in policy.numeric]
    for row in table.rows:
        if not numeric:
            yield row
            continue
        result = list(row)
        for j in numeric:
            if result[j] is not None:
                result[j] = number(result[j])
        yield result


def index(table, keys):
    positions = [table.columns.index(k) for k in keys]
    result = {}
    for i, row in enumerate(table.rows):
        values = tuple(row[j] for j in positions)
        require(all(x is not None and (not isinstance(x, str) or x.strip()) for x in values),
                f"Missing key at data row {i + 1}.")
        key = tuple((type(x), x) for x in values)
        require(key not in result, f"Duplicate key at data rows {result.get(key, -1)+1} and {i+1}.")
        result[key] = i
    return result


def _same(a, b, atol, rtol):
    if a is None or b is None:
        return a is b
    if isinstance(a, Decimal):
        if a == b:
            return True
        if atol == rtol == 0:
            return False
        # Enough precision for the allowed decimal ranges, including near zero.
        with localcontext() as context:
            context.prec = 1024
            return abs(a - b) <= max(atol, rtol * max(abs(a), abs(b)))
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    return a == b


def _unpaired(kind, row, pos, key=None):
    side = "expected" if kind == "missing" else "actual"
    result = {"kind": kind, side+"_row": pos+1, side: row[:8], "truncated": len(row) > 8}
    if key is None:
        result["position"] = pos+1
    else:
        result["key"] = key
    return result


def compare(expected, actual, policy=Policy(), limit=LIMIT):
    """Return exact totals and a bounded selection of evidence rows (1-based, no header)."""
    require(0 <= limit <= 100, "Invalid example limit.")
    for name in policy.keys + policy.numeric:
        require(name in expected.columns, "Unknown key or numeric field in expected table.")
    base = dict(expected_rows=len(expected.rows), actual_rows=len(actual.rows), policy=policy.spec())
    e = list(comparable(expected, policy))
    left = index(expected, policy.keys) if policy.keys else {}
    if tuple(expected.columns) != tuple(actual.columns):
        return dict(base, status="mismatch", reason="columns", expected_columns=expected.columns,
                    actual_columns=actual.columns, examples=[])
    a = list(comparable(actual, policy))
    right = index(actual, policy.keys) if policy.keys else {}
    atol, rtol = number(policy.atol), number(policy.rtol)

    def differences(i, j):
        return [pos for pos, (x, y) in enumerate(zip(e[i], a[j])) if not _same(x, y, atol, rtol)]

    n = min(len(e), len(a))
    positional = sum(bool(differences(i, i)) for i in range(n)) + abs(len(e) - len(a))
    base.update(position_mismatches=positional, examples=[])
    if not policy.keys:
        for i in range(max(len(e), len(a))):
            if len(base["examples"]) >= limit:
                break
            if i >= n:
                if i >= len(a):
                    base["examples"].append(_unpaired("missing", expected.rows[i], i))
                else:
                    base["examples"].append(_unpaired("extra", actual.rows[i], i))
            else:
                for j in differences(i, i):
                    if len(base["examples"]) < limit:
                        base["examples"].append(dict(kind="cell", expected_row=i+1, actual_row=i+1,
                                                    field=expected.columns[j],
                                                    expected=expected.rows[i][j], actual=actual.rows[i][j]))
        base.update(status="mismatch" if positional else "match", reason="ordered")
        return base

    def bare(key):
        return [part[1] for part in key]

    totals = dict(missing=0, extra=0, changed=0, moved_only=0, stationary=0, changed_cells=0)
    examples = {k: [] for k in ("missing", "extra", "cell", "moved")}
    changed_by_field = {}
    for key, i in left.items():
        if key not in right:
            totals["missing"] += 1
            if len(examples["missing"]) < limit:
                examples["missing"].append(_unpaired("missing", expected.rows[i], i, bare(key)))
            continue
        j = right[key]
        cols = differences(i, j)
        if cols:
            totals["changed"] += 1
            totals["changed_cells"] += len(cols)
            for col in cols:
                field = expected.columns[col]
                changed_by_field[field] = changed_by_field.get(field, 0) + 1
                if len(examples["cell"]) < limit:
                    examples["cell"].append(dict(kind="cell", key=bare(key), field=field,
                                                 expected_row=i+1, actual_row=j+1,
                                                 expected=expected.rows[i][col], actual=actual.rows[j][col]))
        elif i != j:
            totals["moved_only"] += 1
            if len(examples["moved"]) < min(limit, 3):
                examples["moved"].append(dict(kind="moved", key=bare(key), expected_row=i+1, actual_row=j+1))
        else:
            totals["stationary"] += 1
    for key, j in right.items():
        if key not in left:
            totals["extra"] += 1
            if len(examples["extra"]) < limit:
                examples["extra"].append(_unpaired("extra", actual.rows[j], j, bare(key)))
    for kind in ("missing", "extra", "cell", "moved"):
        base["examples"].extend(examples[kind])
    count = totals["missing"] + totals["extra"] + totals["changed"]
    mismatch = bool(count or (not policy.ignore_order and positional))
    base.update(totals, status="mismatch" if mismatch else "match", reason="by_key",
                shared=len(e)-totals["missing"], changed_by_field=changed_by_field,
                content_errors=count)
    return base


def repair(expected, actual, policy, result, fields, path):
    """Only restore explicitly approved CSV fields on an unambiguous, unchanged key set."""
    fields = files.names(fields)
    require(policy.keys and not set(fields).intersection(policy.keys) and set(fields) <= set(actual.columns),
            "Specify a key and non-key repair fields.")
    require(result.get("reason") == "by_key" and not result["missing"] and not result["extra"],
            "Repair requires identical columns and key sets.")
    require(result["changed"] and set(result["changed_by_field"]) == set(fields),
            "All and only changed value columns need authorization. No order-only repair.")
    before, after = index(expected, policy.keys), index(actual, policy.keys)
    proposed = [list(row) for row in actual.rows]
    e, a = list(comparable(expected, policy)), list(comparable(actual, policy))
    absolute, relative = number(policy.atol), number(policy.rtol)
    edits = 0
    for key, j in after.items():
        i = before[key]
        for field in fields:
            k = expected.columns.index(field)
            if _same(e[i][k], a[j][k], absolute, relative):
                continue
            value = expected.rows[i][k]
            if value.lstrip().startswith(("=", "+", "-", "@")):
                require(re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value),
                        "Refusing formula-like replacement text.")
            proposed[j][k] = value
            edits += 1
    require(edits == result["changed_cells"], "Unexplained changes in the repair.")
    buf = StringIO(newline="")
    w = csv.writer(buf)
    w.writerow(expected.columns)
    w.writerows(proposed)
    data = buf.getvalue().encode("utf-8")
    require(compare(expected, load(data, ".csv"), policy)["status"] == "match",
            "The proposed cells do not fix every discrepancy. Check row order.")
    saved = files.save(path, data, ".csv")
    verified = compare(expected, load(saved, ".csv"), policy)
    require(verified["status"] == "match", "Saved copy did not verify.")
    return dict(status="saved", edited_cells=edits, fields=fields, output=str(path),
                sha256=files.digest(saved), recheck=verified)


def arguments(p, tr):
    p.add_argument("expected", nargs="?", help=tr("authoritative table", "参考表"))
    p.add_argument("actual", nargs="?", help=tr("observed table", "实际表"))
    p.add_argument("--demo", action="store_true", help=tr("compare two synthetic CSVs", "比较两张合成表"))
    for field in ("key", "numeric", "fix-column"):
        label = {"key": ("unique field", "唯一键"), "numeric": ("numeric field", "数值列"),
                 "fix-column": ("field authorized for CSV restoration", "允许按参考表恢复的列")}[field]
        p.add_argument("--"+field, action="append", metavar="FIELD", help=tr(*label))
    p.add_argument("--ignore-order", action="store_true", help=tr("align by key only", "仅按键对齐"))
    p.add_argument("--atol", action=files.Once, help=tr("absolute tolerance", "绝对容差"))
    p.add_argument("--rtol", action=files.Once, help=tr("relative tolerance", "相对容差"))
    p.add_argument("--write-new", action=files.Once, metavar="NEW.csv",
                   help=tr("restore authorized cells in a new CSV", "另存并复核 CSV"))


def evaluate(args):
    try:
        if args.demo:
            require(all(x is None for x in (args.expected, args.actual, args.key, args.numeric,
                                            args.atol, args.rtol)) and not args.ignore_order,
                    "The comparison demo has fixed inputs and settings.")
            root = files.sample_dir()
            paths = [root/k for k in DEMO]
            policy = Policy(("item",))
        else:
            require(args.expected and args.actual, "Supply expected and actual CSV or JSON files.")
            paths = [Path(args.expected), Path(args.actual)]
            require(not paths[0].samefile(paths[1]), "Use two separate input files.")
            policy = Policy(tuple(args.key or ()), args.ignore_order, tuple(args.numeric or ()),
                            "0" if args.atol is None else args.atol, "0" if args.rtol is None else args.rtol)
        require(bool(args.fix_column) == (args.write_new is not None), "Use --fix-column and --write-new together.")
        raw = [files.read(p) for p in paths]
        hashes = list(map(files.digest, raw))
        if args.demo:
            require(hashes == list(DEMO.values()), "The synthetic CSV inputs changed.")
        ref, got = [load(data, p.suffix) for data, p in zip(raw, paths)]
        result = compare(ref, got, policy)
        report = dict(kind="diff", schema=1, status=result["status"], demo=args.demo,
                      inputs=[dict(file=p.name, sha256=h) for p, h in zip(paths, hashes)], comparison=result)
    except (OSError, ValueError, ArithmeticError, RecursionError) as exc:
        return dict(kind="diff", status="unknown", error=files.error_text(exc)), 2
    if args.write_new is not None:
        try:
            require(all(p.suffix.lower() == ".csv" for p in paths), "Only CSV cells can be restored.")
            require(all(files.digest(files.read(p)) == h for p, h in zip(paths, hashes)), "An input changed.")
            report["repair"] = repair(ref, got, policy, result, args.fix_column, args.write_new)
        except (OSError, ValueError, ArithmeticError) as exc:
            report["repair"] = dict(status="blocked", reason=files.error_text(exc))
            return report, 4
        return report, 0
    return report, int(result["status"] == "mismatch")
