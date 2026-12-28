# Retain verification evidence

Use the caller's evidence location when supplied. Keep the smallest record
another person or agent can check. Identify the revision and local edits,
tested build, target, inputs, action, expected result and observation.
For a fix, keep the matching failure and passing replay together. Save only
the captures or redacted excerpts needed to support the verdict. Keep
attempt counts even when discarding duplicate captures.

Keep disposable builds, result bundles and temporary scripts in separate run
scratch (`mktemp -d`). Export cited evidence before releasing a device or
deleting scratch. Never retain credentials or private data.

In a linked worktree on a branch, the private Git directory keeps proof out
of the diff until worktree removal. Use it when
`git rev-parse --path-format=absolute --git-dir --git-common-dir` prints two
distinct paths and `git symbolic-ref -q HEAD` succeeds.

```sh
proof=$(git rev-parse --path-format=absolute --git-path verify-proof)
mkdir -p "$proof" && mktemp -d "$proof/$(date -u +%Y%m%dT%H%M%SZ)-$(git rev-parse --short HEAD)-XXXXXX"
```

Otherwise use session scratch. If evidence must outlive the worktree or
session, copy it to the caller's approved destination before teardown.
After cleanup, reopen the saved items and give the caller their absolute
paths and lifetime.
