# Share a website with Tailscale Serve

Serve the current changes. After a merge, serve the merged revision and label it
as a private preview. Include a requested deployment separately only after checking
that it contains the change. Leave deployments and PR previews to their owners.

## Publish

1. Start or find the repo's `dev` or `start` server, bound to `127.0.0.1` (for Vite,
   `--host 127.0.0.1`). Check that `lsof -nP -iTCP:<origin> -sTCP:LISTEN` shows an IPv4
   listener (`127.0.0.1:<origin>` or `*:<origin>`); a `localhost` default can bind only
   `[::1]`, which Serve can't reach. Record its process identity, including its command
   and start time or session, and whether you started it or reused it.
2. Check the current Serve configuration, and choose an unused high port other than
   443, 8443, or 10000.
3. Publish with `tailscale serve --bg --https=<port> http://127.0.0.1:<origin>`, or
   `https+insecure://127.0.0.1:<origin>` for an HTTPS origin. Never use Funnel. Record
   the Serve URL, port and origin immediately.
4. Fetch the changed route through the Serve URL. A 403 `Blocked request. This host ("<host>") is not
   allowed.` means Vite rejects the `ts.net` host. If this showing started that server,
   restart it with `__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS=<machine>.<tailnet>.ts.net`
   rather than editing project config. If you reused it, leave it running, start your
   own instance on another port with that variable, and point the same Serve port at
   it. Record the new process identity and mapping, and fetch again. Report any other
   origin's host check as a blocker.
5. Open that route and exercise the change. If no browser is available, check the
   response with `curl` and say which interaction remains untested.
6. Check the URL from another tailnet client if you can. Otherwise report phone access
   as unverified, because a check from this Mac doesn't prove it.

Return the full HTTPS URL including the route as a tappable Markdown link. Mention
any login requirements. The serving machine must stay awake and both devices must
be on the tailnet. Include the Serve mapping and `tailscale serve --https=<port>
off`. If you started the origin, include its stop command. If you reused it, say it
keeps running.

If sharing fails, use this attempt's records to take down its mapping and any
unused origin it started, following the ownership checks below. Preserve earlier
previews and reused services. Report the blocker and any resources left running,
and show checked captures instead.

## Take it down

For a previous preview, find its report using thread search if needed.
Without a record, explain what's missing and leave everything running.

Compare the current Serve mapping and origin identity with the recorded ones. Stop
Serve if its mapping still belongs to this preview, even if the origin changed. Stop
the origin only if this preview started it and its identity still matches. Report any
mismatch or doubt, and leave that service running. Never run `tailscale serve reset`.
Never kill by process name or port. Confirm the URL stopped responding, then report what
stopped and what still runs.
