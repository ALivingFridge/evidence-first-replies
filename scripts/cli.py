"""Public CLI. The standalone Skill engines run in isolated child interpreters."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
if __package__:
    from . import messages, terminal, receipt, paired, table_diff, sql_checks, reading
else:
    sys.path.insert(0, str(HERE))
    import messages
    import terminal
    import receipt
    import paired
    import table_diff
    import sql_checks
    import reading


COMMANDS = {
    "reading": ("check returned text, figures and quote anchors before a claim", "核对声明前已返回的原文、图像和引文位置"),
    "demo": ("check a bundled presentation against its CSV ledger", "用内置 PPT 和 CSV 演示核验"),
    "sql": ("check a SELECT, try edits and rerun separate cases", "核验查询、尝试有限修改并用保留样例复查"),
    "diff": ("compare CSV or JSON tables and explain moved rows", "按行序和唯一键核对 CSV 或 JSON 表"),
    "paired": ("audit two CSV selections by sample ID", "按样本编号核对两组实验记录"),
    "check": ("run a JSON verification plan", "按 JSON 清单核验"),
    "chart": ("compare an editable PowerPoint chart and its workbook with a CSV", "核对原生图表、内嵌工作簿与 CSV"),
    "form": ("compare a Word or PowerPoint file with its template and fields", "对照模板与字段核验 Word 或 PPT"),
    "copies": ("compare files in a folder or ZIP with their originals", "按清单比对文件夹或 ZIP 内的副本"),
    "probe": ("inspect stored Office or ZIP structure without a ledger", "检查 Office 或 ZIP 结构，不使用外部台账"),
}
# Pin the three shared, synthetic source fixtures. A different plan or ledger must
# never turn the demo into a successful check of arbitrary local material.
SAMPLE = {
    "check.json": "83557352341c5aafc8aaab0ee50c2713d41d0e180d310f20bca8df242e788f95",
    "dispatch.pptx": "1a376f07a4fee4ef6c68e91476784ba577a1e0e37808ce98617653a35266539e",
    "ledger.csv": "5aad6c6db9feaf8ff916526eded0f4830030cb6e251b116ad6f2902787d7f31d",
}


def parse(argv):
    finder = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    finder.add_argument("--lang", default="en")
    zh = finder.parse_known_args(argv)[0].lang in ("zh", "zh-CN")
    def tr(en, cn):
        return cn if zh else en

    shared = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    shared.add_argument("--lang", choices=("en", "zh", "zh-CN"), help=tr("diagnostic language (default en)", "诊断语言，默认英文"))
    shared.add_argument("--json", action="store_true", help=tr("full JSON, including matches", "输出完整 JSON，包含一致项"))
    shared.add_argument("--text", action="store_true", help=tr("readable text even when piped", "输出可读摘要，包括重定向时"))
    shared.add_argument("--html", metavar="NEW.html", help=tr("save a new offline report", "另存离线报告，不覆盖原件"))
    shared.add_argument("--redact", action="store_true", help=tr("counts only in HTML. stdout remains private.", "HTML 只保留汇总，终端不脱敏"))

    p = argparse.ArgumentParser(
        prog="efr", parents=[shared], allow_abbrev=False,
        description=tr("Check saved files against source records. Try: efr demo", "依据原始记录核对文件。试用 efr demo"),
        epilog=tr("Checks use text in a terminal and JSON when piped. Demo uses text unless given --json.",
                  "交互终端默认显示摘要，重定向输出为 JSON。演示默认显示文字。"),
    )
    p.add_argument("--version", action="version", version="%(prog)s " + messages.VERSION)
    subs = p.add_subparsers(dest="cmd", required=True)
    for cmd, desc in COMMANDS.items():
        c = subs.add_parser(cmd, parents=[shared], help=tr(*desc), description=tr(*desc), allow_abbrev=False)
        if cmd in {"check", "chart", "form", "copies"}:
            c.add_argument("--root", default=".", help=tr("directory containing the inputs", "输入文件的根目录"))
        if cmd not in {"copies", "probe", "paired", "sql", "diff", "reading"}:
            c.add_argument("--write-new", metavar="NEW_FILE", help=tr("save and recheck a corrected copy (requires lxml)", "另存修复副本并复查，需要 lxml"))
        if cmd == "reading":
            reading.arguments(c, tr)
            c.epilog = tr("Try efr reading --demo", "试用 efr reading --demo --lang zh")
        elif cmd in ("sql", "diff"):
            (sql_checks if cmd == "sql" else table_diff).arguments(c, tr)
            c.epilog = tr(f"Try efr {cmd} --demo", f"试用 efr {cmd} --demo --lang zh")
        elif cmd == "paired":
            paired.arguments(c, tr)
            c.epilog = tr("Example  efr paired a.csv b.csv --id task --outcome passed",
                          "示例  efr paired a.csv b.csv --id task --outcome passed")
        elif cmd == "demo":
            c.epilog = tr("Exit 0 means the two planted errors were detected. No inputs are changed.",
                          "退出码 0 表示识别出两处预设差异。输入文件保持不变。")
        elif cmd == "check":
            c.add_argument("plan", help=tr("UTF-8 JSON plan, or - for stdin", "UTF-8 JSON 清单，- 表示标准输入"))
        elif cmd == "chart":
            for name in ("file", "csv", "key", "value"):
                c.add_argument(name)
            c.add_argument("--slide", required=True, type=int, help=tr("slide number, starting at 1", "幻灯片编号，从 1 开始"))
            c.add_argument("--series", default=1, type=int, help=tr("series number, starting at 1", "系列编号，从 1 开始"))
            c.add_argument("--part", help=tr("chart XML part for slides with multiple charts", "同页多图时指定图表 XML 部件"))
            c.add_argument("--where", action="append", default=[], metavar="FIELD=VALUE", help=tr("filter rows (repeatable)", "筛选行，可重复"))
            c.add_argument("--op", choices=("unique", "sum", "count"), default="unique", help=tr("aggregate by key", "按键汇总"))
        elif cmd == "form":
            for name in ("file", "template", "fields"):
                c.add_argument(name)
        elif cmd == "copies":
            c.add_argument("file")
            c.add_argument("manifest", help=tr("CSV with path and source columns", "含 path 和 source 列的 CSV"))
            c.add_argument("--exact", action="store_true", help=tr("also detect extra files", "同时检查额外文件"))
        else:
            c.add_argument("files", nargs="+", metavar="FILE")
            c.add_argument("--before", metavar="BASELINE", help=tr("baseline for one Office file", "单个 Office 文件的对照原稿"))
    a = p.parse_args(argv)
    if a.cmd == "reading":
        reading.validate(p, a)
    if getattr(a, "text", False) and getattr(a, "json", False):
        p.error(tr("choose --text or --json", "--text 和 --json 只能选一个"))
    if getattr(a, "redact", False) and not getattr(a, "html", None):
        p.error(tr("--redact requires --html", "--redact 需要 --html"))
    if a.cmd == "probe" and (len(a.files) > 32 or (a.before is not None and
            (len(a.files) != 1 or Path(a.files[0]).suffix.lower() not in {".pptx", ".xlsx", ".docx"}))):
        p.error(tr("probe accepts up to 32 files, or one Office file with --before", "最多检查 32 个文件，对照模式需指定一个 Office 文件"))
    a.lang = "zh" if getattr(a, "lang", "en") in ("zh", "zh-CN") else "en"
    return a


def demo_root():
    # The Office demo uses the same three files in wheels and source checkouts.
    root = HERE.parent / "examples" if HERE.name == "scripts" else HERE / "samples"
    for name, expected in SAMPLE.items():
        path = root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 100_000:
            raise ValueError("The bundled sample is missing or invalid. Reinstall the package.")
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("The bundled sample changed. Run 'efr check' for custom inputs.")
    return str(root)


def engine_args(a):
    """Pass normalized options before -- so a file name can never become a flag."""
    if a.cmd == "probe":
        args = [f"--before={a.before}"] if a.before is not None else []
        return ["ooxml_probe.py", *args, "--", *a.files]
    root = demo_root() if a.cmd == "demo" else a.root
    flags = [f"--root={root}", "--json"]
    if getattr(a, "write_new", None) is not None:
        if not a.write_new.strip():
            raise ValueError("Choose a new output path.")
        flags.append(f"--write-new={a.write_new}")
    if a.cmd in {"demo", "check"}:
        file = str(Path(root) / "check.json") if a.cmd == "demo" else a.plan
        return ["delivery.py", *flags, "--", file]
    if a.cmd == "chart":
        files = [a.file, a.csv, a.key, a.value]
        flags.extend([f"--slide={a.slide}", f"--series={a.series}", f"--op={a.op}"])
        flags.extend(f"--where={pair}" for pair in a.where)
        if a.part is not None:
            flags.append(f"--part={a.part}")
    elif a.cmd == "form":
        files = [a.file, a.template, a.fields]
    else:
        files = [a.file, a.manifest]
        if a.exact:
            flags.append("--exact")
    return ["quick.py", a.cmd, *flags, "--", *files]


def confirm_demo(r):
    checks = [(x.get("actual"), x.get("expect"), x["status"]) for x in r["items"]]
    return (r["files_sha256"] == {k: SAMPLE[k] for k in ("dispatch.pptx", "ledger.csv")}
            and r["plan_sha256"] == SAMPLE["check.json"]
            and r["status"] == "mismatch"
            and r["counts"] == {"match": 1, "mismatch": 2, "unknown": 0}
            and checks == [(["18", "12"], "18", "mismatch"),
                           (["24", "24"], "24", "match"),
                           (["19", "19"], "16", "mismatch")])


def evaluate(a):
    if a.cmd == "reading":
        return reading.evaluate(a)
    if a.cmd in ("sql", "diff"):
        return (sql_checks if a.cmd == "sql" else table_diff).evaluate(a)
    if a.cmd == "paired":
        return paired.evaluate(a)
    script, *args = engine_args(a)
    child = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE / script), *args],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # Do not reinterpret a crash or an unexpected stream as a passing report.
    if child.returncode not in (0, 1, 2, 4):
        raise ValueError("The verifier stopped unexpectedly. No result was confirmed.")
    try:
        r = json.loads(child.stdout)
    except (ValueError, UnicodeError):
        raise ValueError("The verifier returned no valid result.") from None
    code = child.returncode
    if a.cmd == "demo" and "items" in r:
        verified = confirm_demo(r)
        r["demo"] = {"synthetic": True, "verified": verified}
        if not verified:
            r["error"] = "Unexpected demo result. Check the installation."
            code = 2
        elif code == 1:
            code = 0
    messages.localize(r, a.lang)
    return r, code


def save_receipt(a, report, code):
    """Write only a user-requested, fresh local file. Never open a browser."""
    path = Path(a.html)
    is_probe = a.cmd == "probe"
    try:
        if is_probe and any(path.resolve() == Path(f).resolve() for f in [*a.files, a.before] if f):
            raise ValueError("Choose a report path different from the input paths.")
        raw = receipt.render(report, a.lang, getattr(a, "redact", False)).encode("utf-8", "replace")
        receipt.write_new(path, raw)
        if is_probe:
            report["receipt"] = dict(status="written", sha256=sha256(raw).hexdigest(),
                                     bytes=len(raw), redacted=getattr(a, "redact", False))
    except (OSError, ValueError, RuntimeError) as exc:
        message = str(exc)
        if isinstance(exc, FileExistsError):
            message = ("文件已存在，请指定新的报告文件名。" if a.lang == "zh"
                       else "A file with this name already exists. Choose a new report path.")
        if is_probe:
            report["receipt"] = dict(status="unwritten", error=type(exc).__name__, message=message)
        else:
            report["html_issue"] = message
        if is_probe or a.cmd == "reading" or code == 0:
            code = 3
    return code


def main(argv=None):
    a = parse(sys.argv[1:] if argv is None else argv)
    if a.cmd == "reading" and a.emit is not None:
        return reading.output_units(a)
    try:
        report, code = evaluate(a)
    except (OSError, ValueError, RuntimeError) as exc:
        report, code = {"status": "unknown", "error": messages.diagnostic(str(exc), a.lang)}, 2
    html = getattr(a, "html", None)
    if html is not None and "error" not in report:
        code = save_receipt(a, report, code)
    verbose = getattr(a, "json", False)
    demo = a.cmd == "demo" or (a.cmd in ("paired", "diff", "sql", "reading") and a.demo)
    readable = getattr(a, "text", False) or (not verbose and (demo or sys.stdout.isatty()))
    if readable:
        output = terminal.render(report, a.lang, html)
    else:
        if not verbose and "items" in report:
            report["items"] = [x for x in report["items"] if x["status"] != "match"]
        output = json.dumps(report, ensure_ascii=False, indent=2 if verbose or a.cmd == "probe" else None)
    try:
        print(output)
    except UnicodeEncodeError:
        sys.stdout.buffer.write((output + "\n").encode("utf-8", errors="backslashreplace"))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
