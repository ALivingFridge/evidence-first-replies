"""Read-only OOXML structural evidence, stored text and optional baseline comparison."""

from __future__ import annotations

import argparse
from collections import Counter
from html import escape
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys

# Python isolated mode removes the script directory from the import path.
if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from archive_guard import ArchiveIssue, CheckedZip, MAX_MEMBER_BYTES, MAX_ZIP_BYTES
from ooxml_evidence import collect_evidence
from ooxml_structure import TYPES, LOCATIONS, _Package, _ProbeIssue, _docx, _pptx, _xlsx, read_locations

STRUCTURE = {"docx": _docx, "pptx": _pptx, "xlsx": _xlsx}
FORMATS = set(TYPES) | {"zip"}
LIMITS = {
    "docx": [
        "Word XML stories and section references are read without determining page visibility or pagination",
        "header inheritance is reported by variant; first/even variants may not render",
        "textbox alternatives and tracked changes are stored XML, not a rendered view",
        "no field evaluation, OCR, linked objects or modern comment-thread metadata",
    ],
    "pptx": [
        "speaker notes are separated from note placeholders for slide images, page numbers and master fields",
        "traditional slide comments and chart caches are supported; modern threads, chartEx, masters and layouts are outside coverage",
        "numeric cache checking uses proven internal XLSX references, one-dimensional A1 ranges and cache indices",
        "embedded cells are stored values; formula cells are not recalculated or used to assert chart mismatches",
    ],
    "xlsx": [
        "visible, hidden and veryHidden grid sheets are read; plain unreferenced data and non-grid sheets are outside value coverage",
        "legacy comments, stored error values and explicit broken references are inspected; formulas are not calculated",
        "no verification of recalculated results, business correctness, pivots or rendering",
    ],
    "zip": [
        "only named Office members are inspected, up to one outer ZIP level",
        "ordinary members are catalog entries without content or CRC validation; no ZIP member is extracted",
    ],
}
SHARED_LIMITS = [
    "package status and exit code describe structural inspection; see findings for content signals",
    "a single file exposes stored evidence without certifying that fields are current or complete",
    "unchanged deep fields are review candidates; only directly paired numeric mismatches are treated as chart errors",
    "only requested package files and internal parts are read; no external data, macro execution or rendering",
]
FIELD_PATTERNS = {
    "date": re.compile(
        r"(?<![0-9])(?:[0-9]{4}\s*(?:[-./]\s*[0-9]{1,2}\s*[-./]\s*[0-9]{1,2}|"
        r"年\s*[0-9]{1,2}\s*月\s*[0-9]{1,2}\s*日?|[- ]W[0-9]{1,2})|"
        r"[0-9]{1,2}\s*月\s*[0-9]{1,2}\s*日)(?![0-9])", re.I,
    ),
    "identifier_or_batch": re.compile(
        r"(?:编号|单号|文号|批次(?:号)?|工单|批号|batch(?:\s+(?:id|no\.?))?|"
        r"(?:doc(?:ument)?|record|sample|order)\s*(?:id|no\.?))\s*[:：#]?\s*"
        r"(?=[A-Z0-9._/-]*[0-9])[A-Z0-9]+(?:[._/-][A-Z0-9]+)*", re.I,
    ),
    "version": re.compile(
        r"(?<![A-Z0-9_])(?:v(?:er(?:sion)?)?\.?|rev(?:ision)?\.?|版本(?:号)?)"
        r"\s*[:：]?\s*[0-9]+(?:\.[0-9]+){0,4}(?:[-_][A-Z0-9]+)?", re.I,
    ),
    "value": re.compile(
        r"(?<![\d./-])[-+]?[0-9]+(?:[,.][0-9]+)*\s*"
        r"(?:%|％|个百分点|次|箱|件|项|例|条|个|份|台|秒|分钟|小时|万元|元|ms\b|kg\b|mg\b|ml\b|mm\b|kpa\b|units?\b)"
        r"|(?<![\d./])[0-9]+(?:\.[0-9]+)?\s*/\s*[0-9]+(?:\.[0-9]+)?(?![\d./])", re.I,
    ),
}
RISK_TRACKS = {"headers", "footers", "notes", "textboxes"}
STATIC_LAYOUT = re.compile(r"(?:签字区|签名区|保密|目录|签收区|签字栏|机密|CONFIDENTIAL|CONTENTS)\s*[:：]?", re.I)


