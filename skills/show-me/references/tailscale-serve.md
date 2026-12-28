# Share a website with Tailscale Serve

Serve the current changes. After a merge, serve the merged revision and label it
as a private preview. Include a requested deployment separately only after checking
that it contains the change. Leave deployments and PR previews to their owners.

## Share privately

1. Start or find the repo's server on `127.0.0.1` (Vite uses `--host 127.0.0.1`).
   Check the IPv4 listener with `ss -4ltnp 'sport = :<origin>'` on Linux or
   `lsof -nP -i4TCP:<origin> -sTCP:LISTEN` on macOS. A server bound only to
   `[::1]` won't answer on IPv4. Record the command, process ID, start time
   or session, and whether you started it or reused it.
2. Check `tailscale serve status` and choose an unused high port other than
   443, 8443, or 10000.
3. Publish with `tailscale serve --bg --https=<port> http://127.0.0.1:<origin>`, or
   `https+insecure://127.0.0.1:<origin>` for an HTTPS origin. Never use Funnel. Record
   the Serve URL, port and origin immediately.
4. Fetch the changed route through the Serve URL with `curl`. If Vite rejects
   the `ts.net` host with a 403, restart your server with
   `__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS=<machine>.<tailnet>.ts.net`.
   Leave project config and reused servers alone. For a reused server, start
   your own on another port with that variable and repoint your Serve mapping.
   Record the new process and mapping, then fetch again. Report any other
   origin's host check as a blocker.
5. Confirm the response matches this build. If the host permits browser interaction,
   exercise the change through that URL.
   Otherwise name any interaction you couldn't check.
6. Check the URL from another tailnet client if you can. Otherwise report phone access
   as unverified, because a check from the serving machine alone can't prove it.

Return the full HTTPS URL including the route as a tappable Markdown link. Mention
any login requirements. The serving machine must stay awake and both devices must
be on the tailnet. Record the mapping, origin identity and ownership in the thread
for teardown. Include `tailscale serve --https=<port> off` and a stop command for
an origin you started. Leave reused services running.

If sharing fails, use this attempt's records to take down its mapping and any
unused origin it started, following the ownership checks below. Preserve earlier
previews and reused services. Report the blocker and any resources left running,
and share any safe, checked captures instead.

## Take it down

For a previous preview, find its report using thread search if needed.
Without a record, explain what's missing and leave everything running.

Compare the current Serve mapping and origin identity with the recorded ones. Stop
Serve if its mapping still belongs to this preview, even if the origin changed. Stop
the origin only if this preview started it and its identity still matches. Report any
mismatch or doubt, and leave that service running. Never run `tailscale serve reset`.
Never kill by process name or port. Check that the mapping is gone and the URL no
longer serves this preview. Report what stopped and what still runs.
