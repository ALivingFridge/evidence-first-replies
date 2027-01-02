"""Human-facing reading receipts. Counts-only HTML never calls the detailed renderer."""
from pathlib import Path

STATUS = {
    "covered": ("Returned", "已返回"), "gap": ("Gap", "有缺口"),
    "unknown": ("Unknown", "无法确认"), "conflict": ("Mismatch", "引文不符"),
    "mixed": ("Check image", "需核图"),
}
LABEL = {
    "excerpt": ("Returned excerpt", "返回片段"), "trace_only": ("Trace match only", "只在工具返回中命中"),
    "text": ("Text", "正文"), "image": ("Image bytes", "图像字节"), "figures": ("Figures", "图像"),
    "quote": ("Quote", "引文"), "fragment": ("Partial text", "部分正文"),
    "unmapped": ("Unmapped", "未绑定"), "search": ("Search", "检索"), "fetch": ("Fetch", "取得文件"),
    "extract": ("Extraction", "提取"), "render": ("Render", "渲染"),
    "supports": ("Support", "支持"), "contradicts": ("Contradiction", "反驳"), "context": ("Context", "背景"),
    "unassessed": ("Unassessed", "待判断"), "unverified": ("Unverified", "未核实"),
    "record_correction": ("Record a correction with a new claim.", "后续已补齐，请另记更正。"),
    "verify_anchor": ("Check the wording and source position.", "复核原话和位置。"),
    "bind_source": ("Check the version or supply a text layer.", "核对原件版本或补充文字层。"),
    "inspect_figures": ("Check the actual images and their scope.", "逐张复核图像和实际范围。"),
    "request_ranges": ("Retrieve the missing text and recheck.", "补取缺失范围后再核对。"),
    "statement_candidate": ("Message", "助手消息"), "note_candidate": ("Request", "工具请求"),
    "qualified_or_planned": ("Qualified or planned", "有限定或在计划中"),
    "page": ("p.", "页"), "line": ("l.", "行"), "bound": ("Bound", "已绑定"),
    "wrong_version": ("Different version", "版本不符"), "unavailable": ("Unavailable", "原件不可用"),
    "unbound": ("Unbound", "未绑定原版"), "crop": ("crop", "局部"), "figure": ("figure", "图"),
    "no_observed_return": ("No mapped text", "未找到已绑定正文"),
    "no_text_layer": ("No text layer", "缺文字层"), "image_not_returned": ("Missing image", "未返回指定图片"),
    "quote_not_here": ("Not at this location", "指定位置未找到"), "only_later": ("Only later", "仅在之后出现"),
    "source_only": ("Source only", "只在原件中找到"), "exact_anchor": ("Exact anchor", "引文已定位"),
    "text_returned": ("Text returned", "原文已返回"), "image_bytes": ("Image returned", "图片已返回"),
    "visual_review_needed": ("Check this page visually", "需核对同页图片"),
    "incomplete_text": ("Incomplete return", "正文返回不完整")
}


def _tr(lang):
    def tr(en, zh):
        return zh if lang == "zh" else en
    return tr


def _name(k, tr):
    return tr(*STATUS.get(k, LABEL.get(k, (k, k))))


def _ranges(values):
    return ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in values)


def _progress(snapshot, tr):
    result = _name(snapshot["status"], tr)
    if "count" in snapshot:
        result += f'  {snapshot["count"]}/{snapshot["required"]}'
    if snapshot.get("scope"):
        result += tr(" · scoped to ", " · 仅核对 ") + _ranges(snapshot["scope"])
        result += tr(" of ", "，原件共 ") + str(snapshot["source_total"])
    if snapshot.get("missing"):
        result += tr(" · missing ", " · 缺 ") + _ranges(snapshot["missing"])
    if snapshot.get("missing_images"):
        result += tr(" · missing ", " · 缺 ") + ", ".join(snapshot["missing_images"])
    if snapshot.get("also_found"):
        result += tr(" · found at ", " · 其他位置 ") + _ranges(snapshot["also_found"])
    if snapshot["status"] in ("unknown", "conflict"):
        result += " · " + _name(snapshot["reason"], tr)
    return result