def _raw_input(path):
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            meta = os.fstat(stream.fileno())
            if not stat.S_ISREG(meta.st_mode):
                raise ArchiveIssue("unknown", "not_regular", "The input is not a regular file.")
            if meta.st_size > MAX_ZIP_BYTES:
                raise ArchiveIssue("unknown", "file_limit", "The input exceeds the compressed size limit.")
            data = stream.read(MAX_ZIP_BYTES + 1)
            if len(data) > MAX_ZIP_BYTES:
                raise ArchiveIssue("unknown", "file_limit", "The input exceeds the compressed size limit.")
            return data
    except OSError as err:
        raise ArchiveIssue("unknown", "unreadable", f"Could not read requested file: {err.strerror}") from err


def _fields(record):
    text = record["text"]
    if STATIC_LAYOUT.fullmatch(text.strip()) or (record.get("contains_page_field") and re.fullmatch(r"[\s\d/]+", text)):
        return []
    fields = []
    occupied = []
    for kind, pattern in FIELD_PATTERNS.items():
        for match in pattern.finditer(text):
            a, b = match.span()
            if any(a < end and start < b for start, end in occupied):
                continue
            occupied.append((a, b))
            fields.append(dict(kind=kind, text=match.group(), offset=a))
    if not fields and re.fullmatch(r"\s*[+-]?[0-9]+(?:\.[0-9]+)?\s*", text):
        fields.append(dict(kind="value", text=text.strip(), offset=len(text) - len(text.lstrip())))
    return sorted(fields, key=lambda item: item["offset"])


def _identity(row):
    return row["track"], row["part"], row["location"]


COMPARE_FIELDS = ("text", "formula", "cell_type", "sheet_state", "sections",
                  "owner_part", "series_id", "point_index", "item_id", "revision_id")


def _changed_fields(current, previous):
    return [key for key in COMPARE_FIELDS if current.get(key) != previous.get(key)]


def _compare_rows(current, previous):
    new = {_identity(row): row for row in current}
    old = {_identity(row): row for row in previous}
    counts = dict(added=0, removed=0, changed=0, unchanged=0)
    entries = []
    affected = set()
    for key in sorted(new.keys() | old.keys()):
        now, was = new.get(key), old.get(key)
        changed = _changed_fields(now, was) if now is not None and was is not None else []
        if now is None:
            status = "removed"
        elif was is None:
            status = "added"
        else:
            status = "changed" if changed else "unchanged"
        counts[status] += 1
        if status == "unchanged":
            continue
        track, part, location = key
        affected.add(part)
        if len(entries) < 200:
            entries.append(dict(track=track, part=part, location=location, status=status,
                                changed_properties=changed,
                                before=was["text"] if was else None, after=now["text"] if now else None,
                                before_formula=was.get("formula") if was else None,
                                after_formula=now.get("formula") if now else None))
    return dict(counts=counts, changes=entries, affected_parts=sorted(affected),
                changes_omitted=sum(counts[k] for k in ("added", "removed", "changed")) - len(entries)), old


def _compare_evidence(current, previous):
    body, _ = _compare_rows(current.body, previous.body)
    deep, old = _compare_rows(current.deep, previous.deep)
    changed_parts = set(body["affected_parts"])
    for row in current.deep:
        if row["track"] not in RISK_TRACKS or not changed_parts:
            continue
        if row["track"] == "notes" and row.get("owner_part") not in changed_parts:
            continue
        was = old.get(_identity(row))
        if was is None:
            continue
        prior = {(f["kind"], f["text"]) for f in _fields(was)}
        candidates = [f for f in _fields(row) if (f["kind"], f["text"]) in prior]
        if candidates:
            current.finding("unchanged_deep_field", "review", track=row["track"],
                            part=row["part"], location=row["location"], fields=candidates,
                            before=was["text"], after=row["text"],
                            reason="Main text changed while these same-location field texts were retained. Verify whether an update was required.")
    limited = any(
        evidence.omitted["body"] or evidence.omitted["deep"] or evidence.unverified
        for evidence in (current, previous)
    )
    return {"status": "partial" if limited else "compared",
            "matching_basis": "same package part, text track and local location; no semantic alignment of moved parts",
            "body": body, "deep": deep}


