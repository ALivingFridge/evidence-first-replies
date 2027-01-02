"""Shared input bounds, duplicate-aware JSON, and exclusive verification copies."""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
import math
import os
from hashlib import sha256
from pathlib import Path
import stat

MAX_BYTES = 24 * 1024 * 1024
MAX_ROWS = 100_000
MAX_CELLS = 1_000_000


class Invalid(ValueError):
    """An incomplete or ambiguous request. No positive verdict is available."""


def require(ok, message):
    if not ok:
        raise Invalid(message)


class Once(argparse.Action):
    def __call__(self, parser, namespace, value, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error(f"Specify {option_string} only once.")
        setattr(namespace, self.dest, value)


def sample_dir():
    here = Path(__file__).resolve().parent
    return here.parent / "examples" if here.name == "scripts" else here / "samples"


def digest(data):
    return sha256(data).hexdigest()


def read(path, limit=MAX_BYTES):
    require(str(path).strip(), "An input path is empty.")
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags), "rb") as f:
        meta = os.fstat(f.fileno())
        require(stat.S_ISREG(meta.st_mode), "Expected a regular file.")
        require(meta.st_size <= limit, "Input exceeds the byte limit.")
        data = f.read(limit + 1)
        require(len(data) <= limit, "Input exceeds the byte limit.")
        return data


def save(path, data, suffix):
    """Create a private file under an existing non-symlink directory, then reread it."""
    path = Path(path)
    require(path.suffix.lower() == suffix and ".." not in path.parts,
            f"Specify a new {suffix} filename without '..'.")
    require(len(data) <= MAX_BYTES, "Output exceeds the readback limit.")
    parent = os.open(path.anchor or ".", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parent.parts:
            if part == path.anchor:
                continue
            directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = directory
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(path.name, flags, 0o600, dir_fd=parent), "wb") as f:
            f.write(data)
        with os.fdopen(os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                               dir_fd=parent), "rb") as f:
            require(stat.S_ISREG(os.fstat(f.fileno()).st_mode), "Missing regular output file.")
            result = f.read(MAX_BYTES + 1)
        require(result == data, "The output changed during readback.")
        return result
    finally:
        os.close(parent)


def _unique(pairs):
    obj = dict(pairs)
    require(len(pairs) == len(obj), "Duplicate JSON property.")
    return obj


def _finite(value):
    number = float(value)
    require(math.isfinite(number) and Decimal(str(number)) == Decimal(value),
            "JSON number loses precision. Use a decimal string and an explicit numeric field.")
    return number


def parse_json(data):
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique,
                          parse_float=_finite, parse_constant=_finite)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise Invalid("Invalid UTF-8 JSON.") from exc


def check_fields(obj, required, optional=()):
    require(isinstance(obj, dict) and set(required) <= obj.keys()
            and obj.keys() <= set(required) | set(optional),
            "Missing or unknown fields. Check the documented schema.")


def names(values, allow_empty=False):
    require(isinstance(values, (list, tuple)) and (allow_empty or values)
            and all(isinstance(x, str) and x.strip() and "\0" not in x for x in values)
            and len(set(values)) == len(values), "Expected unique nonempty field names.")
    return tuple(values)


def scalar(value):
    return (value is None or type(value) in (int, bool)
            or (type(value) is float and math.isfinite(value))
            or (isinstance(value, str) and "\0" not in value
                and (value.isascii() or not any(0xD800 <= ord(c) <= 0xDFFF for c in value))))


def safe_rows(rows, width):
    require(isinstance(rows, (list, tuple)) and 1 <= width <= 512
            and len(rows) <= MAX_ROWS and len(rows) * width <= MAX_CELLS,
            "Table size exceeds the supported bounds.")
    for row in rows:
        require(isinstance(row, (list, tuple)) and len(row) == width
                and all(scalar(x) for x in row), "Invalid cell, row width or nested value.")


def error_text(exc):
    if isinstance(exc, FileExistsError):
        return "Output already exists. Choose a fresh path."
    if isinstance(exc, OSError):
        return f"File operation failed ({type(exc).__name__})."
    if isinstance(exc, Invalid):
        return str(exc)
    return "Invalid input or value outside the supported range."
