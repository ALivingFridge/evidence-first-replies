"""Pair binary observations by exact keys. Standalone entry point emits JSON."""
from __future__ import annotations

import argparse
from copy import copy
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import stat
import sys

MAX_BYTES = 16 * 1024 * 1024
MAX_ROWS = 100_000
MAX_FIELDS = 512
DEMO_DIGESTS = {
    "baseline.csv": "fc388911eee30bdfd5c50ec8838a290dac146f72be5cf1cc2f00a9c7c09460e5",
    "treatment.csv": "b89598c46a78a6036a28d4e36e8d287b0bdafd6634f9bfe6cdd481129b6d217e",
    "roster.csv": "8cf7da3c9fbace200ca2e411995a972378ca6d5dd56bc1f1df193ab0c378abea",
}
TRANSITIONS = {(0, 0): "both_negative", (0, 1): "gains", (1, 0): "losses", (1, 1): "both_positive"}
COUNT_FIELDS = {"paired", "left_positive", "right_positive", "changed", *TRANSITIONS.values()}


class SingleValue(argparse.Action):
    """Flag ambiguous inputs for the shared JSON/text diagnostics."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            namespace.repeated = option_string
        setattr(namespace, self.dest, values)


def arguments(parser, tr):
    parser.add_argument("left", nargs="?", help=tr("left CSV or long table", "左表或长表 CSV"))
    parser.add_argument("right", nargs="?", help=tr("right CSV (defaults to left)", "右表，省略时使用左表"))
    parser.add_argument("--demo", action="store_true", help=tr("compare six synthetic samples", "核对六个合成样本"))
    parser.add_argument("--id", dest="ids", action="append", metavar="FIELD",
                        help=tr("key column, repeat for a composite key", "编号列，重复指定多列联合配对"))
    parser.add_argument("--outcome", action=SingleValue, metavar="FIELD", help=tr("outcome column", "结果列"))
    parser.add_argument("--right-outcome", action=SingleValue, metavar="FIELD", help=tr("use another column on the right", "右侧另用的结果列"))
    parser.add_argument("--identity", action="append", metavar="FIELD",
                        help=tr("require equal nonempty sample metadata, repeatable", "要求样本属性非空且相同，可重复"))
    parser.add_argument("--roster", action=SingleValue, metavar="CSV", help=tr("independent CSV of planned keys", "独立的计划编号表"))
    for opt, en, zh in (("--where", "both", "两侧"), ("--left-where", "left", "左侧"),
                        ("--right-where", "right", "右侧")):
        parser.add_argument(opt, action="append", metavar="FIELD=VALUE",
                            help=tr(f"filter {en}, exact equality, repeatable", f"精确筛选{zh}，可重复"))
    parser.add_argument("--positive", action=SingleValue, metavar="LABEL", help=tr("positive value (default 1)", "阳性标签，默认 1"))
    parser.add_argument("--negative", action=SingleValue, metavar="LABEL", help=tr("negative value (default 0)", "阴性标签，默认 0"))
    parser.add_argument("--missing", action="append", metavar="LABEL",
                        help=tr("additional missing label, repeatable", "额外的缺失标记，可重复"))
    parser.add_argument("--coverage-only", action="store_true",
                        help=tr("check presence only, even for different label systems", "只查记录覆盖，不比较标签含义"))
    parser.add_argument("--expect", action="append", metavar="COUNT=N",
                        help=tr("verify a claimed count, repeatable", "核对指定计数，可重复"))


class Problem(Exception):
    """A diagnostic with no data rows or arbitrary input text."""

    def __init__(self, en, zh):
        super().__init__(en)
        self.zh = zh


def mapping(items):
    result = {}
    for item in items or ():
        name, sep, value = item.partition("=")
        if not sep or not name.strip() or name in result:
            raise Problem("Use FIELD=VALUE once per field.", "每列只能指定一次，格式为 FIELD=VALUE。")
        result[name] = value
    return result


def read_file(path):
    try:
        flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags), "rb") as f:
            meta = os.fstat(f.fileno())
            if not stat.S_ISREG(meta.st_mode):
                raise Problem("Expected a regular CSV file.", "需要普通 CSV 文件。")
            if meta.st_size > MAX_BYTES:
                raise Problem("CSV exceeds 16 MiB.", "CSV 超过 16 MiB。")
            raw = f.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise Problem("CSV exceeds 16 MiB.", "CSV 超过 16 MiB。")
        return raw, (meta.st_dev, meta.st_ino)
    except OSError as err:
        raise Problem("Cannot open the requested CSV.", "无法打开指定的 CSV。") from err


@dataclass(frozen=True)
class Record:
    line: int
    value: str | None
    identity: tuple[str, ...]


def index(raw, ids, identity, field, filters, side):
    """Project only the requested columns. Keep every occurrence of a repeated ID."""
    cn = {"left": "左表", "right": "右表", "roster": "计划表"}[side]
    try:
        reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        head = next(reader, [])
        if (not head or len(head) > MAX_FIELDS or len(set(head)) != len(head)
                or any(not h.strip() or "\0" in h for h in head)):
            raise Problem(f"Invalid or duplicate header in {side} CSV.", f"{cn}表头缺失、重复或超限。")
        pos = {name: i for i, name in enumerate(head)}
        required = [*ids, *identity, *filters] + ([field] if field else [])
        for h in required:
            if h not in pos:
                raise Problem(f"Column {h!r} missing from {side} CSV.", f"{cn}缺少列 {h!r}。")
        rows, blanks, total = defaultdict(list), [], 0
        while True:
            line = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                break
            if not row:
                continue
            total += 1
            if total > MAX_ROWS:
                raise Problem(f"Too many rows in {side} CSV.", f"{cn}超过 100,000 行。")
            if len(row) != len(head) or any("\0" in v for v in row):
                raise Problem(f"Malformed {side} CSV row at line {line}.", f"{cn}第 {line} 行格式错误。")
            if not all(row[pos[k]] == v for k, v in filters.items()):
                continue
            key = tuple(row[pos[k]] for k in ids)
            if any(not part.strip() for part in key):
                blanks.append(line)
                continue
            rows[key].append(Record(line, row[pos[field]] if field else None,
                                    tuple(row[pos[k]] for k in identity)))
        return dict(rows), blanks, total
    except UnicodeDecodeError as err:
        raise Problem(f"Expected UTF-8 in {side} CSV.", f"{cn}需要 UTF-8 编码。") from err
    except csv.Error as err:
        raise Problem(f"Invalid CSV in {side} near line {reader.line_num}.",
                      f"{cn}第 {reader.line_num} 行附近的 CSV 格式无效。") from err


def settings(a):
    if getattr(a, "repeated", None):
        raise Problem(f"Specify {a.repeated} only once.", f"{a.repeated} 只能指定一次。")
    for arg, en, zh in [(a.left, "left CSV", "左表"), (a.right, "right CSV", "右表"),
                        (a.roster, "--roster", "计划表 --roster")]:
        if arg is not None and not arg.strip():
            raise Problem(f"Empty path for {en}. Supply a file or omit the argument.",
                          f"{zh}路径为空。请提供文件，或省略可选参数。")
    if a.demo:
        if any((a.left, a.right, a.ids, a.identity, a.roster, a.outcome is not None, a.right_outcome is not None,
                a.where, a.left_where, a.right_where, a.missing, a.coverage_only,
                a.positive is not None, a.negative is not None)):
            raise Problem("The demo has fixed inputs and labels.", "演示使用固定数据及标签。")
        here = Path(__file__).resolve().parent
        data = here.parent / "examples" if here.name == "scripts" else here / "samples"
        a.left, a.right = str(data / "baseline.csv"), str(data / "treatment.csv")
        a.roster = str(data / "roster.csv")
        a.ids, a.identity, a.outcome = ["task"], ["sample"], "passed"
    if not (a.left and a.ids and a.outcome):
        raise Problem("Supply a CSV, --id and --outcome, or use --demo.", "请提供 CSV、--id 和 --outcome，或用 --demo。")
    keys = a.ids + (a.identity or [])
    if (not a.outcome.strip() or (a.right_outcome is not None and not a.right_outcome.strip())
            or len(keys) != len(set(keys)) or not all(n.strip() for n in keys) or
            a.outcome in keys or a.right_outcome in keys):
        raise Problem("Separate key, identity and outcome columns.", "编号、样本属性和结果列应各自独立。")
    if a.coverage_only and (a.positive is not None or a.negative is not None):
        raise Problem("Coverage mode takes no binary labels.", "覆盖检查不使用正负标签。")
    yes = "1" if a.positive is None else a.positive
    no = "0" if a.negative is None else a.negative
    if not a.coverage_only and (yes == no or not yes.strip() or not no.strip()
                                or {yes, no}.intersection(a.missing or [])):
        raise Problem("Binary labels must be distinct and non-missing.", "两个标签必须不同且不能是缺失值。")
    claims = {}
    for k, v in mapping(a.expect).items():
        if (k not in ({"paired"} if a.coverage_only else COUNT_FIELDS)
                or len(v) > 9 or not v.isascii() or not v.isdecimal()):
            raise Problem("Use a supported count and a nonnegative integer.", "请使用支持的计数名称与非负整数。")
        claims[k] = int(v)
    return {no: 0, yes: 1}, claims


def audit(a):
    a = copy(a)
    labels, claims = settings(a)
    missing = set(a.missing or [])
    identity = a.identity or []
    filters = {s: mapping((a.where or []) + (getattr(a, s + "_where") or []))
               for s in ("left", "right")}
    fields = {"left": a.outcome, "right": a.right_outcome or a.outcome}
    paths = {"left": a.left, "right": a.right or a.left}
    if a.roster:
        paths["roster"] = a.roster
    sources, tables, refs, issues = {}, {}, {}, []
    # Read a long table once so both selections refer to the same snapshot.
    buffers = {}
    for side, path in paths.items():
        if path not in buffers:
            buffers[path] = read_file(path)
        raw, refs[side] = buffers[path]
        digest = sha256(raw).hexdigest()
        if a.demo and digest != DEMO_DIGESTS[Path(path).name]:
            raise Problem("A synthetic demo input changed.", "合成演示输入已变化。")
        if side == "roster" and refs[side] in (refs["left"], refs["right"]):
            raise Problem("Use an independent roster file.", "请另用独立的计划表。")
        table, blanks, total = index(raw, a.ids, identity, fields.get(side), filters.get(side, {}), side)
        tables[side] = table
        sources[side] = dict(file=f"examples/{Path(path).name}" if a.demo else path, sha256=digest,
                             rows=total, selected=sum(map(len, table.values())) + len(blanks),
                             unique_ids=len(table), blank_ids=len(blanks))
        if blanks:
            issues.append(dict(code="blank_id", side=side, key=None, lines=blanks))
    if refs["left"] == refs["right"] and fields["left"] == fields["right"]:
        left_lines = {r.line for records in tables["left"].values() for r in records}
        if (filters["left"] == filters["right"] or
                any(r.line in left_lines for records in tables["right"].values() for r in records)):
            raise Problem("Choose disjoint rows or different outcome columns.",
                          "同一表、同一结果列需要两组不重叠的行。")

    valid = {s: {} for s in paths}
    for side, table in tables.items():
        for key, records in sorted(table.items()):
            if len(records) > 1:
                issues.append(dict(code="duplicate", side=side, key=key, lines=[r.line for r in records]))
                continue
            row = records[0]
            problem = None
            if any(not x.strip() for x in row.identity):
                problem = "blank_identity"
            elif side != "roster":
                if not row.value.strip() or row.value in missing:
                    problem = "missing_outcome"
                elif not a.coverage_only and row.value not in labels:
                    problem = "invalid_outcome"
            if problem:
                issues.append(dict(code=problem, side=side, key=key, lines=[row.line]))
            else:
                valid[side][key] = row
        sources[side]["usable"] = len(valid[side])

    left, right = tables["left"], tables["right"]
    observed = left.keys() | right.keys()
    scope = set(tables["roster"]) if a.roster else observed
    for key in sorted(observed - scope):
        for side in ("left", "right"):
            if key in tables[side]:
                issues.append(dict(code="unexpected", side=side, key=key,
                                   lines=[r.line for r in tables[side][key]]))
    pairs = 0
    counts = dict.fromkeys(TRANSITIONS.values(), 0)
    changes = []
    for key in sorted(scope):
        for side in ("left", "right"):
            if key not in tables[side]:
                issues.append(dict(code="missing_row", side=side, key=key, lines=[]))
        if any(key not in data for data in valid.values()):
            continue
        l, r = valid["left"][key], valid["right"][key]
        if len({data[key].identity for data in valid.values()}) != 1:
            changed = [name for i, name in enumerate(identity)
                       if len({data[key].identity[i] for data in valid.values()}) != 1]
            issues.append(dict(code="identity_mismatch", side="pair", key=key, columns=changed,
                               lines=[data[key].line for data in valid.values()]))
            continue
        pairs += 1
        if not a.coverage_only:
            bucket = TRANSITIONS[labels[l.value], labels[r.value]]
            counts[bucket] += 1
            if l.value != r.value:
                changes.append(dict(key=key, transition=bucket, left=l.value, right=r.value,
                                    left_line=l.line, right_line=r.line))
    if not pairs:
        issues.append(dict(code="no_pairs", side="pair", key=None, lines=[]))
    if not a.coverage_only:
        counts.update(left_positive=counts["both_positive"] + counts["losses"],
                      right_positive=counts["both_positive"] + counts["gains"],
                      changed=len(changes), net=counts["gains"] - counts["losses"])
        counts["delta_pp"] = round(100 * counts["net"] / pairs, 2) if pairs else None
    coverage = dict(planned=len(scope) if a.roster else None, observed=len(observed), scope=len(scope),
                    paired=pairs, excluded=len(scope) - pairs, unexpected=len(observed - scope),
                    left_only=len(left.keys() - right.keys()), right_only=len(right.keys() - left.keys()),
                    missing_both=len(scope - observed))
    checks = []
    for k, want in claims.items():
        got = pairs if k == "paired" else counts[k]
        checks.append(dict(metric=k, expected=want, actual=got, verified=(got == want) if not issues else None))
    status = "incomplete" if issues else "mismatch" if any(not c["verified"] for c in checks) else "complete"
    return dict(schema=1, kind="paired", mode="coverage" if a.coverage_only else "binary",
                status=status, demo=a.demo, sources=sources,
                spec=dict(ids=a.ids, identity=identity, outcomes=fields, filters=filters,
                          missing=sorted(missing), labels=None if a.coverage_only else labels),
                coverage=coverage, counts=None if a.coverage_only else counts, changes=changes,
                issues=issues, issue_counts=dict(Counter(item["code"] for item in issues)),
                assertions=checks)


def evaluate(args):
    try:
        report = audit(args)
    except Problem as e:
        return {"kind": "paired", "status": "unknown", "error": e.zh if args.lang == "zh" else str(e)}, 2
    return report, {"complete": 0, "mismatch": 1, "incomplete": 2}[report["status"]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lang", choices=["en", "zh"], default="en")
    parser.add_argument("--json", action="store_true", help="JSON is the default")
    arguments(parser, lambda en, zh: en)
    report, code = evaluate(parser.parse_args())
    print(json.dumps(report, ensure_ascii=True))
    raise SystemExit(code)
