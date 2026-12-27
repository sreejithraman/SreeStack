---
name: verify
description: Use to prove real product workflows or changes, reproduce behavior, audit UI, stress-test edge data, model-check invariants or races, or when a change or request touches a formal check.
---

# Verify

Prove claims from the brief, request, or diff through public entry points. A
**workflow** is one user path with its **assertions**, each an observable expected
result. Cover every requested claim with assertions; finish when each claim and
selected assertion has a verdict and readable proof that survives cleanup.

- **Formal checks:** for an invariant, race, or event ordering to prove, a
  request to maintain a formal check, or changed code covered by an existing
  formal check (search by function, not name), read
  [formal verification](references/formal-verification.md). It owns its
  prerequisites, verdicts, and repo writes. A model does not replace product
  claims, and ordinary workflows need no new model.
- **Verification maps:** Verify writes no project docs. Route any requested
  verification-map creation or edits to
  [SreeStack Setup](../setup-sreestack/SKILL.md), keeping any requested
  verification checks here.

## Keep proof, not runs

Separate disposable artifacts from proof at the start.
- **Run scratch** (`mktemp -d` under `$TMPDIR`) holds plans, helper and rerun scripts,
  step snapshots, result bundles, intermediate reruns and non-reused builds. Delete
  it at run end, pass or fail. Only a checkout's sole builder leaves builds in the
  default path (see [iOS build output](references/ios.md#build-output)). Record
  builds by build identity rather than copying builds or inputs like source trees or
  Pods.
- **Kept proof** contains only the verdict table, supporting captures (screenshots,
  recordings, transcripts or responses), cited log excerpts and build identity
  (commit SHA plus hash of the installed or tested product). Visual claims require
  visual proof. For repeated attempts keep all outcome counts, retaining captures
  only for open findings.

Write each run's kept proof to a new folder. In a linked worktree on a branch
(where `git rev-parse --path-format=absolute --git-dir --git-common-dir` prints
two distinct paths and `git symbolic-ref -q HEAD` succeeds), store it in that
worktree's private Git directory so Git ignores it and worktree removal deletes it:

```sh
proof=$(git rev-parse --path-format=absolute --git-path verify-proof)
mkdir -p "$proof" && mktemp -d "$proof/$(date -u +%Y%m%dT%H%M%SZ)-$(git rev-parse --short HEAD)-XXXXXX"
```

Otherwise put it in session scratch (or `$TMPDIR` if the host has none) and state
in the report that it lasts only for the session.

## Choose what to prove

Read the request, session context, diff and project instructions.
- **With a map**, read its index, shared setup and affected recipes. Follow links
  to affected behavior and search recursively without an index. A map cannot
  prove whole-app coverage.
- **Without a map**, write a temporary plan in run scratch. Leave existing project verification
  skills in place. Use their launch or control facts only as invocation policy
  allows (explicit-only requires the user). Check facts against the current app,
  revision and environment.

Default to every changed behavior and workflows sharing its dependencies.
Named workflows, surfaces or suites need no diff. Treat each required suite test
as an assertion. For requested whole-app checks, inventory user-facing capabilities
across mapped features and important unmapped surfaces and disclose gaps.

Cover the main path, reachable errors and edges, persistence, distinct entry points
and all required recipe assertions. Exercise supported stateful sequences—repeated
input while pending, failure/retry, interruption, cancellation, late completion—and
any found in the architecture. Derive expectations from product requirements,
never the transition table. Reducer or unit tests alone cannot prove product wiring.

Write each assertion's expected result before driving. Every assertion requires:
1. **An independent expectation:** a requirement, spec, trusted example, design
   standard, or prior base behavior (never derived from the new code).
2. **A runnable public entry point** reachable here.

Find or ask for either if missing; otherwise mark the assertion `blocked`.
Done when every changed behavior has an assertion or a stated reason for omission.

Add specialist references only when needed:
- Ambitious targets, qualitative criteria, competing candidates, or check
  repairs: [acceptance contract](references/acceptance.md).
- Component stress tests or content-dependent failures: [edge data](references/edge-data.md).
- Visual, interaction, accessibility, or platform-material audits:
  [interface review](references/interface-review.md).
- Performance claims:
  [measurement validity](../engineering-principles/references/measurement-validity.md).

## Get a known starting point

Load the matching platform guide: [web](references/web.md), [iOS](references/ios.md),
[macOS](references/macos.md), or [terminal and services](references/terminal-and-service.md).
Otherwise use the best tool showing the public interaction and result.
Follow [Simulator Lifecycle](../simulator-lifecycle/SKILL.md) for simulators and
emulators, and [device delivery](../show-me/references/native-device-delivery.md)
for physical-device installs. For login or authenticated commands, read
[authenticated verification](references/authenticated-verification.md) before
retrieving credentials or driving a login.
Drive the UI yourself when your tools reach it. Delegate driving only for a long
or difficult flow, unavailable tooling, independent verification or repeated
operator errors. Give the driver the session or device, expected and observed
state, evidence and unresolved checks. Keep assertions and verdicts yourself.
Send product defects to the implementer.

Find launch commands, readiness signals, prerequisites, fixtures and isolation options
in the repo and environment. Prefer run-scratch scripts for repeatable setup, driving
and capture. If a check recurs on a later commit, offer a committed test or recipe.

- **Run a read-only doctor first:** run the map's doctor if present, then check
  anything uncovered without mutating state—right instance and build (including
  uncommitted changes), right port/target/connections, right account/role and
  provider test vs live mode, and real workflow readiness after initialization,
  migrations, and fixtures (a live port or DB health check alone is insufficient).
  Bound every wait with an observable condition and deadline. If the doctor
  fails, fix the setup or report it, keeping the failing command and its output.
  Separate missing prerequisites from product failures; missing fixtures leave
  assertions `blocked` (or `failed` if product setup should supply them).
- **Profiles and targets:** test first-run flows from an isolated empty profile
  where supported; routine checks can reuse known state while leaving user data
  untouched. If a substitute environment did setup the real target will not do,
  those steps stay unverified and assertions that depend on the target cannot
  pass.
- **Keep runs apart:** before concurrent or long checks, follow
  [Separate Before Serializing Shared State](../engineering-principles/references/separate-before-serializing-shared-state.md)
  and leave active owners alone. Reuse a launched instance for related checks and
  serialize drives sharing mutable state. Harness isolation changes require task
  authorization plus proof that two simultaneous runs stay isolated and stopping
  one leaves the other working.
- **Limit side effects:** use disposable accounts, fixtures, and verified
  dry-run/test modes. Take an irreversible or externally visible action only
  within the task's authorization; never touch real money, live customer data,
  or external recipients unless the user explicitly names that action. Stop at
  the last safe step and mark the rest `blocked`. Record credential names and
  setup paths, never values, and remove secrets or private data from all
  evidence and kept proof.

## Show it red first

For any claimed behavior change or bug fix, reproduce the old behavior before
trusting the new one: run the exact same check, environment, fixtures, and doctor
against the base revision (in a disposable checkout if changes are already in
place) and store both results in the same run folder. Red counts only when the old
side runs and exhibits the old behavior—a setup error is not red.

If the check passes on both sides, refine it until it discriminates or mark the
claim `untested`. If the base cannot run directly, revert the change in a
disposable copy; if that also fails, mark `untested` and explain why. Reuse
matching red evidence from `tdd` or `diagnosing-bugs` when the method matches.

## Drive

Exercise public interfaces only; a CLI can drive a UI, whereas internal setters
and test-only endpoints can prepare state or aid diagnosis, never prove public
interaction.

- **By hand:** wait for settled state, inspect rendered view and semantic tree,
  perform one meaningful action, and inspect before the next. Target roles,
  labels, and identifiers; use current-state coordinates only when no stable
  target exists.
- **With a suite:** map each assertion to a real check; confirm target, fixtures,
  filters, optional checks, and retries. Afterward reconcile every selected test
  with actual skips, unmet preconditions, and unfinished runs; count duplicate
  tests once and record every attempt. Exercise uncovered assertions yourself. A
  green command, zero tests, partial results, or a passing rerun never establishes
  a pass. Keep required broader gates and report any skipped.
- **Unchanged or stuck state:** record the observation before retrying. Retry once
  only when evidence shows the target moved or had not settled, recording the
  retry as its own attempt; a repeated failure is evidence. After a stuck or
  surprising state, verify instance health and restore known state even if the
  process looks alive.
- **Intermittent reports:** choose an attempt count up front (`~3 / failure_rate`,
  e.g., ~30 for 1 in 10) for both sides, restore equivalent state with disposable
  or uniquely named data before each attempt, record every outcome, and count
  recovery retries separately.

## Judge

Compare observed results with written expectations and usability (layout, readability, focus, input,
navigation, loading, empty, disabled and error states). For qualitative work or
competing candidates, agree on concrete criteria, references, and the judge up front. Never
invent scores for taste. Keep approval gates open until the user accepts.
Read saved data or files afresh outside the current screen and record what you
read. Confirm changed tests, fixtures or measurements still detect failure and
measure the same work.

Classify every mismatch:
- **Drift:** recipe or doc is wrong; adjust steps for this run, rerun, report the
  drift, and leave the doc untouched.
- **Harness gap:** tooling cannot observe the result; fix within task scope or
  mark `blocked`.
- **Product failure:** mark `failed`; fix only if the task includes fixing it.

Never weaken an assertion to accept a defect. Call a failure pre-existing only
with a matching runtime baseline (same source including local changes,
environment, fixtures, and method)—matching source or another revision's results
do not show that—and state comparison limits.

## Clean up and report

Pass or fail, stop only this run's processes and sessions, remove their disposable
data and run scratch, and leave reused services and source fixtures alone.
Reopen kept proof after cleanup to confirm it survived. Report each workflow's
entry point, actions, expected and observed results, absolute proof path, and one verdict per assertion:
- `passed`: observed result matched.
- `failed`: observed result differed.
- `blocked`: missing prerequisite prevented the check.
- `untested`: no check ran, or none distinguished old behavior from new.

A workflow passes only if every required assertion passes; otherwise it takes the
first applicable status of `failed`, `blocked`, `untested`.

Report defect reproduction separately as `reproduced` or `not reproduced in N
attempts`. Reproducing a defect on the build under test fails its assertion;
failing to reproduce does not prove a fix. Mark a fix claim `passed` only when the
defect reproduced on the old behavior and a cause-tied check now passes (otherwise
`untested`, or `blocked` without an independent expectation).

Name omissions, unmapped surfaces, blockers, and drift (stating what the map or
doc should read, and that `setup-sreestack` can apply it). For user-only steps,
give the exact action and location, continue independent checks, resume when
they finish, and label results `user-reported`. Use
[Show Me](../show-me/SKILL.md) with this evidence when showing results or letting
the user try them.
