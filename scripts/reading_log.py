"""Read a bounded local Codex JSONL prefix. Never execute a recorded command."""
from __future__ import annotations

import base64
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import re
import stat

if __package__:
    from .result_io import Invalid, require
else:
    from result_io import Invalid, require

RECORD_LIMIT = 32 * 1024 * 1024
LOG_LIMIT = 1024 * 1024 * 1024
OUTPUTS = {"custom_tool_call_output", "function_call_output"}
CALLS = {"function_call", "custom_tool_call"}
TRUNCATED = re.compile(r"Warning: truncated output|…\d+ tokens truncated…|\.\.\.\d+ tokens truncated\.\.\.")
TAG = re.compile(r"(?m)^EFR1\|([a-f0-9]{64})\|(line|page)\|([1-9][0-9]{0,6})\|([^\r\n]*)")
CANDIDATE = re.compile(
    r"通读|读完|看完|完整阅读|精读全文|已读(?:全文|到|过)?|全文阅读|全文精读|阅读全文|(?:逐字|逐篇)精读|"
    r"逐页(?:核读|阅读|读完)|核图|已看图|"
    r"\bread (?:the )?(?:whole|entire|full)\b|\bread in full\b|\bread all (?:the )?(?:pages|papers|of)\b", re.I)
QUALIFIED = re.compile(
    r"并未|并没有|尚未|没有|只读|部分章节|不能|不代表|不足以|不等于|不许|禁止|打算|将要|我会|"
    r"计划|准备|尚不|不会|只能|未能|是否|还没|避免|区分|严禁|请|[?？]|\b(?:not|never|only|will|cannot)\b", re.I)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate property in a trace record.")
    return result


def sha(data):
    return sha256(data).hexdigest()


def _text(parts, kind):
    if not isinstance(parts, list):
        return ""
    return "\n".join(v["text"] for v in parts if isinstance(v, dict)
                     and v.get("type") == kind and isinstance(v.get("text"), str))


def _images(parts):
    for part in parts if isinstance(parts, list) else []:
        if not isinstance(part, dict) or part.get("type") != "input_image":
            continue
        url = part.get("image_url")
        if not isinstance(url, str) or not re.match(r"^data:image/[\w+.-]+;base64,", url):
            continue
        try:
            raw = base64.b64decode(url.split(",", 1)[1], validate=True)
        except ValueError:
            continue
        if ((raw.startswith(b"\x89PNG\r\n\x1a\n") and raw.endswith(b'IEND\xaeB\x60\x82'))
                or (raw.startswith(b"\xff\xd8\xff") and raw.endswith(b"\xff\xd9"))
                or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")
                or (raw.startswith((b"GIF89a", b"GIF87a")) and raw.endswith(b";"))):
            yield sha(raw)


