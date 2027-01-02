"""Evidence-gated SQL repair. Select edits on tests, then check the fixed choice on holdouts."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

if __package__:
    from . import result_io as files, sql_engine, sql_edits
else:
    import result_io as files
    import sql_engine
    import sql_edits

require = files.require
PLAN_HASH = "f69cd2f9037d0a708c26efa97f7f86fb4c1f16c8a13b59841dfcd26fe838bb09"
QUERY_HASH = "18b04ebfdcb6206dc24b29c48385673b2e2247780b073689bdedd9c1b688dd82"
MAX_CANDIDATES = 64
ERRORS = (OSError, ValueError, ArithmeticError, RecursionError)


def arguments(p, tr):
    p.add_argument("plan", nargs="?", help=tr("local trusted JSON plan", "本地可信 JSON 计划"))
    p.add_argument("--demo", action="store_true", help=tr("two synthetic shipping mistakes", "合成发货示例中的两处错误"))
    p.add_argument("--query", action=files.Once, metavar="FILE.sql",
                   help=tr("override the plan's SQL input", "改用指定 SQL 文件"))
    p.add_argument("--db", action="append", metavar="NAME=PATH",
                   help=tr("frozen DuckDB holdout, repeatable", "只读 DuckDB 复查库，可重复"))
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--search", action="store_true", help=tr("try bounded SQL edits locally", "在本地尝试有限的 SQL 修改"))
    mode.add_argument("--candidate", action=files.Once, metavar="FILE.sql",
                      help=tr("check one proposed query", "复查一份候选查询"))
    p.add_argument("--write-new", action=files.Once, metavar="NEW.sql",
                   help=tr("save a verified copy, implies search unless --candidate is given",
                           "另存通过复查的副本，未指定候选时自动尝试修复"))


def read_query(path):
    require(path.suffix.lower() == ".sql", "Expected a .sql file.")
    content = files.read(path, 16384)
    sql = content.decode("utf-8-sig")
    sql_edits.tokenize(sql)
    return sql, files.digest(content)


def summary(checks):
    counts = Counter(x["status"] for x in checks)
    return {key: counts[key] for key in ("match", "mismatch", "unknown")}


def passed(checks):
    return bool(checks) and all(c["status"] == "match" for c in checks)


def witness(plan, checks):
    wrong = [item for item in checks if item["status"] == "mismatch"]
    if not wrong:
        return None
    # This is the smallest supplied failing fixture, not a globally minimal database.
    item = min(wrong, key=lambda x: x["input_rows"] if x["input_rows"] is not None else float("inf"))
    case = plan.cases[item["name"]]
    result = dict(case=item["name"], input_rows=item["input_rows"], reason=item["comparison"]["reason"],
                  examples=item["comparison"]["examples"][:3])
    if item["input_rows"] is not None and item["input_rows"] <= 20:
        result["tables"] = case["source"]["tables"]
        result["schema"] = plan.schema
        if len(case["expected"].rows) <= 20:
            result["expected"] = case["expected"].rows
    return result


def choose(runner, sql, tests, manual):
    """Holdout input and outcomes are never used for candidate selection."""
    attempts = []
    report = dict(status="blocked", mode="candidate" if manual else "search", attempts=attempts)
    rules = [] if manual else sql_edits.propose(sql, runner.plan.schema)
    if not manual:
        report["available_edits"] = len(rules)
    for depth in ([1] if manual else [1, 2]):
        variants = [((), manual)] if manual else sql_edits.variants(sql, rules, depth)
        winners = []
        for group, candidate in variants:
            if len(attempts) == MAX_CANDIDATES:
                report.update(reason="budget")
                return report, None
            checks = runner.run(candidate, tests, compact=True)
            attempt = dict(edits=[e.describe(sql) for e in group], counts=summary(checks),
                           failed=[x["name"] for x in checks if x["status"] != "match"],
                           sha256=files.digest(candidate.encode()))
            attempts.append(attempt)
            if passed(checks):
                winners.append((attempt, candidate))
        if len(winners) > 1:
            report.update(reason="ambiguous", tied=len(winners))
            return report, None
        if winners:
            selected, candidate = winners[0]
            report.update(selected=selected)
            return report, candidate
    report.update(reason="candidate_failed" if manual else "no_solution")
    return report, None


def evaluate_plan(args):
    if args.demo:
        require(args.plan is None and args.query is None and not args.db,
                "The SQL demo uses fixed fixture files.")
        path = files.sample_dir() / "shipping.json"
    else:
        require(args.plan and args.plan.strip(), "Provide a plan or --demo.")
        path = Path(args.plan)
    raw = files.read(path)
    data = files.parse_json(raw)
    plan = sql_engine.Plan(data, sql_engine.inputs(args.db))
    name = data["query"]
    require(isinstance(name, str) and name == Path(name).name and name.strip(),
            "Specify a sibling .sql filename in the plan.")
    file = path.parent / name if args.query is None else Path(args.query)
    sql, digest = read_query(file)
    if args.demo:
        require(files.digest(raw) == PLAN_HASH and digest == QUERY_HASH, "The SQL demo changed.")
    manual = None
    if args.candidate is not None:
        manual, _ = read_query(Path(args.candidate))
        require(manual != sql, "Candidate and original SQL are identical.")
    repair = args.demo or args.search or manual is not None or args.write_new is not None
    tests = [k for k, case in plan.cases.items() if case["phase"] == "test"]
    held = [k for k, case in plan.cases.items() if case["phase"] == "holdout"]
    with sql_engine.Runner(plan) as runner:
        base_tests = runner.run(sql, tests)
        chosen = None
        attempt = dict(status="blocked", attempts=[])
        if repair:
            if any(c["status"] == "unknown" for c in base_tests):
                attempt["reason"] = "unknown"
            elif passed(base_tests):
                attempt["reason"] = "no_test_failure"
            elif not held:
                attempt["reason"] = "no_holdout"
            else:
                attempt, chosen = choose(runner, sql, tests, manual)
        # Selection is final at this point. A failed holdout never starts a new search.
        base = base_tests + runner.run(sql, held)
        totals = summary(base)
        status = "unknown" if totals["unknown"] else "mismatch" if totals["mismatch"] else "match"
        report = dict(kind="sql", schema=1, status=status, demo=args.demo,
                      plan_sha256=files.digest(raw), query_sha256=digest, query_file=file.name,
                      engine=plan.engine, engine_version=runner.version, policy=plan.policy.spec(),
                      columns=plan.columns, tests=len(tests), holdouts=len(held),
                      counts=totals, checks=base, witness=witness(plan, base))
        code = {"match": 0, "mismatch": 1, "unknown": 2}[status]
        if repair:
            report["repair"] = attempt
            if status == "match" and manual is None:
                attempt["status"] = "unchanged"
            elif passed(base_tests) and manual is not None:
                # Never return success for a requested alternative that was not evaluated.
                attempt["reason"] = "candidate_not_evaluated"
                code = 2
            if manual is not None and attempt.get("reason") == "candidate_failed":
                rejected = runner.run(manual, tests)
                attempt.update(checks=rejected, counts=summary(rejected), witness=witness(plan, rejected))
        if chosen is not None:
            checked = runner.run(chosen, tests + held)
            attempt.update(checks=checked, counts=summary(checked))
            if totals["unknown"]:
                attempt["reason"] = "unknown"
            elif not passed(checked):
                attempt["reason"] = "holdout_failed" if passed(checked[:len(tests)]) else "unstable"
                attempt["witness"] = witness(plan, checked)
            elif not totals["match"]:
                attempt["reason"] = "no_control"
            else:
                attempt.update(status="verified", sql=chosen, sha256=files.digest(chosen.encode()))
                code = 0
        if "checks" in attempt:
            by_case = {x["name"]: x["status"] for x in base}
            attempt["regressions"] = [x["name"] for x in attempt["checks"]
                                      if by_case[x["name"]] == "match" and x["status"] != "match"]

        def inputs_unchanged():
            return (files.digest(files.read(path)) == report["plan_sha256"]
                    and files.digest(files.read(file, 16384)) == digest and plan.stable()
                    and (manual is None or read_query(Path(args.candidate))[0] == manual))

        require(inputs_unchanged(), "An input changed during verification.")
        if args.write_new is not None:
            if attempt["status"] != "verified":
                return report, 4 if status != "unknown" else 2
            try:
                written = files.save(args.write_new, chosen.encode("utf-8"), ".sql")
                reread = runner.run(written.decode("utf-8"), tests + held)
                require(passed(reread) and inputs_unchanged(), "The saved copy or its inputs did not recheck.")
                attempt.update(status="saved", output=args.write_new, recheck=summary(reread),
                               output_sha256=files.digest(written))
            except ERRORS as exc:
                attempt.update(status="unwritten_or_unverified", reason=files.error_text(exc))
                return report, 4
        return report, code


def evaluate(args):
    try:
        return evaluate_plan(args)
    except ERRORS as exc:
        return dict(kind="sql", schema=1, status="unknown", error=files.error_text(exc)), 2
