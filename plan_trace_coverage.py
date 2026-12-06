#!/usr/bin/env python3
"""Check whether an approval trace covers the plan it was run from.

A plan is approved by a human, then run, and the run leaves a trace
(the ``trace.jsonl`` format from `plan-trace
<https://github.com/anubhav9369/plan-trace>`_: one JSON event per
line with ``step_id``, ``ts``, ``modality``, ``kind``, ``ref``,
``note``). Before sign-off the human wants to know whether the run
actually did what the plan said: every plan step needs at least one
trace event, every event needs an evidence reference, and every
permission-gated step (``needs_permission`` in the plan, or a
``send`` event in the trace) needs two modalities of proof — the
same bar `plan-trace-audit
<https://github.com/anubhav9369/plan-trace-audit>`_ applies to a
trace on its own. A trace event for a step the plan never had is an
unplanned action and is flagged too.

Per-step status:

* COVERED — events exist, at least one carries an evidence ``ref``,
  and gated steps are proven by two modalities
* WEAK — events exist but no evidence ``ref``, or a gated step is
  proven by a single modality
* MISSING — the plan step has no trace event at all

Usage::

    python3 plan_trace_coverage.py <plan.json> <trace.jsonl> [--json]

Exit codes: ``0`` = FULL coverage, ``1`` = PARTIAL (some steps
WEAK), ``2`` = INCOMPLETE (a step MISSING, or the trace has steps
the plan never had), ``3`` = INVALID input (missing file, bad JSON,
plan with no steps, plan step with no id).
Stdlib only — no dependencies.

Part of the Week 4 multimodal-tracing toolset for BRJP26100123 —
Building Trustworthy AI Systems through Explainability and
Human-in-the-Loop Control (BITS-RMIT).
"""

import argparse
import json
import os
import sys

REQUIRED_EVENT_FIELDS = ("step_id", "ts")


def load_plan(path):
    """Load an InspectablePlan JSON file.

    Returns a list of ``{"id", "action", "needs_permission"}`` dicts.
    Step ids come from ``id`` (or ``step_id``). Raises ``ValueError``
    on bad JSON, a missing ``steps`` list, or a step with no id.
    """
    with open(path, "r", encoding="utf-8") as f:
        try:
            plan = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError("plan is not valid JSON: %s" % e)
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list):
        raise ValueError("plan has no 'steps' list")
    steps = []
    for i, step in enumerate(plan["steps"]):
        if not isinstance(step, dict):
            raise ValueError("plan step %d is not an object" % (i + 1))
        step_id = step.get("id") or step.get("step_id")
        if not step_id:
            raise ValueError("plan step %d has no 'id'" % (i + 1))
        steps.append({
            "id": str(step_id),
            "action": str(step.get("action", "")),
            "needs_permission": bool(step.get("needs_permission", False)),
        })
    if not steps:
        raise ValueError("plan has an empty 'steps' list")
    return steps


def load_trace(path):
    """Load a trace.jsonl file.

    Returns a list of event dicts. Raises ``ValueError`` on malformed
    JSON lines, non-object events, or events missing ``step_id`` /
    ``ts``.
    """
    with open(path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    events = []
    for lineno, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError("line %d: not valid JSON" % lineno)
        if not isinstance(event, dict):
            raise ValueError("line %d: event is not an object" % lineno)
        missing = [f for f in REQUIRED_EVENT_FIELDS if not event.get(f)]
        if missing:
            raise ValueError("line %d: missing %s"
                             % (lineno, ", ".join(missing)))
        events.append(event)
    return events


def check_coverage(plan_steps, events):
    """Check trace events against plan steps.

    Returns a dict with one row per plan step (``status`` COVERED /
    WEAK / MISSING), the trace-only step ids, and the overall
    verdict: FULL, PARTIAL, or INCOMPLETE.
    """
    by_step = {}
    for event in events:
        by_step.setdefault(str(event["step_id"]), []).append(event)
    rows = []
    for step in plan_steps:
        step_events = by_step.get(step["id"], [])
        modalities = sorted({str(e.get("modality", ""))
                             for e in step_events if e.get("modality")})
        has_ref = any(str(e.get("ref", "")).strip() for e in step_events)
        gated = step["needs_permission"] or any(
            e.get("kind") == "send" for e in step_events)
        two_modality = len(modalities) >= 2
        if not step_events:
            status, notes = "MISSING", ["no trace event for this step"]
        else:
            notes = []
            if not has_ref:
                notes.append("no evidence ref on any event")
            if gated and not two_modality:
                notes.append("gated step proven by a single modality")
            status = "WEAK" if notes else "COVERED"
        rows.append({
            "step_id": step["id"],
            "action": step["action"],
            "events": len(step_events),
            "modalities": modalities,
            "has_ref": has_ref,
            "gated": gated,
            "status": status,
            "notes": notes,
        })
    plan_ids = {s["id"] for s in plan_steps}
    unknown = sorted(set(by_step) - plan_ids)
    if any(r["status"] == "MISSING" for r in rows) or unknown:
        verdict = "INCOMPLETE"
    elif any(r["status"] == "WEAK" for r in rows):
        verdict = "PARTIAL"
    else:
        verdict = "FULL"
    return {"rows": rows, "unknown_steps": unknown, "verdict": verdict}


def format_report(result):
    lines = ["%-8s %6s %-22s %-5s %-6s  %s" % (
        "step", "events", "modalities", "ref?", "gated", "status")]
    for r in result["rows"]:
        lines.append("%-8s %6d %-22s %-5s %-6s  %s" % (
            r["step_id"], r["events"], ",".join(r["modalities"]) or "-",
            "yes" if r["has_ref"] else "no",
            "yes" if r["gated"] else "no", r["status"]))
        for note in r["notes"]:
            lines.append("    - %s" % note)
    for step in result["unknown_steps"]:
        lines.append("    - trace-only step %s: not in the plan" % step)
    counts = {s: sum(1 for r in result["rows"] if r["status"] == s)
              for s in ("COVERED", "WEAK", "MISSING")}
    lines.append("overall: %s (%d steps: %d COVERED, %d WEAK, %d MISSING"
                 "%s)" % (result["verdict"], len(result["rows"]),
                          counts["COVERED"], counts["WEAK"],
                          counts["MISSING"],
                          ", %d trace-only step%s" % (
                              len(result["unknown_steps"]),
                              "" if len(result["unknown_steps"]) == 1
                              else "s") if result["unknown_steps"] else ""))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check an approval trace covers its plan: every "
                    "plan step executed, evidenced, and two-modality "
                    "proven where gated.")
    parser.add_argument("plan", help="InspectablePlan JSON file")
    parser.add_argument("trace", help="trace.jsonl file for the run")
    parser.add_argument("--json", action="store_true",
                        help="print the coverage check as JSON")
    args = parser.parse_args(argv)
    for label, path in (("plan", args.plan), ("trace", args.trace)):
        if not os.path.isfile(path):
            print("error: no such %s file: %s" % (label, path),
                  file=sys.stderr)
            return 3
    try:
        plan_steps = load_plan(args.plan)
        events = load_trace(args.trace)
    except (OSError, ValueError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 3
    result = check_coverage(plan_steps, events)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(format_report(result))
    return {"FULL": 0, "PARTIAL": 1, "INCOMPLETE": 2}[result["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
