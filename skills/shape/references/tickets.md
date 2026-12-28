# Requested task lists and tracker publication

For a breakdown, use the brief or the supplied plan, issue and comments directly.
Keep each outcome independently checkable end to end. Include its proof,
inputs, approvals, real blockers and requested stopping point. Identify shared
contracts before dependent work. Show which results can proceed together and
which share a writer or resource. Return the list without starting owners.

## Publish only on request

Use the named tracker or `docs/agents/issue-tracker.md`. Resolve missing tracker
choices with the user. For a single spec, publish the brief and link the
result from the record. Keep one authoritative copy.

For tickets, show the proposed split and blockers for approval before publishing
unless the user explicitly waived that check. Use the approved list if supplied.
Publish blockers first, one ticket per result. Include proof as a checklist,
link the parent or spec, and leave the parent unchanged.

- In local Markdown, use `.scratch/<feature-slug>/issues/<NN>-<slug>.md` from
  `01`, with `Status: open` and a `Blocked by:` line listing prerequisite numbers.
- On a tracker, use native dependencies or sub-issues where supported,
  otherwise list prerequisite IDs under `Blocked by:`.

Verify the links and report any unpublished items. Publication alone never
starts implementation.
