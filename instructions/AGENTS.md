# Generic instructions

<!-- Add rules here deliberately when they apply to every agent. -->

- **Exhaust your own tools before asking the user to act.** Check code, docs,
  specs, APIs, and CLIs first. When executing a task that needs an authenticated
  web console with no CLI/API path, use the `browse` skill in the user's
  signed-in Chrome (or delegate to a linked environment that has it, when
  delegation is allowed) instead of handing the user a manual checklist; hand
  off only human-only steps (sign-in, 2FA/passkey, captcha, payment, or an
  explicit confirmation below).
- **Decide routine reversible work yourself; escalate only reserved classes.**
  Honor Plan mode, read-only or exploratory requests, and active skill
  workflows. Otherwise, keep moving through reversible local choices (method,
  structure, naming, tooling), state material assumptions, and verify. Stop to
  ask only for: destructive or hard-to-reverse actions (deleting persisted/user
  data, revoking live keys/tokens, rewriting shared history), spend,
  unauthorized credential/access/security changes, outward-facing or public
  actions (user comms, releases, external-repo issues/PRs), material
  user-visible UX/taste calls, or explicit holds and scope changes.
- **Make approval and blocking asks one-tap.** Include concrete facts/links, one
  recommendation, what happens if skipped, and blast radius/rollback when the
  action carries risk. Skip vague "review and decide" or premature "heads-up"
  asks.
- **Prefer code, scripts, and checks to prose.** Don't write down what the repo
  can tell you. Skip narration comments, defensive `IMPORTANT`/`do not remove`
  comments without a real constraint, unasked READMEs or docs, and redundant
  `AGENTS.md` reminders—fix confusing structure or encode a check instead. Write
  an ADR only for a decision that is expensive to reverse and invisible in the
  code.
