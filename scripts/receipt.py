"""Offline EFR receipts, with a separate aggregate-only rendering path."""
from pathlib import Path
from html import escape
import json
import os

if __package__:
    from . import paired_view, result_view, reading_view
    from .messages import VERSION, status, MEMBER_LABELS, coverage_text, member_reason, probe_reason
    from .terminal import visible, chart_point, difference, probe_stats, probe_files
else:
    import paired_view
    import result_view
    import reading_view
    from messages import VERSION, status, MEMBER_LABELS, coverage_text, member_reason, probe_reason
    from terminal import visible, chart_point, difference, probe_stats, probe_files


def write_new(path, raw):
    if path.suffix.lower() != ".html" or ".." in path.parts:
        raise ValueError("Choose a fresh .html file in an existing directory without '..'.")
    parent = os.open(path.anchor or ".", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parent.parts:
            if part == path.anchor:
                continue
            next_dir = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = next_dir
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
        with os.fdopen(os.open(path.name, flags, 0o600, dir_fd=parent), "wb") as f:
            f.write(raw)
    finally:
        os.close(parent)


def h(value):
    return escape(visible(value), quote=True)


def _graphic():
    return ('<svg viewBox="0 0 38 34" width="38" height="34" aria-hidden="true">'
            '<path d="M1 3h23v28H1z M7 10h10M7 16h8M7 22h10" fill="none" '
            'stroke="currentColor" stroke-width="2.3"/>'
            '<path d="M15 16l7 7L36 6" fill="none" stroke="var(--red)" stroke-width="3.8"/></svg>')


def _error_circle():
    return ('<svg aria-hidden="true" class="circle" viewBox="0 0 65 37" preserveAspectRatio="none">'
            '<path d="M51 5C37-1 8 3 4 17c-5 16 23 20 41 16C60 30 69 16 56 9 45 3 34 4 25 6" '
            'fill="none" stroke="currentColor" stroke-width="1.8" vector-effect="non-scaling-stroke"/></svg>')


class Receipt:
    def __init__(self, lang):
        self.lang = lang
        self.zh = lang == "zh"

    def t(self, en, cn):
        return cn if self.zh else en

    def numbers(self, counts):
        labels = [self.t("Matched", "一致"), self.t("Mismatched", "不符"), self.t("Unverified", "待核")]
        return '<dl class="totals">' + "".join(
            f'<div class="{k}"><dt>{label}</dt><dd>{counts[k]}</dd></div>'
            for k, label in zip(("match", "mismatch", "unknown"), labels)
        ) + "</dl>"

    def overview(self, title, subtitle, counts):
        return ('<div class="overview"><div><h1>' + h(title) + '</h1><p>' + h(subtitle) +
                '</p></div>' + self.numbers(counts) + '</div>')

    def checked(self, report, redacted):
        c = report["counts"]
        n = c["mismatch"]
        if n:
            title = self.t("1 discrepancy" if n == 1 else f"{n} discrepancies", f"发现 {n} 项差异")
        elif c["unknown"]:
            title = self.t("Review incomplete", "仍有项目待核")
        else:
            title = self.t("All checks match", "核验结果一致")
        if report.get("demo", {}).get("verified") and not redacted:
            subtitle = self.t("Two of three categories contain errors. The three incorrect values are circled.",
                              "3 个分类中有 2 个与台账不符，红圈标出了 3 个错误数值。")
        elif redacted:
            subtitle = self.t("Summary only. File names, values and hashes are omitted.",
                              "仅显示汇总数量，已省略文件名、数值和指纹。")
        else:
            subtitle = self.t("Results for the original files, limited to the requested checks.",
                              "以下是原文件的结果，范围限于指定检查项。")
        out = [self.overview(title, subtitle, c)]
        if "recheck" in report:
            r = report["recheck"]
            desc = self.t("Saved copy verified", "另存副本已复查")
            detail = self.t("All {} checks passed.", "{} 项全部通过。").format(r["counts"]["match"])
            out.append('<section class="note success"><b>' + desc + '</b> ' + detail +
                       ('' if redacted else '<code>' + h(r["output"]) + '</code>') + '</section>')
        elif "copy_issue" in report:
            out.append('<section class="note warn"><b>' + self.t("Copy not verified", "副本未通过核验") +
                       '</b> ' + ("" if redacted else h(report["copy_issue"])) + '</section>')
        if redacted:
            return "".join(out)
        groups = {}
        for row in report["items"]:
            groups.setdefault(row["check"], []).append(row)
        for group in groups.values():
            points = [chart_point(r) for r in group]
            if all(points):
                out.append(self.chart(group, points))
            else:
                out.append(self.other(group))
        hashes = {**report.get("files_sha256", {})}
        if report.get("plan_sha256"):
            hashes[self.t("Check plan", "核验清单") + " · SHA-256"] = report["plan_sha256"]
        if "recheck" in report:
            hashes[self.t("Saved copy", "另存副本") + " · " + report["recheck"]["output"]] = report["recheck"]["sha256"]
        out.append(self.fingerprints(hashes))
        return "".join(out)

    def identity(self, row):
        caption = self.t("Checked file", "核验文件")
        basis = self.t("Source", "核对依据")
        return ('<div class="pair"><div><small>' + caption + '</small><code>' + h(row["file"]) +
                '</code></div><div><small>' + basis + '</small><code>' + h(row["basis"]) +
                '</code></div></div>')

    def verdict(self, key, text):
        token = {"match": "✓", "mismatch": "×", "unknown": "?", "failure": "×", "ok": "✓"}[key]
        return f'<span class="verdict {key}"><i aria-hidden="true">{token}</i>{h(text)}</span>'

    def chart(self, rows, points):
        first = rows[0]
        names = (["分类", "图表", "内嵌表", "台账", "结论"] if self.zh else
                 ["Category", "Chart", "Workbook", "Ledger", "Finding"])
        title = first.get("name") or self.t("Chart comparison", "图表核对")
        head = "".join('<th scope="col">' + name + '</th>' for name in names)
        body = []
        for row, point in zip(rows, points):
            label = '<th scope="row">' + h(point["label"]) + '<code>' + h(point["cell"]) + '</code></th>'
            nums = []
            for obs, bad in zip(row["actual"], point["bad"]):
                marked = ('<span class="marked">' + _error_circle() + h(obs) + '</span>') if bad else h(obs)
                nums.append(f'<td class="num">{marked}</td>')
            verdict = self.verdict(row["status"], difference(point, self.lang))
            body.append('<tr>' + label + "".join(nums) + '<td class="num source">' +
                        h(row["expect"]) + '</td><td class="finding">' + verdict + '</td></tr>')
        return ('<section class="group">' + self.identity(first) +
                '<table class="chart"><caption class="sr">' + h(title) + '</caption><thead><tr>' + head +
                '</tr></thead><tbody>' + "".join(body) + '</tbody></table>' +
                '<p class="legend"><span class="key" aria-hidden="true">' + _error_circle() + '</span>' +
                self.t("Circled values differ from the ledger. Chart values come from the saved cache.",
                       "圈出的数字与台账不一致。图表数值取自文件保存的缓存。") +
                '</p><details><summary>' + self.t("Chart location", "图表位置") +
                '</summary><code>' + h(points[0]["part"]) + '</code></details></section>')

    def other(self, rows):
        first = rows[0]
        out = ['<section class="group">' + self.identity(first)]
        if first.get("name"):
            out.append('<h2>' + h(first["name"]) + '</h2>')
        for row in rows:
            desc = self.verdict(row["status"], status(row["status"], self.lang))
            out.append('<section class="detail"><div>' + desc + '</div><div><code>' + h(row["at"]) +
                       '</code><p>' + h(row["why"]) + '</p></div>')
            if "actual" in row or "expect" in row:
                obs = (self.t("Chart / workbook", "图表 / 内嵌表") if chart_point(row)
                       else self.t("Observed", "实际值"))
                out.append('<div><small>' + obs + '</small><code>' + h(row.get("actual")) +
                           '</code></div><div><small>' + self.t("Expected", "预期值") +
                           '</small><code>' + h(row.get("expect")) + '</code></div>')
            out.append('</section>')
        return "".join(out) + '</section>'

    def fingerprints(self, hashes):
        if not hashes:
            return ""
        rows = "".join('<dt>' + h(k) + '</dt><dd><code>' + h(v) + '</code></dd>' for k, v in hashes.items())
        return ('<details class="hashes"><summary>' + self.t("File fingerprints", "文件指纹") +
                ' · SHA-256</summary><dl>' + rows + '</dl></details>')

    def probe_values(self, current, prior):
        """Align stored chart points by identity. This comparison has no CSV."""
        fields = ("part", "owner_part", "workbook_part", "series", "series_id",
                  "location", "formula", "sheet", "cell", "point_index")
        def index(data):
            return {tuple(p.get(k) for k in fields): p for p in data.get("numeric_pairs", [])}
        before, now = index(prior), index(current)
        labels = {}
        for point in current.get("deep_extracts", []):
            if point.get("track") == "chart_caches" and point.get("role") == "cat":
                key = point["part"], point["series"], point.get("point_index")
                labels[key] = point["text"] if key not in labels else None
        keys = list(dict.fromkeys([*before, *now]))
        if not keys:
            return ""
        keys.sort(key=lambda k: all(p is None or p["equal"] for p in (before.get(k), now.get(k))))

        def point_value(point):
            if not point:
                return "—"
            text = h(point["cached_value"]) + " / " + h(point["workbook_value"])
            return text if point["equal"] else '<strong class="mismatch">' + text + '</strong>'

        head = [self.t("Category / cell", "分类 / 单元格")]
        if prior:
            head.append(self.t("Before", "原稿"))
        head.extend([self.t("Current", "当前"), self.t("Internal check", "内部对照")])
        tr = ["<tr>" + "".join("<th>" + n + "</th>" for n in head) + "</tr>"]
        for key in keys[:120]:
            old, new = before.get(key), now.get(key)
            point = new or old
            label = (labels.get((point["part"], point["series"], point["point_index"])) if new else None)
            if not new:
                kind, message = "unknown", self.t("No current pair", "当前未配对")
            elif not new["equal"]:
                kind, message = "mismatch", self.t("Conflict", "数值冲突")
            elif prior and not old:
                kind, message = "unknown", self.t("No earlier pair", "原稿未配对")
            elif old and not old["equal"]:
                kind, message = "match", self.t("Now consistent", "冲突转为一致")
            else:
                kind, message = "match", self.t("Consistent", "内部一致")
            where = h(point["sheet"]) + "!" + h(point["cell"])
            if label is not None:
                where = h(label) + "<br>" + where
            cells = [where]
            if prior:
                cells.append(point_value(old))
            cells.extend([point_value(new), self.verdict(kind, message)])
            tr.append("<tr>" + "".join("<td>" + c + "</td>" for c in cells) + "</tr>")
        caption = self.t("Chart cache / embedded workbook", "图表缓存 / 内嵌工作簿")
        omissions = sum(d.get("numeric_pairs_omitted", 0) for d in (prior, current))
        if len(keys) > 120 or omissions:
            caption += self.t(f" · Showing {len(tr)-1} of {len(keys)} locations. {omissions} records omitted.",
                              f" · 展示 {len(tr)-1}/{len(keys)} 个位置，另有 {omissions} 条记录未收录。")
        return ('<div class="wide"><table class="pairs"><caption>' + caption + '</caption>' +
                "".join(tr) + '</table></div>')

    def probe_notes(self, node):
        recorded = node.get("deep_track_counts", {})
        tracks = {"comments": self.t("Comments", "批注"), "word_revisions": self.t("Revisions", "修订"),
                  "notes": self.t("Speaker notes", "演讲者备注")}
        counts = [f"{v} {recorded[k]}" for k, v in tracks.items() if recorded.get(k)]
        out = []
        if counts:
            out.append('<p class="note warn"><b>' + self.t("Check before sharing", "分享前请检查") +
                       '</b> ' + " · ".join(counts) + '</p>')
        if node.get("unverified") or node.get("findings") or node.get("findings_omitted"):
            n = len(node.get("findings", []))
            g = len(node.get("unverified", []))
            missing = sum(node.get("omitted_records", {}).values())
            out.append("<p>" + self.t(f"Findings: {n} · Unverified: {g} · Omitted records: {missing}",
                                     f"发现项 {n} 个 · 待核 {g} 个 · 未收录记录 {missing} 条") + "</p>")
        return "".join(out)

    def archive(self, node):
        counts = node["coverage"]
        summary = f'<p class="rollup">{h(coverage_text(counts, self.lang))}</p>'
        if not node["members"]:
            return summary
        columns = self.t(("File", "Inspection", "Scope"), ("压缩包内文件", "检查状态", "说明"))
        header = "".join(f'<th scope="col">{title}</th>' for title in columns)
        rows = []
        for member in node["members"]:
            key = member["outcome"]
            label = MEMBER_LABELS[key][self.zh]
            reason = member_reason(member, self.lang)
            if key == "structure_read" and member["office"].get("chart_checks"):
                count, conflicts, unresolved = probe_stats(member["office"])
                reason = self.t(f"Chart values paired: {count} · Conflicts: {conflicts} · Unverified: {unresolved}",
                                f"图表配对 {count} 个 · 冲突 {conflicts} 个 · 待核 {unresolved} 个")
            rows.append(f'<tr><th scope="row"><code>{h(member["path"])}</code></th>'
                        f'<td class="{key}">{label}</td><td>{h(reason)}</td></tr>')
        return (summary + '<table class="members"><thead><tr>' + header +
                '</tr></thead><tbody>' + "".join(rows) + '</tbody></table>')

    def structural(self, report, redacted):
        files = report["files"]
        c = {s: sum(row["level"] == s for row in files) for s in ("ok", "failure", "unknown")}
        headings = [self.t("Read", "已读取"), self.t("Failed", "失败"), self.t("Unverified", "待核")]
        metrics = "".join(f'<div class="{s}"><dt>{label}</dt><dd>{c[s]}</dd></div>'
                          for label, s in zip(headings, c))
        title = self.t("Structure review", "文件结构检查")
        sub = self.t("Readability alone cannot establish that the numbers are correct.",
                     "文件可以读取，仍需对照台账确认数值。")
        archives = [f["coverage"] for f in files if "coverage" in f]
        if archives:
            title = self.t("Archive review", "交付包检查") if len(archives) == len(files) else title
            scope = self.t("Input files", "输入文件")
            metrics = f'<div class="scope-name"><dt>{scope}</dt><dd>{len(files)}</dd></div>' + metrics
            sub = self.t("Totals count input files. ZIP contents are listed separately. "
                         "A directory listing does not verify file contents.",
                         "输入文件和 ZIP 内的文件分别统计。“仅列出”表示尚未核验文件内容。")
            if redacted:
                sub = self.t("Input files and ZIP members are counted separately.",
                             "输入文件与 ZIP 内文件分别统计。")
        first = (f'<div class="overview"><div><h1>{title}</h1><p>{sub}</p></div>'
                 f'<dl class="totals">{metrics}</dl></div>')
        if redacted:
            if archives:
                counts = {k: sum(row[k] for row in archives) for k in MEMBER_LABELS}
                first += ('<section class="group probe"><h2>' +
                          self.t("ZIP contents", "压缩包内文件") + '</h2><p>' +
                          coverage_text(counts, self.lang) + '</p></section>')
            return first
        sections, hashes = [first], {}
        for label, node in probe_files(report):
            state = node["level"]
            count, conflicts, unknown = probe_stats(node)
            if node.get("sha256"):
                hashes[label] = node["sha256"]
            label_text = status(state, self.lang)
            if "coverage" in node and state == "ok":
                label_text = self.t("Catalog read", "目录已读取")
            info = self.verdict(state, label_text)
            rows = ['<section class="group probe"><h2>' + info + ' ' + h(label) + '</h2>',
                    self.archive(node) if "coverage" in node else
                    '<p>' + h(probe_reason(node, self.lang)) + '</p>']
            if node.get("chart_checks"):
                rows.append('<p>' + self.t(
                    f"Paired values: {count} · Chart/workbook conflicts: {conflicts} · Unverified: {unknown}",
                    f"配对数值 {count} 个 · 图表与内嵌表冲突 {conflicts} 个 · 待核 {unknown} 个") + '</p>')
            compare = node.get("comparison") or {}
            prior = compare.get("before_summary") or {}
            if compare:
                rows.append('<p>' + self.t("Baseline comparison: ", "原稿对照：") +
                            h(compare.get("status")) + '</p>')
                if compare.get("message"):
                    rows.append('<p>' + h(probe_reason(compare, self.lang)) + '</p>')
                for part, region in (("body", self.t("Body", "正文")),
                                     ("deep", self.t("Other content", "其他内容"))):
                    counts = compare.get(part, {}).get("counts")
                    if counts:
                        labels = self.t(["added", "removed", "changed", "unchanged"], ["新增", "删除", "更改", "未变"])
                        values = [str(counts[key]) + " " + s for s, key in zip(labels, ("added", "removed", "changed", "unchanged"))]
                        rows.append("<p>" + region + " · " + " / ".join(values) + "</p>")
                if compare.get("before_sha256"):
                    hashes[self.t("Before · ", "原稿 · ") + label] = compare["before_sha256"]
            rows.extend([self.probe_notes(node), self.probe_values(node, prior)])
            # Child Office records have their own section. Keep the parent list compact.
            detail = dict(node)
            if "members" in detail:
                detail["members"] = [{k: v for k, v in m.items() if k != "office"} for m in detail["members"]]
            raw = json.dumps(detail, ensure_ascii=False, indent=2)
            rows.append('<details><summary>' + self.t("Evidence and findings", "存储内容与发现项") +
                        '</summary><pre>' + escape(raw) + '</pre></details></section>')
            sections.extend(rows)
        return "".join(sections) + self.fingerprints(hashes)


def render(report, lang, redacted=False):
    if report.get("kind") == "reading":
        return reading_view.html(report, lang, redacted, h, VERSION)
    t = Receipt(lang)
    is_probe = "files" in report
    paired = report.get("kind") == "paired"
    results = report.get("kind") in ("diff", "sql")
    if results:
        body = result_view.html(report, lang, redacted, h)
    elif paired:
        body = paired_view.html(report, lang, redacted, h)
    else:
        body = t.structural(report, redacted) if is_probe else t.checked(report, redacted)
    title = t.t("Paired results", "配对实验核验报告") if paired else t.t("Verification report", "文件核验报告")
    mode = (t.t("Counts only", "仅汇总") if redacted else
            t.t("Sample report", "演示报告") if report.get("demo") else
            t.t("Private report", "本地报告"))
    scope = (t.t("Only the supplied checks were verified. Other inputs may behave differently.",
                 "结论只适用于本次输入和核验规则，其他输入仍可能产生不同结果。") if results else
             t.t("Observed pairs only. No regrading or causal inference.",
                 "仅核对已记录的配对结果，未重新评分或推断因果。") if paired else
             t.t("Findings apply to stored content. This inspection does not render a document.",
                 "检查范围为已存储的内容，不包括版式渲染。") if is_probe else h(report["scope"]))
    css = Path(__file__).with_name("receipt.css").read_text(encoding="utf-8")
    if paired or results:
        css += "\n" + Path(__file__).with_name("paired.css").read_text(encoding="utf-8")
    if results:
        title = t.t("SQL checks", "SQL 核验") if report["kind"] == "sql" else t.t("Table differences", "表格差异")
        css += "\n" + Path(__file__).with_name("results.css").read_text(encoding="utf-8")
    locale = "zh-CN" if lang == "zh" else "en"
    return f'''<!doctype html>
<html lang="{locale}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Evidence-First Replies</title>
<style>{css}</style></head><body><main>
<header><div class="brand">{_graphic()}<strong>Evidence-First Replies</strong></div>
<div class="mode">{mode}</div></header>{body}
<footer><span>{scope}</span><code>EFR {VERSION}</code></footer>
</main></body></html>
'''
