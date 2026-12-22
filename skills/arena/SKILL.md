---
name: arena
description: Use for arena requests, competing designs or implementations of one artifact, or synthesis of independent candidates.
---

# Arena

Produce independent competing candidates for one artifact, judge them against a
shared rubric, and either recommend a winner or synthesize a verified result.
Start from an artifact goal, constraints, and finish line (synthesis by default;
comparison-only when requested). Leave the required Outputs below for that
finish line. You are done when the requested finish line is delivered with
observed proof, or reported incomplete under Phase B.

Open a task plan with one entry per phase (Frame, Fan out, Cross-judge, Pick,
Graft, Verify) before launching. Preserve the caller's finish line; production
implementation follows only when requested.

## Phase A: Frame

Before seeing candidates, write one brief covering the artifact, constraints,
grounding, success evidence and 3–6 concrete gradeable criteria. Share the
rubric with candidates and judge. Require a short rationale covering considered
and rejected alternatives.

Use [Orchestration](../orchestration/SKILL.md) defaults for candidates and
Primary review for the judge unless the caller names models. Honor explicit
counts with a minimum of two independent attempts, even on one model. Report
requested and achieved counts and any unavailable diversity.

Use [Prototype](../prototype/SKILL.md) for UI observation on the target platform
and [architecture experiments](../codebase-design/references/experiments.md) for
technical assumptions; keep product preferences distinct from facts a run can
settle. Coverage partitions and races belong to
[Orchestration](../orchestration/references/parallel-work.md). Arena judges and combines
competing candidates for one artifact.

## Phase B: Fan out

Through Orchestration, dispatch the same brief in parallel within capacity or
in waves. Keep candidates isolated from each other: assign each runner a
delegated worktree for code or a separate scratch directory for standalone
artifacts, with its own output path. Start all from the same confirmed revision
with relevant uncommitted inputs supplied explicitly.
On dropouts, apply Orchestration's bounded recovery; fewer than two usable
candidates makes the comparison incomplete rather than declaring a winner.

## Phase C: Cross-judge

After all candidates stop writing, dispatch one independent read-only cross-judge through
Orchestration (running in parallel with your Phase D reading) with the rubric
and path-labeled candidates. Keep the candidates fixed while judging them. The
judge scores each criterion on evidence—not model reputation—and recommends a
base. An unavailable required judge is a coverage gap to report while retaining
candidates.

## Phase D: Pick a base

Read every candidate end to end, score criterion by criterion, and compare with
the cross-judge. Agreement supports the pick; disagreement signals potential
bias or rubric ambiguity—check evidence and clarify the rubric across all
candidates if needed.

Prefer the base easiest to extend without breaking invariants; on ties, prefer
the cleaner interface or smaller public surface per
[Laziness Protocol](../engineering-principles/references/laziness-protocol.md).
Judge UI on the target surface and performance on comparable workloads; scores
never replace required proof.

Honor any requested user choice or checkpoint here on both paths, before
grafting or adopting consensus. For comparison only, stop with the output below.

## Phase E: Graft (synthesis only)

Scan each losing candidate for 1–2 high-value improvements to fold into the
base by hand per
[Redesign From First Principles](../engineering-principles/references/redesign-from-first-principles.md)
so the result keeps one coherent mental model without breaking base invariants.
If candidates converge on one shape, use the consensus shape with no graft. If
they answered incompatible interpretations of the brief, reframe and rerun
instead of averaging.

## Phase F: Verify (synthesis only)

Verify the combined artifact per
[Prove It Works](../engineering-principles/references/prove-it-works.md)—passing
candidates never prove their combination works. Design sketches support only
claims exercised by caller checks or experiments; label untested runtime claims.
For production changes, run [Verify](../verify/SKILL.md). Revisit the frame or
graft if verification fails instead of papering over it.

## Outputs

- **Comparison-only:** candidates, evidence, tradeoffs, recommendation, dropouts,
  run instructions, and remaining evidence gaps.
- **Synthesis:** synthesized artifact plus synthesis note (base and why,
  cross-judge verdict, each graft and source, rejections and why, convergence or
  dropouts, verification result, run instructions, and gaps).

Retain candidates until the decision and decisive evidence are recorded; clean
up task-owned disposable work only after it is no longer needed.
