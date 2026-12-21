---
name: prototype
description: Use to prototype UI or explore visual directions and interactions by seeing or trying options before production. Excludes direct styling or art-direction implementation.
---

# Prototype

Explore and settle an open UI design decision—from comparing competing interaction
models on a board to building runnable UI on the target platform—before production
implementation. Start from an open UI decision or surface, the existing interface or
target platform, and nearby project code. Leave clearly marked, reviewable options with
labeled evidence (or critiqued key screens for a Look pass). You are done for a decision
when the question and mode are explicit, each option tests a distinct answer (or a Look
pass locks one direction and token plan), relevant states and interactions are exercised
or drawn for the chosen mode, presentation makes judgment easy, and evidence plus
remaining gaps are clear; after a decision, completion also requires a recorded verdict
(including the settled UI contract when handing off an open surface) and disposition of
the disposable work.

A prototype is an exploration surface, not authorization to ship the result.

## Shared safety

Across every mode—including live-app captures during grounding—reuse safe read-only data
access when helpful, stub writes, keep experimental state local, and prevent external
side effects. When exercising or capturing a state would write real data or trigger
external effects, keep that step stubbed, record the unexercised or unreachable state as
a gap, and offer a provider test mode, disposable account, or local fixture instead.

Outside Concept divergence storyboards (which must be labeled as not proof of native
feel), use a browser mockup for a native product only when the user requests or accepts
that fidelity. When target tooling is unavailable, name the blocking gap and what any
fallback can and cannot establish.

## Choose the depth

Inspect the request, current interface, nearby code and tooling. Use the lightest
mode that settles the question. Ask only about choices that materially change
the build and continue safe, reversible work while waiting.

- **Concept divergence** comes first for an open interaction model on a new or
  reworked surface. Run [concept divergence](references/concept-divergence.md)
  in a plain baseline look before live code or styling. After the pick, use a
  Look pass for open visual identity and a Target prototype only if live feel,
  gestures or timing still need proof.
- **Look pass** applies when interaction is settled and appearance is open.
  Hold interaction fixed, apply [art direction](../ui-design/references/art-direction.md)
  to key screens, present via [Show Me](../show-me/SKILL.md) and stop for the Look decision.
- **Target prototype** is the default for localized layout, control, navigation
  or live-feel decisions with a known interaction shape. Follow the
  [target procedure](references/target-prototype.md) to build and exercise
  runnable options and comparison controls on the real platform.

For every mode distinguish observed behavior from drawn or unverified states.
Leave the choice open until the user picks one or asks you to choose;
combine parts only when the resulting direction remains coherent and testable.
Close every mode with Record and dispose below.

## Record and dispose

Before a decision, keep the prototype or board reviewable on the task branch or a clearly marked dev
surface. Once a direction is chosen, record the winner and why in a durable surface already
in scope (such as a calling workflow's record, PR description, project note, or authorized
issue update). When handing off an open surface for spec or production implementation, include its UI
contract in that verdict—confirm user-facing copy, shortcuts, and motion choices with
the user (via Show Me) before marking them settled, and label any unconfirmed values
explicitly as assumptions or proposals so downstream specs do not treat them as decided:
- **Anatomy:** each part named the way code should name it.
- **States and copy:** idle, active, working, empty, long/crowded, error, and first-run
  states with copy and truncation rules.
- **Access and input:** keyboard focus order, shortcuts, accessible names, and
  state-change announcements.
- **Motion:** triggers, properties, curves, durations, and reduced-motion behavior (via
  `animate`), keeping high-frequency transitions crisp.

When production implementation is in scope, apply the chosen direction with the project's
normal quality checks and remove prototype controls and unused options. Preserve the
prototype branch or artifacts when the user requests it, revisiting the comparison still has
value, or no durable record is authorized (recording the branch pointer and run steps in the
durable record when available); otherwise retain the decision and evidence there and clean
up the disposable work. A prototype-only request ends with a reviewable prototype or
settled direction, not a production change.
