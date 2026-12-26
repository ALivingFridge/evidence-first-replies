"""Relationship-scoped extraction of stored Office text and values."""

from collections import Counter
from dataclasses import dataclass, field
import json
from decimal import Decimal, InvalidOperation
import re

from archive_guard import ArchiveIssue, CheckedZip, MAX_MEMBER_BYTES
from ooxml_structure import (
    DRAWING, OOXML, PRESENTATION, SPREADSHEET, WORD, _Package,
    _ProbeIssue, _rel_id, _require_root, _spreadsheet_string, _tag, _word_sections,
)

CHART = (
    "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "http://purl.oclc.org/ooxml/drawingml/chart",
)
SHEET = OOXML + "spreadsheetml."
PPT = OOXML + "presentationml."
DOC = OOXML + "wordprocessingml."
MAX_RECORDS = 6000
MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_WORKBOOK_CELLS = 20000
MAX_EMBEDDED_WORKBOOKS = 12
MAX_EMBEDDED_BYTES = 32 * 1024 * 1024
MAX_CHART_RANGE = 4096

TEMPLATE_PATTERNS = {
    "double_braces": re.compile(r"\{\{[^{}\r\n]{1,96}\}\}"),
    "double_angles": re.compile(r"<<[^<>\r\n]{1,96}>>"),
    "bracket_tbd": re.compile(r"\[TBD\]", re.IGNORECASE),
    "todo": re.compile(r"(?<![A-Za-z0-9_])TODO(?![A-Za-z0-9_])", re.IGNORECASE),
}
CELL = re.compile(r"\$?([A-Z]{1,3})\$?([1-9][0-9]{0,6})", re.ASCII | re.IGNORECASE)
A1_RANGE = re.compile(
    r"(?:'((?:[^']|'')+)'|([^'!]+))!"
    r"(\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6})(?::(\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6}))?"
)
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", re.ASCII)
QUOTED_FORMULA_TEXT = re.compile(r'"(?:[^"]|"")*"|' + r"'(?:[^']|'')*'")
LAYOUT_PLACEHOLDER_TYPES = {"sldNum", "sldImg", "dt", "hdr", "ftr"}


@dataclass
class Evidence:
    body: list = field(default_factory=list)
    deep: list = field(default_factory=list)
    findings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)
    numeric_pairs: list = field(default_factory=list)
    chart_checks: list = field(default_factory=list)
    omitted: dict = field(default_factory=lambda: dict(body=0, deep=0, findings=0, unverified=0))
    used_bytes: int = 0

    def add(self, group, track, part, location, text, *, scan=True, **metadata):
        if not text:
            return
        rows = getattr(self, group)
        size = sum(len(value.encode("utf-8")) for value in (text, part, location))
        size += len(json.dumps(metadata, ensure_ascii=False).encode("utf-8"))
        if len(rows) >= MAX_RECORDS or self.used_bytes + size > MAX_TEXT_BYTES:
            self.omitted[group] += 1
            return
        row = dict(track=track, part=part, location=location, text=text, **metadata)
        rows.append(row)
        self.used_bytes += size
        if scan:
            for name, pattern in TEMPLATE_PATTERNS.items():
                for match in pattern.finditer(text):
                    identity = {k: row[k] for k in ("track", "part", "location")}
                    if "text_index" in row:
                        identity["text_index"] = row["text_index"]
                    self.finding("suspected_template_text", "review", **identity,
                                 pattern=name, token=match.group(), observed_offset=match.start())

    def finding(self, kind, severity, **details):
        if len(self.findings) >= 240:
            self.omitted["findings"] += 1
            return
        self.findings.append(dict(kind=kind, severity=severity, **details))

    def cannot_verify(self, code, part, location, reason):
        if len(self.unverified) >= 240:
            self.omitted["unverified"] += 1
            return
        self.unverified.append(dict(code=code, part=part, location=location, reason=reason))


def _walk(root, exclude=()):
    pending = [root]
    while pending:
        node = pending.pop()
        if node.tag not in exclude:
            yield node
            pending.extend(reversed(node))


