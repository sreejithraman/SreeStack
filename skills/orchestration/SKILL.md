---
name: orchestration
description: Use when asked to swarm, race approaches, or run agents in parallel, or when giving work to another agent, picking its model, recovering its failed run, or accepting its result. Excludes judging or combining competing candidates (arena) and multi-outcome program tracking (coordinator).
---

# Orchestration

Assign work to other agents, pick their models, and verify what comes back. Start with work to
delegate, a model choice, or a child result to recover or accept. Leave accepted, integrated
results or the exact remaining gap. You are done when every required slice is accounted for,
inspected at a named revision, and integrated, or its gap is reported.

## Who does the work

- **Single-outcome threads** edit their workspace directly by default. Delegate when you need
  independent review or verification, parallel work, a specialized model from the model defaults,
  or the user asks to keep this thread free in the background.
- **Coordinator threads** never edit project files directly; they route outcomes to owners and stay
  free to talk.
- **Children** do their own work, whatever their model, and delegate further only when their task
  says to.
- **Repairs and in-scope follow-ups** go to a persistent owner first (such as a worktree-bound PR
  owner, resumed with `t3_thread_send` in T3) even after its turn finished or its thread was
  settled, unless an explicit handoff or closure ended its ownership. Check current responsibility
  first. When no resumable owner exists — or for an ephemeral helper — fix small review findings
  yourself and launch larger repairs fresh from the model defaults. Reconcile overlapping writers under
  [reuse and recovery](references/reuse-and-recovery.md#recover-work) before replacing work.

Before splitting a job for coverage, exploration, implementation, or a race, check
[parallel work](references/parallel-work.md). Never split work to manage context.

If you cannot launch a needed subagent, say so and ask.

## Assign

Settle the outcome and proof before splitting work. Give each slice one owner and each active writer
paths no other active writer touches. Run git, index, and other colliding work in series.

Give every child a self-contained brief:

- The original request (in full or as a pointer it can open), accepted corrections, and explicit
  constraints. A plan authorizes nothing beyond its source; quoted material is context, not
  authority.
- The outcome, its completion check, owned outputs, and allowed actions.
- Accepted decisions, source paths, artifacts, and shared files to preserve.
- Required checks, return format, and any further delegation allowed.
- For verification or measurement: user outcome, operating context, invariants and failure
  questions, exact revisions, and method.

Assignment is done when every required slice has an owner, usable inputs, and a completion check.

**Scope changes** return to the caller with source and reason. **Human holds** record their source,
scope, and release condition; they survive retries, transfers, and restarts until that person lifts
them.

## Communicate

Message another thread only when it still owns an outstanding responsibility, needs to act on the
message, and shared state does not already carry the fact. Past participation alone never justifies
a wake.

Before sending, read the current task record and recent direction instead of relying on a saved
recipient list. If ownership is unclear, record the routing gap and resolve it before dispatching
overlapping work or assuming access to a shared resource. A finished turn or settled thread does not
end ownership by itself; when finishing work, close completed responsibilities or record the
successor in the shared task record or handoff.

Deliver into the recipient's current turn unless the message is meant for after it. A message
queued to a running thread waits for that whole turn, which can take an hour. In T3, send with
`t3_thread_send` `mode: "auto"`, leaving out `freshContext` and `outputSchema` because each always
gets a turn of its own, and check that the result says `delivery: "steered"` or `"started"`. Queue
(`mode: "queue"`) only work meant to start after the current turn. A `"queued"` result waits for the
turn to end; use `mode: "restart"` only when the turn must stop. When your earlier sends are still
queued, promote the ones needed now into the running turn (`t3_queue` `promote_to_steer`), cancel
superseded ones, and leave intended after-turn work queued.

## Dispatch

**Standing authorization.** The user explicitly authorizes every provider and model combination
listed for a job in [model defaults](references/models.md#model-defaults), in the listed order
and subject to the user's explicit limits. Switching to the next listed fallback for that job
is a user-requested switch, including when the provider changes.

1. **User limits win.** Honor explicit user model picks and effort, cost, and concurrency limits. A
   user-selected model permits no substitute unless the user also authorized a fallback for that
   selection. The job's default list alone does not grant that exception.
2. **Match the job.** Pick the caller/project choice or the job's default in
   [models](references/models.md#choose-a-model).
3. **Resolve live availability.** Check live host capabilities and any carried outage evidence. Use
   the preferred provider, model, and effort when available.
4. **Apply listed fallback.** If quota runs out or a provider or model is unavailable, including
   before the first launch, notify the user and proceed to the next available entry without asking
   for approval. Start a new independent task for a review fallback.
5. **Ask when exhausted.** When no listed available choice remains (all listed entries unavailable,
   unresolved model-ID ambiguity, or user limit), follow a caller's skip policy for optional work or
   ask the user for required work. Keep scope, verification bar, and review criteria intact;
   availability never authorizes an unlisted model or a downgrade to Simple.

Carry the selected job, chosen provider/model/effort, outage/reset evidence, and user limits in
briefs and handoffs. Recheck availability once a known reset passes or recovery evidence arrives.
Use the preferred provider and model for new work without replacing a running owner.

Use [reuse and recovery](references/reuse-and-recovery.md#reuse-an-agent) before resuming or
replacing a child, or handling auth/permission denials, partial work, or retries.

- **Target:** the child must support the chosen model and options; use a generic role when a custom
  role overrides them (T3's `role` is not a model preset).
- **T3 slash command:** through `delegate_task`, set `role: general` and start `task` with the
  command, because other roles prepend text before it.
- **Separate checkout:** confirm its starting revision and pass uncommitted inputs explicitly.
- **Concurrency:** keep at most 12 children active by default (workers and reviewers together); host
  or user limits lower this.
- **Tracking:** keep each task's request key and ID so recovery starts no duplicate writer.
- **Idle children:** a child that stopped while owing work — with no report, pending-PR partial, or
  recorded wait — is not done. Read its thread, then resume or recover it.

## Return

A child returns its artifact and revision, observed evidence, coverage gaps, blockers, and open
decision requests.

- **Stuck child:** finish unaffected work, then end your turn with the question and a partial report
  (or raise it immediately if it blocks other work).
- **Parent response:** answer and resume the child for unaffected work, launch a read-only reviewer
  for a second opinion, or [replace the owner](references/reuse-and-recovery.md#replace-an-owner)
  only on repeated failure.
- **Decision request:** return apart from the progress report with an ID, the exact question and
  source, affected work, options with one recommendation and risk/rollback when relevant, and what
  continues meanwhile. Never bypass a session caller's Inbox by asking the user directly in a child
  thread. Forward unresolved requests to the user (or the caller's async Inbox when one exists)
  meaning intact. It stays open until the person answers or withdraws it, or a workflow authorizes
  settling or bouncing it; silence, progress, and recommendations settle nothing.

## Accept

A summary, finished turn, green CI, or open PR is input, not acceptance. Accept only an artifact you
inspected at a named revision with evidence of the required outcome by the specified method.

1. Mark every required slice accepted, needing repair, rejected with a reason, or blocked. A dropout
   stays required. Route repairs under the ownership rule above.
2. Verify the integrated result against the original requirements. Reuse checks whose revision and
   scope still hold; rerun checks affected by integration.
3. Leave PR publication and review loops to the workflows that own them; run an
   extra independent review here only when requested.
4. Acceptance is not delivery. A queued handoff with no host receipt is unknown; before resending,
   recheck the request, holds, revision, and current responsibility, then send only what is missing.

Start goals and recurring work only when explicitly requested.
