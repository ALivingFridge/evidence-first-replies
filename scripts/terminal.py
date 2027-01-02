"""Readable output and shared presentation helpers. No changes to check results."""
from decimal import Decimal, InvalidOperation
import json
import os
import shutil
import sys
import unicodedata

if __package__:
    from . import paired_view, result_view, reading_view
    from .messages import VERSION, status, MEMBER_LABELS, coverage_text, member_reason, probe_reason
else:
    import paired_view
    import result_view
    import reading_view
    from messages import VERSION, status, MEMBER_LABELS, coverage_text, member_reason, probe_reason


def visible(value):
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False)
    if value is None:
        return "—"
    # Treat filenames and spreadsheet cells as data, never terminal instructions.
    return "".join(ch if ch.isprintable() else ascii(ch)[1:-1] for ch in str(value))


def width(s):
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in s)


def pad(s, n, right=False):
    spaces = " " * max(0, n - width(s))
    return spaces + s if right else s + spaces


def chart_point(row):
    """Unpack only the verifier's paired numeric chart rows, never a label gap."""
    pair = row.get("actual")
    if row.get("kind") != "chart" or not isinstance(pair, list) or len(pair) != 2 or "expect" not in row:
        return None
    try:
        part, rest = row["at"].split(" / ", 1)
        label, cell = rest.rsplit(" / ", 1)
        expected = Decimal(row["expect"])
        bad = tuple(Decimal(x) != expected for x in pair)
    except (ValueError, TypeError, InvalidOperation):
        return None
    if any(bad) != (row["status"] == "mismatch"):
        return None
    return {"part": part, "label": label, "cell": cell, "bad": bad}


def difference(point, lang):
    verdicts = {
        (False, False): ("Match", "一致"),
        (False, True): ("Workbook differs", "内嵌表不符"),
        (True, False): ("Chart differs", "图表不符"),
        (True, True): ("Both differ", "两处均不符"),
    }
    return verdicts[point["bad"]][lang == "zh"]


def counts_summary(counts, lang):
    if lang == "zh":
        return f"{counts['match']} 项一致 · {counts['mismatch']} 项不符 · {counts['unknown']} 项待核"
    def plural(n, word):
        return f"{n} {word}" + ("" if n == 1 else "es")
    return " · ".join([plural(counts["match"], "match"), plural(counts["mismatch"], "mismatch"),
                       f"{counts['unknown']} unknown"])


def probe_stats(node):
    return tuple(sum(c[key] for c in node.get("chart_checks", []))
                 for key in ("compared", "mismatches", "unverified"))


def probe_files(report):
    for parent in report["files"]:
        yield parent["path"], parent
        for member in parent.get("members", []):
            if "office" in member:
                yield parent["path"] + "!" + member["path"], member["office"]


def member_lines(node, lang):
    """Show every skipped file, including siblings of a readable Office file."""
    yield "  " + coverage_text(node["coverage"], lang)
    for member in node["members"]:
        if "office" in member:
            continue  # probe_files renders the actual child result below
        label = MEMBER_LABELS[member["outcome"]][lang == "zh"]
        yield f"  {label}  {visible(member['path'])}  {visible(member_reason(member, lang))}"


