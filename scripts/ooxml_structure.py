"""Read structural OOXML evidence without loading external data or rendering pages."""

from __future__ import annotations

from dataclasses import dataclass
import re
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

from archive_guard import ArchiveIssue, CheckedZip


PACKAGE_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
OFFICE_REL = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "http://purl.oclc.org/ooxml/officeDocument/relationships",
)
WORD = (
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
)
PRESENTATION = (
    "http://schemas.openxmlformats.org/presentationml/2006/main",
    "http://purl.oclc.org/ooxml/presentationml/main",
)
DRAWING = (
    "http://schemas.openxmlformats.org/drawingml/2006/main",
    "http://purl.oclc.org/ooxml/drawingml/main",
)
SPREADSHEET = (
    "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "http://purl.oclc.org/ooxml/spreadsheetml/main",
)
OOXML = "application/vnd.openxmlformats-officedocument."
TYPES = {
    "docx": (WORD, "document", OOXML + "wordprocessingml.document.main+xml"),
    "pptx": (PRESENTATION, "presentation", OOXML + "presentationml.presentation.main+xml"),
    "xlsx": (SPREADSHEET, "workbook", OOXML + "spreadsheetml.sheet.main+xml"),
}
LOCATIONS = {
    "docx": {"body", "headers", "footers", "footnotes", "endnotes"},
    "pptx": {"slides", "notes"},
    "xlsx": {"cells"},
}
XML_LIMIT = 8 * 1024 * 1024
METADATA_LIMIT = 1024 * 1024
BAD_PERCENT = re.compile(r"%(?![0-9a-fA-F]{2})")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class _ProbeIssue(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class _NoDtd(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise _ProbeIssue("ooxml-dtd", "OOXML XML parts cannot contain a DTD")


def _tag(namespace: str, local: str) -> str:
    return f"{{{namespace}}}{local}"


def _require_root(element, namespaces, local, part):
    for namespace in namespaces:
        if element.tag == _tag(namespace, local):
            return namespace
    raise _ProbeIssue("ooxml-root", f"Unexpected XML root in {part}; expected {local}")


def _decode_segment(segment: str) -> str:
    if not segment or BAD_PERCENT.search(segment):
        raise _ProbeIssue("ooxml-target", "Invalid path segment in OOXML part name or relationship")
    try:
        decoded = unquote(segment, errors="strict")
    except UnicodeError as exc:
        raise _ProbeIssue("ooxml-target", "Invalid UTF-8 in OOXML part URI") from exc
    if (
        CONTROL.search(decoded)
        or "/" in decoded
        or "\\" in decoded
        or (decoded in (".", "..") and decoded != segment)
    ):
        raise _ProbeIssue("ooxml-target", "Unsafe OOXML part name or relationship")
    return decoded


def _member_key(name: str) -> str:
    return "/".join(_decode_segment(segment) for segment in name.split("/"))


def _target_key(source: str, target: str) -> str:
    if not target or CONTROL.search(target) or "\\" in target:
        raise _ProbeIssue("ooxml-target", f"Invalid relationship target for {source or 'the package'}")
    try:
        url = urlsplit(target)
    except ValueError as exc:
        raise _ProbeIssue("ooxml-target", f"Malformed relationship target for {source or 'the package'}") from exc
    if url.scheme or url.netloc or "?" in target or "#" in target or not url.path:
        raise _ProbeIssue("ooxml-target", f"Relationship target is not a package part for {source or 'the package'}")
    absolute = url.path.startswith("/")
    path = url.path[1:] if absolute else url.path
    segments = [] if absolute or not source else _member_key(source).split("/")[:-1]
    for raw in path.split("/"):
        segment = _decode_segment(raw)
        if segment == "..":
            if not segments:
                raise _ProbeIssue("ooxml-target", "Relationship target escapes the OOXML package")
            segments.pop()
        elif segment != ".":
            segments.append(segment)
    if not segments:
        raise _ProbeIssue("ooxml-target", "Relationship target has no OOXML part name")
    return "/".join(segments)


def _relationships_name(part: str) -> str:
    if not part:
        return "_rels/.rels"
    directory, separator, filename = part.rpartition("/")
    return f"{directory}{separator}_rels/{filename}.rels"


def _rel_id(element) -> str:
    values = [element.get(_tag(namespace, "id")) for namespace in OFFICE_REL]
    present = [value for value in values if value]
    if len(present) != 1:
        raise _ProbeIssue("ooxml-relation-id", "Missing or ambiguous Office relationship ID")
    return present[0]


@dataclass(frozen=True)
class _Relationship:
    kind: str
    target: str
    mode: str

    def is_type(self, local: str) -> bool:
        return any(self.kind == f"{base}/{local}" for base in OFFICE_REL)


class _Package:
    def __init__(self, archive):
        self.archive = archive
        self.names: dict[str, list[str]] = {}
        for name in archive.members:
            try:
                key = _member_key(name)
            except _ProbeIssue:
                # Only relationships to eligible package parts are followed.
                continue
            self.names.setdefault(key, []).append(name)
        self.defaults, self.overrides = self._content_types()

    def xml(self, name, limit=XML_LIMIT):
        if name not in self.archive.members:
            raise _ProbeIssue("ooxml-part-missing", f"Missing OOXML part {name}")
        try:
            return ET.fromstring(self.archive.read(name, limit=limit), parser=ET.XMLParser(target=_NoDtd()))
        except ET.ParseError as exc:
            raise _ProbeIssue("ooxml-xml", f"Invalid XML in {name}: {exc}") from exc
        except (LookupError, UnicodeError, ValueError) as exc:
            raise _ProbeIssue("ooxml-xml", f"Invalid XML encoding in {name}") from exc

    def _content_types(self):
        name = "[Content_Types].xml"
        root = self.xml(name, METADATA_LIMIT)
        _require_root(root, (CONTENT_TYPES,), "Types", name)
        defaults, overrides = {}, {}
        for entry in root:
            content_type = entry.get("ContentType")
            if entry.tag == _tag(CONTENT_TYPES, "Default"):
                ext = entry.get("Extension", "").lower()
                if not ext or ext in defaults or not content_type:
                    raise _ProbeIssue("ooxml-content-types", "Invalid or duplicate OOXML default content type")
                defaults[ext] = content_type
            elif entry.tag == _tag(CONTENT_TYPES, "Override"):
                part = entry.get("PartName", "")
                if not part.startswith("/"):
                    raise _ProbeIssue("ooxml-content-types", "An OOXML content type override lacks an absolute part name")
                key = _target_key("", part)
                if key in overrides or not content_type:
                    raise _ProbeIssue("ooxml-content-types", "Invalid or duplicate OOXML content type override")
                overrides[key] = content_type
        return defaults, overrides

    def _content_type(self, part, expected):
        key = _member_key(part)
        extension = key.rpartition(".")[2].lower()
        if self.overrides.get(key, self.defaults.get(extension)) != expected:
            raise _ProbeIssue("ooxml-content-type", f"Missing or wrong Office content type for {part}")

    def relations(self, source, optional=False):
        name = _relationships_name(source)
        if optional and name not in self.archive.members:
            return {}
        self._content_type(name, "application/vnd.openxmlformats-package.relationships+xml")
        root = self.xml(name, METADATA_LIMIT)
        _require_root(root, (PACKAGE_REL,), "Relationships", name)
        relations = {}
        for element in root:
            if element.tag != _tag(PACKAGE_REL, "Relationship"):
                continue
            identifier = element.get("Id")
            kind = element.get("Type")
            target = element.get("Target")
            mode = element.get("TargetMode", "Internal")
            if not identifier or not kind or not target or identifier in relations or mode not in ("Internal", "External"):
                raise _ProbeIssue("ooxml-relationships", f"Invalid or duplicate relationship in {name}")
            relations[identifier] = _Relationship(kind, target, mode)
        return relations

    def linked_part(self, source, relationship, expected_kind, content_type):
        if relationship is None or not relationship.is_type(expected_kind):
            raise _ProbeIssue("ooxml-relationship-type", f"Missing {expected_kind} relationship for {source or 'the package'}")
        if relationship.mode != "Internal":
            raise _ProbeIssue("ooxml-external-part", f"{expected_kind} must reference an internal OOXML part")
        key = _target_key(source, relationship.target)
        matches = self.names.get(key, ())
        if not matches:
            raise _ProbeIssue("ooxml-part-missing", f"Missing OOXML part {key}")
        if len(matches) != 1:
            raise _ProbeIssue("ooxml-part-ambiguous", f"Ambiguous OOXML part name {key}")
        name = matches[0]
        self._content_type(name, content_type)
        return name

    def main(self, kind):
        namespaces, local, content_type = TYPES[kind]
        relations = [rel for rel in self.relations("").values() if rel.is_type("officeDocument")]
        if len(relations) != 1:
            raise _ProbeIssue("ooxml-main-part", "Expected exactly one Office document relationship")
        name = self.linked_part("", relations[0], "officeDocument", content_type)
        root = self.xml(name)
        namespace = _require_root(root, namespaces, local, name)
        return name, root, namespace


def _text(paragraph, paragraph_tag, text_tag, separators):
    fragments = []
    stack = list(reversed(paragraph))
    while stack:
        item = stack.pop()
        if item.tag == paragraph_tag:
            # Textboxes can contain paragraphs nested within another paragraph.
            continue
        if item.tag == text_tag:
            fragments.append(item.text or "")
        elif item.tag in separators:
            fragments.append(separators[item.tag])
        else:
            stack.extend(reversed(item))
    return "".join(fragments)


def _paragraphs(root, namespace, location, part):
    paragraph_tag = _tag(namespace, "p")
    text_tag = _tag(namespace, "t")
    separators = {_tag(namespace, "tab"): "\t", _tag(namespace, "br"): "\n", _tag(namespace, "cr"): "\n"}
    result = []
    for item in root.iter(paragraph_tag):
        value = _text(item, paragraph_tag, text_tag, separators)
        if value:
            result.append((f"{location}:{part}", value))
    return result


def _unique_child(root, tag, part, required=False):
    found = root.findall(tag)
    if len(found) > 1 or (required and not found):
        raise _ProbeIssue("ooxml-structure", f"Missing or duplicate {tag.rpartition('}')[2]} in {part}")
    return found[0] if found else None


def _word_sections(body, namespace):
    paragraph = _tag(namespace, "p")
    properties = _tag(namespace, "pPr")
    section = _tag(namespace, "sectPr")
    # Follow live section properties, excluding saved revisions inside sectPrChange.
    for node in body.iter(paragraph):
        config = node.find(properties)
        if config is not None:
            bound = config.find(section)
            if bound is not None:
                yield bound
    yield from body.findall(section)


def _docx(package, locations, tracks=None):
    part, document, namespace = package.main("docx")
    body = _unique_child(document, _tag(namespace, "body"), part, required=True)
    texts = _paragraphs(body, namespace, "body", part) if "body" in locations else []
    if tracks is not None:
        for name in ("body","headers","footers","footnotes","endnotes"):
            if name in locations:
                tracks[name]=[]
        if "body" in locations:
            tracks["body"].append({"part":part,"text_paragraphs":len(texts)})
    sources = {
        "headers": ("headerReference", "header", "hdr"),
        "footers": ("footerReference", "footer", "ftr"),
    }
    wanted = {tag: (name, kind, local) for name, (tag, kind, local) in sources.items() if name in locations}
    note_kinds = locations & {"footnotes","endnotes"}
    if not wanted and not note_kinds:
        return None, texts
    relations = None
    seen = set()
    for section in _word_sections(body, namespace):
        for tag, (location, kind, local) in wanted.items():
            for reference in section.findall(_tag(namespace, tag)):
                if relations is None:
                    relations = package.relations(part)
                related = package.linked_part(part, relations.get(_rel_id(reference)), kind,
                                              OOXML + f"wordprocessingml.{kind}+xml")
                if (location, related) in seen:
                    continue
                seen.add((location, related))
                root = package.xml(related)
                root_namespace = _require_root(root, WORD, local, related)
                paragraphs=_paragraphs(root, root_namespace, location, related)
                texts.extend(paragraphs)
                if tracks is not None:
                    tracks[location].append({"part":related,"text_paragraphs":len(paragraphs)})
    if note_kinds:
        relations = package.relations(part, optional=True) if relations is None else relations
        for location in sorted(note_kinds):
            links=[link for link in relations.values() if link.is_type(location)]
            if len(links)>1:
                raise _ProbeIssue("ooxml-structure", f"Multiple {location} parts in {part}")
            if not links:
                continue
            related=package.linked_part(part,links[0],location,OOXML+f"wordprocessingml.{location}+xml")
            root=package.xml(related)
            n=_require_root(root,WORD,location,related)
            paragraphs=[]
            for note in root.findall(_tag(n,location[:-1])):
                if note.get(_tag(n,"type"),"normal")=="normal":
                    paragraphs.extend(_paragraphs(note,n,location,related))
            texts.extend(paragraphs)
            if tracks is not None:
                tracks[location].append({"part":related,"text_paragraphs":len(paragraphs)})
    return None, texts


def _drawing_text(part_root, location, name):
    rows = []
    for namespace in DRAWING:
        rows.extend(_paragraphs(part_root, namespace, location, name))
    return rows


def _pptx(package, locations, tracks=None):
    part, presentation, namespace = package.main("pptx")
    slide_list = _unique_child(presentation, _tag(namespace, "sldIdLst"), part)
    slide_ids = [] if slide_list is None else slide_list.findall(_tag(namespace, "sldId"))
    relations = package.relations(part) if slide_ids else {}
    seen_slides, seen_notes = set(), set()
    texts = []
    if tracks is not None:
        tracks.update(slides=[],notes=[])
    for item in slide_ids:
        slide = package.linked_part(part, relations.get(_rel_id(item)), "slide",
                                    OOXML + "presentationml.slide+xml")
        if slide in seen_slides:
            raise _ProbeIssue("ooxml-structure", f"Duplicate slide in the presentation: {slide}")
        seen_slides.add(slide)
        root = package.xml(slide)
        _require_root(root, PRESENTATION, "sld", slide)
        if "slides" in locations:
            paragraphs=_drawing_text(root, "slides", slide)
            texts.extend(paragraphs)
            if tracks is not None:
                tracks["slides"].append({"part":slide,"order":len(seen_slides),"text_paragraphs":len(paragraphs)})
        if "notes" in locations:
            notes = [rel for rel in package.relations(slide, optional=True).values() if rel.is_type("notesSlide")]
            if len(notes) > 1:
                raise _ProbeIssue("ooxml-structure", f"Multiple notes parts for slide {slide}")
            if notes:
                name = package.linked_part(slide, notes[0], "notesSlide", OOXML + "presentationml.notesSlide+xml")
                if name in seen_notes:
                    continue
                seen_notes.add(name)
                root = package.xml(name)
                _require_root(root, PRESENTATION, "notes", name)
                paragraphs=_drawing_text(root, "notes", name)
                texts.extend(paragraphs)
                if tracks is not None:
                    tracks["notes"].append({"part":name,"slide_order":len(seen_slides),"text_paragraphs":len(paragraphs)})
    return len(seen_slides), texts


def _xlsx(package, locations, tracks=None):
    part, workbook, namespace = package.main("xlsx")
    sheet_list = _unique_child(workbook, _tag(namespace, "sheets"), part, required=True)
    sheets = sheet_list.findall(_tag(namespace, "sheet"))
    if not sheets:
        raise _ProbeIssue("ooxml-structure", f"No sheets listed in {part}")
    relations = package.relations(part)
    strings=[]
    texts=[]
    if "cells" in locations:
        shared = [r for r in relations.values() if r.is_type("sharedStrings")]
        if len(shared)>1:
            raise _ProbeIssue("ooxml-structure", "Multiple shared string parts")
        if shared:
            name=package.linked_part(part,shared[0],"sharedStrings",OOXML+"spreadsheetml.sharedStrings+xml")
            root=package.xml(name)
            n=_require_root(root,SPREADSHEET,"sst",name)
            strings=[_spreadsheet_string(si,n) for si in root.findall(_tag(n,"si"))]
            if tracks is not None:
                tracks["shared_strings"]=[{"part":name,"string_count":len(strings)}]
    seen = set()
    for element in sheets:
        relationship = relations.get(_rel_id(element))
        for sheet_kind in ("worksheet", "chartsheet", "dialogsheet"):
            if relationship is not None and relationship.is_type(sheet_kind):
                break
        else:
            raise _ProbeIssue("ooxml-relationship-type", f"Missing or unsupported worksheet relationship in {part}")
        sheet = package.linked_part(part, relationship, sheet_kind, OOXML + f"spreadsheetml.{sheet_kind}+xml")
        if sheet in seen:
            raise _ProbeIssue("ooxml-structure", f"Duplicate sheet in the workbook: {sheet}")
        seen.add(sheet)
        root=package.xml(sheet)
        n=_require_root(root, SPREADSHEET, sheet_kind, sheet)
        label=element.get("name",sheet)
        detail={"part":sheet,"name":label,"type":sheet_kind,"text_cell_count":0,"tables":[]}
        if sheet_kind=="worksheet" and "cells" in locations:
            data=root.find(_tag(n,"sheetData"))
            if data is not None:
                for cell in data.iter(_tag(n,"c")):
                    kind=cell.get("t")
                    value=cell.findtext(_tag(n,"v"),default="")
                    if kind=="inlineStr":
                        value=_spreadsheet_string(cell.find(_tag(n,"is")),n)
                    elif kind=="s":
                        if len(value)>9 or not value.isascii() or not value.isdecimal() or int(value)>=len(strings):
                            raise _ProbeIssue("ooxml-shared-string", f"Invalid shared string index in {sheet}")
                        value=strings[int(value)]
                    elif kind!="str":
                        continue
                    if value:
                        detail["text_cell_count"]+=1
                        texts.append((f"cells:{sheet}!{cell.get('r','unknown')}",value))
            declared=root.find(_tag(n,"tableParts"))
            if declared is not None:
                links=package.relations(sheet)
                for ref in declared.findall(_tag(n,"tablePart")):
                    table=package.linked_part(sheet,links.get(_rel_id(ref)),"table",OOXML+"spreadsheetml.table+xml")
                    tab=package.xml(table)
                    _require_root(tab,SPREADSHEET,"table",table)
                    detail["tables"].append({"part":table,"name":tab.get("displayName"),"range":tab.get("ref")})
        if tracks is not None:
            tracks.setdefault("sheets",[]).append(detail)
    return None, texts


def _spreadsheet_string(content, ns):
    if content is None:
        return ""
    text_tag=_tag(ns,"t")
    direct=content.findtext(text_tag,default="")
    return direct+"".join(r.findtext(text_tag,default="") for r in content.findall(_tag(ns,"r")))


def _result(level, code, message, pages=None, texts=None):
    return {"level": level, "code": code, "message": message, "pages": pages, "texts": texts or []}


def read_locations(data, kind, locations, *, summarize=False):
    """Read explicitly requested locations using the historical API."""
    if kind not in TYPES:
        return _result("unknown", "ooxml-kind", f"Unsupported OOXML kind: {kind}")
    if any(location not in LOCATIONS[kind] for location in locations):
        return _result("unknown", "ooxml-location", f"Unsupported text location for {kind}")
    methods = {"docx": _docx, "pptx": _pptx, "xlsx": _xlsx}
    try:
        with CheckedZip(data, office_kind=kind) as archive:
            tracks={} if summarize else None
            pages, texts = methods[kind](_Package(archive), set(locations), tracks)
        result=_result("ok", "ooxml-ok", f"{kind.upper()} package structure checked", pages, texts)
        if tracks is not None:
            result["tracks"]=tracks
        return result
    except ArchiveIssue as issue:
        return _result(issue.level, issue.code, issue.message)
    except _ProbeIssue as issue:
        return _result("failure", issue.code, issue.message)

