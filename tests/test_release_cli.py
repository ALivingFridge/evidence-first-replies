"""Run the new entry point like a user, outside the source checkout."""
import ast
import importlib.util
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "cli.py"
SAMPLE = ROOT / "examples"
CAN_REPAIR = importlib.util.find_spec("lxml") is not None


class ReleaseCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve() / "local review"
        self.work.mkdir()

    def invoke(self, *args, code=0, stdin=None, cli=CLI, columns=86):
        run = subprocess.run(
            [sys.executable, "-IB", "-X", "utf8", cli, *args], cwd=self.work,
            env=dict(os.environ, NO_COLOR="1", COLUMNS=str(columns)),
            capture_output=True, text=True, encoding="utf-8", input=stdin, timeout=30,
        )
        self.assertEqual(run.returncode, code, run.stderr[:300] + run.stdout[:500])
        return run.stdout

    def test_version_and_help(self):
        self.assertEqual(self.invoke("--version").strip(), "efr 0.4.0")
        self.assertIn("efr demo", self.invoke("--help"))
        for cmd in ("check", "chart", "probe", "copies", "demo", "form", "paired", "sql", "diff"):
            for lang in ("en", "zh"):
                result = self.invoke(cmd, "--lang", lang, "--help")
                self.assertIn("--html", result)
                self.assertIn("--text", result)

    def test_demo_is_real_and_does_not_write(self):
        out = self.invoke("demo")
        for keyword in ("North", "South", "West", "Workbook differs", "Both differ", "Demo passed"):
            self.assertIn(keyword, out)
        self.assertNotIn("\x1b", out)
        self.assertEqual(list(self.work.iterdir()), [])
        r = json.loads(self.invoke("demo", "--json"))
        self.assertEqual(r["status"], "mismatch")
        self.assertEqual(r["counts"], {"match": 1, "mismatch": 2, "unknown": 0})
        self.assertEqual(r["demo"], {"synthetic": True, "verified": True})
        self.assertEqual(r["items"][2]["actual"], ["19", "19"])
        self.assertEqual(r["items"][2]["expect"], "16")
        self.assertEqual(r["items"][0]["actual"], ["18", "12"])
        self.assertEqual(r["items"][0]["expect"], "18")

    def test_demo_ignores_current_directory(self):
        for name in ("ledger.csv", "check.json", "dispatch.pptx", "messages.py"):
            (self.work / name).write_text("not a valid fixture")
        self.assertIn("Demo passed", self.invoke("demo"))

    def test_tampered_and_missing_demo_input(self):
        local = self.work / "isolated"
        shutil.copytree(ROOT / "scripts", local / "scripts")
        shutil.copytree(SAMPLE, local / "examples")
        cli = local / "scripts/cli.py"
        ledger = local / "examples/ledger.csv"
        ledger.write_text("Site,Units\nSomewhere,0\n")
        self.assertIn("changed", self.invoke("demo", code=2, cli=cli))
        ledger.unlink()
        self.assertIn("missing", self.invoke("demo", code=2, cli=cli))

    def test_detected_mismatch_is_not_a_real_file_pass(self):
        demo = json.loads(self.invoke("demo", "--json"))
        actual = json.loads(self.invoke("check", str(SAMPLE / "check.json"), "--root", SAMPLE, "--json", code=1))
        demo.pop("demo")
        self.assertEqual(demo, actual)
        short = self.invoke("check", str(SAMPLE / "check.json"), "--root", SAMPLE, code=1)
        self.assertEqual([i["status"] for i in json.loads(short)["items"]], ["mismatch"] * 2)
        self.assertNotRegex(short, r"[\u4e00-\u9fff]")

    def test_display_language_and_machine_mode(self):
        zh = self.invoke("--lang", "zh-CN", "demo")
        self.assertIn("内嵌表不符", zh)
        self.assertIn("演示通过", zh)
        self.assertIn("实际", self.invoke("check", SAMPLE / "cells.json", "--root", SAMPLE, "--lang", "zh", "--text"))
        raw = self.invoke("--json", "form", "letter.docx", "template.docx", "fields.json", "--root", SAMPLE)
        self.assertEqual(json.loads(raw)["status"], "match")
        self.invoke("demo", "--html", "hello.html")
        self.assertIn("Matched", (self.work / "hello.html").read_text(encoding="utf-8"))
        self.invoke("--text", "demo", "--json", code=2)

    def test_english_errors_and_missing_sources(self):
        shutil.copyfile(SAMPLE / "dispatch.pptx", self.work / "dispatch.pptx")
        out = self.invoke("check", SAMPLE / "check.json", "--text", code=2)
        self.assertIn("Missing source file", out)
        self.assertNotRegex(out, r"[\u4e00-\u9fff]")
        (self.work / "ledger.csv").write_text("Site,Units\nNorth,18\nNorth,18\n")
        duplicate = self.invoke("check", SAMPLE / "check.json", "--json", code=2)
        self.assertIn("Duplicate source categories", duplicate)
        self.assertIn("Duplicate JSON key", self.invoke("check", "-", code=2, stdin='{"x":1,"x":1}'))

    def test_engine_diagnostic_catalog(self):
        # All static Chinese checker diagnostics must have an English entry.
        module = ROOT / "scripts" / "messages.py"
        spec = importlib.util.spec_from_file_location("efr_messages", module)
        messages = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(messages)
        for script in ("delivery", "delivery_patch", "quick"):
            code = (ROOT / f"scripts/{script}.py").read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(code)):
                if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                    continue
                value = node.value
                if "<" in value or value in {"符合", "不符", "待核"}:
                    continue  # Legacy standalone HTML uses its own renderer.
                self.assertNotRegex(messages.diagnostic(value, "en"), r"[\u4e00-\u9fff]", value)

    def test_user_content_is_never_translated(self):
        text = "核对公式文本，未重算"
        (self.work / "报告.txt").write_text(text, encoding="utf-8")
        data = {"checks": [{"kind": "text", "file": "报告.txt", "track": "plain", "expect": text}]}
        row = json.loads(self.invoke("check", "-", "--json", stdin=json.dumps(data)))["items"][0]
        self.assertEqual(row["actual"], text)
        self.assertEqual(row["expect"], text)
        self.assertEqual(row["file"], "报告.txt")
        self.assertIn("Required content", row["why"])

    def test_terminal_small_width_and_control_characters(self):
        output = self.invoke("demo", columns=36)
        self.assertIn("Workbook", output)
        self.assertIn("North", output)
        self.assertIn("19", output)
        data = {"checks": [{"file": "\x1b[2J.txt", "kind": "exists"}]}
        s = self.invoke("check", "-", "--text", code=1, stdin=json.dumps(data))
        self.assertNotIn("\x1b", s)
        self.assertIn("Delivery file missing", s)

    def test_offline_html_and_language(self):
        self.invoke("demo", "--html", "report.html")
        html = (self.work / "report.html").read_text(encoding="utf-8")
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("<script", html)
        self.assertIn('lang="en"', html)
        self.assertNotRegex(html.split("</style>")[-1], r"[\u4e00-\u9fff]")
        self.assertEqual(html.count('class="marked"'), 3)
        self.assertIn("Sheet1!B2", html)
        self.assertIn("Sheet1!B4", html)
        self.assertIn("Both differ", html)
        self.assertEqual((self.work / "report.html").stat().st_mode & 0o077, 0)
        self.invoke("demo", "--html", "zh.html", "--lang", "zh")
        zh = (self.work / "zh.html").read_text(encoding="utf-8")
        self.assertIn('lang="zh-CN"', zh)
        self.assertIn("两处均不符", zh)

    def test_no_unrequested_html_overwrite_or_symlinks(self):
        target = self.work / "existing.html"
        target.write_text("keep")
        self.assertIn("already exists", self.invoke("demo", "--html", target.name, code=3))
        self.assertEqual(target.read_text(), "keep")
        (self.work / "alias").symlink_to(self.work, target_is_directory=True)
        self.invoke("demo", "--html", "alias/review.html", code=3)
        self.assertFalse((self.work / "review.html").exists())
        self.invoke("demo", "--html", "../unsafe.html", code=3)
        self.invoke("demo", "--html", "oops.txt", code=3)
        self.invoke("demo", "--redact", "--write-new", "skip.pptx", code=2)
        self.assertFalse((self.work / "skip.pptx").exists())

    def test_report_escapes_input(self):
        data = {"checks": [{"kind": "exists", "file": '<img onerror="bad">.txt', "name": "<script>Bad</script>"}]}
        self.invoke("check", "-", "--html", "escape.html", stdin=json.dumps(data), code=1)
        html = (self.work / "escape.html").read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script", html)
        self.assertNotIn("<img", html)

    def test_redact_suppresses_evidence_in_html_only(self):
        r = self.invoke("demo", "--redact", "--html", "counts.html", "--json")
        self.assertIn("North", r)
        for secret in ("North", "dispatch.pptx", "Sheet1!", "ledger.csv", "SHA-256", "B4"):
            self.assertNotIn(secret, (self.work / "counts.html").read_text(encoding="utf-8"))
        self.invoke("probe", SAMPLE / "dispatch.pptx", "--redact", "--html", "probe.html")
        self.assertNotIn("dispatch.pptx", (self.work / "probe.html").read_text(encoding="utf-8"))

    def test_structural_result_distinguishes_internal_conflicts(self):
        txt = self.invoke("probe", SAMPLE / "dispatch.pptx", "--text", "--html", "details.html")
        self.assertIn("conflicts: 1", txt)
        self.assertIn("Structure only", txt)
        html = (self.work / "details.html").read_text(encoding="utf-8")
        self.assertIn("chart_cache_workbook_mismatch", html)
        self.assertIn("Chart/workbook conflicts: 1", html)
        self.assertNotIn("ledger.csv", html)
        r = json.loads(self.invoke("probe", SAMPLE / "packet.zip", "--html", "zip.html"))
        self.assertEqual(r["receipt"]["status"], "written")
        self.assertIn("records/ledger.csv", (self.work / "zip.html").read_text(encoding="utf-8"))

    @unittest.skipUnless(CAN_REPAIR, "optional repair dependency")
    def test_demo_saves_only_a_verified_copy(self):
        out = self.invoke("demo", "--write-new", "fixed.pptx", "--html", "copy.html", "--json")
        r = json.loads(out)
        self.assertEqual(r["status"], "mismatch")
        self.assertEqual(r["recheck"]["status"], "match")
        self.assertEqual(r["recheck"]["counts"]["match"], 3)
        self.assertIn("Saved copy verified", (self.work / "copy.html").read_text(encoding="utf-8"))
        with ZipFile(self.work / "fixed.pptx") as z:
            self.assertIsNone(z.testzip())
        shutil.copyfile(SAMPLE / "ledger.csv", self.work / "ledger.csv")
        self.invoke("chart", "fixed.pptx", "ledger.csv", "Site", "Units", "--slide", "1")
        existing = (self.work / "fixed.pptx").read_bytes()
        self.invoke("demo", "--write-new", "fixed.pptx", code=4)
        self.assertEqual(existing, (self.work / "fixed.pptx").read_bytes())

    def test_compare_an_earlier_file_without_a_ledger(self):
        self.invoke("probe", SAMPLE / "dispatch.pptx", "--before", SAMPLE / "dispatch.pptx",
                    "--html", "compare.html")
        html = (self.work / "compare.html").read_text(encoding="utf-8")
        self.assertIn("Before", html)
        self.assertIn("Chart cache / embedded workbook", html)
        self.assertIn("18 / 12", html)
        self.assertIn("19 / 19", html)
        self.assertIn("Conflict", html)
        self.assertIn("Consistent", html)
        self.assertNotIn("ledger.csv", html)

    def test_mismatch_does_not_swallow_unknown(self):
        checks = [{"kind": "exists", "file": "missing"},
                  {"kind": "copy", "file": "document.txt", "source": "absent.csv"}]
        (self.work / "document.txt").write_text("data")
        r = json.loads(self.invoke("check", "-", "--json", "--html", "mixed.html",
                                   stdin=json.dumps({"checks": checks}), code=1))
        self.assertEqual(r["counts"], {"match": 0, "mismatch": 1, "unknown": 1})
        self.assertIn("Missing source file", (self.work / "mixed.html").read_text(encoding="utf-8"))

    def test_piped_json_stays_parseable(self):
        self.assertEqual(json.loads(self.invoke("check", SAMPLE / "cells.json", "--root", SAMPLE))["items"], [])
        self.assertEqual(json.loads(self.invoke("check", SAMPLE / "cells.json", "--root", SAMPLE, "--json"))["counts"]["match"], 2)
        row = json.loads(self.invoke("check", "-", stdin='{"checks":[{"kind":"exists","file":"missing.txt"}]}', code=1))
        self.assertEqual(row["items"][0]["why"], "Delivery file missing.")
