# plan-trace-coverage

Check whether an approval trace covers the plan it was run from —
one status per plan step: **COVERED / WEAK / MISSING**.

A plan is approved by a human, then run, and the run leaves a trace
(the `trace.jsonl` format from
[`plan-trace`](https://github.com/anubhav9369/plan-trace): one JSON
event per line with `step_id`, `ts`, `modality`, `kind`, `ref`,
`note`). Before sign-off the human wants to know whether the run
actually did what the plan said. A step the plan promised but the
trace never shows is a step that never happened — or happened
without a record. A trace event for a step the plan never had is an
unplanned action.

## What it checks

| Check | Status |
|---|---|
| Plan step has trace events, at least one with an evidence `ref`, and — if gated — two modalities of proof | COVERED |
| Step has events but no evidence `ref`, or a gated step proven by a single modality | WEAK |
| Plan step has no trace event at all | MISSING |
| Trace event for a step the plan never had | flagged as trace-only |

A step is gated when the plan marks it `needs_permission`, or when
the trace shows a `send` event for it — the same two-modality bar
[`plan-trace-audit`](https://github.com/anubhav9369/plan-trace-audit)
applies to a trace on its own.

## Usage

```bash
python3 plan_trace_coverage.py <plan.json> <trace.jsonl> [--json]
```

Exit codes: `0` = FULL coverage, `1` = PARTIAL (some steps WEAK),
`2` = INCOMPLETE (a step MISSING, or the trace has steps the plan
never had), `3` = INVALID input (missing file, bad JSON, plan with
no steps, plan step with no id).

## Example

```bash
python3 plan_trace_coverage.py examples/plan.json examples/trace-full.jsonl
# step     events modalities             ref?  gated   status
# s1            1 text                   yes   no      COVERED
# s2            2 image,text             yes   no      COVERED
# s3            2 audio,text             yes   yes     COVERED
# s4            2 audio,text             yes   yes     COVERED
# overall: FULL (4 steps: 4 COVERED, 0 WEAK, 0 MISSING)

python3 plan_trace_coverage.py examples/plan.json examples/trace-partial.jsonl
# step     events modalities             ref?  gated   status
# s1            1 text                   yes   no      COVERED
# s2            1 text                   no    no      WEAK
#     - no evidence ref on any event
# s3            1 text                   yes   yes     WEAK
#     - gated step proven by a single modality
# s4            0 -                      no    yes     MISSING
#     - no trace event for this step
#     - trace-only step s9: not in the plan
# overall: INCOMPLETE (4 steps: 1 COVERED, 2 WEAK, 1 MISSING, 1 trace-only step)
```

The full trace covers the plan: every step ran, every step has
evidence, and the two permission-gated steps are proven by both text
and audio. The partial trace does not: the summary step has no
evidence, the approval step was confirmed by text alone, the send
step never ran at all, and a follow-up send happened that the plan
never approved.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Part of the Week 4 multimodal-tracing toolset for BRJP26100123 —
Building Trustworthy AI Systems through Explainability and
Human-in-the-Loop Control (BITS-RMIT). Stdlib only, no dependencies.
