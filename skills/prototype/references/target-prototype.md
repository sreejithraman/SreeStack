# Target prototype

## 1. Frame the experiment

State the design question, where the prototype will run, and what evidence
distinguishes the options. Size the option set to expose the real decision (honoring
any count the user specifies):
- One concept when testing whether a specific direction works.
- Two when the decision is a genuine tradeoff.
- Additional options only when each tests a distinct direction the existing set does not.

Unless the user's question is specifically about copy or color, options should differ in
layout, information hierarchy, navigation, behavior, or motion.

## 2. Choose the real surface

Prefer the existing screen with its surrounding navigation, components, and representative
content; use a separate prototype route, screen, preview, or dev target when no existing
screen fits. Mark prototype files, entry points, and controls clearly and keep them out of
release builds.

Load only the specialists the experiment needs: [ui-design](../../ui-design/SKILL.md) for
visual direction and browser behavior/accessibility, [animate](../../animate/SKILL.md) when
motion is part of the question, and [swiftui](../../swiftui/SKILL.md) or
[uikit](../../uikit/SKILL.md) for native Apple construction and behavior.

Match the platform:
- **Web:** prefer the existing route; a query parameter makes each option easy to reopen and
  share.
- **SwiftUI or UIKit:** use the app's framework. A preview answers static layout questions;
  use the running app for navigation, gestures, keyboard behavior, system UI, or runtime
  behavior.
- **Other mobile or desktop:** use the app's normal framework and host with relevant input
  methods and window sizes.

Use a browser mockup for a native product only when the user requests or accepts that
fidelity.

## 3. Build safely

Use the project's components and design system while letting each option make its structural
choice. Share stable fixtures and controls without forcing options through a premature
abstraction.

Use the same representative content and meaningful empty, loading, error, crowded, or
first-run states across options, applying Prototype's shared safety rules (keep writes
stubbed and state local, record unexercised states as gaps, and offer a test mode,
disposable account, or local fixture).

Spend effort on the dimensions the question tests (hierarchy, spacing, touch targets, safe
areas, keyboard overlap, resizing, motion), adding only enough disposable, reliable behavior
to try the flow. Prefer running the prototype over
production-grade automated coverage; add a narrow test only when non-obvious experimental
logic would otherwise make the result untrustworthy.

## 4. Make comparison easy

For multiple options, add one development-only control that names the active option and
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

## 5. Exercise and present

Run every option on the target platform and exercise the interactions that answer the design
question. For multiple options, exercise the switcher and confirm it stays clear of the
interface and interactions under review. Use [verify](../../verify/SKILL.md) when judgment
depends on a real workflow, and [Show Me](../../show-me/SKILL.md) to choose demonstrations and access.

Give the run command or build target, entry screen, option controls, and environment
prerequisites to revisit the prototype. Label each screenshot or recording by option,
explain the tradeoff each option tests, and name any behavior or platform condition that
remains unverified. Then finish with Record and dispose in Prototype.
