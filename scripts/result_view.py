"""Render the same structured verdicts in the terminal and offline receipts."""
from __future__ import annotations

import json

STATUS = {
    "unknown": ("Unverified", "待核验"),
    "match": ("Match", "相符"),
    "mismatch": ("Mismatch", "不符"),
    "verified": ("Verified in memory", "已复查，未写文件"),
    "saved": ("New copy verified", "新副本已复查"),
    "blocked": ("Repair withheld", "未采用修复"),
    "unchanged": ("No change needed", "原查询通过，无需改动"),
    "unwritten_or_unverified": ("Copy not verified", "未能确认副本"),
}
WHY = {
    "budget": ("Search limit reached. No repair selected.", "已达搜索上限，未选择修复。"),
    "no_solution": ("No supported edit passed the tests.", "尝试的改动均未通过全部测试。"),
    "candidate_failed": ("The supplied alternative failed a test.", "提供的候选查询没有通过全部测试。"),
    "candidate_not_evaluated": ("No failing test. Use --query to check this alternative independently.",
                                "原查询在测试组未出现差异。可用 --query 单独核验另一份查询。"),
    "ambiguous": ("Several equally small changes passed. Add a distinguishing test.",
                  "多种同样小的修改均通过了测试。请补充能区分它们的样例。"),
    "unknown": ("Original query could not be fully checked.", "原查询未能完整核验。"),
    "no_test_failure": ("No failing search case. Holdouts do not guide selection.",
                        "没有可用于选方案的失败样例。保留样例不参与选择。"),
    "no_holdout": ("Add a separate holdout before repair.", "请提供独立的保留样例再复查。"),
    "holdout_failed": ("The selected change failed a holdout. Search stopped.",
                        "候选未通过保留样例，停止搜索。"),
    "unstable": ("The candidate failed when rerun.", "候选重新执行时未通过。"),
    "no_control": ("Add a case the original already passes.", "请加入原查询已通过的对照样例。"),
}
RULE = {
    "date_field": ("Date column", "日期字段"),
    "preserve_case": ("Preserve letter case", "保留大小写"),
    "require_join_match": ("Require a matching row", "仅保留连接成功的行"),
    "include_or_exclude_boundary": ("Boundary comparison", "比较边界"),
}


def short(value, n=160):
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text if len(text) <= n else text[:n-1] + "…"


def label(status, zh):
    return STATUS.get(status, (status, status))[zh]


def why(value, zh):
    return WHY.get(value, (value, value))[zh]


def delta(r, zh):
    if r["reason"] == "columns":
        return ("Columns differ.", "列定义不一致。")[zh]
    if r["reason"] == "ordered":
        return (f"Position differences {r['position_mismatches']}",
                f"按位置比较，{r['position_mismatches']} 处不同")[zh]
    labels = [("missing", "Missing", "缺少"), ("extra", "Extra", "多出"),
              ("changed", "Changed", "值有变化"), ("moved_only", "Moved only", "仅位置变化")]
    return " · ".join(f"{cn if zh else en} {r[k]}" for k, en, cn in labels if r[k]) or (
        "All keyed rows agree.", "按键核对的内容全部相符。")[zh]


def table(headers, rows, h):
    head = "".join(f'<th scope="col">{h(x)}</th>' for x in headers)
    body = []
    for row in rows:
        cells = []
        for caption, value in zip(headers, row):
            cells.append(f'<td data-field="{h(caption)}">{h(value)}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    return ('<table class="pairtable"><thead><tr>' + head + '</tr></thead><tbody>' +
            "".join(body) + '</tbody></table>')


def example(ex, zh):
    key = short(ex.get("key", ex.get("position", "")))
    pos = f"{ex.get('expected_row', '–')} / {ex.get('actual_row', '–')}"
    if ex["kind"] == "cell":
        return [key, short(ex["field"]), short(json.dumps(ex["expected"], ensure_ascii=False)),
                short(json.dumps(ex["actual"], ensure_ascii=False)), pos]
    def side(k):
        if k not in ex:
            return "—"
        return short(ex[k]) + (" …" if ex.get("truncated") else "")
    return [key, {"missing": ("Missing", "缺少"), "extra": ("Extra", "多出"),
                  "moved": ("Moved", "位置变化")}[ex["kind"]][zh], side("expected"), side("actual"), pos]