def _flow_text(element, ns, *, word=False, deleted=False):
    separators = {_tag(ns, "br"): "\n", _tag(ns, "tab"): "\t", _tag(ns, "cr"): "\n"}
    sources = {_tag(ns, "t")}
    boundaries = {_tag(ns, "p")}
    if word:
        boundaries.update({_tag(ns, "txbxContent"), _tag(ns, "moveFrom")})
        if deleted:
            sources.add(_tag(ns, "delText"))
        else:
            boundaries.add(_tag(ns, "del"))
    pieces = []
    for child in element:
        for node in _walk(child, boundaries):
            if node.tag in sources:
                pieces.append(node.text or "")
            elif node.tag in separators:
                pieces.append(separators[node.tag])
    return "".join(pieces)


def _numbered_paragraphs(root, ns, exclude=()):
    paragraphs = (node for node in _walk(root, exclude) if node.tag == _tag(ns, "p"))
    return enumerate(paragraphs, start=1)


def _word_region(evidence, root, ns, part, track, *, prefix="", owner=None, **metadata):
    body = track == "body"
    exclusions = {_tag(ns, k) for k in ("txbxContent", "del", "moveFrom")}
    tags = dict() if owner is None else {"owner_part": owner}
    for i, p in _numbered_paragraphs(root, ns, exclusions):
        instructions = " ".join([el.text or "" for el in p.iter(_tag(ns, "instrText"))] + [
            el.get(_tag(ns, "instr"), "") for el in p.iter(_tag(ns, "fldSimple"))
        ])
        has_page_field = bool(re.search(r"\b(?:PAGE|NUMPAGES|SECTIONPAGES)\b", instructions, re.I))
        evidence.add("body" if body else "deep", track, part, f"{prefix}paragraph[{i}]",
                     _flow_text(p, ns, word=True), text_index=i,
                     **({"contains_page_field": True} if has_page_field else {}),
                     **tags, **metadata)
    live_boxes = (box for box in _walk(root, {_tag(ns, "del"), _tag(ns, "moveFrom")})
                  if box.tag == _tag(ns, "txbxContent"))
    for box_index, box in enumerate(live_boxes, 1):
        paragraphs = (p for child in box for _, p in _numbered_paragraphs(child, ns, exclusions))
        for i, p in enumerate(paragraphs, 1):
            evidence.add("deep", "textboxes", part, f"{prefix}textbox[{box_index}]/paragraph[{i}]",
                         _flow_text(p, ns, word=True), text_index=i, **tags, **metadata)
    for revision_kind in ("ins", "del"):
        for r, revision in enumerate(root.iter(_tag(ns, revision_kind)), 1):
            paragraphs = (p for child in revision for _, p in _numbered_paragraphs(child, ns, exclusions))
            places = list(enumerate(paragraphs, 1))
            if not places:
                places = [(1, revision)]
            for i, paragraph in places:
                evidence.add("deep", "word_revisions", part, f"{prefix}{revision_kind}[{r}]/text[{i}]",
                             _flow_text(paragraph, ns, word=True, deleted=revision_kind == "del"),
                             scan=revision_kind == "del", revision=revision_kind,
                             revision_id=revision.get(_tag(ns, "id")), **tags, **metadata)


def _linked_parts(package, source, kind, media_type, evidence):
    for relationship in package.relations(source, optional=True).values():
        if relationship.is_type(kind):
            if relationship.mode == "External":
                evidence.cannot_verify("external_part_not_read", source, kind, "External reference")
                continue
            yield package.linked_part(source, relationship, kind, media_type)
        elif kind == "comments" and relationship.kind.rsplit("/", 1)[-1].lower() in {
            "comments", "comment", "threadedcomment", "threadedcomments",
        }:
            evidence.cannot_verify("unsupported_comment_format", source, "comments", relationship.kind)