def plain(report, lang, visible):
    tr = _tr(lang)
    out = []
    if report["mode"] == "scan":
        out.append(tr("Candidate mentions only. Check the surrounding wording.", "仅列可能的声明，请回看原句。"))
        out.extend(f'#{r["at"]}  {visible(r["word"])}  {_name(r["classification"], tr)}'
                   for r in report["rows"][:80])
        out.append(tr("Mentions ", "命中词次 ") + str(report["count"]))
        if report["count"] > 80:
            out.append(tr("Use --json for the full list.", "用 --json 查看全部。"))
    else:
        if report.get("demo"):
            out.append(tr("Synthetic demo. The expected gaps and sign error were detected.",
                          "合成演示。检测到了预设的缺口和正负号错误。"))
        out.append(tr("Only evidence returned before each claim counts.", "仅计入每次声明之前返回的材料。"))
        for c in report["claims"][:80]:
            text = f'#{c["at"]}  {c["id"]}  {c["doc"]}  {_name(c["type"], tr)}  {_progress(c["before"], tr)}'
            if c["before"] != c["after"]:
                text += tr(" → later ", " → 后续 ") + _progress(c["after"], tr)
            if c.get("anchor"):
                text += "  " + c["anchor"]
            out.append(text)
            if c.get("next"):
                out.append("   " + _name(c["next"], tr))
        if len(report["claims"]) > 80:
            out.append(tr("Showing 80 claims. Use --json for all.", "显示前 80 条，用 --json 查看全部。"))
        out.append(tr("Returns do not establish comprehension or semantic support.",
                      "记录只反映材料返回情况，理解和语义支持需另行判断。"))
    if "ledger" in report:
        out.append(tr("Private ledger saved and checked.", "私有台账已保存并回读。")
                   if report["ledger"]["status"] == "written"
                   else tr("Private ledger could not be saved.", "私有台账未能保存。"))
    return out


def _refs(keys, h, prefix=""):
    return " ".join(f'<a class="ref" href="#{prefix}{h(k)}">{h(k)}</a>' for k in keys) or "—"


