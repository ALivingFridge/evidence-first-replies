"""Small, reproducible table comparisons through the public CLI."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/cli.py"
SKILL = ROOT / "scripts/results.py"


class TableDiff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wd = Path(tmp.name).resolve() / "表格 checks"
        self.wd.mkdir()
        self.args = ["reference.csv", "actual.csv", "--key", "sku"]
        self.csv("reference.csv", "sku,cost\n01,7\n1,4\n02,1\n")
        self.csv("actual.csv", "sku,cost\n01,7\n1,9\n02,1\n")

    def csv(self, file, text):
        (self.wd / file).write_bytes(text.encode())

    def invoke(self, *args, code=0, program=CLI):
        p = subprocess.run([sys.executable, "-IB", program, "diff", *args, "--json"],
                           cwd=self.wd, capture_output=True, text=True, timeout=25)
        self.assertEqual((p.returncode, p.stderr), (code, ""), p.stdout[:500])
        return json.loads(p.stdout)

    def test_one_change_reorders_multiple_rows(self):
        self.csv("actual.csv", "sku,cost\n02,10\n01,7\n1,4\n")
        result = self.invoke(*self.args, code=1)["comparison"]
        self.assertEqual(result["position_mismatches"], 3)
        self.assertEqual(result["moved_only"], 2)
        self.assertEqual(result["changed"], 1)
        self.assertEqual(result["examples"][0], dict(kind="cell", key=["02"], expected_row=3,
                                                     actual_row=1, field="cost", expected="1", actual="10"))

    def test_same_count_different_members(self):
        self.csv("actual.csv", "sku,cost\n01,7\n2,4\n02,1\n")
        result = self.invoke(*self.args, "--ignore-order", code=1)["comparison"]
        self.assertEqual((result["missing"], result["extra"], result["changed"]), (1, 1, 0))
        self.assertEqual([x["key"] for x in result["examples"]], [["1"], ["2"]])

    def test_order_is_checked_unless_explicitly_ignored(self):
        self.csv("actual.csv", "sku,cost\n02,1\n01,7\n1,4\n")
        self.assertEqual(self.invoke(*self.args, code=1)["comparison"]["moved_only"], 3)
        self.assertEqual(self.invoke(*self.args, "--ignore-order")["status"], "match")
        self.assertIn("error", self.invoke(*self.args[:2], "--ignore-order", code=2))

    def test_identity_is_a_tuple_even_with_commas_and_line_breaks(self):
        a = '\ufeffsku,bin,v\r\n"1,2",3,"a\nb"\r\n1,"2,3",two\r\n'
        self.csv("reference.csv", a)
        self.csv("actual.csv", a.replace("two", "three"))
        r = self.invoke(*self.args, "--key", "bin", code=1)
        self.assertEqual(r["comparison"]["examples"][0]["key"], ["1", "2,3"])

    def test_missing_duplicate_keys_never_collapse(self):
        for data in ["sku,cost\n1,2\n1,2\n", "sku,cost\n ,1\n", "sku,cost\n,1\n"]:
            self.csv("actual.csv", data)
            self.assertEqual(self.invoke(*self.args, code=2)["status"], "unknown")

    def test_numeric_policy_is_column_scoped(self):
        self.csv("actual.csv", "sku,cost\n01,7.000001\n1,04\n02,1\n")
        self.invoke(*self.args, code=1)
        self.invoke(*self.args, "--numeric", "cost", "--atol", "1e-6")
        self.invoke(*self.args, "--numeric", "cost", "--rtol", "0.000001")
        for options in (["--atol", "1"], ["--numeric", "sku"], ["--numeric", "cost", "--rtol", "1"],
                        ["--numeric", "cost", "--atol", "nan"], ["--numeric", "cost", "--atol", "-1"]):
            self.invoke(*self.args, *options, code=2)

    def test_header_changes_are_explicit(self):
        self.csv("actual.csv", "cost,sku\n7,01\n")
        self.assertEqual(self.invoke(*self.args, code=1)["comparison"]["reason"], "columns")
        self.csv("actual.csv", "sku,sku\nxx,xx\n")
        self.invoke(*self.args, code=2)

    def test_json_null_is_not_an_empty_result(self):
        self.csv("r.json", '{"columns":2,"rows":[]}')
        self.csv("a.json", "null")
        self.invoke("r.json", "a.json", code=2)
        self.csv("a.json", '{"columns":2,"rows":[]}')
        self.invoke("r.json", "a.json")
        self.csv("a.json", '{"columns":1,"rows":[]}')
        self.invoke("r.json", "a.json", code=1)

    def test_null_bool_and_strings_are_not_interchangeable(self):
        self.csv("r.json", '{"columns":["k","x"],"rows":[[1,true],[2,null],[3,"001"]]}')
        self.csv("a.json", '{"columns":["k","x"],"rows":[[1,1],[2,""],[3,1]]}')
        result = self.invoke("r.json", "a.json", "--key", "k", code=1)
        self.assertEqual(result["comparison"]["changed_cells"], 3)

    def test_bad_numeric_inputs_and_malformed_json_fail_closed(self):
        self.csv("r.json", '{"columns":1,"rows":[[1]]}')
        for data in ['{"columns":1,"rows":[],"rows":[]}', '{"columns":1,"rows":[[NaN]]}',
                     '{"columns":1,"rows":[[1e-900]]}', '{"columns":1,"rows":[[1,2]]}',
                     '{"columns":1,"rows":[[1.0000000000000000000000001]]}',
                     '{"columns":1,"rows":[["1x"]]}', '{"columns":1,"rows":[[[]]]}']:
            self.csv("a.json", data)
            self.invoke("r.json", "a.json", "--numeric", "c1", code=2)

    def test_only_approved_cells_repaired_and_read_back(self):
        a = "sku,cost,zone\n01,7,w\n1,4,west\n02,1,e\n"
        self.csv("reference.csv", a)
        self.csv("actual.csv", a.replace("7,w", "7.0,w").replace("4,west", "9,west"))
        original = (self.wd/"actual.csv").read_bytes()
        r = self.invoke(*self.args, "--numeric", "cost", "--fix-column", "cost",
                        "--write-new", "checked.csv")
        self.assertEqual(r["status"], "mismatch")
        self.assertEqual(r["repair"]["recheck"]["status"], "match")
        self.assertEqual(r["repair"]["edited_cells"], 1)
        saved = (self.wd/"checked.csv").read_bytes()
        self.assertEqual(sha256(saved).hexdigest(), r["repair"]["sha256"])
        self.assertIn(b"01,7.0,w", saved)
        self.assertEqual((self.wd/"actual.csv").read_bytes(), original)
        self.invoke(*self.args, "--fix-column", "cost", "--write-new", "checked.csv", code=4)
        self.assertEqual(saved, (self.wd/"checked.csv").read_bytes())

    def test_no_patch_for_missing_rows_formula_or_wrong_scope(self):
        for data, field in [("sku,cost\n1,1\n","cost"), ("sku,cost\n01,=A1\n1,4\n02,1\n","cost"),
                            ("sku,cost\n01,7\n1,4\n02,1\n","sku")]:
            self.csv("reference.csv", data)
            self.invoke(*self.args, "--fix-column", field, "--write-new", "new.csv", code=4)
            self.assertFalse((self.wd/"new.csv").exists())

    def test_ordinal_diagnostics_without_keys_and_standalone_parity(self):
        r = self.invoke(*self.args[:2], code=1)
        self.assertEqual(r["comparison"]["position_mismatches"], 1)
        self.assertEqual(r, self.invoke(*self.args[:2], program=SKILL, code=1))
        self.invoke("actual.csv", "actual.csv", code=2)
        self.invoke("--demo", "--fix-column", "units", "--write-new", "copy.csv")
        self.invoke("--demo", "--write-new", "bad.csv", code=2)

    def test_html_escapes_and_counts_only_discards_identifiers(self):
        self.csv("actual.csv", "sku,cost\n01,7\n1,<mark>secret</mark>\n02,1\n")
        for option, filename in [([], "private.html"), (["--redact"], "counts.html")]:
            self.invoke(*self.args, *option, "--html", filename, code=1)
            doc = (self.wd/filename).read_text()
            self.assertNotIn("<mark>", doc)
            if option:
                for text in ["secret", "actual.csv", "sku", "cost", "<details>"]:
                    self.assertNotIn(text, doc)
            else:
                self.assertIn("&lt;mark&gt;", doc)


if __name__ == "__main__":
    unittest.main()
