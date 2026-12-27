# Outcome owners

## Message an owner

Read the committed route and recent direction. Contact only the current owner when
it needs to act and shared state alone is insufficient. Resolve unclear ownership
before assigning overlapping work or using a shared resource. In an ensemble, send
reports to Operations. Only the update automation wakes the pinned conversation.

For a persistent T3 thread use `t3_thread_send` with `mode: "auto"` for work needed
now. Omit `freshContext` and `outputSchema` so a running turn can receive it. Check
for `steered` or `started`. A queued message waits until the turn ends. Use
`t3_queue` with `promote_to_steer` for your queued messages needed now, cancel
superseded ones and reserve `queue` for after-turn work. Restart only when the
current turn must stop. Check delivery, holds and current responsibility before
resending anything.

When a T3 delegated task must start with a slash command, use `role: "general"`
and put the command first. Other roles prepend text.

## Recover an owner

A settled thread retains its outcome until closure or explicit transfer. For an idle
owner that owes work, read its latest report, waits, PR state and files. Resume it
with the exact revision and missing check. Handle ambiguous launches and failures
under [worker recovery](../../swarm/SKILL.md#recover-a-worker).

Replace an outcome owner only after confirmed loss or repeated failures such as
dropping the same correction across turns. A model difference, question or single
failed check never justifies replacement. Account for every pending run, confirm
writers stopped, reconcile files and carry forward partial results, holds, proof,
failed assumptions and open decisions. If a new attempt would add no evidence,
record the blocker. This recovery applies only to workers.

## Reconcile missed findings

The program coordinator (Operations in an ensemble) compares the owner's closing
messages or delegated result and report with the committed record. Check for
actionable engineering findings still open, including ones mentioned only in prose.
Reuse matching discoveries and their dispositions.

For a missing held PR reply, have the owner include the GitHub thread ID in
`followups[].thread`. Run `record.py report` before routing to keep the reply
pending. For other missed findings use `record.py discovery --add` with
`--origin`, `--work`, `--text` and `--evidence`.

Route each finding to a tracked issue or a named active owner who accepted it,
or record why it was dropped. Offering another session leaves it open.

## Work outside the program

Reuse an existing issue or an accepted handoff first. File a new issue only
for independently actionable work with evidence and permission under the grant.
Confirm first on external repos.

If filing needs permission or a tracker, the coordinator keeps responsibility.
In one [validated record edit](program-state.md#rare-hand-edits), add an open
[Inbox decision](decisions.md#inbox-items) with the discovery ID as its source
and set `awaitingDecision` on the open discovery to that decision's ID.
Use `blocks: []` when no active work is blocked. Leave the route pending and
hold any PR reply. The decision can now reach the user at turn-end.

After the decision closes, check authority, act on the answer and record the
actual issue, accepted owner or drop reason with `discovery --id <ID> --route
"<disposition>"`. Only then send that route to the PR owner for any held reply.