def _detail(report, tr, h):
    links = {link["claim"]: link for link in report["links"]}
    out = ['<nav><a href="#claims">' + tr("Claims", "声明") + '</a><a href="#evidence">'
           + tr("Evidence", "证据") + '</a><a href="#sources">' + tr("Sources", "原件") + '</a></nav>']
    out.append('<h2 id="claims">' + tr("At the time of the claim", "声明发出时") + '</h2>')
    for c in report["claims"]:
        state = c["status"]
        before, after = c["before"], c["after"]
        out.append(f'<article id="c-{h(c["id"])}"><header><span><b>{h(c["id"])}</b> · '
                   + _name(c["type"], tr) + f' · #{c["at"]} · ' + _refs([c["doc"]], h, "d-")
                   + ' · ' + (tr("tool request", "写入请求") if c["origin"] == "call" else tr("message", "助手消息"))
                   + f'</span><strong class="{state}">{_name(state,tr)}</strong></header>')
        out.append(f'<blockquote>{h(c["statement"])}</blockquote>')
        if c.get("tags"):
            out.append('<small>' + h(" · ".join(c["tags"])) + '</small>')
        out.append('<p>' + h(_progress(before, tr)) + '</p>')
        for unit, fragment in before.get("fragments", {}).items():
            a, b = fragment["missing"]
            out.append('<p>' + tr(f"Unit {unit}, characters {a}–{b} unaccounted for in this return.",
                                  f"第 {unit} 单元的这次文本返回缺少第 {a}–{b} 个字符。") + '</p>')
        if c.get("anchor"):
            obj = report["anchors"][c["anchor"]]
            link = links[c["id"]]
            if obj["unit"] is None:
                pos = " / ".join(f'#{m["record"]} · ' + _ranges(m["spans"]) for m in obj["trace_matches"]) or '—'
            else:
                pos = _name(obj["unit_kind"], tr) + ' ' + str(obj["unit"])
                pos += ' · ' + (_ranges(obj["spans"]) or "—")
            out.append(f'<div class="anchor"><code>{h(c["anchor"])}</code> · {pos}'
                       + '<p>“' + h(obj["quote"]) + '”</p>' + h(c["proposition"]) + ' · '
                       + tr("Reviewer label ", "人工关系 ") + _name(link["declared_relation"], tr)
                       + (' · ' + _name("unverified", tr) if link["relation"] == "unverified" else "")
                       + '</div>')
        out.append('<p class="edges">' + tr("Earlier records ", "此前记录 ") + _refs(c["evidence"], h) + '</p>')
        if c["later"]:
            out.append('<p class="edges">' + tr("Later records ", "之后记录 ") + _refs(c["later"], h) + '</p>')
        if c["same_call_returns"]:
            out.append('<p class="gap">' + tr("Images returned by the same request after the note was written ",
                                              "含登记文字的同一次请求返回的图像 ") + _refs(c["same_call_returns"], h) + '</p>')
        if before != after:
            out.append('<p>' + tr("At cutoff · ", "截至记录末尾 · ") + h(_progress(after, tr)) + '</p>')
        if c.get("next"):
            out.append('<p><b>' + _name(c["next"], tr) + '</b></p>')
        out.append('</article>')
    out.append('<h2 id="evidence">' + tr("Evidence index", "证据索引") + '</h2>')
    for e in report["evidence"]:
        pos = ""
        if "ranges" in e:
            pos = _name(e["unit_kind"], tr) + ' ' + _ranges(e["ranges"])
        elif "page" in e:
            pos = f'{_name("page", tr)} {e["page"]} · {_name(e["area"], tr)}'
        elif "unit" in e:
            pos = str(e["unit"])
        out.append(f'<section id="{h(e["id"])}"><b>{h(e["id"])}</b> · ' + _refs([e["doc"]], h, "d-")
                   + ' · ' + _name(e["kind"], tr) + ' ' + pos + ' ' + h(e.get("asset", ""))
                   + f'<p>#{e["call_at"]} → #{e["at"]} · {h(e["origin"])} · {h(e["timestamp"])}</p>'
                   + '<small>' + h(' · '.join(e["tags"])) + '</small>'
                   + '<p>' + tr("Before ", "早于 ") + _refs(e.get("evidence_for", []), h, "c-")
                   + ' &nbsp; ' + tr("After ", "晚于 ") + _refs(e.get("later_for", []), h, "c-") + '</p>'
                   + '<details><summary>SHA-256</summary><code>' + h(e["record_sha256"])
                   + ('<br>' + h(e["image_sha256"]) if e.get("image_sha256") else '') + '</code></details></section>')
    out.append('<h2 id="sources">' + tr("Source versions", "原件版本") + '</h2>')
    for key, doc in report["documents"].items():
        scope = _ranges(doc.get("scope", []))
        out.append(f'<section id="d-{h(key)}"><b>{h(key)}</b> · ' + _name(doc["state"], tr)
                   + ' · ' + h(doc["format"]) + ' ' + scope + ' ' + h(doc["locator"])
                   + '<p><code>' + h(doc["sha256"]) + '</code></p></section>')
    t = report["trace"]
    out.append('<section>' + tr("Trace through row ", "记录截止行 ") + str(t["through"])
               + f'<p><code>{h(t["sha256"])}</code></p>'
               + tr("Unpaired outputs ", "未配对返回 ") + str(t["unpaired_returns"]) + ' · '
               + tr("Compactions ", "上下文压缩 ") + str(t["compactions"]) + '</section>')
    return "".join(out)


def html(report, lang, redacted, h, version):
    tr = _tr(lang)
    css = Path(__file__).with_name("reading.css").read_text(encoding="utf-8")
    title = tr("Reading record", "阅读核验记录")
    mode = (tr("Counts only", "仅汇总") if redacted else
            tr("Synthetic example", "合成示例") if report.get("demo") else tr("Local review", "本地复核"))
    summary = "".join(f'<div><b>{report["counts"].get(k,0)}</b>{_name(k,tr)}</div>' for k in STATUS)
    body = "" if redacted else _detail(report, tr, h)
    lead = tr("Counts refer to individual checks. A returned passage cannot establish comprehension. "
              "Support and contradiction are reviewer labels. Later evidence stays separate.",
              "按核验项计数，同一篇可以有多项。材料返回不证明理解。支持和反驳由人标注，补读单独记录。")
    return f"""<!doctype html><html lang="{lang}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>{title}</title><style>{css}</style>
<main id="top"><aside>Evidence-First Replies · v{version} &nbsp; / &nbsp; {mode}</aside>
<h1>{title}</h1><p>{lead}</p><div class="summary">{summary}</div>{body}
<footer><a href="#top">{tr("Back to top","返回开头")} ↑</a></footer></main></html>"""