def render(report, lang, html_path=None):
    zh = lang == "zh"
    def tr(en, cn):
        return cn if zh else en
    wide = max(32, min(shutil.get_terminal_size((88, 24)).columns, 104))
    color = sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"
    def ink(s, kind):
        code = {"title": "1", "match": "32", "mismatch": "1;31", "unknown": "33", "muted": "2"}[kind]
        return f"\033[{code}m{s}\033[0m" if color else s
    def clip(value):
        s = visible(value)
        return s if len(s) < 150 else s[:146] + " …"
    paired = report.get("kind") == "paired"
    results = report.get("kind") in ("diff", "sql")
    demo = not (paired or results) and report.get("demo", {}).get("verified", False)
    heading = "Evidence-First Replies  " + VERSION
    reading = report.get("kind") == "reading"
    if reading:
        heading += tr("   /   READING", "   /   阅读核验")
    if results:
        heading += "   /   " + report["kind"].upper()
    if paired:
        heading += tr("   /   PAIRED", "   /   配对核验")
    if demo:
        heading += tr("   /   DEMO", "   /   演示")
    lines = [ink(heading, "title"), ""]
    if "error" in report:
        lines.append(ink(tr("Unable to verify", "无法核验"), "unknown") + "  " + clip(report["error"]))
        return "\n".join(lines)
    if reading:
        lines.extend(reading_view.plain(report, lang, visible))
    elif results:
        lines.extend(result_view.plain(report, lang, visible))
    elif paired:
        lines.extend(paired_view.plain(report, lang, visible))
    elif "files" in report:
        for filename, node in probe_files(report):
            label = status(node["level"], lang)
            if "coverage" in node and node["level"] == "ok":
                label = tr("Catalog read", "目录已读取")
            lines.append(f"{label}  {visible(filename)}")
            if "coverage" in node:
                lines.extend(member_lines(node, lang))
            elif node["level"] != "ok":
                lines.append("  " + clip(probe_reason(node, lang)))
            if node.get("chart_checks"):
                paired, bad, gaps = probe_stats(node)
                lines.append(tr(f"  Paired: {paired} · Chart/workbook conflicts: {bad} · Unverified: {gaps}",
                                f"  配对 {paired} 个 · 图表与内嵌表冲突 {bad} 个 · 待核 {gaps} 个"))
            if node.get("findings"):
                lines.append(tr("  Findings: ", "  发现项：") + str(len(node["findings"])))
            if node.get("comparison"):
                lines.append(tr("  Comparison: ", "  对照：") + clip(node["comparison"].get("status")))
                if node["comparison"].get("message"):
                    lines.append("  " + clip(probe_reason(node["comparison"], lang)))
        lines.append(tr("Structure only. Use --json for stored evidence and findings.",
                        "只检查文件结构。使用 --json 查看已保存的内容和发现项。"))
    else:
        items = report["items"]
        points = [chart_point(r) for r in items]
        simple = bool(items) and all(points) and len({r["check"] for r in items}) == 1
        if simple:
            lines.append(f"{clip(items[0]['file'])}  /  {clip(items[0]['basis'])}")
            lines.append("")
            head = ["分类", "图表", "内嵌表", "台账", "结论"] if zh else ["Category", "Chart", "Workbook", "Ledger", "Result"]
            rows = [[clip(p["label"]), *map(clip, r["actual"]), clip(r["expect"]), difference(p, lang)]
                    for r, p in zip(items, points)]
            sizes = [max(width(s) for s in col) for col in zip(head, *rows)]
            size = sum(sizes) + 3 * 4
            if size <= wide:
                def row(vals):
                    return "   ".join(pad(v, sizes[i], 0 < i < 4) for i, v in enumerate(vals)).rstrip()
                lines.extend([row(head), ink("─" * size, "muted")])
                for vals, point, r in zip(rows, points, items):
                    vals[-1] = ink(vals[-1], r["status"])
                    lines.append(row(vals))
            else:
                for vals, point, r in zip(rows, points, items):
                    lines.append(ink(f"{vals[0]} · {vals[-1]}", r["status"]))
                    lines.extend(f"  {head[i]}  {vals[i]}" for i in range(1, 4))
            lines.append("")
        else:
            # All discrepancies remain available in JSON and HTML, even on large plans.
            relevant = sorted(items, key=lambda r: r["status"] == "match")
            for row in relevant[:20]:
                lines.append(ink(status(row["status"], lang), row["status"]) +
                             f"  {clip(row['file'])}  {clip(row['at'])}")
                lines.append("  " + clip(row["why"]))
                if "actual" in row or "expect" in row:
                    lines.append(tr("  Observed ", "  实际 ") + clip(row.get("actual")) +
                                 tr("  /  Expected ", "  /  预期 ") + clip(row.get("expect")))
            if len(relevant) > 20:
                lines.append(tr("Showing 20 results. Use --json for all rows.", "仅列 20 项，使用 --json 查看全部。"))
            lines.append("")
        lines.append(ink(counts_summary(report["counts"], lang), "title"))
        if demo:
            if "copy_issue" in report or "html_issue" in report:
                lines.append(tr("Both planted discrepancies were detected.", "已识别两处预设差异。"))
            else:
                lines.append(tr("Demo passed. Both planted discrepancies were detected.",
                                "演示通过，已识别两处预设差异。"))
        if "recheck" in report:
            new = report["recheck"]
            lines.append(ink(tr("Saved copy rechecked", "副本复查通过"), "match") + "  " + clip(new["output"]))
            lines.append(counts_summary(new["counts"], lang))
        if "copy_issue" in report:
            lines.append(ink(tr("Copy not verified", "副本未通过核验"), "unknown") + "  " + clip(report["copy_issue"]))
    error = report.get("html_issue") or report.get("receipt", {}).get("message")
    if error:
        lines.append(tr("Report not saved: ", "报告未保存：") + clip(error))
    elif html_path is not None:
        lines.append(tr("Report saved: ", "已保存报告：") + clip(html_path))
    return "\n".join(lines)
