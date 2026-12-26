"""Black-box tests on synthetic files. No credentials or network required."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from importlib.util import find_spec

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/cli.py"
requires_repair = unittest.skipUnless(find_spec("lxml"), "optional repair dependency")


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve() / "case files"
        shutil.copytree(ROOT / "examples", self.work)

    def cli(self, *args, code=0, stdin=None):
        p = subprocess.run([sys.executable, "-I", "-B", CLI, *args], cwd=self.work,
                           input=stdin, text=True, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, code, p.stderr + p.stdout[:700])
        return json.loads(p.stdout)

    def check(self, *checks, code=0):
        return self.cli("check", "-", "--json", code=code,
                        stdin=json.dumps({"checks": checks}))

    def test_chart_both_failure_modes(self):
        r = self.cli("check", "check.json", "--json", code=1)
        self.assertEqual(r["counts"], {"match": 1, "mismatch": 2, "unknown": 0})
        self.assertEqual([(i["actual"], i["expect"]) for i in r["items"]],
                         [(["18", "12"], "18"), (["24", "24"], "24"), (["19", "19"], "16")])

    def test_chart_shortcut(self):
        r = self.cli("chart", "dispatch.pptx", "ledger.csv", "Site", "Units",
                     "--slide", "1", code=1)
        self.assertEqual(len(r["items"]), 2)

    def test_word_header(self):
        self.cli("form", "letter.docx", "template.docx", "fields.json")
        (self.work / "fields.json").write_text('{"code":"ND-99"}')
        self.cli("form", "letter.docx", "template.docx", "fields.json", code=1)

    def test_excel_formula_and_constant(self):
        self.assertEqual(self.cli("check", "cells.json")["counts"]["match"], 2)

    def test_structural_probe_is_distinct(self):
        r = self.cli("probe", "dispatch.pptx", "letter.docx", "totals.xlsx")
        self.assertEqual([x["level"] for x in r["files"]], ["ok"] * 3)

    def test_copies(self):
        self.cli("copies", "packet.zip", "sources.csv", "--exact")
        with ZipFile(self.work / "packet.zip", "a") as z:
            z.writestr("unlisted.txt", "extra")
        self.cli("copies", "packet.zip", "sources.csv")
        self.cli("copies", "packet.zip", "sources.csv", "--exact", code=1)

    def test_changed_source(self):
        (self.work / "ledger.csv").write_text("Site,Units\nNorth,7\n")
        self.cli("copies", "packet.zip", "sources.csv", code=1)

    def test_missing_source(self):
        (self.work / "ledger.csv").unlink()
        self.cli("check", "check.json", code=2)

    def test_missing_delivery(self):
        self.check(dict(kind="exists", file="missing.txt"), code=1)

    def test_ambiguous_source(self):
        with (self.work / "ledger.csv").open("a") as f:
            f.write("North,999\n")
        self.cli("check", "check.json", code=2)

    def test_bad_plan(self):
        for raw in ['{"checks":[]}', '{"checks":[],"checks":[]}', '{', 'null']:
            self.cli("check", "-", code=2, stdin=raw)

    def test_reject_self_comparison(self):
        self.check(dict(kind="copy", file="ledger.csv", source="ledger.csv"), code=2)

    def test_bad_paths(self):
        (self.work / "link").symlink_to("ledger.csv")
        for name in ["../other", "/outside", "link"]:
            self.check(dict(kind="exists", file=name), code=2)

    def test_redacted_html_does_not_redact_stdout(self):
        r = self.cli("check", "check.json", "--html", "out.html", "--redact", code=1)
        self.assertIn("North", str(r))
        html = (self.work / "out.html").read_text()
        for token in ("North", "ledger.csv", "dispatch.pptx"):
            self.assertNotIn(token, html)

    def test_keep_existing_receipt(self):
        target = self.work / "out.html"
        target.write_text("original")
        self.cli("check", "cells.json", "--html", "out.html", code=3)
        self.assertEqual(target.read_text(), "original")

    def test_grouped_csv(self):
        (self.work / "lines.csv").write_text("Site,Units\nNorth,8\nNorth,10\nSouth,24\nWest,16\n")
        self.check(dict(kind="table", file="ledger.csv", source="lines.csv",
                        key="Site", column="Units", op="sum"))

    def test_receipt_context(self):
        sha = hashlib.sha256((self.work / "packet.zip").read_bytes()).hexdigest()
        record = dict(sha256=sha, runtime="3.12", result="pass")
        f = self.work / "receipt.json"
        f.write_text(json.dumps([record]))
        rule = dict(kind="receipt", source=f.name, file="packet.zip",
                    where={"runtime": "3.12"}, expect="pass")
        self.check(rule)
        f.write_text(json.dumps([record, record]))
        self.check(rule, code=2)

    @requires_repair
    def test_chart_repair_with_independent_xml_readback(self):
        original = (self.work / "dispatch.pptx").read_bytes()
        r = self.cli("check", "check.json", "--write-new", "fixed.pptx")
        self.assertEqual(r["status"], "mismatch")
        self.assertEqual(r["recheck"]["counts"]["match"], 3)
        self.assertEqual((self.work / "dispatch.pptx").read_bytes(), original)
        with ZipFile(self.work / "fixed.pptx") as z:
            chart = ET.fromstring(z.read("ppt/charts/chart1.xml"))
            values = chart.findall(".//{*}val/{*}numRef/{*}numCache/{*}pt/{*}v")
            self.assertEqual([v.text for v in values], ["18", "24", "16"])
            with ZipFile(io.BytesIO(z.read(next(n for n in z.namelist() if n.endswith(".xlsx"))))) as w:
                sheet = ET.fromstring(w.read("xl/worksheets/sheet1.xml"))
                self.assertEqual([sheet.find(f".//{{*}}c[@r='B{i}']/{{*}}v").text
                                  for i in (2, 3, 4)], ["18", "24", "16"])

    @requires_repair
    def test_word_copy(self):
        self.cli("form", "template.docx", "template.docx", "fields.json", "--write-new", "done.docx")
        self.cli("form", "done.docx", "template.docx", "fields.json")

    @requires_repair
    def test_excel_copy(self):
        (self.work / "ledger.csv").write_text("Site,Units\nNorth,32\n")
        self.cli("check", "cells.json", "--write-new", "updated.xlsx")
        self.check(dict(kind="cell", file="updated.xlsx", cell="Dispatch!B2", type="number", expect=32))

    def test_do_not_overwrite(self):
        old = (self.work / "totals.xlsx").read_bytes()
        self.cli("check", "cells.json", "--write-new", "totals.xlsx", code=4)
        self.assertEqual((self.work / "totals.xlsx").read_bytes(), old)
