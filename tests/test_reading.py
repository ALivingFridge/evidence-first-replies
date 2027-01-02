"""Regression tests for provenance, historical returns and source binding."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import reading_audit as engine
import reading_sources as src
import reading_log as log
from result_io import Invalid

SAMPLES = ROOT / "examples"


def message(text, role="assistant"):
    return dict(type="message", role=role, content=[dict(type="output_text", text=text)])


def call(k, cmd="read"):
    return dict(type="function_call", call_id=k, name="exec_command", arguments=cmd)


def returned(k, value, **kwargs):
    return dict(type="function_call_output", call_id=k, output=value, **kwargs)


def spec(file, fmt="lines"):
    return dict(id="S", format=fmt, sha256=sha256(file.read_bytes()).hexdigest())


def claim(at=3, **kw):
    return dict(id="C", doc="S", at=at, marker="read it", type=kw.pop("type", "text"), **kw)


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.here = Path(tmp.name).resolve()
        self.file = self.here / "note.md"
        self.file.write_bytes(b"north\r\nsouth\nwest\n")
        self.trace = self.here / "trace.jsonl"
        self.src = spec(self.file)
        self.task = claim()
        self.obs = []
        self.emit = "\n".join(src.emit(self.file, None, None))
        self.events = [call("a", "efr reading --emit note.md"), returned("a", self.emit), message("I read it.")]

    def run_events(self, **kw):
        raw = b"".join((json.dumps(dict(type="response_item", payload=p)) + "\n").encode() for p in self.events)
        self.trace.write_bytes(raw)
        plan = dict(version=1, documents=[self.src], claims=[self.task], observations=self.obs)
        plan.update(kw)
        paths = {} if self.src["format"] == "unbound" else {"S": self.file}
        return engine.audit(plan, self.trace, self.here, paths)

    def test_roundtrip_ranges_do_not_double_count(self):
        rng = random.Random(177)
        for _ in range(100):
            sample = [rng.randint(1, 350) for _ in range(rng.randint(1, 60))]
            runs = src.ranges(sample)
            self.assertTrue(all(x[1]+1 < y[0] for x, y in zip(runs, runs[1:])))
            self.assertEqual(src.select(",".join(f"{a}-{b}" for a, b in runs), 350), set(sample))
        for bad in ("0", "2-1", "1-4", "", "1, 2", "1..3", True):
            with self.assertRaises(Invalid):
                src.select(bad, 3)
        self.events[1]["output"] = self.emit + "\n" + self.emit
        r = self.run_events()["claims"][0]["before"]
        self.assertEqual((r["count"], r["required"], r["ranges"]), (3, 3, [[1, 3]]))

    def test_body_hash_number_and_literal_must_agree(self):
        self.assertEqual(self.run_events()["status"], "covered")
        for a, b in (("north", "north!"), ("|1|", "|2|"), ("|line|", "|page|"), ('"north"', '"nor…')):
            self.events[1]["output"] = self.emit.replace(a, b)
            r = self.run_events()
            self.assertNotEqual(r["status"], "covered")
        self.file.write_bytes(self.file.read_bytes() + b"extra\n")
        r = self.run_events()
        self.assertEqual((r["documents"]["S"]["state"], r["status"]), ("wrong_version", "unknown"))

    def test_cutoff_and_prefix_fingerprint(self):
        self.events.extend([call("b"), returned("b", "extra")])
        r = self.run_events(through=3)
        self.assertEqual(self.run_events(through=3, trace_sha256=r["trace"]["sha256"]), r)
        self.events[2] = message("I read it yesterday.")
        with self.assertRaisesRegex(Invalid, "prefix"):
            self.run_events(through=3, trace_sha256=r["trace"]["sha256"])
        for stop in (1, 6, True, -1):
            with self.assertRaises(Invalid):
                self.run_events(through=stop)

    def test_user_text_and_duplicate_keys_cannot_create_claims(self):
        self.events[2] = message("I read it.", "user")
        with self.assertRaisesRegex(Invalid, "Missing claim"):
            self.run_events()
        self.assertFalse(log.candidates(self.trace)["rows"])
        self.trace.write_bytes(b'{"type":"message","type":"response_item"}\n')
        with self.assertRaises(Invalid):
            log.candidates(self.trace)

    def test_command_and_failed_or_unpaired_outputs_do_not_count(self):
        for e in (returned("missing", self.emit), returned("a", self.emit, status="failed"),
                  returned("a", json.dumps({"output": self.emit, "exit_code": 1})),
                  returned("a", self.emit, is_error=True), returned("a", "north\nsouth\nwest")):
            self.events[1] = e
            self.assertEqual(self.run_events()["status"], "unknown")
        self.events[0] = call("a", "search north")
        self.events[1] = returned("a", self.emit)
        self.assertEqual(self.run_events()["status"], "unknown")
        self.events[0] = call("a", "efr reading --emit fake\n"+self.emit)
        self.events[1] = returned("a", "OK")
        self.assertEqual(self.run_events()["status"], "unknown")
        self.events.insert(1, call("a", "efr reading --emit other"))
        self.task["at"] = 4
        self.events[2] = returned("a", self.emit)
        self.assertEqual(self.run_events()["trace"]["unpaired_returns"], 1)

    def test_explicit_clues_never_earn_text(self):
        self.events[0] = call("a", "search")
        for kind in engine.CLUES:
            if kind == "render":
                continue
            self.obs = [dict(doc="S", at=2, kind=kind)]
            r = self.run_events()
            self.assertEqual(r["claims"][0]["before"]["count"], 0)
            self.assertEqual(r["status"], "unknown")

    def test_direct_and_tool_note_time_are_separate(self):
        self.events[0]["arguments"] += " # read it"
        self.task = claim(1, origin="call")
        r = self.run_events()["claims"][0]
        self.assertEqual((r["before"]["status"], r["after"]["status"]), ("gap", "covered"))
        self.assertEqual(self.run_events(through=1)["status"], "unknown")
        self.task["origin"] = "message"
        with self.assertRaises(Invalid):
            self.run_events()

    def test_historical_matching_requires_exact_blocks_and_version(self):
        self.events[0] = call("a", "print note")
        self.events[1] = returned("a", "tools\nnorth\nsouth\nwest\nok")
        self.obs = [dict(doc="S", kind="text", at=2, style="block", range="1-3")]
        self.assertEqual(self.run_events()["status"], "covered")
        self.events[1] = returned("a", "north\nsouth\nwestern")
        self.assertFalse(self.run_events()["claims"][0]["before"]["count"])
        self.events[1] = returned("a", "   1\tnorth\n   2\tsouth\n   3\twest")
        self.obs[0]["style"] = "numbered"
        self.assertEqual(self.run_events()["status"], "covered")
        self.src.pop("sha256")
        with self.assertRaises(Invalid):
            self.run_events()
        self.src["sha256"] = "0"*64
        self.assertEqual(self.run_events()["status"], "unknown")
        self.file.unlink()
        self.assertEqual(self.run_events()["documents"]["S"]["state"], "unavailable")

    def test_a_page_header_does_not_mask_a_middle_omission(self):
        complete = "A"*75 + "minus" + "B"*55
        self.file.write_text(json.dumps({"pages": ["front", complete, "tail"]}))
        self.src = spec(self.file, "pages")
        self.src["scope"] = "2-3"
        self.events[1] = returned("a", "[S/2] " + "A"*75 + "…13 tokens truncated…" + "B"*55 + "\n[S/3] tail")
        self.obs = [dict(doc="S", kind="text", at=2, style="bracket", range="2-3")]
        before = self.run_events()["claims"][0]["before"]
        self.assertEqual((before["ranges"], before["fragments"]["2"]["missing"]), ([[3, 3]], [76, 80]))
        self.assertEqual((before["scope"], before["source_total"]), ([[2,3]],3))
        self.events[1]["output"] = "[S/2] " + complete + "\n[S/3] tail"
        self.assertEqual(self.run_events()["status"], "covered")
        self.obs[0]["range"] = "1-3"
        with self.assertRaisesRegex(Invalid, "scope"):
            self.run_events()

    def test_blank_text_layer_does_not_certify_a_page(self):
        self.file.write_text(json.dumps({"pages": ["front", ""]}))
        self.src = spec(self.file, "pages")
        self.events[1] = returned("a", "\n".join(src.emit(self.file, None, "pages")))
        r = self.run_events()
        self.assertEqual(r["claims"][0]["before"]["reason"], "no_text_layer")
        self.assertEqual(r["status"], "unknown")

    def test_figure_bytes_match_without_granting_text_coverage(self):
        data = [json.loads(x)["payload"] for x in (SAMPLES/"reading-trace.jsonl").read_text().splitlines()]
        self.file.write_text(json.dumps({"pages": ["not returned"]}))
        self.src = spec(self.file, "pages")
        payload = data[9]["output"]
        digest = next(log._images(payload))
        self.src["images"] = [dict(id="pic", page=1, area="crop", sha256=digest)]
        self.task = claim(1, origin="call", type="figures", images=["pic"])
        self.events = [call("v", "read it"), returned("v", payload), message("read it")]
        r = self.run_events()
        self.assertEqual(r["claims"][0]["same_call_returns"], [r["evidence"][0]["id"]])
        self.task = claim()
        self.assertEqual(self.run_events()["claims"][0]["status"], "mixed")
        self.task = claim(type="figures", images=["pic"])
        self.assertEqual(self.run_events()["status"], "covered")
        self.obs = [dict(doc="S",at=2,kind="render",asset="pic")]
        for alt in ("pic.png", data[14]["output"], [{"type":"input_image","image_url":"data:image/png;base64,YWJj"}]):
            self.events[1] = returned("v", alt)
            r = self.run_events()["claims"][0]["before"]
            self.assertEqual((r["status"],r["count"]), ("gap",0))

    def test_quote_link_has_a_location_and_a_separate_interpretation(self):
        self.task = claim(type="quote", quote="south", unit=2, relation="contradicts", proposition="route")
        r = self.run_events()
        link = r["links"][0]
        self.assertEqual(link["relation"], "contradicts")
        self.assertEqual(link["semantic_verdict"], "not_assessed")
        self.assertEqual(r["anchors"][link["anchor"]]["spans"], [[1,5]])
        self.assertEqual(link["evidence"], [r["evidence"][0]["id"]])
        self.src["tags"] = ["reviewed"]
        self.task["relation"] = "context"
        changed = self.run_events()["links"][0]
        self.assertEqual(changed["anchor"], link["anchor"])
        self.assertEqual(changed["evidence"], link["evidence"])
        self.task["unit"] = 1
        r = self.run_events()
        self.assertEqual(r["claims"][0]["before"]["also_found"], [[2, 2]])
        self.assertEqual((r["links"][0]["relation"],r["links"][0]["evidence"]), ("unverified",[]))

    def test_numeric_substrings_preserve_sign_and_precision(self):
        for quote in ("4%", "4", "14", "4.0"):
            self.assertFalse(engine._locations("-4% −4% +4% 14% 14.0% 0.4%", quote))
        self.assertEqual(engine._locations("a 4% drop", "4%"), [[3,4]])
        self.assertEqual(engine._locations("-4% vs -4%", "-4%"), [[1,3],[8,10]])

    def test_unversioned_excerpt_can_only_prove_return(self):
        self.src = dict(id="S",format="unbound")
        self.obs = [dict(doc="S",kind="unmapped",at=2)]
        self.task = claim(type="quote", quote="Appendix B. Design",unit=None,relation="supports",proposition="design")
        self.events[1] = returned("a", "Header\nAppendix B. Design")
        r = self.run_events()
        a = r["anchors"][r["links"][0]["anchor"]]
        self.assertEqual(a["state"], "trace_only")
        self.assertEqual(a["trace_matches"][0]["spans"], [[8,25]])
        self.assertEqual((r["links"][0]["relation"], r["status"]), ("unverified", "unknown"))
        self.obs[0]["kind"] = "search"
        self.assertEqual(self.run_events()["claims"][0]["before"]["hits"], 0)

    def test_source_only_quote_does_not_satisfy_an_earlier_claim(self):
        self.task = claim(type="quote", quote="south", unit=2, relation="supports", proposition="scope")
        self.events[1] = returned("a", "search success")
        r = self.run_events()
        self.assertEqual(r["claims"][0]["before"]["reason"], "source_only")
        self.assertEqual(r["links"][0]["relation"], "unverified")
        self.events.extend([call("b", 'python "reading.py" --emit note.md'), returned("b",self.emit)])
        r = self.run_events()
        self.assertEqual(r["claims"][0]["before"]["reason"], "only_later")
        self.assertFalse(r["links"][0]["evidence"])
        self.assertTrue(r["links"][0]["later"])

    def test_tampered_mapping_and_malformed_contract_fail_closed(self):
        for changed in (dict(record_sha256="0"*64), dict(invented=True), dict(at=False), dict(marker="  "),
                        dict(tags=["x","x"]), dict(origin="user"), dict(id="bad id")):
            with self.subTest(changed=changed), self.assertRaises(Invalid):
                self.run_events(claims=[dict(self.task, **changed)])
        for extra in (dict(version=True), dict(documents=[self.src]*2), dict(claims=[self.task]*2),
                      dict(observations=[dict(at=3,doc="S",kind="search")]),
                      dict(observations=[dict(at=2,doc="S",kind="fetch",record_sha256="bad")])):
            with self.assertRaises(Invalid):
                self.run_events(**extra)

    def test_qualified_phrases_are_triage_only(self):
        self.events = [message("我不会请模型一次性读完论文。"),message("没有逐字精读每页。"),
                       message("本次已读到附录。"), message("读完了", "user")]
        self.run_events(claims=[dict(self.task, marker="已读到")], through=3)
        r = log.candidates(self.trace)
        self.assertEqual([a["classification"] for a in r["rows"]], ["qualified_or_planned"]*2+["statement_candidate"])
        self.assertNotIn("本次", json.dumps(r, ensure_ascii=False))
        self.assertEqual(r["status"], "review")

    @unittest.skipUnless(importlib.util.find_spec("pypdfium2"), "optional pdf extra")
    def test_pdf_page_text_roundtrip(self):
        objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
                   b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                   b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /Font << /F 4 0 R >> >> /Contents 5 0 R >>",
                   b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
        stream = b"BT /F 12 Tf 20 100 Td (Paper sample) Tj ET\n"
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream")
        data, table = b"%PDF-1.4\n", b"xref\n0 6\n0000000000 65535 f \n"
        for i, body in enumerate(objects,1):
            table += b"%010d 00000 n \n" % len(data)
            data += b"%d 0 obj\n" % i + body + b"\nendobj\n"
        self.file.write_bytes(data + table + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % len(data))
        self.src = spec(self.file, "pdf")
        self.events[1] = returned("a", "\n".join(src.emit(self.file, None, "pdf")))
        self.assertIn("Paper sample", self.events[1]["output"])
        self.assertEqual(self.run_events()["status"], "covered")
        with self.assertRaises(Invalid):
            src.extract(b"not a PDF", "pdf")
