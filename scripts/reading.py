"""Local reading receipts. Run directly for the Skill or with 'efr reading'."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if __package__:
    from . import reading_log as log, reading_sources as src, reading_audit as engine, result_io as io
else:
    sys.path.insert(0, str(HERE))
    import reading_log as log
    import reading_sources as src
    import reading_audit as engine
    import result_io as io

SAMPLE = {
    "reading-plan.json": "a7dca44ddac003836fa5d9d2053140adade1efbaa33c09b970a6eaecf3ff0c40",
    "reading-trace.jsonl": "7a89b8a19225ef1a83bdc8b59f4b9dc296dab77d82f87263debab48d9b9639f8",
    "field-note.txt": "041fe06e6cf7bc19cb53c4eb02219d336eb367d574d7214edd9d2a410fa26460",
    "panels.json": "9caf9999917655e878a3525178324c154479cc2b4cd411ea5341271b38bcd92d",
}


def arguments(p, tr):
    p.add_argument("plan", nargs="?", metavar="PLAN.json", help=tr("explicit claim and source map", "显式声明和原文清单"))
    group = p.add_mutually_exclusive_group()
    group.add_argument("--demo", action="store_true", help=tr("check the synthetic trace", "用合成记录演示核验"))
    group.add_argument("--scan", action=io.Once, metavar="TRACE", help=tr("locate possible claims only", "定位待复核的声明，不作判断"))
    group.add_argument("--emit", action=io.Once, metavar="FILE", help=tr("print tagged source units", "输出带版本和位置的原文"))
    group.add_argument("--at", type=int, action=io.Once, metavar="N", help=tr("single assistant claim at record N", "直接核验第 N 条助手声明"))
    p.add_argument("--log", action=io.Once, metavar="TRACE", help=tr("explicit local JSONL file", "指定本地 JSONL 记录"))
    p.add_argument("--bind", action="append", metavar="ID=FILE", help=tr("supply a local source, repeatable", "绑定本地原件，可重复"))
    p.add_argument("--marker", action=io.Once, help=tr("exact text for --at", "--at 所在行的一段原话"))
    p.add_argument("--range", action=io.Once, metavar="1-3,7", help=tr("inclusive scope for --emit or --at", "输出或直接核验的行号、页码范围"))
    p.add_argument("--format", choices=("lines", "pages", "pdf"), action=io.Once, help=tr("type for --emit or --at", "输出或直接核验的原件类型"))
    p.add_argument("--through", action=io.Once, type=int, metavar="N", help=tr("end --scan or --at at record N", "只扫描或直接核验到第 N 行"))
    p.add_argument("--ledger", action=io.Once, metavar="NEW.json", help=tr("save the private audit and read it back", "另存私有证据台账，写后回读"))


def validate(p, a):
    if sum(x is not None for x in (a.plan, a.at, a.scan, a.emit)) + int(a.demo) != 1:
        p.error("Choose a plan, --at, --demo, --scan or --emit.")
    if (a.at is not None or a.plan is not None) != (a.log is not None):
        p.error("Use --log with a plan or --at.")
    if a.bind and not a.log:
        p.error("Use --bind with an audit.")
    if (a.at is not None) != (a.marker is not None) or (a.at is not None and len(a.bind or []) != 1):
        p.error("Use --at with --marker and exactly one --bind ID=FILE.")
    if a.through is not None and a.at is None and a.scan is None:
        p.error("Use --through with --at or --scan. Other audits use the plan cutoff.")
    if (a.range is not None or a.format is not None) and a.at is None and a.emit is None:
        p.error("Use --range and --format with --emit or --at.")
    if a.emit is not None and any(getattr(a, k, False) for k in ("ledger", "text", "json", "html", "redact")):
        p.error("--emit prints only tagged source text.")
    if a.scan is not None and getattr(a, "html", None):
        p.error("Use --ledger or --json for triage. HTML requires a claim audit.")


def output_units(a):
    try:
        for line in src.emit(a.emit, a.range, a.format):
            print(line)
    except (OSError, ValueError, RuntimeError) as err:
        print(f"Unable to emit source units. {err}", file=sys.stderr)
        return 2
    return 0


def sample():
    here = HERE.parent / "examples" if HERE.name == "scripts" else HERE / "samples"
    for name, digest in SAMPLE.items():
        io.require(io.digest(io.read(here / name, 64_000)) == digest, "Bundled reading fixture changed.")
    return here / "reading-plan.json", here / "reading-trace.jsonl"


def _direct(a, paths):
    key, path = next(iter(paths.items()))
    doc = dict(id=key, format=a.format or ("pdf" if path.suffix.lower() == ".pdf" else "lines"))
    if a.range is not None:
        doc["scope"] = a.range
    return dict(version=1, through=a.through, documents=[doc],
                claims=[dict(id="C1", type="text", doc=key, at=a.at, marker=a.marker)])


def _demo_ok(report):
    rows = {r["id"]: r for r in report["claims"]}
    return (report["counts"] == {"covered": 4, "gap": 2, "conflict": 1}
            and rows["C1"]["before"]["missing"] == [[7, 8]]
            and rows["C2"]["before"]["missing_images"] == ["evening"]
            and rows["C1"]["after"]["status"] == rows["C2"]["after"]["status"] == "covered"
            and rows["Q3"]["status"] == "conflict" and len(report["anchors"]) == 3)


def evaluate(a):
    if a.scan is not None:
        result, code = log.candidates(a.scan, a.through), 0
    else:
        sources = src.bindings(a.bind)
        if a.at is not None:
            plan, trace, folder = _direct(a, sources), a.log, Path(".")
        else:
            planfile, trace = sample() if a.demo else (Path(a.plan), a.log)
            plan, folder = io.parse_json(io.read(planfile)), planfile.parent
        result = engine.audit(plan, trace, folder, sources)
        code = {"covered": 0, "gap": 1, "conflict": 1, "unknown": 2}[result["status"]]
        if a.demo:
            io.require(_demo_ok(result), "Unexpected reading demo result.")
            result["demo"] = dict(synthetic=True, verified=True)
            code = 0
    if a.ledger is not None:
        try:
            raw = (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode()
            saved = io.save(a.ledger, raw, ".json")
            result["ledger"] = dict(status="written", bytes=len(saved), sha256=io.digest(saved))
        except (OSError, ValueError, RuntimeError) as exc:
            result["ledger"] = dict(status="unwritten", error=type(exc).__name__)
            code = 3
    return result, code


def main(argv=None):
    p = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    arguments(p, lambda en, zh: en)
    a = p.parse_args(argv)
    validate(p, a)
    if a.emit is not None:
        return output_units(a)
    try:
        r, code = evaluate(a)
    except (ValueError, OSError, RuntimeError) as err:
        r, code = dict(status="unknown", error=str(err)), 2
    print(json.dumps(r, ensure_ascii=True, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
