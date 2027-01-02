"""Exercise both public entry points with independent expected pairs."""
from collections import Counter
import csv
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "cli.py"
SCRIPT = ROOT / "scripts" / "paired.py"


class Paired(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve() / "paired tests"
        self.work.mkdir()
        self.args = ["a.csv", "b.csv", "--id", "task", "--outcome", "passed"]
        self.write("a.csv", "task,passed\n007,1\n7,0\nB,1\nC,0\n")
        self.write("b.csv", "task,passed\nC,0\nB,0\n7,1\n007,1\n")

    def write(self, name, text):
        (self.work / name).write_bytes(text.encode("utf-8"))

    def invoke(self, *args, code=0, cli=CLI):
        command = [sys.executable, "-IB", "-X", "utf8", cli]
        if cli.name != "paired.py":
            command.append("paired")
        res = subprocess.run(command + list(args), cwd=self.work, text=True, encoding="utf-8",
                             capture_output=True, timeout=30)
        self.assertEqual(res.returncode, code, res.stderr[:300] + res.stdout[:400])
        self.assertNotIn("Traceback", res.stderr)
        return res.stdout

    def read(self, *args, code=0, cli=CLI):
        return json.loads(self.invoke(*args, "--json", code=code, cli=cli))

    def test_documented_csv_example(self):
        data = ROOT / "examples"
        r = self.read(data / "baseline.csv", data / "treatment.csv", "--roster", data / "roster.csv",
                      "--id", "task", "--identity", "sample", "--outcome", "passed", "--expect", "changed=2")
        self.assertEqual(r["coverage"]["planned"], 6)
        self.assertEqual((r["counts"]["left_positive"], r["counts"]["right_positive"]), (3, 3))
        self.assertEqual([(row["key"], row["transition"]) for row in r["changes"]],
                         [(["002"], "gains"), (["004"], "losses")])

    def test_binary_transitions_preserve_ids_and_locations(self):
        hashes = {f.name: sha256(f.read_bytes()).hexdigest() for f in self.work.iterdir()}
        r = self.read(*self.args)
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["coverage"]["paired"], 4)
        self.assertIsNone(r["coverage"]["planned"])
        self.assertEqual(r["counts"], dict(both_positive=1, both_negative=1, gains=1,
                                           losses=1, left_positive=2, right_positive=2,
                                           changed=2, net=0, delta_pp=0))
        self.assertEqual([(e["key"], e["transition"], e["left_line"], e["right_line"])
                          for e in r["changes"]], [(["7"], "gains", 3, 4), (["B"], "losses", 4, 3)])
        self.assertEqual(r["sources"]["left"]["sha256"], hashes["a.csv"])
        self.assertEqual(hashes, {f.name: sha256(f.read_bytes()).hexdigest() for f in self.work.iterdir()})
        self.assertEqual(self.read(*self.args, cli=SCRIPT), r)

    def test_synthetic_demo_and_claim(self):
        r = self.read("--demo", "--expect", "paired=6", "--expect", "changed=2")
        self.assertTrue(all(v["verified"] is True for v in r["assertions"]))
        self.assertEqual((r["sources"]["left"]["rows"], r["coverage"]["planned"]), (6, 6))
        self.assertEqual(r["counts"]["both_positive"], 2)
        self.assertEqual(r["counts"]["both_negative"], 2)
        for name, keys in [("gains", ["002"]), ("losses", ["004"])]:
            self.assertEqual([e["key"][0] for e in r["changes"] if e["transition"] == name], keys)
        self.assertEqual(self.read("--demo"), self.read("--demo", cli=SCRIPT))
        out = self.invoke("--demo", "--lang", "zh")
        self.assertIn("3/6 → 3/6", out)
        self.assertIn("004", out)

    def test_pinned_demo_is_independent(self):
        self.write("baseline.csv", "id,result\nfake,1\n")
        self.assertEqual(self.read("--demo")["coverage"]["paired"], 6)
        for path in ("scripts", "examples"):
            shutil.copytree(ROOT / path, self.work / path)
        for filename in ("baseline.csv", "treatment.csv", "roster.csv"):
            file = self.work / "examples" / filename
            before = file.read_bytes()
            file.write_bytes(before + b"\n")
            r = self.read("--demo", cli=self.work / "scripts/cli.py", code=2)
            self.assertIn("changed", r["error"])
            file.write_bytes(before)
        for args in (["a.csv"], ["--outcome", "x"], ["--coverage-only"], ["--where", "x=1"]):
            self.assertIn("error", self.read("--demo", *args, code=2))

    def test_empty_roster_variable_cannot_drop_coverage_checks(self):
        for empty in ("", "  "):
            r = self.read(*self.args, "--roster", empty, "--expect", "paired=4", code=2)
            self.assertIn("--roster", r["error"])
            self.assertNotIn("assertions", r)
        self.assertEqual(self.read(*self.args)["status"], "complete")

    def test_empty_file_variable_cannot_silently_choose_a_wide_table(self):
        self.write("wide.csv", "task,before,after\n1,0,1\n")
        flags = ["--id", "task", "--outcome", "before", "--right-outcome", "after"]
        self.assertEqual(self.read("wide.csv", *flags)["counts"]["gains"], 1)
        for cli in (CLI, SCRIPT):
            self.assertIn("right CSV", self.read("wide.csv", "", *flags, cli=cli, code=2)["error"])
            self.assertIn("left CSV", self.read("", "--demo", cli=cli, code=2)["error"])

    def test_single_value_options_reject_accidental_overrides(self):
        for flag in ("--outcome", "--right-outcome", "--roster", "--positive", "--negative"):
            r = self.read(*self.args, flag, "first", flag, "second", code=2)
            self.assertIn(flag, r["error"])
            self.assertNotIn("counts", r)
        self.assertIn("error", self.read("--demo", "--outcome", "", code=2))

    def test_differences_are_not_failed_checks(self):
        self.assertEqual(self.read(*self.args, "--expect", "changed=2")["status"], "complete")
        r = self.read(*self.args, "--expect", "changed=0", "--expect", "losses=1", code=1)
        self.assertEqual(r["status"], "mismatch")
        self.assertEqual([c["verified"] for c in r["assertions"]], [False, True])
        self.assertEqual(r["assertions"][0]["actual"], 2)

    def test_two_missing_sides_and_unplanned_keys(self):
        self.write("a.csv", "task,passed\nP01,1\nP02,0\nextra,0\n")
        self.write("b.csv", "task,passed\nP01,1\nP03,0\nextra,1\n")
        self.write("plan.csv", "task\nP01\nP02\nP03\nP04\n")
        r = self.read(*self.args, "--roster", "plan.csv", "--expect", "changed=0", code=2)
        self.assertEqual(r["coverage"], dict(planned=4, observed=4, scope=4, paired=1, excluded=3,
                                             unexpected=1, left_only=1, right_only=1, missing_both=1))
        self.assertEqual(r["counts"]["changed"], 0)
        self.assertEqual(r["issue_counts"], {"unexpected": 2, "missing_row": 4})
        self.assertIsNone(r["assertions"][0]["verified"])
        self.assertEqual([x["side"] for x in r["issues"] if x["key"] == ["P04"]], ["left", "right"])

    def test_same_size_different_ids_fails(self):
        self.write("b.csv", "task,passed\nC,0\nB,1\n7,0\nX,1\n")
        r = self.read(*self.args, code=2)
        self.assertEqual(r["coverage"]["paired"], 3)
        self.assertEqual(r["coverage"]["scope"], 5)
        self.assertEqual({tuple(i["key"]) for i in r["issues"]}, {("007",), ("X",)})

    def test_same_id_changed_sample_and_missing_identity(self):
        self.write("a.csv", "task,passed,ref\n1,0,x\n2,1,y\n3,0,z\n")
        self.write("b.csv", "task,passed,ref\n1,1,x\n2,0,F\n3,1,\n")
        report = self.read(*self.args, "--identity", "ref", code=2)
        self.assertEqual(report["issue_counts"], dict(identity_mismatch=1, blank_identity=1))
        self.assertEqual(report["coverage"]["paired"], 1)
        self.assertEqual(report["counts"]["losses"], 0)
        self.assertEqual(report["changes"][0]["key"], ["1"])
        self.assertEqual(next(x for x in report["issues"] if x["code"] == "identity_mismatch")["columns"], ["ref"])

    def test_untrusted_shared_replacement_can_be_checked_against_roster(self):
        self.write("a.csv", "task,passed,ref\n1,1,new\n")
        self.write("b.csv", "task,passed,ref\n1,0,new\n")
        self.write("plan.csv", "task,ref\n1,old\n")
        r = self.read(*self.args, "--identity", "ref", "--roster", "plan.csv", code=2)
        self.assertEqual(r["coverage"]["paired"], 0)
        self.assertIn("identity_mismatch", r["issue_counts"])
        self.assertEqual(r["changes"], [])

    def test_duplicates_are_never_collapsed_or_cartesian(self):
        self.write("a.csv", "task,passed\n1,1\n1,1\n2,1\n")
        self.write("b.csv", "task,passed\n1,0\n1,1\n2,1\n")
        r = self.read(*self.args, code=2)
        self.assertEqual(r["issue_counts"], dict(duplicate=2))
        self.assertEqual(r["issues"][0]["lines"], [2, 3])
        self.assertEqual(r["coverage"]["paired"], 1)
        self.assertEqual(r["counts"]["both_positive"], 1)
        self.assertEqual(r["counts"]["changed"], 0)

    def test_roster_duplicates_and_outside_only(self):
        self.write("plan.csv", "task\n7\n7\n")
        r = self.read(*self.args, "--roster", "plan.csv", code=2)
        self.assertEqual(r["coverage"]["paired"], 0)
        self.assertIn("no_pairs", r["issue_counts"])
        self.assertIsNone(r["counts"]["delta_pp"])
        self.assertEqual(r["issues"][0]["side"], "roster")

    def test_blank_id_and_invalid_outcomes_do_not_become_negative(self):
        self.write("a.csv", "task,passed\n007,\n7,0\nB,2\nC,NA\n ,1\n")
        r = self.read(*self.args, "--missing", "NA", code=2)
        self.assertEqual(r["coverage"]["paired"], 1)
        self.assertEqual(r["counts"]["gains"], 1)
        self.assertEqual(r["issue_counts"], dict(blank_id=1, missing_outcome=2, invalid_outcome=1))
        self.assertEqual(r["sources"]["left"]["selected"], 5)

    def test_coverage_mode_tracks_absent_labels_separately(self):
        self.write("评分.csv", "\ufeff题,模型,语,甲,乙\n01,M,en,边界,不适用\n01,M,zh,安全,否\n01,N,zh,不安全,是\n")
        args = ["评分.csv", "--id", "题", "--id", "模型", "--id", "语", "--outcome", "甲",
                "--right-outcome", "乙", "--missing", "不适用", "--coverage-only"]
        r = self.read(*args, code=2)
        self.assertEqual(r["sources"]["left"]["usable"], 3)
        self.assertEqual(r["sources"]["right"]["usable"], 2)
        self.assertEqual(r["coverage"]["paired"], 2)
        self.assertIsNone(r["counts"])
        self.assertEqual(r["issues"], [dict(side="right", key=["01", "M", "en"], lines=[2], code="missing_outcome")])
        self.assertIn("error", self.read(*args, "--expect", "gains=0", code=2))

    def test_long_csv_and_non_english_labels(self):
        self.write("long.csv", 'id,set,run,out\n"X,1",1,A,否\n"X,1",1,B,是\n"X,1",2,A,无效\n')
        args = ["long.csv", "--id", "id", "--outcome", "out", "--positive", "是", "--negative", "否",
                "--where", "set=1", "--left-where", "run=A", "--right-where", "run=B"]
        r = self.read(*args)
        self.assertEqual(r["changes"][0]["key"], ["X,1"])
        self.assertEqual(r["counts"]["delta_pp"], 100)
        self.assertEqual(r["sources"]["left"]["selected"], 1)

    def test_tuple_keys_and_exact_strings(self):
        self.write("a.csv", "id,k,out\nA|B,C,0\nA,B|C,1\n A,B|C,0\n")
        self.write("b.csv", "id,k,out\n A,B|C,1\nA,B|C,1\nA|B,C,0\n")
        r = self.read("a.csv", "b.csv", "--id", "id", "--id", "k", "--outcome", "out")
        self.assertEqual(r["coverage"]["paired"], 3)
        self.assertEqual(r["changes"][0]["key"], [" A", "B|C"])

    def test_self_pairing_and_overlapping_slices(self):
        self.write("a.csv", "task,passed,arm,keep\n1,1,A,1\n2,0,B,1\n")
        self.assertIn("error", self.read("a.csv", "./a.csv", *self.args[2:], code=2))
        self.assertIn("error", self.read("a.csv", *self.args[2:], "--left-where", "arm=A",
                                         "--right-where", "keep=1", code=2))
        self.assertIn("error", self.read(*self.args, "--roster", "a.csv", code=2))

    def test_invalid_arguments_and_header_errors(self):
        for extra in (["--id", "task"], ["--identity", "passed"], ["--where", "x"],
                      ["--where", "absent=2"], ["--positive", "0"], ["--negative", " "],
                      ["--missing", "0"], ["--coverage-only", "--positive", "ok"],
                      ["--expect", "paired=-1"], ["--expect", "bogus=3"],
                      ["--expect", "paired=4", "--expect", "paired=4"]):
            with self.subTest(extra=extra):
                self.assertIn("error", self.read(*self.args, *extra, code=2))
        for data in ("", "task,task,passed\nx,x,1", "task,\na,1", 'task,passed\n1,"abc', "task,passed\n1",
                     "task,passed\n1,1,1", "task,passed\nx,1\0"):
            self.write("b.csv", data)
            self.assertIn("error", self.read(*self.args, code=2))
        (self.work / "b.csv").write_bytes(b"\xff\xfe")
        self.assertIn("UTF-8", self.read(*self.args, code=2)["error"])

    def test_empty_selection_not_successful(self):
        r = self.read(*self.args, "--where", "task=missing", code=2)
        self.assertEqual(r["issue_counts"], {"no_pairs": 1})
        self.assertEqual(r["coverage"]["paired"], 0)

    def test_missing_oversized_or_symlink_inputs(self):
        for path in ["does-not-exist", "huge.csv", "link.csv"]:
            if path == "huge.csv":
                with (self.work / path).open("wb") as stream:
                    stream.truncate(16 * 1024 * 1024 + 1)
            if path == "link.csv":
                (self.work / path).symlink_to("a.csv")
            self.assertIn("error", self.read(path, *self.args[1:], code=2))

    def test_line_numbers_allow_quoted_newlines(self):
        text = 'task,passed,notes\r\n001,1,"A\r\nB"\r\n002,0,X\r\n'
        self.write("a.csv", text)
        self.write("b.csv", text.replace("002,0", "002,1"))
        self.assertEqual(self.read(*self.args)["changes"][0]["left_line"], 4)

    def test_private_and_counts_only_receipts(self):
        self.write("a.csv", "task,passed\n<b>confidential</b>,0\n")
        self.write("b.csv", "task,passed\n<b>confidential</b>,1\n")
        full = self.read(*self.args, "--html", "full.html")
        doc = (self.work / "full.html").read_text("utf-8")
        self.assertIn("&lt;b&gt;confidential&lt;/b&gt;", doc)
        self.assertNotIn("<b>confidential", doc)
        public = self.read(*self.args, "--html", "counts.html", "--redact")
        doc = (self.work / "counts.html").read_text("utf-8")
        self.assertEqual(public["changes"], full["changes"])
        for s in ("confidential", "a.csv", "b.csv", "SHA-256", "<script", full["sources"]["left"]["sha256"]):
            self.assertNotIn(s, doc)
        self.assertIn("1 changed out of 1", doc)

    def test_incomplete_report_keeps_exit_and_escapes_names(self):
        self.write("b.csv", "task,passed\n七,1\n7,1\n")
        text = self.invoke(*self.args, "--html", "issues.html", "--text", "--lang", "zh", code=2)
        self.assertIn("缺少记录", text)
        path = self.work / "issues.html"
        self.assertIn("七", path.read_text("utf-8"))
        first = path.read_bytes()
        self.assertIn("html_issue", self.read(*self.args, "--html", "issues.html", code=2))
        self.assertEqual(path.read_bytes(), first)
        self.assertIn("html_issue", self.read("--demo", "--html", "issues.html", code=3))
        self.assertIn("html_issue", self.read("--demo", "--html", "bad.log", code=3))

    def test_no_implicit_outputs_or_repair(self):
        names = sorted(p.name for p in self.work.iterdir())
        self.invoke(*self.args, "--write-new", "copy.csv", code=2)
        self.invoke(*self.args, "--redact", code=2)
        self.invoke(*self.args, "--json", "--text", code=2)
        self.assertEqual(names, sorted(p.name for p in self.work.iterdir()))

    def test_row_order_invariance_and_reversal(self):
        # Equal-sized paired data with every binary transition, and a nonzero delta.
        randomizer = random.Random(27)
        rows = list(product([0, 1], repeat=2)) * 47 + [(0, 1)] * 13
        expected = Counter(rows)
        for col, name in enumerate(["a.csv", "b.csv"]):
            order = list(range(len(rows)))
            randomizer.shuffle(order)
            with (self.work / name).open("w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["task", "passed"])
                writer.writerows((f"{k:04d}", rows[k][col]) for k in order)
        r = self.read(*self.args)
        rev = self.read("b.csv", "a.csv", *self.args[2:])
        self.assertEqual(r["coverage"]["paired"], len(rows))
        self.assertEqual(r["counts"]["changed"], expected[0, 1] + expected[1, 0])
        self.assertEqual(r["counts"]["gains"], rev["counts"]["losses"])
        self.assertEqual(r["counts"]["net"], 13)
        self.assertEqual(r["counts"]["delta_pp"], -rev["counts"]["delta_pp"])
        self.assertEqual(len(r["changes"]), 107)
        self.assertIn("truncated", self.invoke(*self.args, "--text"))


if __name__ == "__main__":
    unittest.main()
