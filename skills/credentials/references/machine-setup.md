# Machine setup

Use this for a requested machine setup: a dedicated vault and service account,
the token in each agent runtime, or a runtime that prompts for Touch ID during
automatic access. Machine setup provisions shared access; account onboarding
consumes it. A machine-only request needs no project path or URL.

## Settle the scope

Identify the designated 1Password account and agent vault, including whether to
create a new vault. Confirm the requested provisioning operations before any
authenticated administration. For enforced separation, follow the access boundary
in `access.md`.

Make the skill available to each host from a stable source checkout, not a
temporary worktree. Confirm discovery in a new agent session and `op` on `PATH`.

## Create the vault and service account

Create the dedicated vault and service account that the access boundary in `access.md`
describes, with the grants the user requested. Typical vault contents are test
logins or sandbox API keys.

The agent can create the vault and service account with `op` when that
administration is authorized. Check installed help first. Service-account
creation returns the token once: save it through a protected path that keeps it
out of tool output and arguments. If no such path exists, have the user run the
creation wizard and save the token privately in 1Password, outside the
automation vault.
([Service-account creation](https://www.1password.dev/service-accounts/get-started))

This step is done when the vault, service-account identity, and selected grants
are confirmed and the token is saved privately. The vault can start empty.

## Find the affected runtime

Check inside the agent's command environment whether `OP_SERVICE_ACCOUNT_TOKEN` is
set or, after `op-guard move-token`, `OP_AGENT_TOKEN_FILE` is, printing only booleans
(`${VAR+set}` for each). `op-guard check` names the one source `op` will use. A working T3 session does not establish access in the
Codex desktop app. GUI apps may not inherit terminal exports, and existing
processes keep their earlier environment.

A desktop authorization prompt on the service-account route (see Authenticate in
`access.md`) is a provisioning failure.
Repair the affected runtime instead of asking a remote user to touch the Mac.

## Choose the token source

Use the host's secret facility when available. In T3 versions with provider
Environment/Variables settings, a sensitive `OP_SERVICE_ACCOUNT_TOKEN` entry
supplies the provider process. The value is literal: entering a filename or shell
expression does not load an environment file. Check installed storage behavior;
masking is not isolation, and other projects using that provider inherit access.
([Environment UI](https://github.com/pingdotgg/t3code/blob/2cbc24fcae2b5649d7b60b68da72053a37fa82d5/apps/web/src/components/settings/ProviderInstanceCard.tsx),
[provider environment merge](https://github.com/pingdotgg/t3code/blob/2cbc24fcae2b5649d7b60b68da72053a37fa82d5/apps/server/src/provider/ProviderInstanceEnvironment.ts))

For a shared local file, Codex loads `.env` from its `CODEX_HOME` (default
`~/.codex`) at startup, following symlinks. It ignores `CODEX_*` keys in that
file. Restart the app or CLI after a change; a running process keeps its earlier
environment. This does not establish environment-file support for other T3
providers.
([Desktop environment setup](https://learn.chatgpt.com/docs/amazon-bedrock#desktop-app-and-ide-extension),
[Codex `.env` loading](https://github.com/openai/codex/blob/d960b366941bf062adb4d43111e81b64507e8879/codex-rs/arg0/src/lib.rs#L272-L284))

Claude Code does not load `.env` files. Find its effective config directory:
`CLAUDE_CONFIG_DIR` if set, else `~/.claude`. Confirm the bundled
[loader](../scripts/load-env.sh) is installed at
`<config dir>/skills/credentials/scripts/load-env.sh`, then add a SessionStart
command hook to `<config dir>/settings.json` that appends one line to
`CLAUDE_ENV_FILE`.
Claude Code runs that file before each Bash command, so the loader rereads the
shared file every time. Like Codex, file values replace inherited ones, the last
duplicate wins, and `CLAUDE_*` keys are ignored. The guard keeps a repeated
SessionStart from adding a duplicate line:

```sh
line='eval "$(sh "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/credentials/scripts/load-env.sh")"'; [ -z "$CLAUDE_ENV_FILE" ] || grep -qxF "$line" "$CLAUDE_ENV_FILE" 2>/dev/null || printf '%s\n' "$line" >> "$CLAUDE_ENV_FILE"
```

The hook takes effect in new sessions; running sessions keep their environment.
([Persist environment variables](https://code.claude.com/docs/en/hooks#persist-environment-variables),
[config directory](https://code.claude.com/docs/en/claude-directory))

A reusable layout is:

```text
~/.config/agents/shared.env        # canonical private agent environment
~/.codex/.env                      # symlink to that file
<T3 Codex home>/.env               # symlink to that file
<Claude config dir>/settings.json  # SessionStart hook that loads that file
```

Discover the effective homes; keep their configs and sessions separate. The
shared file can hold credentials and configuration meant for every linked agent
runtime; 1Password is one section. When provisioning or rotating 1Password,
update only its variables and preserve other entries. Keep variables specific to
one runtime in that host's separate configuration. Treat the shared file as
plaintext secrets: keep the parent directory owner-only (`0700`) and the
canonical file owner-readable/writable (`0600`), outside repositories.

Provision `OP_SERVICE_ACCOUNT_TOKEN` and `OP_BIOMETRIC_UNLOCK_ENABLED=false`
inside the transfer process, using an existing authorized environment or private
source. Capture outputs and exceptions; neither file contents nor secret values
belong in a tool argument. Write the file as UTF-8 text without NUL bytes that
ends with a newline, one `KEY=value` entry per line, not executable shell code.
Both loaders accept this subset: an optional `export ` prefix, optional
whitespace around `=`, and a value that is empty, unquoted ASCII without
whitespace or any of `# " ' \ $`, single-quoted without `'` or `\`, or
double-quoted without `" \ $`. Any other line makes the Claude loader export
nothing from the file and print one warning that names the line, never the
value.
Reading the token from the user's personal vault is personal access: get the
user's approval for that item under `access.md`,
or have the user enter the token privately. Have the user enter it privately
too if no protected transfer path exists.
The biometric setting disables desktop integration for automatic access;
approved personal access sets its own invocation environment.
([Desktop integration toggle](https://www.1password.dev/cli/app-integration#optional-set-the-biometric-unlock-environment-variable))

Inspect existing `.env` paths and symlink targets before changing them. Preserve
unrelated settings; reconcile existing files privately instead of overwriting
them. To migrate a token-only file, verify its replacement privately, keep it
recoverable during migration, and remove the old destination before creating
the link. Account for any retained secret copies during rotation.

When an existing `.env` needs runtime-specific settings, keep it. Use a
host-supported launcher to load the shared environment file if available;
otherwise keep that host's separate provisioning and report shared-file setup as
incomplete. Moving all runtime settings into the shared file would supply them
to every linked runtime. Create links only at absent destinations, and keep the
canonical path stable through worktree cleanup.

An existing provider environment value can compete with file loading. Keep a
working configuration during the trial. Test the file with the parent token
removed, then reconcile duplicate entries through the host's supported settings
interface before claiming one active source. Rotation must account for remaining
copies and already-running processes.

For Codex, inspect the effective `shell_environment_policy` if a parent token
does not reach commands. Resolve the specific inheritance or filter conflict
while preserving unrelated settings; keep token values out of `config.toml`.
([Command environment](https://learn.chatgpt.com/docs/config-file/config-advanced#shell-environment-policy))

## Install the output guard

[`op-guard`](../scripts/op-guard) stands in front of the real `op` and refuses, whenever a
service-account token is in use, the commands that print a value, wherever their output
goes; a person's own `op` use, with no token, passes through. It also lets
the token stay out of agents' environments. Set up both from the stable checkout, so
updates reach them:

1. Find the folder that comes before the real `op` on PATH for every agent runtime: check
   each runtime's command PATH, or the provider processes' environments, not your login
   shell's. Run `op-guard install <dir>` there (it links `op`, `with-secret` and
   `op-guard`; a root-owned folder needs the user's approved elevation). `op-guard check`
   from each runtime then reports `guarded`.
2. Run `op-guard move-token [env file] [token file]`. It moves `OP_SERVICE_ACCOUNT_TOKEN`
   from the shared env file into a `0600` token file, checks it signs in, and leaves
   `OP_AGENT_TOKEN_FILE=<path>` in its place, which the guard reads. Running sessions keep
   their old environment until they restart. A runtime whose `op` isn't the guard can no
   longer sign in, which `op-guard check` shows.

The guard stops mistakes, not an agent set on reading a secret: the real CLI and the token
file stay reachable.

## Verify each runtime

For **shared-file provisioning**, before transferring a token, use a harmless
marker in an isolated Codex home to test `.env` loading into command subprocesses.
Then start each installed runtime with `OP_SERVICE_ACCOUNT_TOKEN`,
`OP_AGENT_TOKEN_FILE`, Connect variables, and `OP_SESSION_*` removed from its parent
environment, using its actual Codex home. Check token presence without printing the
value (after `move-token`: the file variable is set and the token variable isn't);
inherited access can otherwise hide a broken file setup.

For **every provisioning source**:

1. From the affected runtime's command environment, check token presence as above and
   capture `op whoami --format=json` privately. Compare its service-account
   identity with the designated identity. Check the exit status before parsing
   JSON; retry an unexplained empty failure once in a fresh subprocess, then
   diagnose a persistent failure from privately captured errors. Output only the
   identity comparison result. Confirm `OP_BIOMETRIC_UNLOCK_ENABLED=false` in
   the subprocess environment and successful authentication without a desktop
   authorization prompt.
2. Restart the affected GUI/provider as needed without interrupting other work,
   then repeat the identity check from a fresh agent session. An app-server
   subprocess probe establishes runtime loading, not a completed GUI restart.
   For Claude Code, run the check from a Bash command in a new Claude session.

Record the runtime/version, effective home, token source path or setting name,
expected identity, and completed checks without secret values, in existing
project instructions when maintaining them is in scope. Report partial coverage
explicitly. Machine setup ends here.
