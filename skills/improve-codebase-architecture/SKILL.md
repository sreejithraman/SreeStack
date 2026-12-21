---
name: improve-codebase-architecture
description: Use when asked to find structural problems in existing code, propose structural refactors, or plan an architecture migration. Excludes routine diff review and new interface design.
---

# Improve Codebase Architecture

Surface architectural friction and propose **deepening opportunities**—refactors
that turn shallow modules into deep ones for testability and AI-navigability.
Start from a named area, pain point, or recent codebase hot spots. Leave
evidence-backed recommendations in chat (an HTML report only when requested) and,
for a design or migration request, a checked plan. You are done when the
completion criteria in stage 4 hold for the chosen finish line.

Resolve glossary paths with
[glossary paths](../domain-modeling/references/glossary-paths.md) before reading
or writing domain vocabulary (`GLOSSARY.md` names good seams; ADRs in `docs/adr/`
record settled decisions). Use
[Codebase Design](../codebase-design/SKILL.md)'s exact vocabulary and principles
throughout, including its deletion test for suspected shallow modules.

Own structural improvement; [Correct](../correct/SKILL.md) owns mining repeated
agent mistakes and proving their prevention (use its findings as input when
addressing an evidenced failure class). Apply
[Redesign From First Principles](../engineering-principles/references/redesign-from-first-principles.md)
when shaping candidates,
[Model the Domain](../engineering-principles/references/model-the-domain.md)
when ownership or event order governs correctness, and
[Migrate Callers Then Delete Legacy APIs](../engineering-principles/references/migrate-callers-then-delete-legacy-apis.md)
when moving callers.

## Choose the finish line

Default to interactive exploration: present candidates, let the user pick one,
then explore its design together. For a requested autonomous investigation or
experiment-backed plan, carry strong candidates through design and technical
checks before returning the recommendation; resolve routine technical questions
from code and experiments, asking only for product, access, or scope decisions
that materially change the result. Both paths return recommendations; a planning
request never authorizes production refactoring.

## 1. Explore

**Scope before scanning (YAGNI):** if the user named a module, subsystem, or pain
point, use it; otherwise inspect recent commit history (`git log --oneline`) to
prioritize actively changing hot spots before widening the net. Read `GLOSSARY.md`
and relevant ADRs first.

Explore read-only, delegating only as [Orchestration](../orchestration/SKILL.md)
allows. Use [architecture signals](../codebase-design/references/architecture-signals.md)
as the investigation checklist. Give delegates that checklist, scope, domain
vocabulary and ADRs. Require evidence for every finding.
Check ownership and enforcement with
[preventing recurring mistakes](../codebase-design/references/preventing-mistakes.md).

Require caller traces, constructible states, and maintenance history—never layout
or size preferences alone. Accept the findings against the assigned scope and
evidence before recommending changes.

## 2. Share findings and recommendations

Lead in chat with the strongest recommendation. For each candidate give the
finding with file links or examples, the change in plain domain and design
terms, why its benefits justify the cost and tradeoffs, and confidence
(`Strong`, `Worth exploring`, or `Speculative`).

If nothing earns a refactor, say so and why. Flag ADR conflicts only when
observed friction justifies reopening them.

Only on explicit request, deliver an [HTML report](HTML-REPORT.md) alongside
the high-level recommendation in chat.

In interactive mode, ask which candidate to explore before designing interfaces.
In autonomous mode, pick the strongest candidate (or compare contenders when a
real tradeoff remains) and continue below.

## 3. Explore the design

In interactive mode, use [Grilling](../grilling/SKILL.md) after the user chooses
a candidate (constraints, dependencies, deepened interface, what sits behind the
seam, surviving tests). In autonomous mode, settle those from code, ADRs, and
evidence, escalating only user-judgment or missing-access questions.

- Test unresolved assumptions with an [architecture experiment](../codebase-design/references/experiments.md).
  Compare caller requirements, migration cost and enforceable invariants.
  Return commands, observations and limits separately from unrun proposals.
- **Lifecycle candidates:** include a compact transition table per Model the
  Domain's stateful behavior rules, comparing lifecycle ownership and caller
  obligations, and carry observed event sequences into verification plans. For
  multi-actor, crash-recovery, cross-relaunch, or external-sync protocols (not
  single-actor UI state) whose interleavings unit checks cannot exhaust,
  model-check invariants in scratch via
  [formal verification](../verify/references/formal-verification.md) as
  design-model evidence before recommending the transition design.
- **Alternative interfaces:** compare structurally distinct designs through
  [Arena](../arena/SKILL.md) (comparison-only by default unless synthesis is
  requested) using [Design It Twice](../codebase-design/DESIGN-IT-TWICE.md).
- Apply [Domain Modeling](../domain-modeling/SKILL.md) criteria. Propose glossary
  and ADR changes in the recommendation or plan. Offer an ADR for a durable,
  load-bearing rejection reason unless self-evident. Write project docs only
  with explicit authorization.

## 4. Return a usable plan

For a migration plan, connect the finding to the target interface and owner,
affected callers and compatibility paths, migration order, enforcement,
verification, tradeoffs, rejected alternatives, experiment artifacts/commands,
proposed checks, and any glossary or ADR updates.

Interactive findings are complete when worthwhile candidates have evidence,
reasons, and confidence. A requested design or plan is complete when its
technical uncertainties have been checked (or have explicit evidence gaps and
next checks) and the migration and proof are concrete enough to review.
Production implementation happens only within the user's authorized scope; hand
selected designs that need design-in-the-loop implementation to
[Architect](../architect/SKILL.md), carrying forward checked findings and
experiments.
