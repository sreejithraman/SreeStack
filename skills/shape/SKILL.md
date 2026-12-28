---
name: shape
description: Use to plan a project, explore an idea, sharpen a prompt or brief, synthesize a spec, split a plan into tasks or publish tickets. Excludes direct implementation and running a settled plan.
---

# Shape

Turn the conversation into one brief another owner can act on without
reopening settled decisions. Planning stops there unless the user also asks
to build or coordinate. A plan, its approval or a proposed finish line grants
no permission to start owners, schedule work, publish or merge.

## Resolve what would change the plan

Read the request, corrections, named sources and affected code. Reuse the
project's terms, architecture decisions and existing evidence. If the user
already settled the direction, synthesize it without another interview.

- Separate the desired result from the proposed method. If a stronger target,
  better evidence or a technique from another field would change the result,
  propose it and keep any expansion outside the agreed scope.
- Check facts yourself. Use [Research](../research/SKILL.md) for X, YouTube
  or a research brief. Test consequential assumptions with disposable
  experiments when possible.
- For a visual choice, use [Prototype](../prototype/SKILL.md) and
  [Show Me](../show-me/SKILL.md) to let the user compare real options.
  Keep the selected design and what it settles.
- Use [Grilling](../grilling/SKILL.md) only for decisions the user needs
  to make. Keep exploring independent questions while waiting. Consult
  [Architect](../architect/SKILL.md) for consequential interface design
  and [Domain Modeling](../domain-modeling/SKILL.md) for durable terms or
  decisions. Stay within planning scope.

## Keep one brief

For a simple request, answer inline. For a prompt rewrite, return a copyable
prompt with the goal, constraints, method and evaluation. For a project, update
one authorized record as decisions change. If none exists, use a task-owned
draft in host scratch space and link its absolute path. Write project docs
only on request. A requested spec is the brief itself.

Keep the following details where they affect execution.

- Who benefits, what should change and what stays out of scope.
- Settled decisions, corrections, constraints, holds and links to sources
  or approved designs. Preserve reasons that rule out tempting alternatives.
- Each outcome's scope, inputs, access gaps and [proof](../verify/references/acceptance.md).
  Prefer existing tests of observable behavior. Include how to check the
  combined result where outcomes interact.
- Shared contracts, material assumptions and open decisions with what each
  blocks. Preserve any requested stopping point. If only a build can settle
  a question, propose **Try** and say what the user would evaluate.

Keep unresolved work visibly open. If the idea is dropped, record why and stop.
Only [draft tasks or publish to a tracker](references/tickets.md) on request.

## Hand off once

Show the brief and any unresolved decision. For planning alone, stop.
If another workflow asked for planning, return the brief to that owner.

When the user asks to build, route one outcome to [Implement](../implement/SKILL.md).
For several outcomes or “give it to coordinator”, use [Coordinator](../coordinator/SKILL.md).
Honor an execution request already made without another approval round.
Pass the latest brief and the user's actual instruction together. Reuse
the existing owner. If the receiver cannot open the record, include the brief
inline. Let the execution owner split and track the work.
