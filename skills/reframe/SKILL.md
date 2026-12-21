---
name: reframe
description: Use when asked to sharpen or stretch a prompt, task brief, or acceptance criteria. Excludes direct implementation and code review.
---

# Reframe

Turn a request and its context into a stronger, execution-ready brief (or a
copyable prompt when prompt rewriting was asked) while preserving explicit
constraints. You are done when every required field under **Return the brief**
is delivered to the caller (or handed to authorized execution if the user also
asked to execute).

Read the request, settled decisions, and relevant project evidence, scaling the
pass to what is unsettled: a clear request needs only a short confirmation.
Separate the desired result from the proposed means, label stretch proposals
beyond authorized scope as proposals, and use
[acceptance guidance](../verify/references/acceptance.md) for evaluation
criteria.

## Four lenses

Choose only the lenses that materially improve the task—extra deliverables must
earn their place:

- **Outcome:** who needs what change, and what decision or activity does it
  serve? Consider whether a stronger target or lasting workflow beats a one-off
  artifact, keeping stretch targets distinct from the agreed finish line.
- **Depth:** what original inputs, expert methods, or instruments make the work
  more rigorous? Test consequential assumptions against raw evidence rather
  than naming a persona; predictive claims need evaluation on unseen evidence.
- **Range:** what adjacent field handles these activities better, and which
  concrete technique or tool transfers cleanly?
- **Evaluation:** how and by whom will the result be judged, what must survive
  unchanged, and what setup or data is missing?

Use [Research](../research/SKILL.md) when factual uncertainty could change the
framing, run disposable in-scope experiments when an empirical check would
settle a decision-changing assumption, and keep ambitious targets distinct from
proof they were met.

## Return the brief

State the outcome and target, covered code, preserved constraints, out-of-scope
items, methods, required inputs/tools/environment/access (separating available
resources from missing setup), evaluation, finish line, material assumptions
and unknowns, and any meaningful framing changes. For a lasting workflow, name
its signal, action, feedback, and owner; treat a proposal alone as authorizing
neither automation nor recurring execution. Reuse an existing format or task
record when present. For prompt rewriting, return a copyable prompt with
outcome, preserved constraints, methods, and evaluation.

Reframing alone authorizes no implementation, native goal, schedule, or
external action. When another workflow calls Reframe, return the brief to that
owner without starting another copy of its workflow. For a direct request,
return the brief in chat or the requested destination, and continue to
authorized execution only when the user also asked to execute.
