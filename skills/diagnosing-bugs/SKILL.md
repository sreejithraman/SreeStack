---
name: diagnosing-bugs
description: Use when the user asks to diagnose a failure or reports a bug or unexplained slowness.
---

# Diagnosing Bugs

Trace a reported failure or slowdown to an evidence-backed root cause. Report the
diagnosis as provisional whenever no runnable loop exists. Repair only when
authorized and finish repairs only after Phase 6.

Resolve domain terms with
[glossary paths](../domain-modeling/references/glossary-paths.md) and read
relevant ADRs when exploring affected modules. Use
[Fix Root Causes](../engineering-principles/references/fix-root-causes.md) for
repair ownership and
[Attack the Premise](../engineering-principles/references/attack-the-premise.md)
when successive fixes fail the same check.

## Protect evidence

Pass potentially sensitive artifacts through a redacting filter so secrets become
`<REDACTED>` **before tool output enters the conversation**—on initial reads as
well as final reports. Reference credentials via environment variables, quote only
signal lines from captures that may hold auth headers, and ask the user if
redacted evidence is insufficient.

## Phase 1: Build a feedback loop

Before hypothesizing, run one command that goes red on the actual bug path
and can go green after repair. Show the redacted invocation and output.
Only the provisional path below permits diagnosis without a runnable loop.

- Assert the exact symptom in the shortest faithful run with a fixed end.
  Launch and memory workloads may take minutes.
- Pin time, seeds, filesystem, and network for a repeatable verdict. For flakes,
  raise, pin, and record the reproduction rate using repetition, concurrency,
  stress, or timing.
- Run unattended. If human input is unavoidable, use `scripts/hitl-loop.template.sh`.
  Follow host browser routing before standalone drivers.
- For performance work, read
  [measurement validity](../engineering-principles/references/measurement-validity.md)
  before building a baseline, choosing a fix, or reporting comparisons.

**Apple targets:** load the matching reference—runtime/crashes/hangs:
[Apple runtime](references/apple-runtime.md); slow launch/hitches/CPU:
[Apple performance](references/apple-performance.md) (classify hangs with runtime
first); growing memory/leaks/jetsam: [Apple memory](references/apple-memory.md).
Drive Simulators through [Simulator Lifecycle](../simulator-lifecycle/SKILL.md)
and host device rules; reach physical devices via
[iOS verification](../verify/references/ios.md).

For timing or lifecycle bugs, capture starting state, event order, and active
operation identity, including cancellation, replacement, and completion timing.
For invalid transitions use
[Model the Domain](../engineering-principles/references/model-the-domain.md#stateful-behavior).

**When no runnable loop exists:** state what you tried and what blocks
reproduction, and ask for environment access, a redacted artifact (HAR, logs,
core dump, timestamped recording), or temporary production instrumentation
permission. A captured artifact showing the exact symptom in the affected build
supports a **provisional diagnosis**: skip Phases 2 and 4, rank falsifiable
hypotheses in Phase 3 against the artifact and code, and separate supported
conclusions from untested ones. Stay diagnosis-only until a runnable loop exists;
Phase 5 and verified-fix claims require one. Without a matching artifact, stop
before hypothesizing.

## Phase 2: Reproduce and minimise

Confirm the reported failure across repeated runs and retain exact output or
timing. Keep the original scenario for final verification. When noise obscures
the cause, shrink or remove one element at a time until any further cut turns the
loop green.

## Phase 3: Rank falsifiable hypotheses

Compare and rank all explanations consistent with the evidence. Predict what
change would remove or worsen the failure for each. Refine or discard any
explanation you cannot test.

## Phase 4: Probe predictions

Map each probe to a Phase 3 prediction and change one variable at a time. Prefer
debugger or REPL inspection; otherwise add targeted boundary logs tagged with a
unique prefix (such as `[DEBUG-a4f2]`) for clean removal. Avoid broad logging.
For performance regressions, establish a baseline with a timing harness, profiler,
or query plan before fixing. Bisect when comparing known-good and failing
revisions settles competing causes.

## Phase 5: Fix and add a regression test

Pick a **correct seam** reaching the actual failure and its triggering caller
chain (including multiple callers when needed). Starting from the Phase 2 repro,
repair through [TDD](../tdd/SKILL.md)'s red → green cycle at that seam; temporary
probes are diagnostic, never regression or acceptance tests. If no correct seam
exists, record the architectural limitation. In either case, rerun the Phase 1
loop on the original unminimised scenario.

## Phase 6: Clean up and report

Finish only when:
- the original repro is green;
- the regression test passes (or its missing seam is recorded);
- any repair affecting a user workflow has a passing [Verify](../verify/SKILL.md)
  verdict (a green diagnostic loop is evidence, not acceptance; Verify can reuse
  matching red evidence);
- all temporary probes are removed (search for the unique debug prefix to
  confirm log removal);
- throwaway prototypes are removed or moved to a clearly marked debug location.

State the supported cause in the report and commit or PR message. For a
recurring failure class, report examples, verified cause, and live path for
the caller to route. An isolated incident supports only a regression repair.
Keep diagnosis focused on this failure. Historical mining and broader
prevention require user authorization. Pass recurring evidence to
[Correct](../correct/SKILL.md) only on direct request within that scope.

If the decisive fact required deep investigation, propose the cheapest persistent
signal that would have exposed it earlier (health check, counter, or structured
log), naming the fact and its runtime and privacy costs; implement only within
authorized scope, keeping persistent signals distinct from temporary probes.