def plain(r, lang, clean):
    zh = lang == "zh"

    def tr(en, cn):
        return cn if zh else en

    yield tr("Original", "原始结果") + "   " + label(r["status"], zh)
    if r["kind"] == "diff":
        comp = r["comparison"]
        yield tr("Expected and actual rows", "参考与实际行数") + f"   {comp['expected_rows']} / {comp['actual_rows']}"
        yield delta(comp, zh)
        if comp["reason"] == "by_key":
            yield tr("Order checked", "检查行序") if comp["policy"]["ordered"] else tr("Order ignored", "忽略行序")
        if comp["reason"] == "columns":
            yield clean(short(comp["expected_columns"])) + " / " + clean(short(comp["actual_columns"]))
        examples = comp["examples"]
    else:
        yield f"{r['engine']} {r['engine_version']}   " + tr(
            f"{r['tests']} tests · {r['holdouts']} holdouts",
            f"{r['tests']} 个测试 · {r['holdouts']} 个保留样例")
        for item in r["checks"]:
            tag = tr("test", "测试") if item["phase"] == "test" else tr("holdout", "保留")
            detail = delta(item["comparison"], zh) if item["status"] == "mismatch" else item.get("error", "")
            yield f"  {tag}  {clean(item['name'])}  {label(item['status'], zh)}  {clean(detail)}".rstrip()
        examples = []
        if r["witness"]:
            yield tr("Failing example", "失败样例") + "   " + clean(r["witness"]["case"])
            examples = r["witness"]["examples"]
    if examples:
        yield tr("Key · field · expected · actual · rows E/A", "键 · 列 · 参考 · 实际 · 行号 参考/实际")
        for row in examples[:6]:
            yield "  " + " · ".join(map(clean, example(row, zh)))
    repair = r.get("repair")
    if not repair:
        return
    yield ""
    yield label(repair["status"], zh)
    if "reason" in repair and repair["status"] != "unchanged":
        yield clean(why(repair["reason"], zh))
    if repair.get("regressions"):
        yield tr("Regressions", "原本通过但回归失败") + "   " + clean(", ".join(repair["regressions"]))
    for item in repair.get("selected", {}).get("edits", []):
        yield f"  {RULE[item['rule']][zh]}   {clean(short(item['old']))} → {clean(short(item['new']))}"
    if "counts" in repair:
        yield tr("Passed on recheck", "复查通过") + f"   {repair['counts']['match']}/{len(repair['checks'])}"
    if "edited_cells" in repair:
        yield tr("Cells restored", "已恢复单元格") + "   " + str(repair["edited_cells"])
    if "output" in repair:
        yield tr("Saved", "另存为") + "   " + clean(repair["output"])
    elif repair["status"] == "verified" and "sql" in repair:
        yield tr("Proposed SQL", "候选 SQL") + "\n" + "\n".join(clean(line) for line in repair["sql"].splitlines())