def _office_evidence(data, kind):
    with CheckedZip(data, office_kind=kind) as archive:
        package = _Package(archive)
        tracks = {}
        pages, texts = STRUCTURE[kind](package, LOCATIONS[kind], tracks)
        del texts
        evidence = collect_evidence(package, kind, tracks)
    return pages, tracks, evidence


def _invalid(kind, level, code, message):
    return dict(kind=kind, level=level, code=code, message=message, pages=None, tracks={},
                findings=[], findings_omitted=0, deep_extracts=[], deep_extracts_omitted=0,
                unverified=[], unverified_omitted=0, chart_checks=[], comparison=None,
                limits=LIMITS.get(kind, []))


def _limit_details(issue):
    info = getattr(issue, "limit_info", None)
    return {"limit_info": info} if info else {}


def _summary(evidence):
    counts = Counter(row["track"] for row in evidence.deep)
    review = [v for v in evidence.deep if v["track"] in {"comments", "word_revisions", "notes"}]
    points = sum(c["compared"] for c in evidence.chart_checks)
    return dict(chart_checks=evidence.chart_checks, numeric_pairs=evidence.numeric_pairs,
                numeric_pairs_omitted=points - len(evidence.numeric_pairs),
                deep_track_counts=dict(counts), review_records=review[:80],
                review_records_omitted=max(0, len(review)-80), omitted_records=evidence.omitted,
                findings=evidence.findings, findings_omitted=evidence.omitted["findings"],
                unverified=evidence.unverified, unverified_omitted=evidence.omitted["unverified"])


def _office(data, kind, before=None):
    pages, tracks, evidence = _office_evidence(data, kind)
    comparison = None
    if before is not None:
        try:
            old_pages, old_tracks, old = _office_evidence(before, kind)
            comparison = _compare_evidence(evidence, old)
            comparison["before_summary"] = dict(kind=kind, level="ok", pages=old_pages,
                tracks=old_tracks, **_summary(old))
        except (ArchiveIssue, _ProbeIssue) as issue:
            comparison = dict(status="unverified", code=issue.code, message=issue.message, **_limit_details(issue),
                              before_summary={"level": "unverified", "code": issue.code})
        comparison["before_sha256"] = sha256(before).hexdigest()
    return dict(kind=kind, level="ok", code="ooxml-ok", message=f"{kind.upper()} package structure checked",
                pages=pages, tracks=tracks, deep_extracts=evidence.deep,
                deep_extracts_omitted=evidence.omitted["deep"], comparison=comparison,
                limits=LIMITS[kind], **_summary(evidence))


def _zip(data):
    result = _invalid("zip", "ok", "catalog_read", "ZIP catalog checked")
    result["members"] = []
    # Keep the original 'status' field. An inspection attempt can fail, so its
    # outcome must come from the nested result rather than the word 'inspected'.
    coverage = dict(structure_read=0, listed_only=0, not_supported=0, unknown=0, failure=0)
    office_count = office_bytes = 0
    with CheckedZip(data) as archive:
        for name, entry in archive.members.items():
            ext = Path(name).suffix.lower().lstrip(".")
            row = dict(path=name, size=entry.file_size, status="listed_only")
            if ext in TYPES:
                try:
                    if office_count >= 24 or office_bytes + entry.file_size > 48 * 1024 * 1024:
                        raise ArchiveIssue("unknown", "nested_office_budget", "Nested Office inspection budget exceeded.")
                    office_count += 1
                    office_bytes += entry.file_size
                    child = inspect_ooxml(archive.read(name, limit=MAX_MEMBER_BYTES), ext)
                    level = child["level"]
                    row.update(status="inspected", office=child)
                except ArchiveIssue as issue:
                    level = issue.level
                    row.update(status="unread", level=level, code=issue.code,
                               message=issue.message, **_limit_details(issue))
            elif ext in {"doc", "xls", "ppt", "docm", "xlsm", "pptm", "odt", "ods", "odp", "zip"}:
                level = "unknown"
                row["status"] = "not_supported"
            else:
                level = "ok"
            outcome = row["status"]
            if outcome in ("inspected", "unread"):
                outcome = "structure_read" if level == "ok" else level
            row["outcome"] = outcome
            coverage[outcome] += 1
            if level == "failure" or (level == "unknown" and result["level"] == "ok"):
                result["level"] = level
            result["members"].append(row)
    result["member_count"] = len(result["members"])
    result["coverage"] = coverage
    return result


