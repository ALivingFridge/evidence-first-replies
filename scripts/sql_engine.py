"""Local SELECT execution over typed fixtures or a separately supplied read-only database."""
from __future__ import annotations

from contextlib import ExitStack
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
from threading import Timer
from time import monotonic

if __package__:
    from . import result_io as files, table_diff, sql_edits
else:
    import result_io as files
    import table_diff
    import sql_edits

require = files.require
IDENT = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]{0,63}")
TYPES = {"INTEGER", "REAL", "TEXT", "DATE", "BOOLEAN"}
MAX_STEPS = 20_000_000


def identifier(value):
    require(isinstance(value, str) and IDENT.fullmatch(value) and
            not value.lower().startswith(("sqlite_", "duckdb_")), "Invalid table or field name.")


def validate_schema(schema):
    require(isinstance(schema, dict) and 1 <= len(schema) <= 24, "Declare 1 to 24 fixture tables.")
    for table, columns in schema.items():
        identifier(table)
        require(isinstance(columns, dict) and 1 <= len(columns) <= 64, "Invalid fixture columns.")
        for name, kind in columns.items():
            identifier(name)
            require(isinstance(kind, str) and kind in TYPES, "Unsupported fixture type.")
        require(len(set(k.lower() for k in columns)) == len(columns), "Ambiguous column names.")
    require(len(set(k.lower() for k in schema)) == len(schema), "Ambiguous table names.")


def validate_tables(data, schema):
    require(isinstance(data, dict) and data.keys() == schema.keys(), "Expected every declared fixture table.")
    count = 0
    for name, fields in schema.items():
        rows = data[name]
        files.safe_rows(rows, len(fields))
        count += len(rows)
        require(count <= 10_000, "Too many fixture rows.")
        for row in rows:
            for kind, value in zip(fields.values(), row):
                if value is None:
                    continue
                if kind == "INTEGER":
                    ok = type(value) is int and -(2**63) <= value < 2**63
                elif kind == "REAL":
                    ok = type(value) in (float, int) and math.isfinite(value)
                elif kind == "BOOLEAN":
                    ok = type(value) is bool
                elif kind == "DATE":
                    ok = isinstance(value, str) and date.fromisoformat(value).isoformat() == value
                else:
                    ok = isinstance(value, str)
                require(ok, "Fixture type mismatch.")
    return count


def setup(db, tables, schema, engine):
    types = dict(INTEGER="BIGINT", REAL="DOUBLE", BOOLEAN="BOOLEAN", TEXT="TEXT",
                 DATE="TEXT" if engine == "sqlite" else "DATE")
    for name, columns in schema.items():
        definition = ", ".join(f'"{key}" {types[value]}' for key, value in columns.items())
        db.execute(f'CREATE TABLE "{name}" ({definition})')
        if tables[name]:
            params = ", ".join("?" for _ in columns)
            db.executemany(f'INSERT INTO "{name}" VALUES ({params})', tables[name])


def fingerprint(path):
    p = Path(path)
    require(p.is_file() and not p.is_symlink() and not Path(str(path)+".wal").exists(),
            "Use a regular, offline DuckDB file without an active WAL.")
    sha = hashlib.sha256()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
        meta = os.fstat(stream.fileno())
        require(stat.S_ISREG(meta.st_mode), "Database is not a regular file.")
        while block := stream.read(1024 * 1024):
            sha.update(block)
    return sha.hexdigest()


def inputs(bindings):
    paths = {}
    for value in bindings or ():
        alias, sep, path = value.partition("=")
        identifier(alias)
        require(sep and path.strip() and alias not in paths, "Use --db NAME=PATH once per database.")
        paths[alias] = Path(path)
    return paths


class Plan:
    def __init__(self, obj, paths):
        files.check_fields(obj, ("version", "query", "schema", "columns", "cases"),
                           ("engine", "key", "numeric", "atol", "rtol", "ignore_order"))
        require(type(obj["version"]) is int and obj["version"] == 1, "Use SQL plan version 1.")
        self.engine = obj.get("engine", "sqlite")
        require(self.engine in ("sqlite", "duckdb"), "Choose sqlite or duckdb.")
        self.paths = paths
        self.schema = obj["schema"]
        validate_schema(self.schema)
        self.columns = files.names(obj["columns"])
        self.policy = table_diff.Policy(files.names(obj.get("key", []), True),
                                       obj.get("ignore_order", False),
                                       files.names(obj.get("numeric", []), True),
                                       obj.get("atol", "0"), obj.get("rtol", "0"))
        require(isinstance(obj["cases"], list) and 1 <= len(obj["cases"]) <= 32, "Declare 1 to 32 cases.")
        self.cases = {}
        self.sources = {}
        seen = set()
        used = set()
        for case in obj["cases"]:
            files.check_fields(case, ("name", "expected"), ("phase", "tables", "database"))
            name = case["name"]
            phase = case.get("phase", "test")
            require(isinstance(name, str) and name.strip() and len(name) <= 100 and name not in self.cases,
                    "Use unique case names.")
            require(phase in ("test", "holdout"), "Expected phase test or holdout.")
            require(("database" in case) ^ ("tables" in case), "Choose either fixture tables or a database.")
            if "database" in case:
                alias = case["database"]
                require(isinstance(alias, str) and alias in paths and self.engine == "duckdb" and phase == "holdout",
                        "Only a bound DuckDB file can serve as a database holdout.")
                used.add(alias)
                checks = fingerprint(paths[alias])
                self.sources[alias] = checks
                size = None
            else:
                size = validate_tables(case["tables"], self.schema)
                checks = files.digest(json.dumps(case["tables"], sort_keys=True, separators=(",", ":")).encode())
            require(checks not in seen, "Each case needs different input data.")
            seen.add(checks)
            expected = table_diff.Table(self.columns, case["expected"])
            # A faulty expectation invalidates the plan before any candidate executes.
            table_diff.compare(expected, expected, self.policy, 0)
            self.cases[name] = dict(phase=phase, expected=expected, source=case, size=size, sha256=checks)
        require(used == set(paths), "All database bindings must be used.")
        require(any(v["phase"] == "test" for v in self.cases.values()), "A test case is required.")

    def stable(self):
        return all(fingerprint(self.paths[key]) == digest for key, digest in self.sources.items())


