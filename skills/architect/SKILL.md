---
name: architect
description: Use for architect requests or consequential interface and ownership decisions that need a design before implementation.
---

# Architect

Design consequential interfaces and module structure from caller usage first,
synthesize across independent candidates, and keep the sketch aligned while
implementation fills it in. Start from a design request, existing callers and
constraints, or a caller-supplied selection. Leave a caller-first type sketch,
module map, and design rationale—plus verified code when implementation is in
scope. You are done when the requested finish line is met (design package,
ordered migration plan, or verified implementation) with checked vs unproven
claims separated.

Use [Codebase Design](../codebase-design/SKILL.md) terminology. Skip the panel
for routine changes with an established shape. Set the finish line and open a
task plan for Ground, Sketch, Agree, Implement and, if needed, Scrap.

## Phase A: Ground the problem

Build a real mental model of every system the change touches: read affected
callers, types, state owners, project glossary, and relevant ADRs, and trace how
data and control flow and which invariants must hold. Use [Why](../why/SKILL.md)
when redefining ownership or layering so prior rationale acts as a constraint. Skip
Phase A only for genuinely greenfield work, still naming requirements and caller
constraints.

## Phase B: Sketch

If the caller supplied a selected design, reuse its rationale, checked findings,
and experiments while they still fit current callers and requirements; fill gaps
and reopen only unresolved or invalidated choices without running a new panel.

Write caller usage before deriving types. For fresh decisions give
[Arena](../arena/SKILL.md) the grounding and [candidate brief](references/design-candidate.md).
Require at least two independent whole designs per
[Exhaust the Design Space](../engineering-principles/references/exhaust-the-design-space.md).
Request synthesis for a design package. For alternative interfaces apply
[Design It Twice](../codebase-design/DESIGN-IT-TWICE.md) and stop at comparison
unless synthesis was requested. Record why constraints favor any consensus
and which alternatives lost.

- Before synthesis [screen every candidate’s contributor path](../codebase-design/references/preventing-mistakes.md).
  Prefer designs where copying a nearby example with limited context preserves
  repo-wide invariants. Favor deeper interfaces that keep call chains short.
- **Test empirical questions:** use [Prototype](../prototype/SKILL.md) for UI
  interaction and
  [architecture experiments](../codebase-design/references/experiments.md) for
  caller compatibility, state, concurrency, or performance. For multi-actor,
  crash-recovery, cross-relaunch, or external-sync lifecycles whose
  interleavings unit checks cannot exhaust (not single-actor UI state),
  model-check invariants in scratch via
  [formal verification](../verify/references/formal-verification.md) as
  design-model evidence. Record what each experiment or model check proved and
  what stays unproven before finalizing synthesis.

## Phase C: Agree (opt-in)

Stop at the checked design for design-only requests or the ordered migration
plan for planning requests. For authorized implementation proceed directly
unless the user requested a checkpoint. In that case show the design and wait
for sign-off.

The accepted design can be its own commit when commits are in scope. Keep
temporary scaffolding inside development boundaries and restore delivery checks
before handoff per
[Outcome-Oriented Execution](../engineering-principles/references/outcome-oriented-execution.md).
Use [Review](../review/SKILL.md) if independent pre-implementation assessment
was requested. Treat human pushback on the shape as Phase A evidence: re-ground
and re-run Phase B before writing code.

## Phase D: Implement against the sketch

Replace `not implemented` bodies with code and pseudocode with logic. Treat the
accepted sketch as the contract: surface deviations rather than absorbing them
silently—if a function needs an unanticipated parameter, determine whether the
sketch was wrong, a requirement was missed, or the implementation overreached.
Resolve technical questions from code and experiments; ask the user only for
product choices that materially change the result.

Implement with [TDD](../tdd/SKILL.md) at the agreed seams, sequencing multi-part
work into small verifiable units. Verify real workflows with
[Verify](../verify/SKILL.md), demonstrate integrated results with
[Show Me](../show-me/SKILL.md), remove temporary stubs and comparison controls,
and record decisive evidence in the project record already in scope.

## Phase E: Scrap when the architecture is wrong

When implementation repeatedly produces friction the sketch cannot absorb, scrap
the sketch instead of bolting fixes onto a wrong design per
[Redesign From First Principles](../engineering-principles/references/redesign-from-first-principles.md)
and [Fix Root Causes](../engineering-principles/references/fix-root-causes.md).

Distinguish isolated cases or inherent data complexity from repeated workarounds
across unrelated code, special branches for unrelated cases, type escapes
(`any`, casts, always-set optionals), unexpected locks on supposedly unshared
state, leaked internal rules or two independent deviations of the same shape.

Re-ground with new caller and runtime evidence as day-one constraints.
[Subtract Before You Add](../engineering-principles/references/subtract-before-you-add.md)
so the redesign starts smaller, then return to Sketch within scope.

## Outputs

Pair the type sketch (one file for small changes, module map plus types for
larger ones) with the [design rationale](references/design-rationale.md).
Record Arena's verdict or the supplied selection there. Check or explicitly
bound technical uncertainties before delivering the requested plan. Include
verified implementation only when authorized.
