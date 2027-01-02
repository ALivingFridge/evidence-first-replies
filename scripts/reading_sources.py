"""Local source versions, scoped units and the small tagged-output protocol."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

if __package__:
    from . import result_io as io
else:
    import result_io as io

require = io.require
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
DIGEST = re.compile(r"[a-f0-9]{64}")


def identifier(value):
    require(isinstance(value, str) and ID.fullmatch(value), "Use short, unique ASCII IDs.")
    return value


def checksum(value):
    require(isinstance(value, str) and DIGEST.fullmatch(value), "Expected a lower-case SHA-256 digest.")
    return value


def fingerprint(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def tags(obj):
    values = io.names(obj.get("tags", []), True)
    require(len(values) <= 16 and all(len(v) <= 64 and io.scalar(v) for v in values), "Invalid tags.")
    return list(values)


def ranges(units):
    """Convert any set of 1-based positions into disjoint inclusive intervals."""
    out = []
    for n in sorted(set(units)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def select(spec, length):
    if spec is None:
        return set(range(1, length + 1))
    require(isinstance(spec, str) and spec and len(spec) <= 2048, "Invalid source scope.")
    selected = set()
    for interval in spec.split(","):
        match = re.fullmatch(r"([1-9]\d{0,6})(?:-([1-9]\d{0,6}))?", interval)
        require(match, "Expected inclusive ranges such as 1-3,7.")
        lo = int(match[1])
        hi = int(match[2] or match[1])
        require(1 <= lo <= hi <= length, "Range exceeds the source or is reversed.")
        selected.update(range(lo, hi + 1))
    return selected


def pdf_normalize(text):
    text = unicodedata.normalize("NFKC", text).replace("\r", "").replace("\u00ad", "").replace("\x02", "")
    text = re.sub(r"([a-z])-\s*\n\s*([a-z])", r"\1\2", text)
    return re.sub(r"\s+", " ", text).strip()


def extract(data, fmt):
    if fmt == "lines":
        values = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").split("\n")
        if values and values[-1] == "":
            values.pop()
        method = "utf8-lines-v1"
    elif fmt == "pages":
        payload = io.parse_json(data)
        io.check_fields(payload, ("pages",))
        values = payload["pages"]
        method = "supplied-page-text-v1"
    elif fmt == "pdf":
        try:
            import pypdfium2 as pdf
        except ImportError as exc:
            raise io.Invalid("Install the optional pdf extra or supply a versioned page-text export.") from exc
        values = []
        try:
            with pdf.PdfDocument(data) as doc:
                require(0 < len(doc) <= 2000, "PDF page count outside supported range.")
                total = 0
                for i in range(len(doc)):
                    page = doc[i]
                    try:
                        layer = page.get_textpage()
                        try:
                            text = pdf_normalize(layer.get_text_bounded())
                        finally:
                            layer.close()
                    finally:
                        page.close()
                    total += len(text)
                    require(total <= 16_000_000, "PDF text too large.")
                    values.append(text)
        except io.Invalid:
            raise
        except Exception as err:
            raise io.Invalid("Unable to extract the supplied PDF.") from err
        method = "pdf-text-v1/" + str(pdf.PYPDFIUM_INFO.version)
    else:
        raise io.Invalid("Unknown source format.")
    require(isinstance(values, list) and 1 <= len(values) <= 100_000 and
            all(isinstance(x, str) and io.scalar(x) and len(x) <= 1_000_000 for x in values),
            "Invalid source, extraction or unit size.")
    return values, method


def bindings(items):
    result = {}
    for spec in items or ():
        key, sep, path = spec.partition("=")
        identifier(key)
        require(sep and path.strip() and key not in result, "Use --bind ID=PATH once per source.")
        result[key] = Path(path)
    return result


@dataclass
class Document:
    name: str
    version: str | None
    units: list
    scope: set
    unit: str
    images: dict
    meta: dict

    @property
    def available(self):
        return self.meta["state"] == "bound"


def document(spec, folder, paths):
    io.check_fields(spec, ("id", "format"), ("file", "sha256", "kind", "scope", "tags", "images", "locator"))
    name = identifier(spec["id"])
    fmt = spec["format"]
    require(fmt in ("lines", "pages", "pdf", "unbound"), "Invalid source format.")
    role = identifier(spec.get("kind", "document"))
    label = spec.get("locator", "")
    require(isinstance(label, str) and io.scalar(label) and len(label) <= 400, "Invalid source locator.")
    unit = "line" if fmt == "lines" else "page"
    expected = checksum(spec["sha256"]) if "sha256" in spec else None
    meta = dict(id=name, kind=role, tags=tags(spec), locator=label, unit=unit,
                format=fmt, expected_sha256=expected, state="unbound")
    version, units, scope = None, [], set()
    if fmt == "unbound":
        require(not set(spec).intersection({"file", "scope", "images"}) and name not in paths,
                "Unbound sources cannot declare file, range or image evidence.")
    else:
        require(("file" in spec) ^ (name in paths), "Use one sibling file or explicit source binding.")
        if "file" in spec:
            local = spec["file"]
            require(isinstance(local, str) and local.strip() and Path(local).name == local
                    and local not in (".", ".."), "Source files must be siblings of the plan.")
            path = folder / local
        else:
            path = paths[name]
        try:
            raw = io.read(path, 96 * 1024 * 1024 if fmt == "pdf" else io.MAX_BYTES)
        except OSError:
            meta["state"] = "unavailable"
        else:
            version = io.digest(raw)
            if expected and expected != version:
                meta["state"] = "wrong_version"
            else:
                units, method = extract(raw, fmt)
                scope = select(spec.get("scope"), len(units))
                meta.update(state="bound", method=method, extraction_sha256=fingerprint(units),
                            total=len(units), scope=ranges(scope),
                            no_text=ranges(n for n in scope if not units[n-1].strip()))
    images = {}
    require(isinstance(spec.get("images", []), list), "Invalid image manifest.")
    for item in spec.get("images", []):
        io.check_fields(item, ("id", "page", "sha256", "area"), ("tags",))
        key = identifier(item["id"])
        require(key not in images and unit == "page" and type(item["page"]) is int
                and item["page"] >= 1 and (not scope or item["page"] in scope)
                and item["area"] in ("page", "crop", "figure"), "Invalid or repeated image locator.")
        images[key] = dict(page=item["page"], sha256=checksum(item["sha256"]),
                           area=item["area"], tags=tags(item))
    meta.update(sha256=version, images=images)
    return Document(name, version, units, scope, unit, images, meta)


def emit(path, selection, fmt):
    path = Path(path)
    fmt = fmt or ("pdf" if path.suffix.lower() == ".pdf" else "lines")
    raw = io.read(path, 96 * 1024 * 1024 if fmt == "pdf" else io.MAX_BYTES)
    units, _ = extract(raw, fmt)
    digest = io.digest(raw)
    unit = "line" if fmt == "lines" else "page"
    for n in sorted(select(selection, len(units))):
        yield f"EFR1|{digest}|{unit}|{n}|" + json.dumps(units[n-1], ensure_ascii=False)