def collect_word(package, evidence):
    part, document, ns = package.main("docx")
    body = document.find(_tag(ns, "body"))
    _word_region(evidence, body, ns, part, "body")
    relations = package.relations(part, optional=True)
    active = {}
    locations = {}
    for number, section in enumerate(_word_sections(body, ns), start=1):
        explicit = {}
        for kind in ("header", "footer"):
            for ref in section.findall(_tag(ns, kind + "Reference")):
                variant = ref.get(_tag(ns, "type"), "default")
                related = package.linked_part(part, relations.get(_rel_id(ref)), kind, DOC + kind + "+xml")
                explicit[kind, variant] = related
        active.update(explicit)
        for (kind, variant), related in active.items():
            locations.setdefault((kind, related), []).append(dict(
                section=number, variant=variant,
                reference="explicit" if (kind, variant) in explicit else "inherited",
            ))
    for (kind, related), references in locations.items():
        root = package.xml(related)
        namespace = _require_root(root, WORD, "hdr" if kind == "header" else "ftr", related)
        _word_region(evidence, root, namespace, related, kind + "s", owner=part, sections=references)
    for kind in ("footnotes", "endnotes", "comments"):
        for related in _linked_parts(package, part, kind, DOC + kind + "+xml", evidence):
            root = package.xml(related)
            namespace = _require_root(root, WORD, kind, related)
            for i, item in enumerate(root.findall(_tag(namespace, kind[:-1])), 1):
                if item.get(_tag(namespace, "type"), "normal") != "normal":
                    continue
                identifier = item.get(_tag(namespace, "id"))
                _word_region(evidence, item, namespace, related, kind, prefix=f"{kind[:-1]}[{i}]/",
                             owner=part, item_id=identifier)


def _draw_region(evidence, root, part, track, *, owner=None, prefix=""):
    ignored = set()
    if track == "notes":
        for pns in PRESENTATION:
            for shape in root.iter(_tag(pns, "sp")):
                ph = shape.find("/".join(_tag(pns, tag) for tag in ("nvSpPr", "nvPr", "ph")))
                if ph is not None and ph.get("type") in LAYOUT_PLACEHOLDER_TYPES:
                    ignored.add(shape)
    paragraphs = [(p, ns) for ns in DRAWING for p in root.iter(_tag(ns, "p"))]
    neutral = {
        p for node in ignored for ns in DRAWING for p in node.iter(_tag(ns, "p"))
    }
    for i, (p, ns) in enumerate(paragraphs, 1):
        actual_track = "notes_layout" if p in neutral else track
        context = {"owner_part": owner} if owner is not None else {}
        evidence.add("body" if track == "slides" else "deep", actual_track, part,
                     f"{prefix}paragraph[{i}]", _flow_text(p, ns), text_index=i,
                     scan=p not in neutral, **context)


def _collect_ppt_comments(package, slide, evidence):
    for related in _linked_parts(package, slide, "comments", PPT + "comments+xml", evidence):
        root = package.xml(related)
        ns = _require_root(root, PRESENTATION, "cmLst", related)
        for i, item in enumerate(root.findall(_tag(ns, "cm")), 1):
            evidence.add("deep", "comments", related, f"comment[{i}]",
                         item.findtext(_tag(ns, "text"), default=""),
                         owner_part=slide, item_id=item.get("idx"))


