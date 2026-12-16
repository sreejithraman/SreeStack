---
name: prototype
description: Use when asked to build a UI prototype, explore or compare interaction models for an open UI surface, or settle a UI design decision by seeing or trying options before production implementation. Excludes pure CSS or styling fixes with a settled interaction (ui-design).
---

# Prototype

Explore and settle an open UI design decision—from comparing competing interaction
models on a board to building runnable UI on the target platform—before production
implementation. Start from an open UI decision or surface, the existing interface or
target platform, and nearby project code. Leave clearly marked, reviewable options with
labeled evidence, and after a decision, a recorded verdict (with the settled UI
contract when handing off a full surface) and disposition of disposable work. You are
done for a decision when the question and mode are explicit, each option tests a
distinct answer, relevant states and interactions are exercised or drawn for the chosen
mode, comparison is easy, and evidence plus remaining gaps are clear; after a decision,
completion also requires a recorded verdict and disposition of the disposable work.

A prototype is an exploration surface, not authorization to ship the result.

## 1. Choose the depth

Inspect the request, current interface, nearby code, and available tooling. Pick the
lightest mode that answers what is actually unsettled—do not run storyboard divergence
for a small control tweak, and do not jump straight to one polished screen when the
interaction model itself is open:

| What is unsettled | Mode | Path |
| --- | --- | --- |
| A localized layout, control, navigation, or live-feel tradeoff (interaction shape is mostly known) | **Target prototype** *(default)* | Build 1–2 runnable options directly on the target platform (sections 2–6 below). Skip storyboards, job matrices, and a separate Look pass. |
| The surface's interaction model is open (nobody agreed *what it is* or *how you use it*—new surface, redesign, or "what should X look like") | **Concept divergence** | Run [concept divergence](references/concept-divergence.md) first: jobs, ground, baseline reference frame, 3–5 complete 3-frame flows in plain baseline look on one board, and an independent critic matrix before the user picks. Follow with a Target prototype only if the pick still needs live feel, gesture, or timing proof. |
| Interaction is settled (right after a Pick, or from the start) and visual identity or look is open | **Look pass** | Hold interaction fixed. Use [art direction](../ui-design/references/art-direction.md) (and [extract-taste](../extract-taste/SKILL.md) when working from a visual reference) to lock one primary reference and token plan, redraw key screens using only those values, and run an independent screenshot critique before presenting. |

Keep human stops to real decisions: stop on **Jobs** only when ambiguous (otherwise
state them and continue straight through Ground, Diverge, and Compare), stop on
**Pick** with the board and matrix ready, and stop on **Look** when visual identity is
open. Ask only when a missing choice would materially change what you build; continue
safe, reversible work while waiting.

## 2. Frame the experiment (Target prototype)

State the design question, where the prototype will run, and what evidence
distinguishes the options. Size the option set to expose the real decision (honoring
any count the user specifies):
- One concept when testing whether a specific direction works.
- Two when the decision is a genuine tradeoff.
- Additional options only when each tests a distinct direction the existing set does not.

Unless the user's question is specifically about copy or color, options should differ in
layout, information hierarchy, navigation, behavior, or motion.

## 3. Choose the real surface

Prefer the existing screen with its surrounding navigation, components, and representative
content; use a separate prototype route, screen, preview, or dev target when no existing
screen fits. Mark prototype files, entry points, and controls clearly and keep them out of
release builds.

Load only the specialists the experiment needs: [ui-design](../ui-design/SKILL.md) for
visual direction and browser behavior/accessibility, [animate](../animate/SKILL.md) when
motion is part of the question, and [swiftui](../swiftui/SKILL.md) or
[uikit](../uikit/SKILL.md) for native Apple construction and behavior.

Match the platform for a **Target prototype**:
- **Web:** prefer the existing route; a query parameter makes each option easy to reopen and
  share.
- **SwiftUI or UIKit:** use the app's framework. A preview answers static layout questions;
  use the running app for navigation, gestures, keyboard behavior, system UI, or runtime
  behavior.
- **Other mobile or desktop:** use the app's normal framework and host with relevant input
  methods and window sizes.

For a **Target prototype**, use a browser mockup for a native product only when the user
requests or accepts that fidelity. For **Concept divergence**, an HTML board,
[create-canvas](../create-canvas/SKILL.md) workspace, or optional design canvas is an
intentional storyboard medium for comparing interaction models quickly—label it as a
storyboard, not proof of native feel. When target tooling is unavailable, name the
blocking gap and what any fallback can and cannot establish.

## 4. Build safely

Use the project's components and design system while letting each option make its structural
choice. Share stable fixtures and controls without forcing options through a premature
abstraction.

Use the same representative content and meaningful empty, loading, error, crowded, or
first-run states across options. Reuse safe read-only data access when helpful, stub writes, keep
experimental state local, and prevent external side effects. When the workflow would write
real data or trigger external effects, keep that step stubbed, state what was not exercised,
and offer a provider test mode, disposable account, or local fixture instead.

Spend effort on the dimensions the question tests (hierarchy, spacing, touch targets, safe
areas, keyboard overlap, resizing, motion), adding only enough disposable, reliable behavior
to try the flow. Prefer running the prototype over
production-grade automated coverage; add a narrow test only when non-obvious experimental
logic would otherwise make the result untrustworthy.

## 5. Make comparison easy

For multiple Target prototype options, add one development-only control that names the active option and
switches without rebuilding, visually separated from and clear of the interface under
review:
- **Web:** a switcher updating the option through the router; keyboard shortcuts must not
  hijack text inputs or controls.
- **Mobile:** a debug menu, sheet, or compact native picker respecting safe areas and
  existing gestures.
- **Desktop:** a development menu or toolbar suited to the app.

Keep sample state stable across switches when that makes the comparison fair; when options
require different state or navigation, reset to a known starting point and make the reset
visible. Give each option a short name stating its design choice.

## 6. Exercise and present

Run every Target prototype option on the target platform and exercise the interactions that answer the design
question. For multiple options, exercise the switcher and confirm it stays clear of the
interface and interactions under review. Use [verify](../verify/SKILL.md) when judgment
depends on a real workflow, and [show-me](../show-me/SKILL.md) to choose demonstrations and
access.

Give the run command or build target, entry screen, option controls, and environment
prerequisites to revisit the prototype. Label each screenshot or recording by option,
explain the tradeoff each option tests, and name any behavior or platform condition that
remains unverified. Leave the choice open until the user picks one or asks you to choose;
combine parts only when the resulting direction remains coherent and testable.

## 7. Record and dispose

Before a decision, keep the prototype or board reviewable on the task branch or a clearly marked dev
surface. Once a direction is chosen, record the winner and why in a durable surface already
in scope (such as a calling workflow's record, PR description, project note, or authorized
issue update). When handing off an open surface for spec or production implementation,
settle and include its UI contract in that verdict so downstream work does not re-invent it:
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
