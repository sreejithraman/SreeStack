# Git resources

## Inventory

When a repository is in scope, resolve the repository, worktrees, default and task branches,
relevant pull requests, and local or remote refs; refresh remote refs before judging branch tips.

For a merged PR, obtain the merge-time source head from the handoff or another immutable record;
the branch's current tip is not that evidence.

## Check eligibility

Inspect staged, unstaged, untracked and ignored files, nested repositories and worktree-specific
Git metadata. Preserve evidence, unrelated changes and anything still in use.

A commit has **landed** when it is reachable from its intended base, or when it equals or is an
ancestor of the verified merge-time source head of a PR merged into that base. Landed work is
complete; later commits on the same branch are not.

Before calling a branch or detached commit unfinished, look for its PR with
`gh pr list --head <branch> --state all --json number,state,headRefOid,baseRefName`. If no result's
head matches or contains the tip, try `gh api "repos/{owner}/{repo}/commits/<sha>/pulls"`: a reused
branch name can return an unrelated PR. A squash merge leaves the branch's own commits out of the
base, so commits ahead of the base do not show that work never landed.

### Git copy check

For a finished task, check whether dirty files are copies before treating them as unique.
Record the original tip and a ref **outside the removal set** that will keep each recovery
commit reachable. Check the tip too, including any commits made after a merge. A reflog,
an unreferenced object or a branch being deleted cannot protect a copy.

Compare each changed path in the index and working tree separately, including untracked
files. Verify exact bytes, file type and executable bit against the corresponding Git entries
in the retained history. Verify both sides of renames and the actual deletion relative to
the original version. Absence from an unrelated tree proves nothing. Record which commit
restores each version. If any version, dependency or ownership is uncertain, skip the
worktree. For unique work follow the saved copies rule within the user's scope.

## When saving unique work under the saved copies rule

- Changes and loose commits: detach `HEAD` so the branch tip stays put, commit the changes, then give
  each unique tip its own ref with
  `git update-ref refs/cleanup/<date>/<worktree>-<short-sha> <commit> ""`, which fails if the ref exists.
  If that repository is also being removed, write a `git bundle` of those refs.

## Remove eligible Git resources

- **Worktrees:** identify each exact inactive worktree and inspect its status, ignored files,
  `HEAD`, branch, and host ownership. Preserve active worktrees and user data; leave the current
  worktree in place for Codex. A clean detached worktree can still hold unique commits — remove
  it only when `HEAD` has landed, is reachable from a retained ref, or the user explicitly
  authorized discarding those commits. Inspect any host cleanup command before using it.
  Recheck consumers, refs and the full inventory immediately before removal. Stop on drift.
  Leave retained ignored data intact. Clear only individually verified task changes covered
  by the Git copy check, a verified save or explicit discard authorization. Use normal
  worktree removal once clean. Never force past unexpected changes or locks.
  When removing a worktree on macOS/Xcode, also clean its
  DerivedData under development resource cleanup.
- **Branches and refs:** recheck each tip and worktree use immediately before deleting. For
  merged work, the tip must still have landed. For rejected or abandoned work, delete an
  in-scope local branch only if its exact tip remains reachable from a retained ref or the
  user explicitly authorized discarding it. Keep and report later or uncertain work. Retain any
  remote branch used as an open PR's head or base. Delete a remote branch only when eligible and
  in scope (merged task, explicitly abandoned task, or explicit request for that remote branch),
  using an expected-tip lease (`git push --force-with-lease=refs/heads/<branch>:<expected-tip> <remote> :refs/heads/<branch>`) so a
  concurrent push fails the delete. If a clean current worktree holds a branch
  being deleted, detach it at the appropriate base first; otherwise leave the worktree and branch
  in place. Delete a local branch only when no worktree holds it—skipping symbolic refs unless
  alias cleanup is explicitly in scope—using an atomic expected-old-tip check
  (`git update-ref --no-deref -d refs/heads/<branch> <expected-tip>`). Remove
  branch-specific Git config afterward only if the branch name remains absent; retain and report
  the config if recreated.

## Refresh the local default branch

When a repository is in scope (skip for directory-only cleanup), fetch the default branch's
configured upstream (or established authoritative remote ref) and compare tips. If local is behind,
fast-forward it in its existing worktree only when clean; if not checked out, confirm ancestry and
use an atomic expected-old-tip ref update. Leave it unchanged and report why if ahead, diverged,
dirty, or lacking a usable remote. Never switch another worktree to it, reset it, or force-move it.
