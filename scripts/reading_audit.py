"""Link versioned return records to claims. No assumption about human or model comprehension."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import os
import re

if __package__:
    from . import reading_log as log, reading_sources as src, result_io as io
else:
    import reading_log as log
    import reading_sources as src
    import result_io as io

require = io.require
CLUES = ("search", "extract", "fetch", "render", "unmapped")
RELATIONS = ("supports", "contradicts", "context", "unassessed")


def _locations(text, quote):
    """Literal, 1-based spans. Reject a number cut from a larger or signed number."""
    # '4%' is not an exact numeric anchor for '-4%' or '12.4%'.
    result = []
    for hit in re.finditer(re.escape(quote), text):
        a, b = hit.span()
        if quote[0].isdigit() and a and text[a-1] in "0123456789.,+-−":
            continue
        if quote[-1].isdigit() and b < len(text) and (text[b].isdigit() or
                text[b] == "%" or re.match(r"[.,]\d", text[b:b+2])):
            continue
        result.append([a+1, b])
        require(len(result) <= 2000, "Quote is too common. Select a more specific passage.")
    return result


def _anchor(doc, claim, row, recorded):
    """A content address identifies the passage. Relation and meaning remain human annotations."""
    n, quote = claim["unit"], claim["quote"]
    positions = _locations(doc.units[n-1], quote) if doc.available and n is not None else []
    anchor = dict(doc=doc.name, source_sha256=doc.version, extraction_sha256=doc.meta.get("extraction_sha256"),
                  unit_kind=doc.unit, unit=n, quote_sha256=log.sha(quote.encode()), spans=positions)
    if n is None:
        anchor["trace_matches"] = [dict(evidence=k, record=recorded[k]["at"], spans=recorded[k]["spans"])
                                   for k in row["evidence"] + row["later"]]
    anchor["id"] = "A-" + src.fingerprint(anchor)[:16]
    anchor["quote"] = quote
    anchor["state"] = "located" if positions else ("absent" if row["status"] == "conflict" else "unknown")
    if anchor.get("trace_matches"):
        anchor["state"] = "trace_only"
    row["anchor"] = anchor["id"]
    link = dict(claim=row["id"], proposition=row["proposition"], anchor=anchor["id"],
                declared_relation=row["relation"], status=row["status"],
                relation=row["relation"] if row["status"] == "covered" else "unverified",
                evidence=[k for k in row["evidence"] if recorded[k]["kind"] == "text" and positions],
                later=[k for k in row["later"] if recorded[k]["kind"] == "text" and positions],
                semantic_verdict="not_assessed")
    return anchor, link


def _check_at(row):
    require(type(row.get("at")) is int and row["at"] > 0, "Invalid JSONL record number.")


def _partial(text, value):
    """Record verified prefix/suffix lengths only around an explicit truncation mark."""
    if not log.TRUNCATED.search(text) or len(value) < 64:
        return None
    left = len(os.path.commonprefix([value, text]))
    right = len(os.path.commonprefix([value[::-1], text[::-1]]))
    left, right = (left if left >= 24 else 0), (right if right >= 24 else 0)
    if not 0 < left + right < len(value):
        return None
    found = []
    if left:
        found.append([1, left])
    if right:
        found.append([len(value) - right + 1, len(value)])
    return dict(chars=len(value), returned=found, missing=[left+1, len(value)-right])


def _mapped(doc, item, body):
    """Validate an explicitly mapped historical block against the version supplied by the auditor."""
    selected = src.select(item.get("range"), len(doc.units))
    require(selected <= doc.scope, "Observation outside the declared scope.")
    found, partial = set(), {}
    style = item["style"]
    if style == "block":
        require(len(src.ranges(selected)) == 1, "A plain text block must be contiguous.")
        lines = [doc.units[n-1] for n in sorted(selected)]
        block = "\n".join(lines)
        require(block.strip(), "A blank block cannot establish coverage.")
        # No detached substring, fuzzy matching or matching across separate output events.
        if "\n" + block + "\n" in "\n" + body + "\n":
            found.update(selected)
    else:
        matches = (re.compile(r"^\[" + re.escape(doc.name) + r"/([1-9]\d{0,6})\] (.*)$")
                   if style == "bracket" else re.compile(r"^ *([1-9]\d{0,6})\t(.*)$"))
        for line in body.split("\n"):
            m = matches.fullmatch(line)
            if not m or int(m[1]) not in selected:
                continue
            n = int(m[1])
            original = doc.units[n - 1]
            if original == m[2]:
                found.add(n)
            elif style == "bracket":
                part = _partial(m[2], original)
                if part:
                    partial[n] = part
    if doc.unit == "page":
        found = {n for n in found if doc.units[n-1].strip()}
    return found, {k: v for k, v in partial.items() if k not in found}


def _snapshot(doc, claim, events):
    texts = set()
    images = set()
    parts = {}
    for e in events:
        if e["kind"] == "text":
            for first, last in e["ranges"]:
                texts.update(range(first, last+1))
        if e["kind"] == "fragment":
            parts[str(e["unit"])] = e["fragment"]
        if e["kind"] == "image":
            images.add(e["asset"])
    missing = doc.scope - texts
    # A crop does not close the text gap, even if it was returned in time.
    alternate = sorted(set(doc.images[i]["page"] for i in images).intersection(missing))
    details = dict(status="unknown", observed=sorted(images))
    if claim["type"] == "quote" and claim["unit"] is None:
        return dict(details, reason="trace_only" if events else "no_observed_return", hits=len(events))
    if not doc.available:
        return dict(details, reason=doc.meta["state"])
    if claim["type"] == "figures":
        expected = set(claim["images"])
        details.update(required=len(expected), count=len(images & expected),
                       missing_images=sorted(expected - images))
        if expected <= images:
            return dict(details, status="covered", reason="image_bytes")
        return dict(details, status="gap" if events else "unknown", reason="image_not_returned")
    if claim["type"] == "quote":
        n = claim["unit"]
        text = doc.units[n-1]
        if not text.strip():
            return dict(details, reason="no_text_layer")
        if not _locations(text, claim["quote"]):
            also = [i for i in sorted(doc.scope) if _locations(doc.units[i-1], claim["quote"])]
            return dict(details, status="conflict", reason="quote_not_here", also_found=src.ranges(also))
        if n in texts:
            return dict(details, status="covered", reason="exact_anchor")
        return dict(details, reason="source_only")
    require(claim["type"] == "text", "Unknown claim type.")
    n = len(doc.scope)
    if n != len(doc.units):
        details.update(scope=doc.meta["scope"], source_total=len(doc.units))
    unavailable = {i for i in missing if doc.unit == "page" and not doc.units[i-1].strip()}
    details.update(count=len(texts), required=n, ranges=src.ranges(texts), missing=src.ranges(missing),
                   percent=round(100*len(texts)/n, 2), alternative_images=alternate,
                   fragments={k: v for k, v in parts.items() if int(k) in missing})
    if not missing:
        return dict(details, status="covered", reason="text_returned")
    if not any(e["kind"] in ("text", "fragment", "image") for e in events) or missing <= unavailable:
        return dict(details, reason="no_text_layer" if unavailable else "no_observed_return")
    if missing <= set(alternate) | unavailable:
        return dict(details, status="mixed", reason="visual_review_needed")
    return dict(details, status="gap", reason="incomplete_text")


def _assess(doc, claim, mark, events):
    at = claim["at"]
    # A request can already contain the text of the claim. Its own output is later.
    early = [x for x in events if x["at"] < at]
    late = [x for x in events if x["at"] >= at]
    before = _snapshot(doc, claim, early)
    after = _snapshot(doc, claim, events)
    if before["status"] == "unknown" and after["status"] == "covered" and late:
        before.update(status="gap", reason="only_later")
    row = dict(id=claim["id"], doc=doc.name, type=claim["type"], at=at, origin=mark.kind,
               timestamp=mark.ts, statement=claim["marker"], tags=src.tags(claim),
               record_sha256=mark.digest, prefix_sha256=mark.prefix, source_sha256=doc.version,
               before=before, after=after, status=before["status"])
    if claim["type"] == "quote":
        row.update(unit=claim["unit"], quote=claim["quote"], relation=claim["relation"],
                   proposition=claim["proposition"], semantic_verdict="not_assessed")
    if claim["type"] == "figures":
        row["images"] = claim["images"]
    row["evidence"] = [x["id"] for x in early]
    row["later"] = [x["id"] for x in late]
    row["same_call_returns"] = [x["id"] for x in late if x["call_at"] == at and x["kind"] == "image"]
    if before["status"] != "covered":
        if after["status"] == "covered":
            row["next"] = "record_correction"
        elif before["status"] == "conflict":
            row["next"] = "verify_anchor"
        elif not doc.available or before["reason"] == "no_text_layer":
            row["next"] = "bind_source"
        elif claim["type"] == "figures" or after["status"] == "mixed":
            row["next"] = "inspect_figures"
        else:
            row["next"] = "request_ranges"
    return row


def _parse(plan, folder, paths):
    io.check_fields(plan, ("version", "documents", "claims"),
                    ("observations", "through", "trace_sha256"))
    require(type(plan["version"]) is int and plan["version"] == 1, "Use reading plan version 1.")
    for key, limit in (("documents", 128), ("claims", 1000), ("observations", 20000)):
        seq = plan.get(key, [])
        require(isinstance(seq, list) and len(seq) <= limit and (key == "observations" or seq)
                and all(isinstance(x, dict) for x in seq), "Invalid audit list.")
    docs, seen, outputs, images = {}, set(), defaultdict(list), {}
    total = 0
    for item in plan["documents"]:
        d = src.document(item, folder, paths)
        require(d.name not in docs, "Duplicate source ID.")
        total += sum(len(s) for s in d.units)
        require(total <= 64_000_000, "Combined sources are too large.")
        docs[d.name] = d
        for key, im in d.images.items():
            require(im["sha256"] not in images, "Image digests must identify one asset.")
            images[im["sha256"]] = (d.name, key)
    require(paths.keys() <= docs.keys(), "Unused source binding.")
    for claim in plan["claims"]:
        _check_at(claim)
        kind = claim.get("type")
        required = ("id", "doc", "type", "at", "marker")
        if kind == "quote":
            required += ("unit", "quote", "proposition", "relation")
        elif kind == "figures":
            required += ("images",)
        else:
            require(kind == "text", "Use text, figures or quote.")
        io.check_fields(claim, required, ("origin", "tags", "record_sha256"))
        require(src.identifier(claim["id"]) not in seen, "Duplicate claim ID.")
        seen.add(claim["id"])
        require(src.identifier(claim["doc"]) in docs, "Unbound claim.")
        doc = docs[claim["doc"]]
        require(claim.get("origin", "message") in ("message", "call") and
                isinstance(claim["marker"], str) and io.scalar(claim["marker"])
                and claim["marker"].strip() and len(claim["marker"]) <= 500,
                "Provide an exact, short claim marker.")
        if kind == "figures":
            require(set(io.names(claim["images"])) <= doc.images.keys(), "Unbound image.")
        if kind == "quote":
            source_unit = (type(claim["unit"]) is int and claim["unit"] >= 1
                           and (not doc.available or claim["unit"] in doc.scope))
            trace_only = claim["unit"] is None and doc.meta["format"] == "unbound"
            require((source_unit or trace_only) and isinstance(claim["quote"], str) and claim["quote"].strip()
                    and (not trace_only or len(claim["quote"].strip()) >= 8)
                    and io.scalar(claim["quote"]) and len(claim["quote"]) <= 1000 and claim["relation"] in RELATIONS,
                    "Invalid anchor, quote or relation.")
            src.identifier(claim["proposition"])
    for item in plan.get("observations", []):
        _check_at(item)
        require(src.identifier(item.get("doc")) in docs, "Observation has no matching source.")
        doc = docs[item["doc"]]
        kind = item.get("kind")
        require(kind in CLUES + ("text",), "Unsupported observation.")
        required = ("at", "doc", "kind")
        if kind == "text":
            required += ("range", "style")
            require(item.get("style") in ("bracket", "numbered", "block") and doc.meta["format"] != "unbound"
                    and doc.meta["expected_sha256"] is not None,
                    "Mapped text needs a pinned source and supported format.")
        if kind == "render":
            required += ("asset",)
            require(src.identifier(item.get("asset")) in doc.images, "Unknown rendered asset.")
        io.check_fields(item, required, ("tags", "record_sha256"))
        outputs[item["at"]].append(item)
    return docs, outputs, images


def audit(plan, trace_path, folder, paths):
    docs, mappings, images = _parse(plan, folder, paths)
    by_digest = defaultdict(list)
    for d in docs.values():
        if d.available:
            by_digest[d.version].append(d)
    marks, excerpts = defaultdict(list), defaultdict(set)
    for claim in plan["claims"]:
        marks[claim["at"]].append(claim)
        if claim["type"] == "quote" and claim["unit"] is None:
            excerpts[claim["doc"]].add(claim["quote"])
    trace = log.Trace(trace_path, plan.get("through"))
    recorded, linked = {}, {}
    indexed = defaultdict(list)
    seen_mappings = set()

    def add(entry, doc, kind, origin, labels=(), **attrs):
        tag = dict(doc=doc.name, source_sha256=doc.version, unit_kind=doc.unit,
                   kind=kind, origin=origin, at=entry.at, timestamp=entry.ts,
                   call_at=entry.call_at, tool=entry.tool, record_sha256=entry.digest,
                   call_sha256=entry.command_digest, tags=sorted(set(doc.meta["tags"] + list(labels))),
                   **attrs)
        key = "E-" + src.fingerprint({k: v for k, v in tag.items() if k != "tags"})[:16]
        if key in recorded:
            prev = recorded[key]
            prev["tags"] = sorted(set(prev["tags"] + tag["tags"]))
            return
        require(len(recorded) < 50_000, "Too many evidence records.")
        tag["id"] = key
        recorded[key] = tag
        indexed[doc.name].append(tag)

    for entry in trace.items():
        if entry.at in marks:
            for claim in marks[entry.at]:
                require(claim.get("origin", "message") == entry.kind and claim["marker"] in entry.text,
                        "Claim marker missing at the specified row or wrong speaker.")
                require(claim.get("record_sha256", entry.digest) == entry.digest, "The claim record changed.")
                linked[claim["id"]] = entry
        if entry.at in mappings:
            require(entry.kind in ("return", "emitted") and entry.usable, "Observation is not a successful return.")
            seen_mappings.add(entry.at)
            for item in mappings[entry.at]:
                require(item.get("record_sha256", entry.digest) == entry.digest, "The evidence record changed.")
                doc = docs[item["doc"]]
                kind, labels = item["kind"], src.tags(item)
                if kind in CLUES:
                    attrs = dict(asset=item["asset"]) if kind == "render" else {}
                    add(entry, doc, kind, "declared_context", labels, **attrs)
                    if kind == "unmapped":
                        for quote in sorted(excerpts[doc.name]):
                            spans = _locations(entry.text, quote)
                            if spans:
                                add(entry, doc, "excerpt", "matched_trace_only", labels,
                                    spans=spans, quote_sha256=log.sha(quote.encode()))
                elif not doc.available:
                    add(entry, doc, "unmapped", "source_unavailable", labels)
                else:
                    found, parts = _mapped(doc, item, entry.text.replace("\r\n", "\n"))
                    if found:
                        add(entry, doc, kind, "matched_output", labels, ranges=src.ranges(found))
                    for n, piece in parts.items():
                        add(entry, doc, "fragment", "matched_output", labels, unit=n, fragment=piece)
                    if not found and not parts:
                        add(entry, doc, "unmapped", "no_exact_match", labels)
        if not entry.usable:
            continue
        if entry.kind == "emitted":
            returned = defaultdict(set)
            for match in log.TAG.finditer(entry.text.replace("\r\n", "\n")):
                digest, unit, number, payload = match.groups()
                n = int(number)
                if digest not in by_digest:
                    continue
                try:
                    value = json.loads(payload)
                except (ValueError, RecursionError):
                    continue
                for d in by_digest[digest]:
                    if (d.unit == unit and n in d.scope and value == d.units[n-1]
                            and (unit == "line" or value.strip())):
                        returned[d.name].add(n)
            for key, units in returned.items():
                add(entry, docs[key], "text", "tagged_output", ranges=src.ranges(units))
        for digest in sorted(set(entry.images).intersection(images)):
            key, asset = images[digest]
            doc = docs[key]
            if doc.available:
                info = doc.images[asset]
                add(entry, doc, "image", "matched_image_bytes", info["tags"], asset=asset,
                    area=info["area"], page=info["page"], image_sha256=digest)

    require(len(linked) == len(plan["claims"]) and seen_mappings == set(mappings),
            "Missing claim or observation record.")
    require(plan.get("trace_sha256", trace.digest) == trace.digest, "Trace prefix digest mismatch.")
    claims, anchors, links = [], {}, []
    edges = 0
    for c in plan["claims"]:
        wanted = indexed[c["doc"]]
        if c["type"] == "figures":
            wanted = [v for v in wanted if v.get("asset") in c["images"]]
        elif c["type"] == "quote":
            n = c["unit"]
            if n is None:
                phrase = log.sha(c["quote"].encode())
                wanted = [v for v in wanted if v["kind"] == "excerpt" and v["quote_sha256"] == phrase]
            else:
                wanted = [v for v in wanted if (v["kind"] == "text" and any(a <= n <= b for a, b in v["ranges"]))
                          or (v["kind"] == "fragment" and v["unit"] == n)]
        row = _assess(docs[c["doc"]], c, linked[c["id"]], wanted)
        edges += len(wanted)
        require(edges <= 100_000, "Too many evidence links. Split the plan.")
        if c["type"] == "quote":
            anchor, link = _anchor(docs[c["doc"]], c, row, recorded)
            anchors[anchor["id"]] = anchor
            links.append(link)
        for field in ("evidence", "later"):
            for name in row[field]:
                recorded[name].setdefault(field + "_for", []).append(c["id"])
        claims.append(row)
    counts = dict(Counter(c["status"] for c in claims))
    status = ("conflict" if counts.get("conflict") else "gap" if counts.get("gap")
              else "unknown" if counts.get("unknown") or counts.get("mixed") else "covered")
    return dict(schema=1, kind="reading", mode="audit", status=status, trace=trace.meta(),
                counts=counts, documents={key: d.meta for key, d in docs.items()},
                claims=claims, evidence=list(recorded.values()), anchors=anchors, links=links)
