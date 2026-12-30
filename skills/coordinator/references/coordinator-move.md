# Move or take over the coordinator

Only one thread coordinates a program at a time so two coordinators never act on stale state or
clobber `program.json`. `coordinator` enforces `chief` on `init`, writes, `status`, `--turn-end`, and
`--heartbeat` whenever caller identity is known (`T3CODE_THREAD_ID` wins and refuses a conflicting
`--chief-id`; outside T3, `--chief-id` is used) and `chief` is a thread link (a non-link `chief`
warns with the repair command and proceeds), refusing mismatched callers unless `--takeover` is
explicitly passed on `move` or `land --landing --to cancelling|withdrawn|landed`.

## Check the coordinator

Before acting on any request, direction, report, event, or pasted answer, and before every record
write, read `chief` from `git -C /absolute/path show HEAD:program.json`. Before messaging that
thread, read it with `t3_thread_read`, reconcile recent direction with `next`, live owners, waits,
and `owner.route`, and apply [owner messaging rules](owners.md).

If this thread is not `chief`, forward actionable items to `chief` via `t3_thread_send` (linking
the user's source message for requests, directions, or answers). Stop there unless
following the pinned [conversation](ensembles.md#conversation) instructions. Unwatch PRs when the
coordinator asks. If `chief` is unavailable, recover in place or report the blocker.
Only an explicit user request to transfer ownership permits the recovery steps below.
Keep ensemble conversations pinned. These transfer steps apply to legacy programs only.

## Move

Only the current coordinator moves a program:

1. Reconcile every pending landing release (`released`, `submitted`, or `cancelling` in `landings`):
   withdraw it under `landing.md` (Withdraw a release: moving active releases to
   `cancelling` first, confirming forge cancellation, then marking `withdrawn` or `landed`).
   `coordinator move` refuses while any landing release stays pending.
2. Run `coordinator move --chief <new thread link>` (updates `chief` and sets every live owner's
   `owner.route` to `t3_thread_send` to the coordinator). Do **not** publish from this thread.
3. Delete your heartbeat (`delete_scheduled_task` in T3) and message the new thread via
   `t3_thread_send`. Owners keep running.

## Take over

If `chief`'s thread cannot act, ask the user to approve a takeover unless already explicitly requested.
With approval:

1. Interrupt the old thread (`t3_thread_interrupt`) if still active and delete its heartbeat (`grant.heartbeat`).
2. Reconcile any pending landing releases bound to the old chief in the same order as
   Withdraw a release in `landing.md`: first move each active release to `cancelling`
   (`coordinator land --landing <ID> --to cancelling --note "Coordinator takeover" --takeover`), which fences
   its lander while keeping `coordinator move` blocked until forge confirmation; notify/fence its
   lander, cancel any in-flight forge auto-merge or merge-queue entry, and once confirmed stopped
   mark it `withdrawn` (or `landed` if it already merged) with `--takeover` (`--takeover` on
   `land` permits only `cancelling`, `withdrawn`, or `landed`).
3. Repeat until the old thread is idle or gone (`thread_not_found`) and `chief` at `HEAD` names
   this thread: run `coordinator move --chief <this thread link> --takeover` without publishing, interrupt the
   old thread, and confirm via `t3_thread_read`. If it will not settle or a call fails, stop and
   report an incomplete takeover.

## Same-thread provider switch

When this thread's model or provider changes in place (such as Claude ↔ Codex ↔ another provider
via `t3_thread_configure` or the model picker), `chief` and the bound heartbeat stay the same, so
do not run `coordinator move`. Instead:

1. Check the existing private inbox route under `hosting.md`.
2. Verify the existing heartbeat's `enabled` and `nextRunAt`.

## After either

The new coordinator keeps the same program folder and git history, verifies private sync under
`hosting.md`, and sets up its own heartbeat bound to its thread (`grant.heartbeat`). The rest of
the grant stays unchanged. Reconcile state as on resume, send owners their updated route, watch any
delegated owner's pending PRs, and ask any remaining old thread to unwatch.
