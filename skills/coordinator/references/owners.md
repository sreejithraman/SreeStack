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
