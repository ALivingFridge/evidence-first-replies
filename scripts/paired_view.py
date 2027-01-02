"""Terminal and offline HTML views. They never infer outcomes from source rows."""
from html import escape
import json


ISSUES = {
    "blank_id": ("Blank ID", "编号为空"),
    "duplicate": ("Duplicate ID", "编号重复"),
    "blank_identity": ("Missing identity field", "样本属性为空"),
    "missing_outcome": ("Missing outcome", "缺少结果"),
    "invalid_outcome": ("Unknown label", "标签无效"),
    "unexpected": ("Outside roster", "计划外编号"),
    "missing_row": ("Missing row", "缺少记录"),
    "identity_mismatch": ("Sample identity differs", "样本属性不同"),
    "no_pairs": ("No usable pairs", "无有效配对"),
}
SIDES = {"left": ("Left", "左表"), "right": ("Right", "右表"),
         "roster": ("Roster", "计划表"), "pair": ("Pair", "配对")}
STATUS = {"complete": ("Aligned", "配对完整"), "mismatch": ("Claim mismatch", "声明不符"),
          "incomplete": ("Incomplete", "配对不完整")}
VERDICTS = {True: ("Match", "一致"), False: ("Mismatch", "不符"), None: ("Unverified", "待核")}
DEMO = ("Synthetic example · Baseline → Treatment · The second CSV is shuffled.",
        "合成示例 · 基线组 → 处理组 · 第二份表已打乱行序。")


def key_text(key):
    if key is None:
        return "—"
    return json.dumps(key, ensure_ascii=False) if len(key) > 1 else repr(key[0])


def issue_text(row, zh):
    label = ISSUES[row["code"]][zh]
    if row.get("columns"):
        label += " · " + ", ".join(row["columns"])
    return label


def basis(report, zh):
    c = report["coverage"]
    if report["demo"]:
        return ("Checked IDs and sample names against the independent roster.",
                "已对照独立清单核对编号和样本名。")[zh]
    if c["planned"] is None:
        scope = ("No roster. IDs absent from both files cannot be detected.",
                 "未提供计划表，无法发现两侧同时缺失的编号。")[zh]
    else:
        scope = (f"Roster of {c['planned']} IDs · Missing on both sides {c['missing_both']} · Outside roster {c['unexpected']}",
                 f"计划 {c['planned']} 个编号 · 两侧均缺 {c['missing_both']} · 计划外 {c['unexpected']}")[zh]
    attrs = len(report["spec"]["identity"])
    matching = ((f"Checked {attrs} additional sample field(s).", f"另核对 {attrs} 个样本属性。")
                if attrs else ("Matched by ID alone.", "仅按编号匹配。"))[zh]
    return scope + " " + matching


def margins(r, zh):
    c = r["coverage"]
    if not c["paired"]:
        return ("No valid pairs. Check the input issues below.", "没有有效配对，请查看下方问题。")[zh]
    if not r["counts"]:
        return ("Coverage only. No label meanings compared.", "只检查结果是否存在，不比较标签含义。")[zh]
    v, n = r["counts"], c["paired"]
    change = f"{v['delta_pp']:+.2f}" if v["net"] else "0.00"
    if r["demo"]:
        return (f"Tasks passed   {v['left_positive']}/{n} → {v['right_positive']}/{n}",
                f"通过任务数   {v['left_positive']}/{n} → {v['right_positive']}/{n}")[zh]
    return (f"Positive on paired IDs   {v['left_positive']}/{n} → {v['right_positive']}/{n}   ({change} pp)",
            f"可配对样本中的阳性数   {v['left_positive']}/{n} → {v['right_positive']}/{n}   （{change} 个百分点）")[zh]


