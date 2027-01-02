"""Counterexamples, independent checks and safety limits on synthetic data only."""
import csv
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/cli.py"
SKILL = ROOT / "scripts/results.py"


def diagnosis():
    return {
        "version": 1, "query": "original.sql", "engine": "sqlite",
        "schema": {"stock": {"item": "TEXT", "amount": "INTEGER"}},
        "columns": ["item"], "key": ["item"],
        "cases": [
            {"name": "outside", "tables": {"stock": [["A", 4], ["B", 7]]}, "expected": [["B"]]},
            {"name": "edge", "tables": {"stock": [["C", 5]]}, "expected": [["C"]]},
            {"name": "guard", "phase": "holdout", "tables": {"stock": [["D", 5], ["E", 6]]},
             "expected": [["D"], ["E"]]},
        ],
    }


class SQLCheck(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve() / "小测试 SQL"
        self.work.mkdir()
        self.plan = diagnosis()
        self.query = "SELECT item FROM stock WHERE amount > 5 ORDER BY item;"
        self.write("original.sql", self.query)
        self.update()

    def write(self, name, text):
        (self.work / name).write_text(text, encoding="utf-8")

    def update(self):
        self.write("test.json", json.dumps(self.plan))

    def call(self, *args, status=0, cli=CLI, expect_json=True):
        p = subprocess.run([sys.executable, "-IB", cli, "sql", *args, *(["--json"] if expect_json else [])],
                           cwd=self.work, capture_output=True, encoding="utf-8", timeout=35)
        self.assertEqual(p.returncode, status, p.stderr[:300]+p.stdout[:320])
        self.assertNotIn("Traceback", p.stderr)
        return json.loads(p.stdout) if expect_json else p.stdout

    def test_verdict_contains_actual_counterexample_and_no_implicit_write(self):
        before = list(self.work.iterdir())
        r = self.call("test.json", status=1)
        self.assertEqual(r["status"], "mismatch")
        self.assertNotIn("repair", r)
        self.assertEqual(r["witness"]["case"], "edge")
        self.assertEqual(r["witness"]["tables"], {"stock": [["C", 5]]})
        self.assertEqual(r["witness"]["expected"], [["C"]])
        self.assertEqual(r["witness"]["examples"][0]["kind"], "missing")
        self.assertEqual(set(before), set(self.work.iterdir()))

    def test_edit_rechecked_and_standalone_parity(self):
        r = self.call("test.json", "--search")
        self.assertEqual(r, self.call("test.json", "--search", cli=SKILL))
        self.assertEqual(r["repair"]["status"], "verified")
        self.assertEqual(r["repair"]["counts"], {"match": 3, "mismatch": 0, "unknown": 0})
        self.assertEqual(r["repair"]["sql"], self.query.replace(">", ">="))
        self.assertEqual(r["repair"]["regressions"], [])
        self.assertEqual(r["repair"]["attempts"][0]["counts"]["match"], 2)

    def test_output_rerun_after_readback_and_no_overwrite(self):
        r = self.call("test.json", "--write-new", "corrected.sql")
        fix = r["repair"]
        self.assertEqual(fix["status"], "saved")
        self.assertEqual(fix["recheck"]["match"], 3)
        raw = (self.work/"corrected.sql").read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), fix["output_sha256"])
        self.assertEqual(self.call("test.json", "--query", "corrected.sql")["status"], "match")
        self.call("test.json", "--write-new", "corrected.sql", status=4)
        self.call("test.json", "--write-new", "original.sql", status=4)
        self.assertEqual((self.work/"corrected.sql").read_bytes(), raw)
        self.assertEqual((self.work/"original.sql").read_text(), self.query)

    def test_no_change_to_passing_sql(self):
        self.write("original.sql", self.query.replace(">", ">="))
        r = self.call("test.json", "--search")
        self.assertEqual(r["repair"]["status"], "unchanged")
        self.assertEqual(r["repair"]["attempts"], [])
        self.call("test.json", "--write-new", "copy.sql", status=4)
        self.assertFalse((self.work/"copy.sql").exists())
        self.write("wrong.sql", self.query)
        self.call("test.json", "--candidate", "wrong.sql", status=2)

    def test_no_holdout_no_repair(self):
        self.plan["cases"].pop()
        self.update()
        r = self.call("test.json", "--search", status=1)
        self.assertEqual(r["repair"]["reason"], "no_holdout")
        self.call("test.json", "--write-new", "copy.sql", status=4)
        self.assertFalse((self.work/"copy.sql").exists())

    def test_no_previously_passing_control(self):
        self.plan["cases"].pop(0)
        self.update()
        r = self.call("test.json", "--search", status=1)
        self.assertEqual(r["repair"]["counts"]["match"], 2)
        self.assertEqual(r["repair"]["reason"], "no_control")

    def test_holdout_regression_never_used_to_start_another_search(self):
        # Test and holdout deliberately disagree about the treatment of a boundary value.
        self.plan["cases"][2]["expected"] = [["E"]]
        self.update()
        r = self.call("test.json", "--write-new", "bad.sql", status=4)
        fix = r["repair"]
        self.assertEqual(fix["reason"], "holdout_failed")
        self.assertEqual(fix["regressions"], ["guard"])
        self.assertEqual(fix["witness"]["case"], "guard")
        self.assertEqual(len(fix["attempts"]), 1)
        self.assertNotIn("sql", fix)
        self.assertFalse((self.work/"bad.sql").exists())

    def test_holdout_cannot_supply_the_error_used_for_selection(self):
        self.plan["cases"][1]["expected"] = []
        self.update()
        r = self.call("test.json", "--search", status=1)
        self.assertEqual(r["repair"]["reason"], "no_test_failure")
        self.assertFalse(r["repair"]["attempts"])

    def test_equally_small_candidates_are_ambiguous_even_if_holdout_could_pick_one(self):
        self.write("original.sql", "SELECT item FROM stock WHERE amount > 5 OR amount < 5 ORDER BY item")
        self.plan["cases"][0]["expected"] = [["A"], ["B"]]
        self.update()
        r = self.call("test.json", "--write-new", "a.sql", status=4)
        self.assertEqual(r["repair"]["reason"], "ambiguous")
        self.assertEqual(r["repair"]["tied"], 2)
        self.assertFalse((self.work/"a.sql").exists())

    def test_repeated_inputs_do_not_count_as_holdouts(self):
        self.plan["cases"][2]["tables"] = self.plan["cases"][1]["tables"]
        self.update()
        self.assertIn("different input", self.call("test.json", "--search", status=2)["error"])

    def test_manual_proposal_is_distinguished_from_automatic_search(self):
        self.write("original.sql", "SELECT item FROM stock WHERE amount = 7")
        self.write("manual.sql", self.query.replace(">", ">="))
        self.assertEqual(self.call("test.json", "--search", status=1)["repair"]["reason"], "no_solution")
        r = self.call("test.json", "--candidate", "manual.sql", "--write-new", "copy.sql")
        self.assertEqual(r["repair"]["mode"], "candidate")
        self.assertEqual(r["repair"]["status"], "saved")

    def test_manual_regression_on_a_previously_correct_case(self):
        self.write("bad.sql", "SELECT item FROM stock")
        r = self.call("test.json", "--candidate", "bad.sql", "--write-new", "out.sql", status=4)
        self.assertEqual(r["repair"]["regressions"], ["outside"])
        self.assertEqual(r["repair"]["reason"], "candidate_failed")
        self.assertFalse((self.work/"out.sql").exists())

    def test_execution_failure_is_not_an_empty_result(self):
        self.write("original.sql", "SELECT missing FROM stock")
        r = self.call("test.json", "--write-new", "bad.sql", status=2)
        self.assertEqual(r["counts"]["unknown"], 3)
        self.assertEqual(r["repair"]["reason"], "unknown")
        self.assertFalse((self.work/"bad.sql").exists())

    def test_invalid_or_misspelled_rules_are_not_ignored(self):
        for key, value in [("keys", ["item"]), ("engine", "unknown"), ("version", True),
                           ("ignore_order", "false"), ("query", "../original.sql"), ("key", ["absent"])]:
            self.plan = diagnosis()
            self.plan[key] = value
            self.update()
            self.assertIn("error", self.call("test.json", status=2))
        self.write("test.json", '{"version": 1, "version": 2}')
        self.call("test.json", status=2)

    def test_duplicate_expectations_or_invalid_fixture_columns(self):
        for case in ["duplicate", "wrong_type", "name", "width"]:
            self.plan = diagnosis()
            row = self.plan["cases"][0]
            if case == "duplicate":
                row["expected"] = [["A"], ["A"]]
            elif case == "wrong_type":
                row["tables"]["stock"][0][1] = True
            elif case == "name":
                row["name"] = "edge"
            else:
                row["tables"]["stock"].append(["bad"])
            self.update()
            self.call("test.json", status=2)

    def test_query_only_subset_and_no_side_effects(self):
        for sql in ["DELETE FROM stock", "SELECT item FROM stock; SELECT item FROM stock",
                    "SELECT * FROM 'other.csv'", "SELECT random() FROM stock", "SELECT 1 /*",
                    "WITH k AS (SELECT 1) DELETE FROM stock", "SELECT item FROM stock; /* a */ UPDATE stock SET amount=1"]:
            self.write("original.sql", sql)
            self.call("test.json", status=2)
        self.assertEqual({x.name for x in self.work.iterdir()}, {"test.json", "original.sql"})

    def test_literals_comments_and_non_ascii_aliases(self):
        self.write("original.sql", "SELECT item AS 编号 FROM stock /* amount < 3 */ WHERE amount > 5 AND "
                  "'u; DATE > 2' = 'u; DATE > 2' ORDER BY item; -- LEFT JOIN")
        fix = self.call("test.json", "--search")["repair"]
        self.assertEqual(len(fix["attempts"]), 1)
        self.assertIn("/* amount < 3 */", fix["sql"])
        self.assertIn("'u; DATE > 2'", fix["sql"])

    def test_budget_failure_never_selects_a_partial_winner(self):
        self.write("original.sql", "SELECT item FROM stock WHERE " + " AND ".join(["amount > 5"] * 13))
        r = self.call("test.json", "--search", status=1)["repair"]
        self.assertEqual((r["reason"], len(r["attempts"])), ("budget", 64))
        self.assertNotIn("selected", r)

    def test_outer_join_filter_minimal_counterexample(self):
        self.plan = dict(version=1, query="original.sql", schema={
            "jobs": {"job": "INTEGER"}, "done": {"job": "INTEGER"}}, columns=["job"], key=["job"],
            cases=[
                dict(name="done", tables={"jobs": [[1]], "done": [[1]]}, expected=[[1]]),
                dict(name="unmatched", tables={"jobs": [[2]], "done": []}, expected=[]),
                dict(name="mixed", phase="holdout", tables={"jobs": [[1], [2]], "done": [[2]]}, expected=[[2]])])
        self.update()
        self.write("original.sql", "SELECT j.job FROM jobs j LEFT OUTER JOIN done d ON j.job = d.job")
        r = self.call("test.json", "--search")
        self.assertEqual(r["witness"]["case"], "unmatched")
        self.assertIn("INNER JOIN", r["repair"]["sql"])

    def test_pinned_example_requires_two_edits(self):
        r = self.call("--demo")
        self.assertEqual(r, self.call("--demo", cli=SKILL))
        self.assertEqual(r["counts"]["match"], 1)
        self.assertEqual(r["repair"]["counts"]["match"], 5)
        self.assertEqual([e["rule"] for e in r["repair"]["selected"]["edits"]],
                         ["date_field", "preserve_case"])
        self.assertEqual({x["failed"][0] for x in r["repair"]["attempts"][:2]},
                         {"case_sensitive_bin", "ordered_in_january"})

    def test_demo_is_not_replaced_by_a_local_file(self):
        self.write("shipping.sql", "SELECT 1")
        self.assertEqual(self.call("--demo")["repair"]["status"], "verified")
        self.call("test.json", "--demo", status=2)
        self.call("--demo", "--query", "shipping.sql", status=2)
        for folder in ("scripts", "examples"):
            shutil.copytree(ROOT/folder, self.work/folder)
        self.write("examples/shipping.sql", "SELECT 1")
        self.assertIn("changed", self.call("--demo", cli=self.work/"scripts/cli.py", status=2)["error"])

    def test_existing_paths_symlink_parent_and_extension_are_refused(self):
        (self.work/"link").symlink_to(self.work, target_is_directory=True)
        for path in ["link/other.sql", "other.txt", "../copy.sql"]:
            r = self.call("test.json", "--write-new", path, status=4)
            self.assertEqual(r["repair"]["status"], "unwritten_or_unverified")
        self.assertFalse((self.work/"other.sql").exists())

    def test_real_html_and_redacted_html_are_separate(self):
        self.plan["cases"][1]["name"] = "<i>private-case</i>"
        self.update()
        self.call("test.json", "--search", "--html", "full.html")
        self.call("test.json", "--search", "--redact", "--html", "public.html")
        private = (self.work/"full.html").read_text()
        redacted = (self.work/"public.html").read_text()
        self.assertIn("&lt;i&gt;private-case", private)
        self.assertNotIn("<i>private-case", private)
        for token in ("private-case", "amount", "SELECT ", "original.sql", "<details>", "stock"):
            self.assertNotIn(token, redacted)
        self.call("test.json", "--search", "--html", "full.html", status=3)

    def test_chinese_summary(self):
        output = self.call("--demo", "--lang", "zh", expect_json=False)
        self.assertIn("候选 SQL", output)
        self.assertIn("5/5", output)

    @unittest.skipUnless(importlib.util.find_spec("duckdb"), "optional DuckDB")
    def test_read_only_duckdb_holdout_and_input_digest(self):
        import duckdb
        db = self.work/"fixed.duckdb"
        with duckdb.connect(str(db)) as connection:
            connection.execute("CREATE TABLE stock AS SELECT 'X' AS item, 5 AS amount")
        before = sha256(db.read_bytes()).hexdigest()
        self.plan["engine"] = "duckdb"
        self.plan["cases"][-1] = dict(name="db", database="held", phase="holdout", expected=[["X"]])
        self.update()
        self.call("test.json", "--search", status=2)
        self.call("test.json", "--db", "held=fixed.duckdb", "--db", "held=fixed.duckdb", status=2)
        r = self.call("test.json", "--search", "--db", "held=fixed.duckdb")
        self.assertEqual(r["repair"]["counts"]["match"], 3)
        self.assertEqual(r["checks"][-1]["sha256"], before)
        self.assertEqual(sha256(db.read_bytes()).hexdigest(), before)
        self.assertFalse((self.work/"fixed.duckdb.wal").exists())


if __name__ == "__main__":
    unittest.main()