def _workbook_sheets(package, evidence, *, outer_part=None):
    part, workbook, ns = package.main("xlsx")
    uri = f"{outer_part}!/" if outer_part else ""
    relationships = package.relations(part)
    shared = [rel for rel in relationships.values() if rel.is_type("sharedStrings")]
    if len(shared) > 1:
        raise _ProbeIssue("ooxml-structure", "Multiple shared string parts")
    strings = []
    if shared:
        name = package.linked_part(part, shared[0], "sharedStrings", SHEET + "sharedStrings+xml")
        root = package.xml(name)
        strings_ns = _require_root(root, SPREADSHEET, "sst", name)
        strings = [_spreadsheet_string(row, strings_ns) for row in root.findall(_tag(strings_ns, "si"))]
    sheets = {}
    scanned_cells = 0
    for item in workbook.findall(f"{_tag(ns, 'sheets')}/{_tag(ns, 'sheet')}"):
        relationship = relationships.get(_rel_id(item))
        if relationship is None or not relationship.is_type("worksheet"):
            continue  # Standard non-grid sheet types are covered by the structural reader.
        name = item.get("name")
        related = package.linked_part(part, relationship, "worksheet", SHEET + "worksheet+xml")
        display = uri + related
        sheet_state = item.get("state", "visible")
        if not name or name.casefold() in sheets:
            raise _ProbeIssue("ooxml-structure", "Missing or ambiguous worksheet name")
        grid = {}
        sheets[name.casefold()] = grid
        hidden = sheet_state in {"hidden", "veryHidden"}
        if hidden:
            evidence.add("deep", "hidden_sheets", display, "sheet", name, scan=False, sheet_state=sheet_state)
        root = package.xml(related)
        sn = _require_root(root, SPREADSHEET, "worksheet", related)
        rows = root.find(_tag(sn, "sheetData"))
        if rows is not None:
            for cell in rows.iter(_tag(sn, "c")):
                address = (cell.get("r") or "").upper()
                if scanned_cells >= MAX_WORKBOOK_CELLS:
                    evidence.cannot_verify("workbook_cell_budget", display, name, "Remaining sheet cells not read")
                    break
                if not CELL.fullmatch(address):
                    evidence.cannot_verify("missing_cell_address", display, name, "Cell has no supported A1 address")
                    continue
                if address in grid:
                    raise _ProbeIssue("ooxml-structure", f"Duplicate cell {name}!{address}")
                scanned_cells += 1
                kind = cell.get("t", "n")
                value = cell.findtext(_tag(sn, "v"))
                formula = cell.find(_tag(sn, "f"))
                if kind == "inlineStr":
                    value = _spreadsheet_string(cell.find(_tag(sn, "is")), sn)
                elif kind == "s":
                    if value is None or not re.fullmatch(r"[0-9]{1,9}", value) or int(value) >= len(strings):
                        raise _ProbeIssue("ooxml-shared-string", f"Invalid shared string index in {display}")
                    value = strings[int(value)]
                grid[address] = (kind, value, formula is not None)
                context = dict(sheet=name, address=address, sheet_state=sheet_state, cell_type=kind)
                if formula is not None:
                    context["formula"] = formula.text or ""
                location = f"{name}!{address}"
                if outer_part or hidden:
                    track = "embedded_workbook" if outer_part else "hidden_cells"
                    if value is not None:
                        evidence.add("deep", track, display, location, value, **context)
                    elif formula is not None:
                        evidence.add("deep", track, display, location, formula.text or "", **context)
                elif value is not None:
                    evidence.add("body", "cells", display, location, value, **context)
                if kind == "e" and value is not None:
                    evidence.add("deep", "worksheet_errors", display, location, value, scan=False, **context)
                    evidence.finding("stored_worksheet_error", "error", part=display, location=location,
                                     value=value, **context)
                unquoted = QUOTED_FORMULA_TEXT.sub("", formula.text or "") if formula is not None else ""
                if "#REF!" in unquoted.upper() and not (kind == "e" and value == "#REF!"):
                    evidence.finding("broken_formula_reference", "review", part=display, location=location, **context)
        if outer_part is None:
            for comment_part in _linked_parts(package, related, "comments", SHEET + "comments+xml", evidence):
                comment_root = package.xml(comment_part)
                cn = _require_root(comment_root, SPREADSHEET, "comments", comment_part)
                for comment in comment_root.findall(f"{_tag(cn, 'commentList')}/{_tag(cn, 'comment')}"):
                    address = comment.get("ref", "?")
                    value = _spreadsheet_string(comment.find(_tag(cn, "text")), cn)
                    evidence.add("deep", "comments", comment_part, f"{name}!{address}", value, sheet=name)
    return sheets


def _a1_cell(value):
    match = CELL.fullmatch(value)
    if match is None:
        return None
    letters, row = match.groups()
    column = 0
    for letter in letters.upper():
        column = column * 26 + ord(letter) - ord("A") + 1
    if column > 16384 or int(row) > 1048576:
        return None
    return column, int(row)


def _cell_address(column, row):
    letters = []
    while column:
        column, remainder = divmod(column - 1, 26)
        letters.append(chr(ord("A") + remainder))
    return f"{''.join(reversed(letters))}{row}"


def _source_vector(formula):
    match = A1_RANGE.fullmatch(formula.strip().removeprefix("="))
    if match is None:
        return None
    quoted, plain, first, last = match.groups()
    sheet = quoted.replace("''", "'") if quoted is not None else plain
    if any(ch in sheet for ch in "[]:/\\") or (quoted is None and not re.fullmatch(r"[\w.]+", sheet)):
        return None
    start, end = _a1_cell(first), _a1_cell(last or first)
    if start is None or end is None:
        return None
    x, y = start
    dx, dy = end[0] - x, end[1] - y
    if min(dx, dy) < 0 or (dx and dy) or dx + dy + 1 > MAX_CHART_RANGE:
        return None
    return sheet, [
        _cell_address(x + (i if dx else 0), y + (i if dy else 0))
        for i in range(dx + dy + 1)
    ]