def plain(report, lang, clean):
    zh = lang == "zh"
    c = report["coverage"]
    if report["demo"]:
        yield DEMO[zh]
    yield STATUS[report["status"]][zh] + "   " + (
        f"Paired {c['paired']}/{c['scope']} · Excluded {c['excluded']}",
        f"有效配对 {c['paired']}/{c['scope']} · 未能配对 {c['excluded']}")[zh]
    yield basis(report, zh)
    for side in ("left", "right"):
        source = report["sources"][side]
        yield SIDES[side][zh] + "   " + (
            f"{source['selected']} rows · {source['unique_ids']} distinct IDs · {source['usable']} usable",
            f"{source['selected']} 行 · {source['unique_ids']} 个不同编号 · {source['usable']} 条可用")[zh]
    yield margins(report, zh)
    v = report["counts"]
    if v and c["paired"]:
        names = {flag: value for value, flag in report["spec"]["labels"].items()}
        if report["demo"]:
            names = {0: ("Fail", "未通过")[zh], 1: ("Pass", "通过")[zh]}
            yield (f"Both passed {v['both_positive']} · Both failed {v['both_negative']} · Changed {v['changed']}",
                   f"两组均通过 {v['both_positive']} · 两组均未通过 {v['both_negative']} · 结果变化 {v['changed']}")[zh]
        else:
            yield (f"Both positive {v['both_positive']} · Both negative {v['both_negative']} · Changed {v['changed']}",
                   f"共同阳性 {v['both_positive']} · 共同阴性 {v['both_negative']} · 结果变化 {v['changed']}")[zh]
        for field, old, new in (("gains", 0, 1), ("losses", 1, 0)):
            rows = [i for i in report["changes"] if i["transition"] == field]
            ids = ", ".join(clean(key_text(r["key"])) for r in rows[:10])
            yield f"{clean(names[old])} → {clean(names[new])}   {v[field]}   {ids}".rstrip()
    if report["issues"]:
        yield ("Issues", "问题")[zh] + "   " + " · ".join(
            ISSUES[k][zh] + " " + str(n) for k, n in report["issue_counts"].items())
        for row in report["issues"][:12]:
            lines = ", ".join(map(str, row["lines"][:10])) or "—"
            yield f"  {SIDES[row['side']][zh]}  {clean(key_text(row['key']))}  {clean(issue_text(row, zh))}  " + (
                f"lines {lines}", f"行号 {lines}")[zh]
    if (len(report["issues"]) > 12 or any(len(r["lines"]) > 10 for r in report["issues"])
            or (v and max(v["gains"], v["losses"]) > 10)):
        yield ("Preview truncated. Use --json for all IDs and line numbers.",
               "终端仅列部分记录，使用 --json 查看全部编号和行号。")[zh]
    for row in report["assertions"]:
        yield (f"{VERDICTS[row['verified']][zh]}   {row['metric']}   " +
               (f"expected {row['expected']} · observed {row['actual']}",
                f"声明 {row['expected']} · 观测 {row['actual']}")[zh])


def table(headers, rows, h):
    columns = "".join(f'<th scope="col">{h(x)}</th>' for x in headers)
    body = "".join("<tr>" + "".join(f"<td>{h(x)}</td>" for x in row) + "</tr>" for row in rows)
    return f'<table class="pairtable"><thead><tr>{columns}</tr></thead><tbody>{body}</tbody></table>'


