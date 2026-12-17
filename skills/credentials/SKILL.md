---
name: credentials
description: Use when a task needs a credential (an API key, token, or password for a command, script, or test), a new key must be saved, an application needs signing into, or agent credential access on a machine needs setting up or diagnosing.
---

# Credentials

Get a credential to the command or session that uses it, or save a new one, without its
value ever reaching chat, tool arguments, logs, or files. Start from a task that needs a
key, a key to save, an application to sign into, or a machine-setup request. Leave the
consumer authenticated, the key saved where it belongs, the session signed in, or the
runtime verified, or name the missing prerequisite. You are done when the matching
route's finish line holds and every rule below holds.

## Rules for every route

- **Values stay inside their consumer.** Keep credential values out of chat, output, tool
  arguments, logs, source, tracked files such as `.env` and fixtures, and verification
  artifacts. Pass `op://` references, and let `op read` or `op run` resolve them inside
  the process that uses them, with shell tracing off. Apply the user's capture policy.
- **Ask the user for a value only through the host's private secret prompt** (in T3,
  `request_secret` with `delivery: "file"`, read only inside the consuming command). Never
  ask in chat.
- **Send a credential only to approved destinations,** including identity providers and
  redirects, over an encrypted transport such as HTTPS. Plain HTTP is for approved
  loopback test origins only.
- **Approval covers using the credential, not what the application does next.**
- **Administration needs an explicit request:** creating vaults or service accounts,
  changing grants, storing or rotating tokens, and host configuration. A login or
  credential task creates no tokens and changes no grants, and goes on to an application
  login only when the user or calling workflow asks for one.
- **Report provider authentication, delivery, and login as separate results,** each with
  its own proof.

## Get a key

Pick the first source that applies:

1. **The project's own documented delivery** for that key, such as a 1Password
   Environment (`op run --environment <id>` with the project's token) or an env file of
   `op://` references, runs as the project documents it.
2. **A broker the machine's instructions name** covers every other key: list what agents
   may use, get the key by its exact title with a short reason, and follow the reply. An
   approval reply means: show the user its link, wait with the tool it names, then get
   the key again with the same input. A denial, a request still pending after the wait,
   or missing broker tools ends the task as a missing scope; don't ask in chat or fall
   back to personal access. If the broker itself is down, the machine's instructions say
   what to do; without such a line, stop and say so.
3. **No project delivery and no broker:** read [access without a broker](references/access.md)
   before any authenticated lookup.

The broker returns references, never values. A lent key's references stop working when
its approval ends, so resolve them when the command runs instead of keeping values.
Deliver them to the consumer with [`with-secret`](scripts/with-secret), which drops
unrelated `op://` variables and the 1Password token from the command:

```sh
with-secret --env API_KEY='op://<vault id>/<item id>/<field id>' -- ./run-tests
with-secret --stdin '<reference>' -- some-command --password-stdin
```

`--env` goes through `op run`, which masks the value in what the command prints; `--stdin`
doesn't mask, so give it only a consumer that doesn't echo its input. A pipe (`op read '<reference>' | some-command`) or `$(op read ...)` inside a
script also keeps the value out of your output. Never let a value reach your own output,
and check that one arrived by its length or a hash, not by showing it. Masking doesn't
cover transformed output, files, or browser artifacts. Dropping the token limits its
spread; it isn't a sandbox. Read an OTP reference immediately before using it.

Where machine setup installed [`op-guard`](scripts/op-guard) as `op`, commands that would
print a value straight into the caller's output (`op read`, `op inject`, `op document get`,
`op item get --reveal` or JSON, `op run --no-masking`) are refused with the alternatives;
follow them rather than working around the guard.

Done when the consumer authenticates or accepts the credential, or the missing
prerequisite is named: no broker tools, denied or pending approval, missing runtime
token, or missing scope.

## Save a key

For a key you generate or the user gives you:

1. Get the value into a private file: your command's own output, or the host's secret
   prompt with file delivery.
2. Pipe it into the agent vault the machine's instructions name, as a JSON template on
   stdin, discarding the output because it can echo values:

   ```sh
   jq -n --rawfile v "$file" \
     '{title: "Example API key", category: "API_CREDENTIAL", fields: [{id: "credential", type: "CONCEALED", value: ($v | rtrimstr("\n"))}]}' \
     | op item create --vault "<agent vault>" - >/dev/null && rm -f "$file"
   ```

3. Record it with the broker's save tool, protecting it when the machine's instructions
   say the key needs approval to use. Without a broker, follow Manage items in the
   access-without-a-broker reference above.

Done when the broker's answer, or `op item get` metadata read without values, shows the
item where it belongs.

## Sign in to an application

Reuse an authenticated session whose account and role fit the work, and preserve
sessions the user established. Otherwise hand the sign-in to the user through the host's
handoff (the `browse` skill's handoff for the user's Chrome, or the device session) and
continue once they finish. Typing tools take literal values, so never type a credential
with them. A project-supplied consumer that resolves fields privately into the session
may fill the form instead. Reuse doesn't prove automatic login: a login test starts from
the signed-out state.

Done when the original session shows the intended account and role and stays open for
the requested work. Product and test assertions belong to the caller.

## Set up a machine

For a requested setup (a dedicated agent vault and service account, the token in each
agent runtime, or a runtime that prompts for Touch ID during automatic access), follow
[machine setup](references/machine-setup.md). Done when each affected runtime
authenticates as the designated identity, or the gap is reported.