def _number(value):
    if value is None or len(value) > 128 or not NUMBER.fullmatch(value.strip()):
        return None
    try:
        result = Decimal(value)
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def _checked_chart_values(evidence, part, location, formula, declared, points, workbook, book_part, context):
    vector = _source_vector(formula)
    if workbook is None or vector is None:
        evidence.cannot_verify("chart_source_not_mapped", part, location,
                               "No internal workbook or supported one-dimensional A1 range")
        return 0, 0, len(vector[1]) if vector is not None else max(len(points), 1)
    sheet, addresses = vector
    cells = workbook.get(sheet.casefold())
    if cells is None or declared != len(addresses) or not points or len(set(i for i, _ in points)) != len(points) or any(
        idx is None or idx >= len(addresses) for idx, _ in points
    ):
        evidence.cannot_verify("chart_index_not_mapped", part, location,
                               "Sheet, point count or cache indices cannot be unambiguously paired")
        return 0, 0, len(addresses)
    compared = differences = 0
    for index, cached in points:
        address = addresses[index]
        kind, value, formula_cell = cells.get(address, (None, None, False))
        a, b = _number(cached), _number(value)
        if kind != "n" or formula_cell or a is None or b is None:
            continue
        compared += 1
        # Carry only points paired by the validator. Do not zip rows by storage order.
        if len(evidence.numeric_pairs) < 240 and len(formula) < 512:
            evidence.numeric_pairs.append(dict(part=part, location=location, point_index=index,
                formula=formula, workbook_part=book_part, sheet=sheet, cell=address,
                cached_value=cached, workbook_value=value, equal=a == b, **context))
        if a != b:
            differences += 1
            evidence.finding("chart_cache_workbook_mismatch", "error", part=part, location=location,
                             formula=formula, point_index=index, workbook_part=book_part,
                             sheet=sheet, cell=address, cached_value=cached, workbook_value=value)
    skipped = len(addresses) - compared
    if skipped:
        evidence.cannot_verify("chart_points_unverified", part, location,
                               f"{skipped} missing, non-numeric, uncached or formula-dependent position(s)")
    return compared, differences, skipped


def _integer(value):
    if value is not None and re.fullmatch(r"[0-9]{1,7}", value):
        return int(value)
    return None


def _chart_values(evidence, root, ns, part, owner, workbook, book_part):
    paired = differences = unverified = 0
    chart_root = root.find(_tag(ns, "chart"))
    if chart_root is None:
        return
    for i, title in enumerate(chart_root.iter(_tag(ns, "title")), 1):
        _draw_region(evidence, title, part, "chart_titles", owner=owner, prefix=f"title[{i}]/")
        for j, value in enumerate(title.iter(_tag(ns, "v")), 1):
            evidence.add("deep", "chart_titles", part, f"title[{i}]/cache[{j}]", value.text or "",
                         owner_part=owner)
    for number, series in enumerate(chart_root.iter(_tag(ns, "ser")), 1):
        series_id = series.find(_tag(ns, "idx"))
        label = series_id.get("val") if series_id is not None else None
        for role in ("tx", "cat", "val", "xVal", "yVal", "bubbleSize"):
            item = series.find(_tag(ns, role))
            if item is None:
                continue
            context = dict(owner_part=owner, series=number, series_id=label, role=role)
            location = f"series[{number}]/{role}"
            for ref_type in ("numRef", "strRef", "numLit", "strLit", "multiLvlStrRef"):
                ref = item.find(_tag(ns, ref_type))
                if ref is None:
                    continue
                formula = ref.findtext(_tag(ns, "f"), default="")
                location = f"series[{number}]/{role}/{ref_type}"
                if ref_type == "multiLvlStrRef":
                    for i, value in enumerate(ref.iter(_tag(ns, "v")), 1):
                        evidence.add("deep", "chart_caches", part, f"{location}/value[{i}]",
                                     value.text or "", formula=formula, **context)
                    continue
                cache_type = "numCache" if ref_type == "numRef" else "strCache"
                cache = ref.find(_tag(ns, cache_type)) if ref_type.endswith("Ref") else ref
                if cache is None:
                    if ref_type == "numRef":
                        unverified += 1
                        evidence.cannot_verify("chart_no_numeric_cache", part, location, "Numeric cache is absent")
                    continue
                points = [(_integer(pt.get("idx")), pt.findtext(_tag(ns, "v"), default=""))
                          for pt in cache.findall(_tag(ns, "pt"))]
                occurrences = Counter(index for index, _ in points)
                for ordinal, (index, value) in enumerate(points, 1):
                    anchor = f"index[{index}]" if index is not None and occurrences[index] == 1 else f"point[{ordinal}]"
                    evidence.add("deep", "chart_caches", part, f"{location}/{anchor}", value,
                                 point_index=index, formula=formula, **context)
                count = cache.find(_tag(ns, "ptCount"))
                declared = _integer(count.get("val")) if count is not None else None
                if ref_type == "numRef":
                    a, b, c = _checked_chart_values(evidence, part, location, formula, declared,
                                                     points, workbook, book_part, context)
                    paired += a
                    differences += b
                    unverified += c
            direct = item.findtext(_tag(ns, "v"), default="")
            evidence.add("deep", "chart_caches", part, f"series[{number}]/{role}/value", direct, **context)
    evidence.chart_checks.append(dict(part=part, owner_part=owner, workbook_part=book_part, compared=paired,
                                      mismatches=differences, unverified=unverified))