def html(report, lang, redacted, h):
    zh = lang == "zh"
    def tr(en, cn):
        return cn if zh else en

    c, v = report["coverage"], report["counts"]
    n = c["paired"]
    demo = report["demo"] and not redacted
    left, right = ((tr("Baseline", "基线组"), tr("Treatment", "处理组")) if demo
                   else (SIDES["left"][zh], SIDES["right"][zh]))
    names = {i: str(i) for i in (0, 1)}
    if v and not redacted:
        names = {flag: label for label, flag in report["spec"]["labels"].items()}
    if report["demo"] and not redacted:
        names = {0: tr("Fail", "未通过"), 1: tr("Pass", "通过")}
    title = tr("Paired outcomes", "配对结果") if v else tr("Outcome coverage", "评分覆盖")
    if v and n:
        title = tr(f"{v['changed']} changed out of {n}", f"{n} 对中有 {v['changed']} 对变化")
        if demo:
            title = tr(f"{v['changed']} of {n} tasks changed outcome",
                       f"{n} 个样本中有 {v['changed']} 个结果不同")
    if report["status"] != "complete":
        title = STATUS[report["status"]][zh]
    blocks = ['<div class="experiment"><section class="audit-head"><small>' +
              tr("ID pairing", "按编号配对") + '</small><h1>' + h(title) + '</h1>']
    if report["demo"] and not redacted:
        blocks.append('<p>' + DEMO[zh] + '</p>')
    blocks.append(f'<p class="audit-delta">{h(margins(report, zh))}</p></section>')
    if report["issues"]:
        blocks.append('<p class="note unknown">' + tr(
            "Only unambiguous pairs contribute to the counts. Claims remain unverified.",
            "下方只统计可确认的配对。数据不完整，计数声明仍待核验。") + '</p>')
    blocks.append('<div class="audit-scope"><b>' + tr(f"Paired {n}/{c['scope']}",
                  f"有效配对 {n}/{c['scope']}") + '</b> · ' + h(basis(report, zh)) + '</div>')
    rows = []
    for side, src in report["sources"].items():
        label = {"left": left, "right": right, "roster": SIDES["roster"][zh]}[side]
        rows.append([label, src["rows"], src["selected"], src["unique_ids"], src["usable"]])
    blocks.append(table(tr(["Input", "Rows", "Selected", "Distinct IDs", "Usable"],
                           ["输入", "总行数", "入选", "不同编号", "可用"]), rows, h))
    if v and n:
        caption = tr("Paired outcomes", "配对结果对照")
        blocks.append(f'<section class="transitions"><h2>{caption}</h2>')
        cells = [[names[0], v["both_negative"], v["gains"]],
                 [names[1], v["losses"], v["both_positive"]]]
        blocks.append(table([left + " ↓", right + " · " + names[0], right + " · " + names[1]], cells, h))
        note = tr("Shaded cells show changes. A positive value need not mean a better result.",
                  "底色标出发生变化的样本。阳性含义由实验定义。")
        if demo:
            note = tr(f"{v['losses']} passed only at baseline. {v['gains']} passed only under treatment.",
                      f"有 {v['losses']} 个样本仅在基线组通过，另有 {v['gains']} 个仅在处理组通过。")
        blocks.append('<p>' + note + '</p></section>')
    if report["assertions"]:
        rows = [[x["metric"], x["expected"], x["actual"], VERDICTS[x["verified"]][zh]]
                for x in report["assertions"]]
        blocks.append('<h2>' + tr("Claims", "计数声明") + '</h2>' +
                      table(tr(["Metric", "Expected", "Observed", "Check"], ["指标", "声明", "观测", "核验"]), rows, h))
    if report["issues"]:
        blocks.append('<h2>' + tr("Data issues", "数据问题") + '</h2><p>' + " · ".join(
            ISSUES[k][zh] + " " + str(n) for k, n in report["issue_counts"].items()) + '</p>')
    if not redacted:
        for rows, heading, columns, transform in [
            (report["issues"], tr("Affected IDs", "问题编号"),
             tr(["Side", "ID", "Reason", "Lines"], ["位置", "编号", "原因", "行号"]),
             lambda r: [SIDES[r["side"]][zh], key_text(r["key"]), issue_text(r, zh),
                        ", ".join(map(str, r["lines"][:20])) + (" …" if len(r["lines"]) > 20 else "") or "—"]),
            (report["changes"], tr("Changed IDs", "变化编号"),
             tr(["ID", left, right, "Lines L / R"], ["编号", left, right, "行号 左 / 右"]),
             lambda r: [key_text(r["key"]), names[report["spec"]["labels"][r["left"]]],
                        names[report["spec"]["labels"][r["right"]]], f"{r['left_line']} / {r['right_line']}"]),
        ]:
            if not rows:
                continue
            blocks.append(f'<h2>{heading}</h2>' + table(columns, [transform(r) for r in rows[:200]], h))
            if len(rows) > 200 or any(len(r.get("lines", [])) > 20 for r in rows):
                blocks.append('<p>' + tr("Excerpt. Use --json for the full list.", "仅列部分记录，完整清单见 --json。") + '</p>')
        blocks.append('<details><summary>' + tr("Input files, filters and SHA-256", "输入文件、筛选条件与 SHA-256") +
                      '</summary><pre>' + escape(json.dumps({"sources": report["sources"], "spec": report["spec"]},
                                                       ensure_ascii=False, indent=2)) + '</pre></details>')
    blocks.append("</div>")
    return "".join(blocks)
