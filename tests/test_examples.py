"""Validate documentation against the distributed sample files."""
import csv
import io
import json
from pathlib import Path
import re
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


class DocumentationTests(unittest.TestCase):
    def test_examples_match_the_published_ledger(self):
        source = (ROOT / "examples/ledger.csv").read_bytes()
        with ZipFile(ROOT / "examples/packet.zip") as z:
            self.assertEqual(z.read("records/ledger.csv"), source)
        self.assertEqual(list(csv.reader(io.StringIO(source.decode()))),
                         [["Site", "Units"], ["North", "18"], ["South", "24"], ["West", "16"]])

    def test_guides_have_resolvable_relative_links(self):
        for folder in ("", "docs", "examples", "research", "references"):
            for md in (ROOT / folder).glob("*.md"):
                for link in re.findall(r'\]\(([^)]+)\)', md.read_text(encoding="utf-8")):
                    if "://" not in link:
                        self.assertTrue((md.parent / link.split("#")[0]).exists(), (md, link))

    def test_sample_documents_have_no_external_relationships(self):
        def inspect(raw):
            with ZipFile(io.BytesIO(raw)) as z:
                self.assertIsNone(z.testzip())
                for name in z.namelist():
                    if name.endswith(".rels"):
                        self.assertNotIn(b'TargetMode="External"', z.read(name))
                    elif name.endswith(".xlsx"):
                        inspect(z.read(name))
        for path in (ROOT / "examples").glob("*.???x"):
            inspect(path.read_bytes())

    def test_json_blocks_parse(self):
        for name in ("README.md", "README.zh-CN.md", "references/checks.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for block in re.findall(r"```json\n(.*?)```", text, re.S):
                json.loads(block)
