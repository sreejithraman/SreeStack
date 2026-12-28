---
name: verify
description: Use to verify product behavior, reproduce a defect, confirm a fix, audit UI, stress-test edge cases, or prove invariants. Also use when a change touches an existing formal check.
---

# Verify

Exercise the path the user takes. Report routine checks and observations
inline. Keep [reusable proof](references/proof.md) for visual claims and
when a caller, investigation or later session needs the evidence.

## Choose the check

Cover the requested behavior, affected callers and plausible failure paths.
Follow the project's verification map when available, including setup and
affected recipes. Preserve required checks and report drift. Include unmapped
surfaces in whole-app checks. Route requested map edits to
[SreeStack Setup](../setup-sreestack/SKILL.md).

Ground expectations in requirements, a trusted example or established behavior.
Block claims without an independent expectation or runnable entry point.
Exercise public interfaces with existing harnesses where possible. Use
internal setters only for setup or diagnosis. Check the visible result and
side effects. Confirm persistence with a fresh read. Replay relevant event
orders, especially interruption, retry, cancellation and late completion.

Use the relevant guide for [web](references/web.md), [iOS](references/ios.md),
[macOS](references/macos.md) or [terminal and services](references/terminal-and-service.md).
For specialized checks, see [interface audits](references/interface-review.md),
[edge data](references/edge-data.md), [performance measurements](../engineering-principles/references/measurement-validity.md)
and [acceptance criteria](references/acceptance.md) for qualitative targets,
comparisons or test repairs.

Follow [formal verification](references/formal-verification.md) for invariant
or race proofs and changes to a formal check or the code it models.
Model results alone cannot establish product behavior.

## Check the target

Run the project's read-only doctor if present. Confirm the actual build,
local edits, target, account, test mode and readiness after setup. Bound waits.
Use isolated empty state for first launch. A substitute cannot prove
target-specific behavior. Follow [Simulator Lifecycle](../simulator-lifecycle/SKILL.md)
for simulators and emulators, [device delivery](../show-me/references/native-device-delivery.md)
for physical installs and [authenticated verification](references/authenticated-verification.md)
before login or credential use.

Use disposable data and verify what dry runs actually skip. Stop before
unauthorized side effects. Real money, customer data and external recipients
require explicit authorization. [Isolate concurrent runs](../engineering-principles/references/separate-before-serializing-shared-state.md)
or serialize shared state. When changing isolation, prove two runs can coexist
and stopping one leaves the other working.

## When the claim needs a baseline

Check new behavior against the requirement directly. To confirm a fix,
reproduce the exact symptom on the old build and show the same scenario
passes after repair under equivalent conditions. Reuse matching failure
evidence. A setup error doesn't count. If both versions pass, refine the
check or mark the fix `untested`. Require a matching runtime baseline to
call a failure pre-existing.

A field report tied to the affected build can support a provisional diagnosis.
For intermittent failures, set a trial count up front, restore equivalent state
and report failure counts and total attempts on each side. A quiet run alone
cannot prove a fix.

## Report the result

Match required tests to actual attempts across filters, shards and retries.
Count missing or unfinished tests as gaps. Preserve skips and failures.
After a surprising result, recheck the target and restore known state.
Demonstrate that changed tests and fixtures still catch the defect.
Keep responsibility for verdicts even when someone else drives.

Group passing checks and name each gap. Use `failed` for mismatches, `blocked`
for missing prerequisites and `untested` for unchecked claims. Mark the workflow
`passed` only if every required assertion passed. Label user-reported results.
For a reproduction request, report `reproduced` or `not reproduced in N attempts`
separately from the product verdict. If no attempt could run, name the blocker.
Repair failures only when authorized.

Even on failure, close only sessions and processes started for this check.
Remove its probes, disposable test data and run scratch. Preserve reused
services, source fixtures and user data. Report anything left behind.
Keep cited evidence accessible and use [Show Me](../show-me/SKILL.md) for
results the user can see or try.
