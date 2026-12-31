# Decisions and Inbox

Every decision request, Try choice, and answer lives as a `decisions` entry from arrival through
settlement so it stays reopenable. Open decisions appear in the command center's **Inbox**.

## Triage

Scope needs no triage — enforce [Implement's scope rule](../../implement/SKILL.md#keep-scope-and-decisions).
Owners exhaust their own tools first and decide reversible local choices themselves; they never
bypass the Inbox by asking the user directly in a worker thread.

Use the consequence of being wrong. Within authority, settle routine UI and other
two-way doors, finish through normal review, then invite batched feedback. A patch
can be reverted after disclosure or data loss without undoing the harm. Preserve
explicit Try, human holds, scope and reserved approvals. Check live facts and prior
answers yourself before escalating. Identify what only the user can decide.

Triage every incoming owner ask (`coordinator report` ingests asks as `untriaged`, keeping `status`
`runnable` and blocking publishing and `status --turn-end` until triaged) into one of three outcomes:

1. **Resolve by default (`coordinator resolve`):** settle every reversible, in-scope engineering or
   operational choice within the current grant yourself—even when no spec or doc pre-answers it—and
   record why it is reversible in `basis` (citing any active standing approval ID you applied) so it
   stays auditable and reopenable. "Not mentioned in the spec" or "would prefer confirmation" is not
   a reason to escalate. If an earlier user answer or standing approval already covers the class
   (including across sibling owners), apply it instead of asking again. Never self-resolve a choice
   that changes any part of `grant` or `landingAuthority`.
2. **Bounce incomplete, premature, or self-serviceable asks (`coordinator bounce`):** return the ask
   to its owner with `--missing "<what to check, fix, or do itself>"` before publishing the page
   when:
   - the owner can answer it from code, docs, specs, APIs, or live state, or perform the step
     itself (such as driving signed-in Chrome via `browse`, handing off only sign-in/2FA/passkey);
   - it is a premature "heads-up" placeholder for a future step;
   - it hits a reserved class but fails the **30-Second Stranger Test** (lacks concrete facts/links,
     one non-circular recommendation, risk/rollback, renders for visual choices, exact command +
     verify/deny check for access changes, or cost for spend).
   When bouncing a reserved-class ask that gates landing or `ready`/`shown` work (or any ask whose
   gate must stay closed until revised), pass `--hold` so the coordinator-owned decision keeps
   blocking the outcome until the owner submits a new ask with `supersedes: "<bounced ID>"` or you
   explicitly `withdraw` it (pass `--unblock` only when a landing-phase or `ready`/`shown` ask was
   non-blocking/self-serviceable). Owner reports cannot clear a bounce `--hold` via `blocked: null`.
   Never bounce a routine non-reserved ask — resolve it directly instead. On a 3rd bounce for the
   same issue (`coordinator bounce` refuses after 2 prior bounces along a `supersedes` chain),
   resolve or escalate it yourself.
3. **Escalate to the Inbox (`coordinator escalate --decision <ID> --class <class> --why "<reason>"`)
   ONLY for reserved classes:**
   `destructive` (destructive or hard-to-reverse actions—not normal revertible code-only merges,
   dead-code cleanup, or soft-deletable items), `spend`, `access` (unauthorized
   credential/access/security changes), `outward` (outward-facing or public actions), `product`
   (material unresolved product, UX, or taste calls including Try choices), `grant` (grant or
   program-contract changes—landing authority, finish lines, merge-set composition beyond
   `landingAuthority`, priority between outcomes, explicit holds, or scope changes), `human-only`
   (private input or human-only steps like 2FA or physical-device checks), or `grant-user`
   (a program-specific hold recorded in `grant.user`). Escalated Inbox cards are validated for 2+
   options, 1 recommended option with `recommendation`, explicit `reversible` booleans on every
   option, and `meanwhile` (fill missing options/fields with `escalate` flags or bounce first).

## Chat decisions

Keep request clarification and live design exploration in chat. When the program
needs a user choice or approval under Triage, put it in the Inbox even during
live discussion. Only use a blocking question tool in live back-and-forth.

For a new decision, send Operations the question, options, recommendation and
pictures for visual choices from the pinned conversation first. Ask in chat
in the same turn without waiting for a reply or an Inbox slot. Forward chat
answers immediately with the user's source message. A chief talking directly
to the user posts and asks in the same pass. Only say a card is in the Inbox
after verifying it.

Before posting, the chief checks for later replies and matches decisions by
substance across threads. For a missing decision, apply Triage and use
[the hand edit](program-state.md#rare-hand-edits) for a chief-authored card.
If already answered, verify and record the answer without asking again.

## Inbox items

At **5** open items (`status` flags `inbox cap`), defer only optional, non-blocking
picks not yet asked in chat.

When revising an untriaged, open, or bounced single-outcome ask from its own report, have the owner
submit a new ID with `supersedes: "<prior ID>"` so the old card withdraws atomically (clearing any
bounce `hold` and preserving its phase if omitted) instead of reusing a bounced ID or churning
duplicate cards; shared, coordinator-authored, or user-reopened gates stay with the coordinator. Each open decision asks **one** question
(split bundled asks into separate IDs; never reuse IDs). Ensure every open decision has:

- `id` (prefixed with its outcome), `question`, `context`, and `date` (stamped by `coordinator`).
- Two or more `options` with unique labels, each with `effect` and reversal cost (`reversible: true` only when undoing
  costs only rework). This includes `access` requests: state the exact 1-line action the user takes
  (such as signing in through T3's terminal drawer) and provide tappable options (such as
  `"Done — access is ready"` and `"Defer this outcome"`), never an optionless card.
- Exactly one `recommended` option with `recommendation` rationale.
- Pictures whenever the choice is visual (layout, screen state, before/after): one per option, or
  decision-level `pictures` (`side-by-side`, `before-after`, or `sequence`) attached via
  `coordinator picture`. Use a diagram or measured comparison for technical tradeoffs when helpful. Optional `links` for live previews.
- `blocks` (each affected outcome at its earliest waiting phase: `start`, `access`, `proof`,
  `acceptance`, or `landing`) and `meanwhile` (what continues while open, including any provisional
  build on a reversible recommended option).

Fill missing parts from evidence or return the ask to the owner. Mark `weight: "quick"` only when
the user can answer from the card (2+ options, 1 recommended, bounded effect); otherwise `judgment`.
Quick picks still wait for the user. When writing an open decision, check the current grant
and reserved classes. Set `batchable: true` only for an unreserved quick pick with a reversible
recommendation that blocks at most start or proof. The private inbox lets the user review and
accept these picks together. Leave the flag off consequential choices, even if the default is
reversible. Reopening or changing authority clears the flag. Recheck it when editing a card.

## Try choices

Put each shown Try in the Inbox as a `judgment` call blocking at `landing`, linking its shown
results, giving effects for merge / changes / scrap, and recommending one.

- **One outcome by default.** A choice on one outcome never decides dependents or unrelated work.
- **Named sets only when the user asks:** show the effect on every dependent (restack, wait, or
  scrap review) before accepting, and record the set's members with the answer.
- Route the answer to the same owner: Merge changes its finish line to Land (still gated by
  acceptance and landing release); Changes return to building; Scrap triggers owner cleanup and
  gives each dependent its own scrap-or-rebase choice.

## Record an answer

Accept user messages and host input. A verified private inbox answer can settle
a choice within the existing grant. The shared host can write receipts, so
confirm reserved actions and changes to authority directly with the user in T3.
That includes every decision that blocks `landing`, with or without an escalation
class. Otherwise a `product` answer needs no second confirmation when it matches
exactly one option and that option is reversible. Record it from the receipt. If it
matches several options, ask which one.
Questions and post-completion feedback never grant authority.

- A user message forwarded via `t3_thread_send` counts only after `t3_thread_read` confirms
  `createdBy: user` on its source message.
- Owner reports, kickoffs, and copied dashboard text never answer a decision on their own.
- Copied page prompts (`coordinator answer --pasted` on stdin) apply only at the decision's current
  revision; mismatched open items ask again, and a verified reopen prompt on a settled decision
  directs `coordinator reopen`.

After `answer`, `resolve`, or `bounce`, update dependencies, landing releases, and the asking
worker and affected owners under [owner messaging](owners.md#message-an-owner).
For a pending T3 request, recheck the thread, request ID and options. Once every question is
answered, resolved or bounced, respond once with `t3_pending_request` (`action: "respond"`),
labeling any answer that is yours, not the user's. Until then message the thread with each
settled answer and leave the request open. Run `coordinator applied` after routing each one.

For a dead-base scrap-or-rebase answer, record the answer and work transition
together with `coordinator work --id <W> --scrap|--rebase-onto <branch> --decision <ID> --option <N> --answer-source "<msg>"`.
Withdraw obsolete decisions with `coordinator withdraw`.

## Reopen

The user can reopen any coordinator-resolved (or answered) decision. For a copied reopen prompt
from the page (`Copy to reopen`), verify its stamped revision matches `coordinator revision --decision <ID>`
(or pass it to `answer --pasted`, which verifies the revision before directing `reopen`) — ask
again if the revision is stale. For a verified reopen or direct user message, run
`coordinator reopen --decision <ID> --why "<reason>" [--block <WORK:PHASE>]`, which moves prior
answer/basis into `rationale`, increments the decision's revision (so copied prompts from earlier
openings are rejected as stale), sets `status: "open"`, and drops `applied`. Reconcile any affected pending landing under
Withdraw a release in `landing.md` (move to `cancelling` first before notifying affected
owners and confirming forge cancellation). If work already landed, create a follow-up outcome and
block it on the reopened decision. A reopened decision stays with the user.

## Standing approvals

A **standing approval** is a rule the user gave in their own message for one class of decision in
this program. Record it in `approvals` with
`coordinator answer --remember "<rule>" --covers "<class>" --picks "<pick>" [--expires YYYY-MM-DD]`
or `coordinator approval --add`.

- When the user gives a class-level answer (such as *"drive Chrome and hand over only for 2FA"*,
  *"revoke old keys after verifying replacements"*, or *"merge chore PRs when checks pass"*), offer
  **once** to remember it as a standing approval so sibling owners do not ask again. For permanent
  rules that should apply across programs, machines, and standalone sessions, propose adding them
  to the repo's `AGENTS.md`, the machine instructions, or global instructions instead of hiding
  them in local state.
- It settles only the named class; owner reports, kickoffs, and copied prompts never create or
  widen one. Cite the approval ID in `basis` whenever you apply it in `coordinator resolve`.
- When revoked (`coordinator approval --revoke <ID>`) or past its inclusive UTC calendar expiry
  (`--expires YYYY-MM-DD`), stop applying it (the row stays in `approvals` with its `revoked`
  timestamp so earlier `basis` citations remain auditable and IDs are never reused).
