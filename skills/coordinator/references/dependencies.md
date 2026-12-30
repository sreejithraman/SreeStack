# Dependencies, stacks, and integration

## From brief to owners

Use the latest brief or go straight from the request, tickets and comments,
or active work. Read named sources and check accepted corrections, project
rules and current code. Flag a materially simpler approach if one is obvious.
Preserve approved designs, exclusions, holds and the requested finish line.
Resolve gaps from evidence before asking about a material open choice.
Reuse settled outcomes and existing owners. Skip a separate spec or task list.

Map each requested result to one owner and a check that proves it works
end to end. Split by independently verifiable results, never by context size
or technical layer. Keep destructive or outward-facing steps separate and
gated on authorization. Name one owner for the combined result and its proof.

Settle shared contracts first or make defining them a prerequisite. For each
pair proposed to run together, check that both can finish against fixed inputs
without waiting on or revising around the other's decisions. Otherwise add a
dependency or combine the work. Coordinate shared writes, accounts, fixtures,
ports and devices even across separate worktrees.

For a mechanical migration that breaks callers, add the compatible form first,
migrate callers in independently checked batches, then remove the old form once
all batches and running versions are clear. Dual-write and backfill stored data
as needed. If batches cannot pass independently, use an integration branch
with a final combined check before landing.

## Ready

Start only when dependencies have delivered, inputs and approvals exist, the result can be checked
and concurrent work meets the independence conditions above. An empty blocker
list alone is insufficient. If the only missing input is an open decision with
a reversible recommendation, build provisionally on that stated assumption.
Keep the decision open. Acceptance and landing wait for the answer. Never
assume permission for destructive or outward-facing actions or bypass a hold.
For single-outcome handling see [provisional work](../../implement/references/provisional.md).

## Frontier scheduling

A dependency is satisfied for building when its artifact is available and verified at the
dependent's base. Another owner's unmerged branch can satisfy it (making the dependent provisional);
a finished turn, closed ticket, or absent PR cannot. Keep logical dependencies (`blockedBy`) apart
from branch order (`stackedOn`).

1. Read specs, tickets, open PRs, and edges; resolve cycles, missing blockers, and ambiguous
   contracts before starting affected work.
2. Apply the readiness checks above to each outcome. Track
   accepted artifacts yourself — trackers may hold tickets open until final merge.
3. Start ready owners within [worker limits](../../swarm/SKILL.md#assign) (using a canary unit first for 3+
   homogeneous outcomes). Independent outcomes branch from the intended shared base; dependents
   stack only once all required inputs are committed on the chosen parent branch.
4. Recompute the frontier after every accepted result, landing, answer, or dependency change.

## Coordinating provisional work

Record each provisional outcome's `basis`, `clears`, and `on` (if resting on another owner's
outcome) in `program.json`, and show what continues in the holding decision's `meanwhile`.

- **Base changed:** dependents restack and recheck bottom-first, one owner at a time.
- **Base landed, or decision answered as assumed:** owner refreshes affected proof, drops
  `## Provisional`, and returns through acceptance and landing release.
- **Decision answered another way:** owner rebuilds on the answer or offers the work for scrap.
- **Base scrapped or closed without merge (dead base):** halt every dependent with its own
  scrap-or-rebase decision in the Inbox. Record the user's choice atomically with
  `coordinator work --scrap` or `--rebase-onto <base> [--stack-on <layer>]` plus `--decision`:
  - Onto another unmerged layer: retargets `stackedOn` and `provisional.on`.
  - Onto the target branch: drops `stackedOn` and clears dead-base `provisional`; owner restacks
    and refreshes proof.
- **Two close options:** when building both costs less than waiting, the outcome's owner builds
  both on separate branches as a [Swarm](../../swarm/SKILL.md) race; the user's answer keeps one
  and scraps the other.

## Stacks and joins

Plan branch topology before dispatch when outcomes must review as one chain or a dependent needs
multiple unmerged inputs:

- Linearize independent inputs A and B feeding C as A → B on A → C on B. Record `stackedOn` apart
  from `blockedBy`, and verify C's base contains both inputs before C starts.
- If A and B already have sibling PRs, pick an anchor and have B's owner restack only B's change
  onto A via [gh-stack](../../gh-stack/SKILL.md), preserving local files under
  [preserve local files](../../gh-stack/references/preserve-local-files.md). Refresh diffs, review, and
  proof affected by the base change.
- Serialize restacks bottom-first (one writer per branch). Never invent multi-parent stacks in a
  linear-chain tool; if the repo cannot support the chain, collapse into one cohesive outcome with
  one owner or escalate the topology choice in the Inbox.

## Integration

Check compatibility at shared boundaries as results arrive. Concurrent merges move integration tips,
invalidating earlier proof — recheck affected scope before accepting, and verify combined behavior
where outcomes interact, not only isolated slices. When the program grows, classify additions as
required or optional (`work --optional`), and escalate scope/limit tradeoffs in the Inbox.
