---
name: codebase-design
description: Use for deep-module design, interface seams, testability, AI navigability, or shared deep-module vocabulary.
---

# Codebase Design

Provide the shared deep-module vocabulary, seam principles, and structural checks
for designing or restructuring code. Start from a module, interface, or structural
friction question. Leave consistent terminology and grounded interface, ownership,
or experiment recommendations. You are done when every structural choice uses this
vocabulary consistently and rests on caller, state, or maintenance evidence.

Resolve project, legacy, or custom glossary paths with [glossary paths](../domain-modeling/references/glossary-paths.md) before reading or writing the domain vocabulary.

## Glossary

Use these terms exactly.

- A **module** has an implementation and exactly one interface at any scale,
  from a function or class to a package or tier-spanning slice. Avoid “unit”,
  “component” and “service”.
- **Interface** includes everything callers must know about signatures, invariants,
  ordering, errors, configuration and performance. Avoid “API” or “signature”
  (public methods or a TypeScript declaration alone are too narrow). Can fewer
  methods, simpler parameters or more hidden complexity serve the same callers?
- **Implementation** is the code inside the module.
- **Seam** is where the interface lives and behavior can change without editing
  that location. Choose placement separately from what sits behind it. Avoid
  “boundary” because it can mean a bounded context. Private, swappable parts
  can have internal seams for the module's own tests without enlarging its
  external seam.
- **Adapter** names the role of satisfying an interface at a seam. Use
  implementation for its contents. A small adapter can hide extensive database
  code; a large one, such as an in-memory fake, can have a tiny implementation.
- **Depth** measures behavior callers and tests can exercise per unit of
  interface learned. Prefer deep modules that hide complexity. A shallow
  module has an interface nearly as complex as its implementation. Reject ratios of
  implementation lines to interface lines because they reward padding.
- **Leverage** lets many callers and tests gain capability from one deep module.
- **Locality** concentrates knowledge, changes, fixes and verification there.

## Principles

- **The deletion test.** Imagine deleting the module. If complexity vanishes, it was a pass-through. If complexity reappears across N callers, it was earning its keep.
- **The interface is the test surface.** Callers and tests cross the same seam. If you want to test *past* the interface, the module is probably the wrong shape.
- **Own the lifecycle.** When correctness depends on event order, a deep module owns the states, allowed transitions, and effects. Callers express intent through its interface rather than coordinating flags or remembering operation order. Model the lifecycle explicitly under Model the Domain below.
- **One adapter means a hypothetical seam. Two adapters means a real one.** Don't introduce a seam unless something actually varies across it.

When designing or assessing ownership and enforceable interfaces, read
[preventing recurring mistakes](references/preventing-mistakes.md). Use it to
check whether a contributor working from a few files can follow the supported
path without silently breaking rules elsewhere.

When investigating structural friction or reviewing a structural change, use
[architecture signals](references/architecture-signals.md) to trace caller
obligations, state validity, ownership, and scattered changes before recommending
a redesign.

Read [Model the Domain](../engineering-principles/references/model-the-domain.md)
when choosing state ownership or module responsibilities,
[Type System Discipline](../engineering-principles/references/type-system-discipline.md)
when designing domain types,
[Boundary Discipline](../engineering-principles/references/boundary-discipline.md)
when setting visibility or enforcement points, and
[Test Behavior, Not Implementation](../engineering-principles/references/test-behavior-not-implementation.md)
for the interface's test surface.

## Going deeper

- **Deepening a cluster given its dependencies:** [DEEPENING.md](DEEPENING.md) (dependency categories, seam discipline, and replace-don't-layer testing).
- **Exploring alternative interfaces:** [DESIGN-IT-TWICE.md](DESIGN-IT-TWICE.md) (compare independent designs on depth, locality, and seam placement, with synthesis when requested).
- **Testing an unresolved technical assumption:** [architecture experiments](references/experiments.md) (disposable caller, type, state, or measurement checks before production migration).
