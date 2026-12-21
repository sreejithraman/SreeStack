---
name: pr
description: Use when asked to write a PR title or body, prepare or publish a PR, or watch or babysit a PR's checks and reviews.
---

# PR

Publish a change as a PR and watch it to ready. Start from a change or an existing PR.
Leave one PR at a verified head, with its checks and feedback accounted for. You are done
when the PR is [ready or a finished draft](references/watch.md#ready-or-blocked), or you have
named exactly what blocks it. A request for text alone is done when you return the text.

[Review Sweep](../review-sweep/SKILL.md) fixes findings. [Merge](../merge/SKILL.md) lands
PRs, so send a merge request there, including `/pr yolo`. A draft request wins over `/pr
yolo`. [gh-stack](../gh-stack/SKILL.md) owns stack operations.

Resolve the PR or branch, its immediate base, and what was asked. Leave unrelated local
work out of commits, review inputs, and fixes.

## Write the title and body

Use [PR body](references/pr-body.md). Return the text locally unless asked to update the
remote description. Writing text commits and pushes nothing.

## Publish

Watching an existing PR starts at step 4. For stacked PRs, run steps 1 and 2 on
each layer against its immediate base before `gh stack submit` (or `gh stack link`
when creating PRs or marking them ready), run each layer's held
`review-fix-loop` status command unchanged once its SHA is pushed, link every
layer in T3, and use Review Fix Loop's repair routing after a restack.

1. **Prepare it.** Check the diff for narration comments, unasked docs, and
   prose reminders already covered by code or verified checks (fix confusing
   structure or add and verify a check before removing the comment or reminder
   that covers it), then [commit](references/publish.md#commit).
2. **Get it reviewed.** Run [Review Fix Loop](../review-fix-loop/SKILL.md) on the committed
   head; record its `review-fix-loop` commit status once Prepare and review cover this change. A
   new head of reviewed work, such as after a base update or restack, uses its
   [repair routing](../review-fix-loop/SKILL.md#route-repairs) (clean disjoint base updates carry
   forward coverage; edits or interacting base changes run a repair pass). Earlier review of
   this exact commit [finishes it](../review-fix-loop/SKILL.md#finish) and posts the status.
   A draft PR carrying `## Provisional` may skip Review Fix Loop until the provisional
   condition clears or before marking it ready (`pr_state` blocks both drafts and
   `## Provisional`). Continue once required review and verification pass.
3. **Publish it.** Follow [publish](references/publish.md#push). Publish ready for review
   unless the user asks for a draft. In T3, link each PR you create, push to, or take over,
   including every stack layer.
4. **Watch it.** Follow [watch](references/watch.md).

## Report

Give the PR link, head and base, verification, readiness, blockers, and any `Deferred`
findings or `Stops` returned by review or feedback settlement for the caller to route. A
caller gets the same evidence plus related issues and task resources.