def html(r, lang, redact, h):
    zh = lang == "zh"

    def tr(en, cn):
        return cn if zh else en

    def title(s):
        return "<h2>" + h(s) + "</h2>"

    def pre(s):
        return "<pre>" + "\n".join(h(line) for line in s.split("\n")) + "</pre>"

    sql = r["kind"] == "sql"
    repair = r.get("repair", {})
    headline = label(repair.get("status", r["status"]), zh)
    if sql and repair.get("status") == "verified":
        headline = tr("The candidate passed", "候选通过复查")
    if "edited_cells" in repair:
        headline = tr("New CSV verified", "新 CSV 已复查")
    parts = ['<div class="experiment reconciliation"><section class="audit-head"><small>' +
             tr("SQL verification" if sql else "Table comparison", "SQL 核验" if sql else "表格核对") +
             "</small><h1>" + h(headline) + "</h1>"]
    if sql:
        c = r["counts"]
        n = len(r["checks"])
        text = tr(f"Original passed {c['match']}/{n} checks", f"原查询通过 {c['match']}/{n} 项检查")
        if repair.get("counts"):
            total = len(repair["checks"])
            text += tr(f" · Candidate {repair['counts']['match']}/{total}", f" · 候选通过 {repair['counts']['match']}/{total} 项")
        parts.append('<p class="audit-delta">'+h(text)+'</p></section>')
        parts.append("<p>" + h(tr(f"{r['tests']} tests · {r['holdouts']} holdouts",
                                   f"{r['tests']} 个测试 · {r['holdouts']} 个保留样例")) + "</p>")
        if repair.get("status") == "verified":
            parts.append("<p>" + tr("Tested in memory. No SQL file was written.",
                                     "仅在内存中复查，没有另存 SQL 文件。") + "</p>")
        if not redact:
            comparisons = {x["name"]: x for x in repair.get("checks", [])}
            rows = []
            for x in r["checks"]:
                kind = tr("Test", "测试") if x["phase"] == "test" else tr("Holdout", "保留")
                v = delta(x["comparison"], zh) if x["status"] == "mismatch" else x.get("error", "—")
                after = comparisons.get(x["name"])
                rows.append([x["name"], kind, label(x["status"], zh),
                             label(after["status"], zh) if after else "—", v])
            parts.append('<div class="checks-grid">' +
                         table(tr(["Case", "Phase", "Original", "Candidate", "Original finding"],
                                  ["样例", "阶段", "原始", "候选", "原始差异"]), rows, h) + '</div>')
            w = r.get("witness")
            if w:
                parts.append(title(tr("Failing example", "失败样例") + " · " + w["case"]))
                if "tables" in w:
                    for name, records in w["tables"].items():
                        parts.append("<p>" + tr("Input", "输入表") + " · " + h(name) + "</p>")
                        fields = list(w["schema"][name])
                        if len(fields) <= 6 and records:
                            cells = [[short(json.dumps(cell, ensure_ascii=False)) for cell in record]
                                     for record in records]
                            parts.append(table(fields, cells, h))
                        else:
                            parts.append(pre(json.dumps(records, ensure_ascii=False)))
            examples = w["examples"] if w else []
        else:
            rows = [[tr("Original", "原查询"), c["match"], c["mismatch"], c["unknown"]]]
            if repair.get("counts"):
                c = repair["counts"]
                rows.append([tr("Candidate", "候选"), c["match"], c["mismatch"], c["unknown"]])
            parts.append(table(tr(["Run", "Pass", "Fail", "Unknown"], ["结果", "通过", "不符", "待核验"]), rows, h))
    else:
        comp = r["comparison"]
        parts.append('<p class="audit-delta">'+h(delta(comp, zh))+'</p></section>')
        parts.append("<p>" + tr("Expected / actual", "参考 / 实际") +
                     f"　{comp['expected_rows']} / {comp['actual_rows']}" + "</p>")
        if "position_mismatches" in comp:
            parts.append("<p>" + tr(f"Position differences {comp['position_mismatches']}",
                                     f"按行号比较有 {comp['position_mismatches']} 处不同") + " · " +
                         (tr("Order checked", "检查行序") if comp["policy"]["ordered"]
                          else tr("Order ignored", "忽略行序")) + "</p>")
        if not redact and comp["reason"] == "columns":
            parts.append(pre(json.dumps([comp["expected_columns"], comp["actual_columns"]], ensure_ascii=False)))
        examples = comp["examples"]

    if not redact and examples:
        rows = [example(i, zh) for i in examples]
        parts.append(table(tr(["Key", "Field", "Expected", "Actual", "Row E / A"],
                              ["键", "列", "参考", "实际", "行号 参考/实际"]), rows, h))
        parts.append("<p>" + tr("Examples only. Row 1 is the first data record.", "仅展示部分证据。行号从首条数据开始。") + "</p>")
    if "reason" in repair and repair["status"] != "unchanged":
        parts.append('<p class="note unknown">' +
                     h(tr("Repair withheld.", "未确认修复。") if redact else why(repair["reason"], zh)) + "</p>")
    if "edited_cells" in repair:
        parts.append(title(tr("Cell restoration", "单元格恢复")) + "<p>" +
                     tr(f"{repair['edited_cells']} cells restored and checked in the new file.",
                        f"新文件中已恢复并核对 {repair['edited_cells']} 个单元格。") + "</p>")
    if not redact and sql and "selected" in repair:
        edits = repair["selected"]["edits"]
        if edits:
            parts.append(title(tr("Selected edits", "选中的修改")))
            parts.append(table(tr(["Line", "Rule", "Before", "After"], ["行号", "规则", "修改前", "修改后"]),
                               [[v["line"], RULE[v["rule"]][zh], v["old"], v["new"]] for v in edits], h))
        if "sql" in repair:
            parts.append(pre(repair["sql"]))
    if not redact and sql and repair.get("attempts"):
        body = [[", ".join(RULE[e["rule"]][zh] for e in choice["edits"]) or tr("Supplied SQL", "外部候选"),
                 ", ".join(choice["failed"]) or tr("Passed tests", "测试组通过")]
                for choice in repair["attempts"]]
        parts.append("<details><summary>" + tr("Attempts on test cases only", "展开候选筛选记录（不含保留样例）") +
                     "</summary>" + table(tr(["Edit", "Failed cases"], ["修改", "未通过的样例"]), body, h) + "</details>")
    if not redact:
        if "output" in repair:
            parts.append("<p>" + tr("New file", "新文件") + "　" + h(repair["output"]) + "</p>")
        parts.append("<details><summary>" + tr("Evidence and input fingerprints", "核验记录和输入摘要") +
                     "</summary>" + pre(json.dumps(r, ensure_ascii=False, indent=2)) + "</details>")
    return "".join(parts) + "</div>"