def _chart_workbook(package, part, chart, ns, evidence, books):
    targets = chart.findall(_tag(ns, "externalData"))
    if len(targets) != 1:
        return None, None
    try:
        relation = package.relations(part).get(_rel_id(targets[0]))
        workbook = package.linked_part(part, relation, "package", SHEET + "sheet")
        if workbook not in books:
            size = package.archive.members[workbook].file_size
            if len(books) >= MAX_EMBEDDED_WORKBOOKS or sum(info[0] for info in books.values()) + size > MAX_EMBEDDED_BYTES:
                evidence.cannot_verify("embedded_workbook_budget", part, "externalData", "Embedded workbook inspection limit")
                return workbook, None
            with CheckedZip(package.archive.read(workbook, limit=MAX_MEMBER_BYTES), nested=True) as archive:
                books[workbook] = (size, _workbook_sheets(_Package(archive), evidence, outer_part=workbook))
        return workbook, books[workbook][1]
    except (ArchiveIssue, _ProbeIssue) as issue:
        evidence.cannot_verify("embedded_workbook_unverified", part, "externalData", f"{issue.code}: {issue.message}")
        return None, None


def collect_presentation(package, tracks, evidence):
    notes = {row["slide_order"]: row["part"] for row in tracks["notes"]}
    charts_seen = set()
    workbooks = {}
    for row in tracks["slides"]:
        slide, order = row["part"], row["order"]
        root = package.xml(slide)
        _draw_region(evidence, root, slide, "slides")
        note = notes.get(order)
        if note is not None:
            _draw_region(evidence, package.xml(note), note, "notes", owner=slide)
        _collect_ppt_comments(package, slide, evidence)
        relations = package.relations(slide, optional=True)
        if any(rel.kind.rsplit("/", 1)[-1] == "chartEx" for rel in relations.values()):
            evidence.cannot_verify("unsupported_chart_format", slide, "chartEx", "Extended chart XML is outside coverage")
        for namespace in CHART:
            for chart_ref in root.iter(_tag(namespace, "chart")):
                part = package.linked_part(slide, relations.get(_rel_id(chart_ref)), "chart", OOXML + "drawingml.chart+xml")
                if part in charts_seen:
                    continue
                charts_seen.add(part)
                chart = package.xml(part)
                ns = _require_root(chart, CHART, "chartSpace", part)
                book_part, data = _chart_workbook(package, part, chart, ns, evidence, workbooks)
                _chart_values(evidence, chart, ns, part, slide, data, book_part)


def collect_evidence(package, kind, tracks):
    evidence = Evidence()
    if kind == "docx":
        collect_word(package, evidence)
    elif kind == "pptx":
        collect_presentation(package, tracks, evidence)
    else:
        _workbook_sheets(package, evidence)
    return evidence
