"""Exercise the real public and standalone entry points outside the source tree."""
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples"


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets, self.refs = [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.targets.append(attrs["id"])
        if "href" in attrs:
            self.refs.append(attrs["href"])


class EntryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name).resolve()
        self.log = SAMPLE / "reading-trace.jsonl"
        self.base = [SAMPLE / "reading-plan.json", "--log", self.log]

    def invoke(self, *args, code=0, standalone=False, tree=ROOT):
        entry = [tree/"scripts"/"reading.py"] if standalone else [tree/"scripts"/"cli.py","reading"]
        run = subprocess.run([sys.executable, "-IB", *entry, *args], cwd=self.cwd, capture_output=True,
                             text=True, encoding="utf-8", timeout=30)
        self.assertEqual(run.returncode, code, (run.stderr[:300], run.stdout[:260]))
        self.assertNotIn("Traceback", run.stderr)
        return run.stdout

    def test_demo_only_exits_zero_for_expected_findings(self):
        a = json.loads(self.invoke("--demo", "--json"))
        b = json.loads(self.invoke("--demo", standalone=True))
        self.assertEqual(a, b)
        self.assertTrue(a.pop("demo")["verified"])
        self.assertEqual(a, json.loads(self.invoke(*self.base, code=1)))
        self.assertEqual(a["status"], "conflict")
        self.assertEqual(a["counts"], dict(gap=2, conflict=1, covered=4))
        rows = {c["id"]:c for c in a["claims"]}
        self.assertEqual(rows["C1"]["before"]["count"], 6)
        self.assertEqual(rows["C1"]["after"]["count"], 8)
        self.assertEqual(rows["C2"]["before"]["missing_images"], ["evening"])
        self.assertEqual(rows["C3"]["status"], "covered")
        self.assertIn("有缺口", self.invoke("--lang", "zh-CN", "--demo"))
        self.assertIn("Synthetic", self.invoke("--demo"))

    def test_minimal_command_can_check_a_new_record_without_a_plan(self):
        flags = ["--log", self.log, "--bind", "doc="+str(SAMPLE/"field-note.txt"), "--marker","read the entire note"]
        a = json.loads(self.invoke("--at","11",*flags,code=1))
        b = json.loads(self.invoke("--at","16",*flags))
        c = json.loads(self.invoke("--at","11","--range","1-6",*flags))
        self.assertEqual(a["claims"][0]["after"]["count"], 8)
        self.assertEqual((b["status"],c["status"]), ("covered","covered"))
        self.assertEqual(c["documents"]["doc"]["scope"], [[1,6]])
        self.assertIn("scoped to 1–6 of 8",self.invoke("--at","11","--range","1-6",*flags,"--text"))
        d = json.loads(self.invoke("--at","11","--through","11",*flags,code=1))["claims"][0]
        self.assertEqual(d["before"], d["after"])
        missing = self.invoke("--log",self.log,"--at","11","--bind","doc=gone","--marker","read",code=2)
        self.assertEqual(json.loads(missing)["status"],"unknown")

    def test_emit_and_scan_preserve_utf8_and_avoid_empty_assurances(self):
        p = self.cwd / "two words.txt"
        p.write_bytes("一\nCafé\n三\n".encode())
        args = ["--emit",p,"--range","1-2,2"]
        emitted = self.invoke(*args)
        self.assertEqual(emitted,self.invoke(*args,standalone=True))
        self.assertEqual(len(emitted.splitlines()),2)
        self.assertIn(sha256(p.read_bytes()).hexdigest()+'|line|2|"Café"', emitted)
        scan = json.loads(self.invoke("--scan",self.log,"--through","11"))
        self.assertEqual(scan["count"],1)
        self.assertNotIn("scheduled deliveries", json.dumps(scan))
        self.assertNotIn("claims", scan)

    def test_ledger_exclusive_output_and_existing_html_survives(self):
        data = json.loads(self.invoke("--demo","--ledger","check.json","--json"))
        file = self.cwd/"check.json"
        before = file.read_bytes()
        self.assertEqual(stat.S_IMODE(file.stat().st_mode),0o600)
        self.assertEqual(data.pop("ledger")["sha256"],sha256(before).hexdigest())
        self.assertEqual(data,json.loads(before))
        self.assertIn("unwritten",self.invoke(*self.base,"--ledger",file,code=3))
        self.assertEqual(file.read_bytes(),before)
        html = self.cwd/"file.html"
        html.write_text("keep")
        self.invoke(*self.base,"--html",html,code=3)
        self.assertEqual(html.read_text(),"keep")
        (self.cwd/"alias.json").symlink_to(file)
        self.invoke("--demo","--ledger","alias.json",code=3)
        self.assertEqual(file.read_bytes(),before)

    def test_private_html_anchors_link_both_ways_and_redaction_drops_labels(self):
        for name in ("field-note.txt","panels.json"):
            shutil.copyfile(SAMPLE/name,self.cwd/name)
        plan = json.loads(self.base[0].read_text())
        plan["documents"][0]["locator"] = "private <script>hidden()</script>"
        plan["claims"][0]["tags"] = ["PERSONAL-TAG"]
        local = self.cwd/"map.json"
        local.write_text(json.dumps(plan))
        args = [local,"--log",self.log,"--json"]
        record = json.loads(self.invoke(*args,"--html","one.html",code=1))
        self.invoke(*args,"--html","two.html","--redact",code=1)
        full = (self.cwd/"one.html").read_text()
        redacted = (self.cwd/"two.html").read_text()
        self.assertIn("PERSONAL-TAG", full)
        self.assertIn("&lt;script&gt;",full)
        self.assertNotIn("<script>",full)
        self.assertIn("default-src 'none'",full)
        self.assertIn("Counts only",redacted)
        for phrase in ("PERSONAL-TAG","private","field-note","evening","rate-change",
                       record["evidence"][0]["id"], record["trace"]["sha256"], "C1", "A-"):
            self.assertNotIn(phrase,redacted)
        parser = Links()
        parser.feed(full)
        self.assertTrue(parser.refs)
        self.assertEqual(len(set(parser.targets)),len(parser.targets))
        self.assertTrue(all(href.startswith("#") and href[1:] in parser.targets for href in parser.refs))
        self.assertTrue(all("#"+e["id"] in parser.refs for e in record["evidence"]))

    def test_tampered_trace_is_rejected_in_demo(self):
        shutil.copytree(ROOT/"scripts",self.cwd/"scripts")
        shutil.copytree(SAMPLE,self.cwd/"examples")
        (self.cwd/"examples/reading-trace.jsonl").write_text("{}\n")
        self.assertIn("changed",self.invoke("--demo",tree=self.cwd,code=2))

    def test_incompatible_modes_cannot_silently_ignore_inputs(self):
        for flags in ([],["--demo",*self.base],["--emit","x","--json"],["--demo","--log","y"],
                      ["--scan","x","--ledger","one.json","--html","a.html"],
                      ["--at","7","--log","x"],["--emit","x","--emit","y"],
                      ["--demo","--range","2"],["--demo","--redact"],["--demo","--write-new","a"]):
            with self.subTest(flags=flags):
                self.invoke(*flags,code=2)

    def test_bad_json_non_regular_sources_and_traversal_fail_closed(self):
        doc = self.cwd/"bad.json"
        for raw in (b'{"version":1,"version":2}',b"[1]",b'{"documents":null}',b'\xff',b'{"version":NaN}'):
            doc.write_bytes(raw)
            r = json.loads(self.invoke(doc,"--log",self.log,code=2))
            self.assertIn("error",r)
        plan = json.loads(self.base[0].read_text())
        for name in ("../note","/note","..",".","folder/note"):
            plan["documents"][0]["file"] = name
            doc.write_text(json.dumps(plan))
            self.assertIn("error",json.loads(self.invoke(doc,"--log",self.log,code=2)))
        self.invoke("--scan",self.cwd,code=2)
