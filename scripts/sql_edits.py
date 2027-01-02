"""Small, enumerable SQL edits. This module never receives expected results."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
import re

if __package__:
    from .result_io import require
else:
    from result_io import require

# Only the supported syntax is considered. Literals and comments are single tokens.
TOKEN = re.compile(
    r"(?P<space>\s+)|(?P<comment>--[^\r\n]*|/\*[\s\S]*?\*/)"
    r"|(?P<literal>'(?:[^']|'')*')|(?P<quoted>\"(?:[^\"]|\"\")*\")"
    r"|(?P<word>[^\W\d]\w*)|(?P<number>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"|(?P<op><=|>=|<>|!=|\|\||::|[.,;=*+\-/%<>()])"
)
FORBIDDEN = set("""
    ALTER ATTACH BEGIN CALL CHECKPOINT COMMIT COPY CREATE DELETE DESCRIBE DETACH DROP EXECUTE
    EXPORT EXPLAIN FOR IMPORT INSERT INSTALL INTO LOAD MERGE PRAGMA PREPARE RECURSIVE REPLACE
    RESET ROLLBACK SECRET SET SHOW SUMMARIZE TRUNCATE UPDATE USE VACUUM WRITE
""".split())
FUNCTIONS = set("""
    ABS AVG CAST CEIL CEILING COALESCE COUNT DATE DATE_TRUNC DATETIME EXTRACT FLOOR GREATEST
    IFNULL JULIANDAY LAG LEAD LEAST LENGTH LOWER MAX MIN NULLIF RANK REGEXP_MATCHES ROUND
    ROW_NUMBER STRFTIME SUBSTR SUBSTRING SUM TIME TRIM UPPER
""".split())
# These words can precede an opening parenthesis without naming a function.
GROUPING = set("""
    SELECT AS EXISTS IN NOT AND OR WHERE ON BY FROM JOIN OVER HAVING WHEN THEN ELSE
    DISTINCT ALL CASE UNION WITH FILTER BETWEEN VALUES GROUP ORDER
""".split())
RESERVED = GROUPING | FORBIDDEN | set("""
    LEFT RIGHT INNER OUTER FULL CROSS OFFSET LIMIT USING EXCEPT INTERSECT NATURAL
""".split())


@dataclass(frozen=True)
class Token:
    kind: str
    raw: str
    start: int
    end: int

    @property
    def name(self):
        return self.raw.upper() if self.kind == "word" else self.raw


def tokenize(sql):
    require(isinstance(sql, str) and 0 < len(sql.encode("utf-8")) <= 16_384 and "\0" not in sql,
            "Expected one short UTF-8 SELECT.")
    result = []
    pos = 0
    while pos < len(sql):
        match = TOKEN.match(sql, pos)
        require(match is not None, "Unsupported SQL token or unterminated string.")
        kind, value = match.lastgroup, match.group()
        if kind == "comment":
            require(not (value.startswith("/*") and "/*" in value[2:]), "Nested comments are unsupported.")
        elif kind != "space":
            require(not sql.startswith("/*", pos), "Unclosed SQL comment.")
            result.append(Token(kind, value, pos, match.end()))
        pos = match.end()
    if result and result[-1].name == ";":
        result.pop()
    require(result and len(result) <= 2048 and result[0].name in ("SELECT", "WITH"),
            "Use one SELECT or nonrecursive WITH query.")
    names = [x.name for x in result]
    require("SELECT" in names and ";" not in names and not FORBIDDEN.intersection(names),
            "Only one read-only query is supported.")
    for i, token in enumerate(result[:-1]):
        nxt = result[i+1]
        if nxt.name == "(" and token.kind in ("word", "quoted"):
            require(token.name in GROUPING | FUNCTIONS, "Function outside the supported SQL subset.")
        if token.name in ("FROM", "JOIN"):
            require(nxt.name == "(" or nxt.kind in ("word", "quoted"), "Use named tables only.")
    return result


@dataclass(frozen=True, order=True)
class Edit:
    start: int
    end: int
    rule: str
    replacement: str

    def describe(self, sql):
        return dict(rule=self.rule, line=sql.count("\n", 0, self.start)+1,
                    old=sql[self.start:self.end], new=self.replacement)


def _aliases(tokens, schema):
    # Ambiguous bindings (e.g. two subqueries reusing the same alias) get no edits.
    result = {}
    tables = {k.upper(): v for k, v in schema.items()}
    for i, tok in enumerate(tokens[:-1]):
        if tok.name not in ("FROM", "JOIN"):
            continue
        table = tokens[i+1]
        if table.name not in tables:
            continue
        j = i + 2
        if j < len(tokens) and tokens[j].name == "AS":
            j += 1
        alias = table
        if j < len(tokens) and tokens[j].kind == "word" and tokens[j].name not in RESERVED:
            alias = tokens[j]
        result[alias.name] = None if alias.name in result else (alias.raw, tables[table.name])
    return {k: v for k, v in result.items() if v is not None}


def propose(sql, schema):
    tokens = tokenize(sql)
    words = [t.name for t in tokens]
    aliases = _aliases(tokens, schema)
    dates = [(alias, name) for alias, fields in aliases.values()
             for name, kind in fields.items() if kind == "DATE"]
    edits = set()
    for i, token in enumerate(tokens):
        window = words[i:i+8]
        if window[:2] == ["LEFT", "JOIN"] or window[:3] == ["LEFT", "OUTER", "JOIN"]:
            end = tokens[i + (1 if window[1] == "OUTER" else 0)].end
            if "/*" not in sql[token.start:end] and "--" not in sql[token.start:end]:
                edits.add(Edit(token.start, end, "require_join_match", "INNER"))
        if token.name in ("<", ">", "<=", ">="):
            other = {"<": "<=", ">": ">=", "<=": "<", ">=": ">"}[token.name]
            edits.add(Edit(token.start, token.end, "include_or_exclude_boundary", other))
        if token.name in ("LOWER", "UPPER") and window[1:2] == ["("] and len(window) >= 5:
            j = i+2
            k = j+2 if window[3:4] == ["."] else j
            if (k+2 < len(tokens) and tokens[j].kind == tokens[k].kind == "word"
                    and words[k+1] == ")" and words[k+2] in ("LIKE", "GLOB", "=")):
                expr = sql[token.start:tokens[k+1].end]
                if "--" not in expr and "/*" not in expr:
                    edits.add(Edit(token.start, tokens[k+1].end, "preserve_case",
                                   sql[tokens[j].start:tokens[k].end]))
        # Limit substitutions to simple, qualified DATE fields used in a predicate.
        if (len(window) >= 4 and token.name in aliases and window[1] == "."
                and window[3] in {"BETWEEN", "=", ">", ">=", "<", "<="}
                and any((a.upper(), b.upper()) == (token.name, window[2]) for a, b in dates)):
            span = sql[token.start:tokens[i+2].end]
            if "/*" in span or "--" in span:
                continue
            for alias, field in dates:
                if (alias.upper(), field.upper()) != (token.name, window[2]):
                    edits.add(Edit(token.start, tokens[i+2].end, "date_field", alias+"."+field))
        require(len(edits) <= 32, "Too many possible edits. Reduce the query before searching.")
    return sorted(edits)


def apply(sql, edits):
    for edit in sorted(edits, reverse=True):
        sql = sql[:edit.start] + edit.replacement + sql[edit.end:]
    return sql


def variants(sql, edits, size):
    seen = set()
    for group in combinations(edits, size):
        if any(a.end > b.start for a, b in zip(group, group[1:])):
            continue
        other = apply(sql, group)
        if other not in seen:
            seen.add(other)
            yield group, other