def authorize(action, first, second, db, source):
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and (second or "").upper() in sql_edits.FUNCTIONS | {"LIKE", "GLOB"}:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def cell(x):
    if isinstance(x, (date, datetime)):
        return x.isoformat()
    if isinstance(x, Decimal):
        return str(x)
    require(files.scalar(x), "Unsupported cell in SQL output.")
    if isinstance(x, str):
        require(len(x) <= 131072, "SQL value too long.")
    return x


class Runner:
    """Reuse each case's independent connection. No model or external execution service."""

    def __init__(self, plan):
        self.plan = plan
        self.sessions = {}
        self.stack = ExitStack()
        self.engine = plan.engine
        self.errors = (sqlite3.Error,)
        self.version = sqlite3.sqlite_version
        if self.engine == "duckdb":
            try:
                import duckdb
            except ImportError as exc:
                raise files.Invalid("This plan needs the optional duckdb extra.") from exc
            self.duck = duckdb
            self.version = duckdb.__version__
            self.errors = (duckdb.Error,)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stack.close()

    def session(self, name):
        if name in self.sessions:
            return self.sessions[name]
        case = self.plan.cases[name]["source"]
        bound = "database" in case
        try:
            if self.engine == "sqlite":
                db = sqlite3.connect(":memory:", isolation_level=None)
                self.stack.callback(db.close)
                db.execute("PRAGMA temp_store=MEMORY")
                db.execute("PRAGMA trusted_schema=OFF")
            else:
                path = str(self.plan.paths[case["database"]]) if bound else ":memory:"
                db = self.duck.connect(path, read_only=bound, config={
                    "threads": "1", "enable_external_access": "false",
                    "autoinstall_known_extensions": "false", "autoload_known_extensions": "false",
                    "temp_directory": "", "memory_limit": "512MB",
                })
                self.stack.callback(db.close)
                access, external, spill = db.execute(
                    "SELECT current_setting('access_mode'), current_setting('enable_external_access'), "
                    "current_setting('temp_directory')").fetchone()
                require(not external and not spill and (not bound or access == "read_only"),
                        "The DuckDB session did not satisfy the read-only limits.")
            if not bound:
                setup(db, case["tables"], self.plan.schema, self.engine)
            if self.engine == "sqlite":
                db.execute("PRAGMA query_only=ON")
                db.set_authorizer(authorize)
                if hasattr(db, "setlimit"):
                    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024 * 1024)
                    db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 128)
            self.sessions[name] = db
            return db
        except self.errors as exc:
            raise files.Invalid("Unable to open the database or load the case.") from exc

    def execute(self, db, sql):
        timer = None
        if self.engine == "sqlite":
            remaining = MAX_STEPS // 1000
            deadline = monotonic() + 4

            def expired():
                nonlocal remaining
                remaining -= 1
                return remaining <= 0 or monotonic() > deadline

            db.set_progress_handler(expired, 1000)
        else:
            statements = db.extract_statements(sql)
            require(len(statements) == 1 and statements[0].type == self.duck.StatementType.SELECT,
                    "Expected a single DuckDB SELECT statement.")
            timer = Timer(6, db.interrupt)
            timer.daemon = True
            timer.start()
        try:
            cursor = db.execute(sql)
            width = len(cursor.description)
            require(0 < width <= 512, "Unsupported SQL result width.")
            values = []
            chars = 0
            while batch := cursor.fetchmany(256):
                n = len(values) + len(batch)
                require(n <= files.MAX_ROWS and n * width <= files.MAX_CELLS, "SQL result exceeds row or cell limit.")
                for row in batch:
                    cells = [cell(x) for x in row]
                    chars += sum(len(v) for v in cells if isinstance(v, str))
                    require(chars <= files.MAX_BYTES, "SQL text output too large.")
                    values.append(cells)
            return width, values
        finally:
            if timer is not None:
                timer.cancel()
                timer.join()
            else:
                db.set_progress_handler(None, 0)

    def run(self, sql, names, compact=False):
        sql_edits.tokenize(sql)
        checks = []
        for name in names:
            spec = self.plan.cases[name]
            db = self.session(name)
            item = dict(name=name, phase=spec["phase"], input_rows=spec["size"], sha256=spec["sha256"])
            try:
                width, values = self.execute(db, sql)
                columns = self.plan.columns if width == len(self.plan.columns) else tuple(
                    f"c{i+1}" for i in range(width))
                r = table_diff.compare(spec["expected"], table_diff.Table(columns, values),
                                       self.plan.policy, 0 if compact else 8)
                item.update(status=r["status"])
                if not compact:
                    item.update(comparison=r)
            except self.errors as exc:
                item.update(status="unknown", error=type(exc).__name__)
            except (files.Invalid, OverflowError, UnicodeError) as exc:
                item.update(status="unknown", error=files.error_text(exc))
            checks.append(item)
        return checks