def output(value):
    """Read visible output only. A command string, hidden state or tool request is not a return."""
    failed = False
    if isinstance(value, str) and value.lstrip().startswith("{"):
        try:
            obj = json.loads(value, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            obj = None
        if isinstance(obj, dict) and "output" in obj:
            failed = obj.get("exit_code", 0) not in (None, 0) or bool(obj.get("is_error"))
            value = obj["output"]
    if isinstance(value, str):
        text = value
    else:
        text = _text(value, "input_text")
    failed = failed or bool(re.search(r"(?m)^(?:Process exited with code [1-9]|Script failed|Command failed)", text))
    return text, list(_images(value)), failed


@dataclass
class Entry:
    at: int
    ts: str
    kind: str
    digest: str
    prefix: str
    text: str = ""
    images: tuple = ()
    call_at: int = 0
    command_digest: str = ""
    tool: str = ""
    usable: bool = False


class Trace:
    def __init__(self, path, through=None):
        require(through is None or type(through) is int and 1 <= through <= 2_000_000,
                "Invalid trace cutoff.")
        self.path, self.through = path, through
        self.count = self.orphans = self.compactions = self.outputs = 0
        self.digest = None

    def items(self, *, scan=False):
        calls, seen = {}, set()
        total, digest = 0, sha256()
        with os.fdopen(os.open(self.path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as f:
            require(stat.S_ISREG(os.fstat(f.fileno()).st_mode), "Expected a regular local trace.")
            while self.through is None or self.count < self.through:
                line = f.readline(RECORD_LIMIT + 1)
                if not line:
                    break
                total += len(line)
                self.count += 1
                at = self.count
                require(total <= LOG_LIMIT and at <= 2_000_000 and len(line) <= RECORD_LIMIT,
                        "Trace or record exceeds audit limits.")
                digest.update(line)
                try:
                    event = json.loads(line.decode("utf-8-sig"), object_pairs_hook=unique)
                except (ValueError, RecursionError) as exc:
                    raise Invalid(f"Invalid JSONL record at line {at}.") from exc
                require(isinstance(event, dict), "Expected trace objects.")
                if event.get("type") == "compacted":
                    self.compactions += 1
                if event.get("type") != "response_item":
                    continue
                p = event.get("payload")
                require(isinstance(p, dict), "Invalid response item.")
                kind = p.get("type")
                require(isinstance(kind, str), "Missing trace item type.")
                ts = event.get("timestamp", "")
                require(isinstance(ts, str) and len(ts) <= 64 and (not ts or ts.isprintable()),
                        "Invalid event timestamp.")
                call = p.get("call_id")
                if kind == "message" and p.get("role") == "assistant":
                    yield Entry(at, ts, "message", sha(line), digest.hexdigest(),
                                _text(p.get("content"), "output_text"))
                elif kind in CALLS:
                    value = p.get("input") if kind == "custom_tool_call" else p.get("arguments")
                    body = value if isinstance(value, str) else ""
                    tool = p.get("name") if isinstance(p.get("name"), str) else ""
                    require(len(tool) <= 256 and (not tool or tool.isprintable()), "Invalid tool identifier.")
                    if isinstance(call, str) and call:
                        # Never use a duplicated ID to pair a return with the wrong request.
                        if call in seen:
                            calls[call] = None
                        else:
                            seen.add(call)
                            emits = bool(re.search(r"""\breading(?:\.py)?["']?\s+(?:[^;&|\n]{1,240}\s+)?--emit\b""", body))
                            calls[call] = at, sha(line), tool, emits, kind+"_output"
                    yield Entry(at, ts, "call", sha(line), digest.hexdigest(), body, tool=tool)
                elif kind in OUTPUTS and not scan:
                    self.outputs += 1
                    parent = calls.get(call) if isinstance(call, str) else None
                    if not parent or parent[-1] != kind:
                        self.orphans += 1
                        yield Entry(at, ts, "orphan", sha(line), digest.hexdigest())
                        continue
                    call_at, command_digest, tool, emits, _ = parent
                    text, images, failed = output(p.get("output"))
                    failed = failed or p.get("status") in ("failed", "cancelled", "incomplete") or p.get("is_error")
                    yield Entry(at, ts, "emitted" if emits else "return", sha(line),
                                digest.hexdigest(), text, tuple(images), call_at, command_digest,
                                tool, not failed)
        require(self.count and (self.through is None or self.through == self.count),
                "The trace ends before the requested cutoff.")
        self.digest = digest.hexdigest()

    def meta(self):
        return dict(through=self.count, sha256=self.digest, compactions=self.compactions,
                    returns=self.outputs, unpaired_returns=self.orphans)


def candidates(path, through=None):
    """Locate potential claims for review. Neither the scanner nor keywords establish a claim."""
    trace = Trace(path, through)
    rows = []
    for entry in trace.items(scan=True):
        if entry.kind != "message" and entry.tool not in ("exec", "exec_command", "send_message_to_user_async", "apply_patch"):
            continue
        for found in CANDIDATE.finditer(entry.text):
            start = max(0, found.start()-72)
            nearby = re.split(r"[。！\n]", entry.text[start:found.start()])[-1] + entry.text[found.start():found.end()+10]
            reason = "note_candidate" if entry.kind == "call" else "statement_candidate"
            if QUALIFIED.search(nearby):
                reason = "qualified_or_planned"
            rows.append(dict(at=entry.at, timestamp=entry.ts, origin=entry.kind, word=found.group(),
                             classification=reason, offset=found.start(), record_sha256=entry.digest))
            require(len(rows) <= 20_000, "Too many candidates. Use a smaller trace.")
    return dict(kind="reading", mode="scan", status="review", rows=rows,
                trace=dict(through=trace.count, sha256=trace.digest), count=len(rows))
