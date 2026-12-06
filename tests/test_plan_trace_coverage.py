"""Tests for plan_trace_coverage.py — 12 tests, stdlib only."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import plan_trace_coverage as ptc


def write_plan(directory, steps):
    path = os.path.join(directory, "plan.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"goal": "Do the thing", "steps": steps}, f)
    return path


def write_trace(directory, name, lines):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as f:
        for line in lines:
            f.write(line if isinstance(line, str) else json.dumps(line))
            f.write("\n")
    return path


def step(step_id, gated=False):
    return {"id": step_id, "action": "Do %s" % step_id,
            "needs_permission": gated}


def event(step_id, ts="2026-12-06T09:00:00Z", modality="text",
          kind="note", ref="evidence/x.png", note=""):
    return {"step_id": step_id, "ts": ts, "modality": modality,
            "kind": kind, "ref": ref, "note": note}


class CoverageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, steps, events):
        plan = write_plan(self.dir, steps)
        trace = write_trace(self.dir, "trace.jsonl", events)
        return ptc.check_coverage(ptc.load_plan(plan),
                                  ptc.load_trace(trace))

    def test_full_coverage(self):
        result = self.check(
            [step("s1"), step("s2", gated=True)],
            [event("s1"),
             event("s2", kind="approve"),
             event("s2", modality="audio", kind="approve")])
        self.assertEqual(result["verdict"], "FULL")
        self.assertEqual([r["status"] for r in result["rows"]],
                         ["COVERED", "COVERED"])
        self.assertEqual(result["unknown_steps"], [])

    def test_missing_step_is_incomplete(self):
        result = self.check(
            [step("s1"), step("s2")],
            [event("s1")])
        self.assertEqual(result["verdict"], "INCOMPLETE")
        self.assertEqual(result["rows"][1]["status"], "MISSING")
        self.assertIn("no trace event", result["rows"][1]["notes"][0])

    def test_no_ref_is_weak(self):
        result = self.check(
            [step("s1")],
            [event("s1", ref="")])
        self.assertEqual(result["verdict"], "PARTIAL")
        self.assertEqual(result["rows"][0]["status"], "WEAK")
        self.assertIn("no evidence ref", result["rows"][0]["notes"][0])

    def test_gated_single_modality_is_weak(self):
        result = self.check(
            [step("s1", gated=True)],
            [event("s1", kind="approve")])
        self.assertEqual(result["verdict"], "PARTIAL")
        self.assertEqual(result["rows"][0]["status"], "WEAK")
        self.assertTrue(any("single modality" in n
                            for n in result["rows"][0]["notes"]))

    def test_gated_two_modalities_is_covered(self):
        result = self.check(
            [step("s1", gated=True)],
            [event("s1", kind="approve"),
             event("s1", modality="audio", kind="approve")])
        self.assertEqual(result["verdict"], "FULL")
        self.assertEqual(result["rows"][0]["status"], "COVERED")
        self.assertTrue(result["rows"][0]["gated"])

    def test_non_gated_single_modality_is_covered(self):
        result = self.check(
            [step("s1")],
            [event("s1")])
        self.assertEqual(result["verdict"], "FULL")
        self.assertEqual(result["rows"][0]["status"], "COVERED")
        self.assertFalse(result["rows"][0]["gated"])

    def test_send_event_gates_step(self):
        result = self.check(
            [step("s1")],
            [event("s1", kind="send")])
        self.assertTrue(result["rows"][0]["gated"])
        self.assertEqual(result["rows"][0]["status"], "WEAK")

    def test_unknown_trace_step_is_incomplete(self):
        result = self.check(
            [step("s1")],
            [event("s1"), event("s9", kind="send")])
        self.assertEqual(result["verdict"], "INCOMPLETE")
        self.assertEqual(result["unknown_steps"], ["s9"])

    def test_empty_trace_is_incomplete(self):
        result = self.check([step("s1"), step("s2")], [])
        self.assertEqual(result["verdict"], "INCOMPLETE")
        self.assertEqual([r["status"] for r in result["rows"]],
                         ["MISSING", "MISSING"])

    def test_malformed_trace_is_invalid(self):
        plan = write_plan(self.dir, [step("s1")])
        trace = write_trace(self.dir, "broken.jsonl",
                            ['{"step_id": "s1", "ts": "2026-12-06T09:00:00Z"'])
        with self.assertRaises(ValueError):
            ptc.load_trace(trace)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(ptc.main([plan, trace]), 3)

    def test_plan_without_steps_is_invalid(self):
        path = os.path.join(self.dir, "plan.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"goal": "Do the thing"}, f)
        with self.assertRaises(ValueError):
            ptc.load_plan(path)
        trace = write_trace(self.dir, "trace.jsonl", [event("s1")])
        self.assertEqual(ptc.main([path, trace]), 3)

    def test_main_exit_codes_and_json(self):
        plan = write_plan(self.dir, [step("s1"), step("s2")])
        trace = write_trace(self.dir, "trace.jsonl", [event("s1")])
        self.assertEqual(ptc.main([plan, trace]), 2)
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ptc.main([plan, trace, "--json"])
        self.assertEqual(code, 2)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["verdict"], "INCOMPLETE")
        self.assertEqual(payload["rows"][1]["status"], "MISSING")
        self.assertEqual(ptc.main([plan, "/does/not/exist"]), 3)


if __name__ == "__main__":
    unittest.main()