def inspect_ooxml(data: bytes, kind: str, *, before: bytes | None = None):
    """Inspect bytes; structure, evidence, and findings match the CLI's per-file report."""
    try:
        if kind == "zip":
            result = _zip(data)
            if before is not None:
                result["comparison"] = dict(status="unverified", code="comparison_format",
                                            message="Baseline comparison requires a single Office file.")
        elif kind in TYPES:
            result = _office(data, kind, before)
        else:
            result = _invalid(kind, "unknown", "unsupported_format", "Use .docx, .pptx, .xlsx, or .zip.")
    except (ArchiveIssue, _ProbeIssue) as issue:
        level = issue.level if isinstance(issue, ArchiveIssue) else "failure"
        result = _invalid(kind, level, issue.code, issue.message)
        result.update(_limit_details(issue))
    if before is not None and kind in TYPES and result.get("comparison") is None:
        # An unreadable current file must not erase a readable baseline.
        old = inspect_ooxml(before, kind)
        summary = {k: v for k, v in old.items() if k not in ("deep_extracts", "comparison", "limits")}
        result["comparison"] = dict(status="unverified", code="current_unreadable",
                                    before_sha256=old["sha256"], before_summary=summary)
    result["sha256"] = sha256(data).hexdigest()
    return result


def inspect_path(path, *, before=None):
    path = Path(path)
    kind = path.suffix.lower().lstrip(".")
    if kind not in FORMATS:
        return {"path": str(path), **_invalid(kind, "unknown", "unsupported_format", "Use .docx, .pptx, .xlsx, or .zip.")}
    try:
        data = _raw_input(path)
    except ArchiveIssue as issue:
        return {"path": str(path), **_invalid(kind, issue.level, issue.code, issue.message)}
    baseline_error = None
    if before is None or isinstance(before, bytes):
        baseline = before
    else:
        base_path = Path(before)
        baseline = None
        try:
            if base_path.suffix.lower() != path.suffix.lower():
                raise ArchiveIssue("unknown", "comparison_format", "Baseline must have the same Office format.")
            baseline = _raw_input(base_path)
        except ArchiveIssue as issue:
            baseline_error = dict(status="unverified", code=issue.code, message=issue.message)
    result = inspect_ooxml(data, kind, before=baseline)
    if baseline_error is not None:
        result["comparison"] = baseline_error
    return {"path": str(path), **result}


def probe_ooxml(data, kind=None, locations=None, *, summarize=False, before=None):
    """Probe a path or format-tagged bytes; explicit-location callers keep their prior API."""
    if locations is not None:
        if not isinstance(data, bytes) or before is not None:
            raise TypeError("Explicit locations require bytes and no baseline.")
        return read_locations(data, kind, locations, summarize=summarize)
    if isinstance(data, bytes):
        return inspect_ooxml(data, kind, before=before)
    if kind is not None:
        raise TypeError("Pass a path with its extension or pass bytes and kind.")
    return inspect_path(data, before=before)


