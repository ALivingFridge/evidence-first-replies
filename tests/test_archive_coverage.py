"""Regression checks with small, generated archives. No personal documents."""
import importlib.util
from html import unescape
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples"
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    from archive_guard import ArchiveIssue, CheckedZip
    from ooxml_probe import inspect_ooxml, probe_ooxml
finally:
    sys.path.pop(0)


def bundle(items):
    result = BytesIO()
    with ZipFile(result, "w", compression=ZIP_DEFLATED) as z:
        for name, data in items:
            z.writestr(name, data)
    return result.getvalue()


def layout_deck(entries):
    """Add real layout relationships to the synthetic slide, leaving its chart intact."""
    with ZipFile(SAMPLE / "dispatch.pptx") as z:
        parts = {name: z.read(name) for name in z.namelist()}
    extra, padding = divmod(entries - len(parts), 2)
    assert extra >= 0
    master = "ppt/slideMasters/slideMaster1.xml"
    rels = "ppt/slideMasters/_rels/slideMaster1.xml.rels"
    types = "[Content_Types].xml"
    references = []
    links = []
    content_types = []
    for i in range(100, 100 + extra):
        layout = f"slideLayout{i}.xml"
        parts["ppt/slideLayouts/" + layout] = parts["ppt/slideLayouts/slideLayout1.xml"]
        parts[f"ppt/slideLayouts/_rels/{layout}.rels"] = parts["ppt/slideLayouts/_rels/slideLayout1.xml.rels"]
        references.append(f'<p:sldLayoutId id="{2147483648+i}" r:id="rId{i}"/>')
        links.append(f'<Relationship Id="rId{i}" Target="../slideLayouts/{layout}" '
                     'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"/>')
        content_types.append(f'<Override PartName="/ppt/slideLayouts/{layout}" '
                             'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>')
    for part, tag, rows in [(master, b"</p:sldLayoutIdLst>", references),
                            (rels, b"</Relationships>", links),
                            (types, b"</Types>", content_types)]:
        assert parts[part].count(tag) == 1
        parts[part] = parts[part].replace(tag, "".join(rows).encode() + tag)
        ET.fromstring(parts[part])
    if padding:
        parts["ppt/media/"] = b""  # Directory entries also count against the limit.
    assert len(parts) == entries
    return bundle(parts.items())


class ArchiveCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.deck = layout_deck(911)
        cls.large = layout_deck(1025)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        (self.work / "deck.PPTX").write_bytes(self.deck)

    def invoke(self, *args, code=0, script="cli.py", stdin=None):
        res = subprocess.run([sys.executable, "-IB", SCRIPTS / script, *args],
                             input=stdin, capture_output=True, text=True, cwd=self.work, timeout=30)
        self.assertEqual(res.returncode, code, res.stderr + res.stdout[:500])
        self.assertFalse(res.stderr, res.stderr[:500])
        return res.stdout

    def mixed(self):
        return bundle([("folder/", b""), ("folder/talk.PPTX", self.deck),
                       ("reference.pdf", b"unused"), ("slides & demo.html", b"unused"),
                       ("old.DOC", b"unused"), ("code.ZIP", bundle([]))])

    def test_pptx_thresholds_and_original_chart(self):
        ref = inspect_ooxml((SAMPLE / "dispatch.pptx").read_bytes(), "pptx")
        for n in [511, 512, 513, 737, 911, 1024]:
            with self.subTest(entries=n):
                data = self.deck if n == 911 else layout_deck(n)
                r = inspect_ooxml(data, "pptx")
                self.assertEqual(r["level"], "ok")
                for field in ("pages", "findings", "numeric_pairs", "chart_checks", "tracks"):
                    self.assertEqual(r[field], ref[field], field)
                self.assertEqual((r["chart_checks"][0]["compared"], r["chart_checks"][0]["mismatches"]), (3, 1))
                self.assertEqual(probe_ooxml(data, "pptx", ["slides"])["level"], "ok")

    def test_upper_bound_and_visible_reason(self):
        (self.work / "big.pptx").write_bytes(self.large)
        r = json.loads(self.invoke("probe", "big.pptx", "--json", code=2))["files"][0]
        self.assertEqual((r["level"], r["code"]), ("unknown", "zip_directory_limit"))
        self.assertEqual(r["limit_info"], dict(unit="entries", actual=1025, maximum=1024))
        for lang in ("en", "zh"):
            txt = self.invoke("probe", "big.pptx", "--lang", lang, "--text", "--html", f"{lang}.html", code=2)
            html = (self.work / f"{lang}.html").read_text(encoding="utf-8").split("<details>")[0]
            for v in ("1024", "1025"):
                self.assertIn(v, txt)
                self.assertIn(v, html)

    def test_other_budgets_unchanged(self):
        for kind in ("zip", "docx", "xlsx"):
            limit = 256 if kind == "zip" else 512
            if kind == "zip":
                parts = {}
            else:
                sample = "totals.xlsx" if kind == "xlsx" else "letter.docx"
                with ZipFile(SAMPLE / sample) as z:
                    parts = {n: z.read(n) for n in z.namelist()}
            parts.update({f"parts/t{i}.txt": b"entry" for i in range(limit - len(parts))})
            self.assertEqual(inspect_ooxml(bundle(parts.items()), kind)["level"], "ok")
            parts["one-more.txt"] = b"entry"
            r = inspect_ooxml(bundle(parts.items()), kind)
            self.assertEqual(r["code"], "zip_directory_limit")
            self.assertEqual(r["limit_info"]["maximum"], limit)
        with self.assertRaises(ArchiveIssue) as caught:
            CheckedZip(self.deck, nested=True)
        self.assertEqual(caught.exception.limit_info["maximum"], 512)

    def test_check_and_baseline_show_which_limit_was_hit(self):
        (self.work / "large.pptx").write_bytes(self.large)
        plan = {"checks": [{"kind": "text", "track": "slides", "file": "large.pptx",
                           "expect": "Example"}]}
        item = json.loads(self.invoke("check", "-", "--lang", "zh", "--json",
                                      code=2, stdin=json.dumps(plan)))["items"][0]
        self.assertEqual(item["status"], "unknown")
        self.assertIn("1025 个条目", item["why"])
        self.assertEqual(item["limit_info"]["maximum"], 1024)
        txt = self.invoke("probe", "deck.PPTX", "--before", "large.pptx", "--text")
        for marker in ("unverified", "1025", "1024"):
            self.assertIn(marker, txt)

    def test_before_and_nested_deck(self):
        (self.work / "handout.zip").write_bytes(self.mixed())
        ref = inspect_ooxml(self.deck, "pptx", before=self.deck)
        self.assertEqual(ref["comparison"]["status"], "compared")
        item = {"kind": "chart", "file": "handout.zip!folder/talk.PPTX",
                "source": "ledger.csv", "key": "Site", "column": "Units", "slide": 1}
        (self.work / "ledger.csv").write_bytes((SAMPLE / "ledger.csv").read_bytes())
        r = json.loads(self.invoke("check", "-", "--json", code=1, stdin=json.dumps({"checks": [item]})))
        self.assertEqual(r["counts"], dict(match=1, mismatch=2, unknown=0))

    @unittest.skipUnless(importlib.util.find_spec("lxml"), "optional repair dependency")
    def test_repair_preserves_layouts_and_source(self):
        (self.work / "ledger.csv").write_bytes((SAMPLE / "ledger.csv").read_bytes())
        r = json.loads(self.invoke("chart", "deck.PPTX", "ledger.csv", "Site", "Units",
                                   "--slide", "1", "--write-new", "checked.pptx", "--json"))
        self.assertEqual(r["recheck"]["counts"], dict(match=3, mismatch=0, unknown=0))
        self.assertEqual((self.work / "deck.PPTX").read_bytes(), self.deck)
        with ZipFile(BytesIO(self.deck)) as src, ZipFile(self.work / "checked.pptx") as fixed:
            self.assertIsNone(fixed.testzip())
            self.assertEqual(set(src.namelist()), set(fixed.namelist()))
            for name in src.namelist():
                if name.startswith("ppt/slideLayouts/"):
                    self.assertEqual(src.read(name), fixed.read(name))

    def test_mixed_coverage_and_legacy_status(self):
        r = inspect_ooxml(self.mixed(), "zip")
        self.assertEqual(r["level"], "unknown")
        self.assertEqual(r["member_count"], 5)
        self.assertEqual(r["coverage"], dict(structure_read=1, listed_only=2,
                                            not_supported=2, unknown=0, failure=0))
        self.assertEqual([m["status"] for m in r["members"]],
                         ["inspected", "listed_only", "listed_only", "not_supported", "not_supported"])
        self.assertEqual(r["members"][0]["office"]["chart_checks"][0]["compared"], 3)
        self.assertEqual(r["members"][0]["outcome"], "structure_read")

    def test_directory_only_preserves_exit_status_with_warning(self):
        (self.work / "plain.zip").write_bytes(bundle([("page.html", b"not opened")]))
        txt = self.invoke("probe", "plain.zip", "--text")
        self.assertIn("Listed only", txt)
        self.assertIn("Structure read 0", txt)
        self.assertIn("page.html", txt)
        self.assertIn("Contents not checked", txt)
        empty = inspect_ooxml(bundle([]), "zip")
        self.assertEqual(sum(empty["coverage"].values()), 0)

    def test_attempts_are_not_successes_and_failure_wins(self):
        z = bundle([("bad.pptx", b"not a presentation"), ("over.pptx", self.large),
                    ("data.csv", b"unread")])
        (self.work / "test.zip").write_bytes(z)
        r = json.loads(self.invoke("probe", "test.zip", "--json", code=1))["files"][0]
        self.assertEqual(r["coverage"], dict(structure_read=0, listed_only=1,
                                            not_supported=0, unknown=1, failure=1))
        self.assertEqual([m["outcome"] for m in r["members"]], ["failure", "unknown", "listed_only"])
        self.assertEqual(r["members"][1]["office"]["limit_info"]["actual"], 1025)
        txt = self.invoke("probe", "test.zip", "--text", code=1)
        for token in ("bad.pptx", "over.pptx", "1025", "1024", "data.csv"):
            self.assertIn(token, txt)

    def test_nested_office_budget_is_visible(self):
        sample = (SAMPLE / "letter.docx").read_bytes()
        (self.work / "many.zip").write_bytes(bundle((f"note/{i}.docx", sample) for i in range(25)))
        r = json.loads(self.invoke("probe", "many.zip", "--json", code=2))["files"][0]
        self.assertEqual(r["coverage"]["structure_read"], 24)
        self.assertEqual(r["coverage"]["unknown"], 1)
        self.assertEqual(r["members"][-1]["status"], "unread")
        txt = self.invoke("probe", "many.zip", "--text", "--html", "many.html", code=2)
        for out in (txt, (self.work / "many.html").read_text(encoding="utf-8").split("<details>")[0]):
            self.assertIn("note/24.docx", out)
            self.assertIn("budget", out.lower())

    def test_filenames_reasons_and_locales(self):
        (self.work / "mixed.zip").write_bytes(self.mixed())
        for lang, labels in (("en", ["Listed only", "Unsupported", "Nested ZIP not opened"]),
                             ("zh-CN", ["仅列出", "不支持", "内层 ZIP 未展开"])):
            txt = self.invoke("probe", "mixed.zip", "--lang", lang, "--text", "--html", f"{lang}.html", code=2)
            visible = (self.work / f"{lang}.html").read_text(encoding="utf-8").split("<details>")[0]
            self.assertIn('<table class="members">', visible)
            self.assertIn("Conflicts: 1" if lang == "en" else "冲突 1 个", visible)
            for token in ["reference.pdf", "slides & demo.html", "old.DOC", "code.ZIP", "folder/talk.PPTX", *labels]:
                self.assertIn(token, txt)
                self.assertIn(token, unescape(visible))
            self.assertNotIn("slides & demo.html", visible)

    def test_counts_only_never_contains_member_names(self):
        (self.work / "sensitive.zip").write_bytes(self.mixed())
        r = json.loads(self.invoke("probe", "sensitive.zip", "--redact", "--html", "public.html", code=2))
        self.assertEqual(r["files"][0]["coverage"]["listed_only"], 2)
        html = (self.work / "public.html").read_text(encoding="utf-8")
        self.assertIn("Listed only 2", html)
        self.assertIn("Unsupported 2", html)
        for value in ("sensitive.zip", "talk.PPTX", "reference.pdf", "demo.html", "old.DOC", "code.ZIP",
                      "North", r["files"][0]["sha256"]):
            self.assertNotIn(value, html)

    def test_standalone_report(self):
        (self.work / "report.zip").write_bytes(self.mixed())
        r = json.loads(self.invoke("report.zip", "--html", "full.html",
                                   script="ooxml_probe.py", code=2))
        self.assertEqual(r["files"][0]["coverage"]["structure_read"], 1)
        html = (self.work / "full.html").read_text(encoding="utf-8")
        for token in ("reference.pdf", "未核验内容", "内层 ZIP 未展开"):
            self.assertIn(token, html)
        self.invoke("report.zip", "--html", "redacted.html", "--redact", script="ooxml_probe.py", code=2)
        redacted = (self.work / "redacted.html").read_text(encoding="utf-8")
        self.assertNotIn("reference.pdf", redacted)
        self.assertNotIn("talk.PPTX", redacted)

    def test_multiple_archives_have_separate_totals(self):
        (self.work / "first.zip").write_bytes(self.mixed())
        (self.work / "other.zip").write_bytes(bundle([("second.pdf", b"unused")]))
        report = json.loads(self.invoke("probe", "first.zip", "other.zip", "deck.PPTX",
                                        "--redact", "--html", "totals.html", code=2))
        first, second, standalone = report["files"]
        self.assertEqual(first["coverage"]["listed_only"], 2)
        self.assertEqual(second["coverage"]["listed_only"], 1)
        self.assertNotIn("coverage", standalone)
        text = (self.work / "totals.html").read_text(encoding="utf-8")
        for value in ("6 files", "Structure read 1", "Listed only 3", "Unsupported 2"):
            self.assertIn(value, text)
        for value in ("first.zip", "other.zip", "second.pdf", "deck.PPTX"):
            self.assertNotIn(value, text)


if __name__ == "__main__":
    unittest.main()