# The HTML renderer reads only the same records as the JSON interface.
# No source path, user text, raw values or hashes enter the aggregate-only view.
_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#eff3f6;color:#142f41;font:16px/1.55 -apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif}
main{max-width:1110px;margin:auto;padding:26px 32px}header{display:flex;justify-content:space-between;align-items:center;margin-bottom:15px;color:#476075;font-size:13px}
header b{font-size:14px;color:#173c55;letter-spacing:1.3px}mark{padding:4px 9px;background:#d8e7ed;color:#20485e;border-radius:5px}
article{background:white;border:1px solid #dae3e9;border-radius:17px;overflow:hidden;margin-bottom:18px;box-shadow:0 5px 22px #243c5210}
section{padding:19px 27px}section+section{border-top:1px solid #e1e8eb}.lead{background:#122f46;color:white;padding:24px 27px}
h1,h2,p{margin:0}h1{font-size:28px;letter-spacing:.3px;line-height:1.35;overflow-wrap:anywhere}h2{font-size:19px;margin-bottom:10px}
.lead small{color:#c3d8e7}.lead .tag{color:#8ed9df;letter-spacing:1px;font-size:13px;font-weight:600;margin-bottom:5px}
.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-top:18px}
.metric{border-left:2px solid #62869c;padding-left:14px;color:#ccdfed;font-size:14px}
strong{display:block;font-size:30px;font-weight:620;font-variant-numeric:tabular-nums;line-height:1.2;color:#fff;margin-top:3px}
strong i{font-style:normal;color:#ffba7b}strong span{color:#8eb2c7;font-size:22px;margin:0 10px}
small,.muted,footer{color:#51697c;font-size:14px}.muted{margin-top:9px}footer{padding:0 2px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:10px 14px;overflow-wrap:anywhere}
th{background:#edf3f7;color:#365468;font-size:14px}td{border-bottom:1px solid #e6edf1}
td.num{font-size:19px;font-weight:600}td.fault{background:#fff2e4;color:#9b3b0a}td.changed{background:#e4f3f5;color:#0b5662}
td .sub{display:block;color:#546c80;font-size:12px}summary{cursor:pointer;font-weight:600;overflow-wrap:anywhere}
aside{padding:12px 16px;background:#fff3df;border-left:4px solid #c26a1d;border-radius:4px;margin:10px 0;color:#74360f}
details{margin-top:10px}details:first-child{margin-top:0}code{overflow-wrap:anywhere;font-size:13px}
li{overflow-wrap:anywhere}ul{padding-left:22px}p{overflow-wrap:anywhere}.wrap{overflow-x:auto}.wrap table{min-width:590px}
.note{color:#31536b;background:#f6f9fb;font-size:15px}.note b{color:#153e59}
@media(max-width:660px){main{padding:13px 10px}section,.lead{padding:17px 15px}h1{font-size:23px}header{font-size:11px}header b{font-size:12px}.metric{padding-left:7px;font-size:12px}strong{font-size:22px}strong span{font-size:16px;margin:0 3px}.metrics{gap:4px}th,td{padding:8px}}
@media print{body{background:white}main{padding:0}article{box-shadow:none}section,tr{break-inside:avoid}.lead{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
"""


def _h(value):
    return escape(str(value), quote=True)


def _stats(r):
    return tuple(sum(c[k] for c in r.get("chart_checks", []))
                 for k in ("compared", "mismatches", "unverified"))


def _metrics(cur, old):
    columns = ("已配对数值", "图表与工作簿冲突", "未核验数值")
    out = []
    for i, label in enumerate(columns):
        def number(r):
            n = _stats(r)[i]
            if not r.get("chart_checks") or (i == 1 and not _stats(r)[0]):
                return "—"
            return f"<i>{n}</i>" if n and i > 0 else str(n)
        prefix = number(old) + "<span>→</span>" if old else ""
        out.append(f'<div class="metric">{label}<strong>{prefix}{number(cur)}</strong></div>')
    return '<div class="metrics">' + "".join(out) + "</div>"


_POINT_ID = ("part", "owner_part", "workbook_part", "series", "series_id", "location",
             "formula", "sheet", "cell", "point_index")


def _numbers(cur, old):
    def keyed(record):
        return {tuple(row[k] for k in _POINT_ID): row for row in record.get("numeric_pairs", [])}
    a, b = keyed(old), keyed(cur)
    categories = {}
    for row in cur.get("deep_extracts", []):
        if row.get("track") == "chart_caches" and row.get("role") == "cat":
            key = (row["part"], row["series"], row.get("point_index"))
            categories[key] = None if key in categories else row["text"]
    keys = list(dict.fromkeys([*a, *b]))
    if not keys:
        return '<p>没有可直接配对的图表数值。无法据此判断数值是否一致。</p>'
    def rank(key):
        return all(row is None or row["equal"] for row in (a.get(key), b.get(key)))
    keys.sort(key=rank)
    headers = ["当前类别 / 位置"] + (["原稿图表", "原稿内嵌表"] if old else []) + ["当前图表", "当前内嵌表", "内部对照"]
    def values(v, changed=False):
        if not v:
            return "<td>—</td><td>—</td>"
        style = "fault" if not v["equal"] else ("changed" if changed else "")
        return (f'<td class="num">{_h(v["cached_value"])}</td>'
                f'<td class="num {style}">{_h(v["workbook_value"])}</td>')
    body = []
    for key in keys[:16]:
        u, v = a.get(key), b.get(key)
        point = v or u
        cell = _h(point["sheet"]) + "!" + _h(point["cell"])
        where = _h(point["part"].split("/")[-1]) + " · 系列 " + str(point["series"])
        category = categories.get((point["part"], point["series"], point["point_index"])) if v else None
        if category:
            cell = _h(category) + "　" + cell
        if not v:
            status = "当前未配对"
        elif not v["equal"]:
            status = "数值冲突"
        elif old and not u:
            status = "原稿未配对"
        elif u and not u["equal"]:
            status = "冲突转为一致"
        else:
            status = "数值一致"
        body.append(f'<tr><td><b>{cell}</b><span class="sub">{where}</span></td>'
                    + (values(u) if old else "") + values(v, bool(u and not u["equal"]))
                    + f"<td>{status}</td></tr>")
    omitted = sum(x.get("numeric_pairs_omitted", 0) for x in (cur, old))
    total = f'当前 {_stats(cur)[0]} 个配对点'
    if old:
        total += f'，原稿 {_stats(old)[0]} 个'
    return ('<div class="wrap"><table><thead><tr>' + "".join(f"<th>{k}</th>" for k in headers)
            + "</tr></thead><tbody>" + "".join(body) + "</tbody></table></div>"
            + f'<p class="muted">{total}。列出 {len(body)} / {len(keys)} 个已收录位置，优先显示冲突。'
            + (f'另有 {omitted} 条配对记录未收录。' if omitted else "")
            + '横线表示缺少对应证据。</p>')


def _review(r, redacted):
    counts = r.get("deep_track_counts", {})
    kinds = {"comments": "批注", "word_revisions": "修订", "notes": "演讲者备注"}
    risk = [f"{v} {counts[k]} 条" for k, v in kinds.items() if counts.get(k)]
    if not risk:
        return ""
    html = '<aside><b>外发前请复核</b>　' + " · ".join(risk) + "（按提取记录计）"
    if not redacted:
        items = "".join(f'<li>{_h(x["part"])} · {_h(x["location"])}　{_h(x["text"])}</li>'
                        for x in r["review_records"])
        html += f'<details><summary>查看审阅与备注原文，仅限本机</summary><ul>{items}</ul></details>'
        html += f'另有 {r["review_records_omitted"]} 条未展开。' if r["review_records_omitted"] else ""
    return html + "</aside>"


def _flags(r, redacted):
    findings = r.get("findings", [])
    kinds = Counter(x["kind"] for x in findings)
    unknown = r.get("unverified", [])
    dropped = sum(r.get("omitted_records", {}).values())
    summary = (f'发现 {len(findings)} · 待查模板文本 {kinds["suspected_template_text"]} · 疑似未更新字段 {kinds["unchanged_deep_field"]}'
               + f' · 无法核验记录 {len(unknown)} · 省略记录 {dropped}')
    rows = []
    if not redacted:
        for item in (findings + unknown)[:40]:
            fields = ("part", "location", "kind", "code", "cell", "token", "before", "after", "reason")
            rows.append("<li>" + " · ".join(_h(item[k]) for k in fields if item.get(k)) + "</li>")
    if not rows:
        return f'<p class="muted">{summary}</p>'
    return (f'<details><summary>{summary}</summary><ul>' + "".join(rows)
            + f'</ul>列出 {len(rows)} / {len(findings)+len(unknown)} 条发现与未核验记录。</details>')

def _locations(record):
    # Show actual values even if a generic detector has no domain rule for them.
    labels = {"headers": "页眉", "footers": "页脚", "textboxes": "文本框", "hidden_cells": "隐藏单元格"}
    fields = [x for x in record.get("deep_extracts", []) if x.get("track") in labels]
    if not fields:
        return ""
    rows = "".join(f'<tr><td>{labels[r["track"]]}</td><td>{_h(r["part"])} · {_h(r["location"])}</td>'
                   f'<td>{_h(r["text"])}</td></tr>' for r in fields[:16])
    return ('<section><h2>当前字段原值</h2><div class="wrap"><table><thead><tr><th>来源</th>'
            '<th>部件与位置</th><th>存储内容</th></tr></thead><tbody>' + rows
            + f'</tbody></table></div><p class="muted">显示 {min(len(fields), 16)} / {len(fields)} 条已提取记录。'
            '请对照任务资料核实应填值。</p></section>')


def _file_view(cur, redacted, ordinal):
    cmp = cur.get("comparison") or {}
    old = cmp.get("before_summary", {})
    label = (f"文件 {ordinal}" if redacted else _h(Path(cur["path"]).name))
    heading = "原稿 → 当前文件" if old else "当前文件"
    parts = [f'<article><section class="lead"><div class="tag">文件核验　/　{heading}</div><h1>{label}</h1>']
    if cur["level"] != "ok":
        parts.append("<aside>文件结构未能完整读取，无法确认内容。</aside>")
        if not redacted and cur.get("limit_info"):
            parts.append("<p>" + _h(cur["message"]) + "</p>")
    if old.get("chart_checks") or cur.get("chart_checks"):
        parts.append(_metrics(cur, old))
    parts.append('</section><section class="note"><b>范围</b>　仅检查文件内部证据。未核对外部业务台账，未重算公式或验证放映效果。</section>')
    if cmp.get("status") in ("unverified", "partial"):
        parts.append('<section><aside>原稿对照不完整。不能据此确认全部变更。</aside></section>')
    if cur.get("kind") == "pptx" or old.get("chart_checks") or cur.get("chart_checks"):
        view = _numbers(cur, old) if not redacted else "共享版仅保留汇总计数，原始数值和定位信息已移除。"
        parts.append('<section><h2>图表与内嵌工作簿</h2>' + view + '</section>')
    if not redacted:
        parts.append(_locations(cur))
    if cmp.get("deep"):
        counts = cmp["deep"]["counts"]
        parts.append('<section><b>深层内容</b>　' + '　'.join(f'{title} {counts[k]}' for k,title in
                     (("changed","变更"),("added","新增"),("removed","移除"),("unchanged","保留")))
                     + ("<aside>发现移除项，请核查是否缺失必填内容或关联。</aside>" if counts["removed"] else "") + "</section>")
    parts.append("<section><h2>核验记录</h2>")
    for title, r in (("当前文件",cur),("原稿",old)):
        if not r:
            continue
        parts.append(f"<b>{title}</b>")
        if r.get("level") != "ok":
            parts.append("<p>未能完成检查</p>")
            continue
        parts.append(_review(r, redacted) + _flags(r, redacted))
    if cur.get("members") is not None:
        labels = dict(structure_read="结构已读取", listed_only="仅列出，未核验内容",
                      not_supported="格式不支持", unknown="待核验", failure="读取失败")
        counts = cur["coverage"]
        parts.append(f'<p>压缩包共 {len(cur["members"])} 个文件。</p><p>' +
                     " · ".join(f"{labels[k]} {v}" for k, v in counts.items() if v) + "</p>")
        for idx, child in enumerate(cur["members"], 1):
            sub = child.get("office")
            name = f"成员 {idx}" if redacted else _h(child["path"])
            if sub:
                parts.append("<b>"+name+"</b>" + _review(sub,redacted) + _flags(sub,redacted))
                parts.append(f'<p>配对 {_stats(sub)[0]} 个数值，冲突 {_stats(sub)[1]} 个，未核验 {_stats(sub)[2]} 个。</p>')
                if not redacted and sub.get("chart_checks"):
                    parts.append(_numbers(sub, {}))
                if sub.get("level") != "ok":
                    parts.append("<p>此成员结构未能完整读取。</p>")
                    if not redacted:
                        parts.append("<p>" + _h(sub["message"]) + "</p>")
            elif not redacted:
                detail = child.get("message", "")
                if child["outcome"] == "not_supported" and child["path"].lower().endswith(".zip"):
                    detail = "内层 ZIP 未展开。"
                parts.append(f'<p>{name} · {labels[child["outcome"]]} {_h(detail)}</p>')
    parts.append("</section>")
    if not redacted:
        parts.append('<section><details><summary>文件指纹 · SHA-256</summary>')
        for k,v in (("当前文件",cur.get("sha256")),("原稿",cmp.get("before_sha256"))):
            if v:
                parts.append(f'<p>{k}　<code>{_h(v)}</code></p>')
        parts.append('</details></section>')
    return "".join(parts) + "</article>"


def render_html(results, *, redact=False):
    mode = "共享版 · 仅汇总" if redact else "本机核验 · 含文件数据"
    return ("""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EFR · 文件核验回执</title><style>""" + _STYLE + "</style></head><body><main>"
            + f"<header><b>EFR　/　EVIDENCE-FIRST REPLIES</b><mark>{mode}</mark></header>"
            + "".join(_file_view(r, redact, i) for i, r in enumerate(results, 1))
            + '<footer>Evidence-First Replies　·　离线生成　·　仅对应核验时的文件版本。修改文件后请重新核验。</footer></main></body></html>\n')


def _save_receipt(path, results, redact):
    # New regular file only. Do not create parents, overwrite files or follow symlinks.
    if path.suffix.lower() != ".html" or ".." in path.parts:
        raise ValueError("Supply a new .html path with an existing parent and no parent traversal.")
    data = render_html(results, redact=redact).encode("utf-8")
    parent = os.open(path.anchor or ".", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parent.parts:
            if part == path.anchor:
                continue
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = nxt
        fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
    finally:
        os.close(parent)
    return dict(status="written", redacted=redact, sha256=sha256(data).hexdigest(), bytes=len(data))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path, metavar="FILE",
                        help="One or more .docx, .pptx, .xlsx or .zip files")
    parser.add_argument("--before", metavar="FILE", type=Path, help="Optional baseline for one Office document")
    parser.add_argument("--html", metavar="PATH", type=Path, help="Create a new offline .html file in an existing directory")
    parser.add_argument("--redact", action="store_true", help="Emit aggregate-only HTML. JSON stdout remains private.")
    args = parser.parse_args(argv)
    if args.redact and not args.html:
        parser.error("--redact requires --html")
    if len(args.files) > 32:
        parser.error("Inspect at most 32 requested files per invocation.")
    if args.before is not None and (len(args.files) != 1 or args.files[0].suffix.lower().lstrip(".") not in TYPES):
        parser.error("--before requires exactly one .docx, .pptx or .xlsx file.")
    results = [probe_ooxml(file, before=args.before) for file in args.files]
    payload = dict(schema=2, files=results, limits=SHARED_LIMITS)
    if args.html:
        try:
            if any(args.html.resolve() == p.resolve() for p in [*args.files, args.before] if p):
                raise ValueError("The receipt must not replace an input.")
            payload["receipt"] = _save_receipt(args.html, results, args.redact)
        except (OSError, ValueError, RuntimeError) as exc:
            payload["receipt"] = dict(status="unwritten", error=type(exc).__name__, message=str(exc))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if payload.get("receipt", {}).get("status") == "unwritten":
        return 3
    levels = {row["level"] for row in results}
    return 1 if "failure" in levels else 2 if "unknown" in levels else 0


if __name__ == "__main__":
    raise SystemExit(main())
