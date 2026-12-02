# Share a website

Include a checked link for website work in the report, without being asked. After a
merge, link only a deployment you checked holds the change. If none does, post the
captures, say so, and share no local preview. Stop one you started under Take it
down below.

1. Use the project's PR preview if it holds the current changes. Use a requested
   deployment if the user named one. Open no PR just to get a preview.
2. Otherwise, in T3 Code, share the local server through T3's preview tunnel below.
   Use [Tailscale Serve](tailscale-serve.md) instead when outside T3 Code, when the
   host's Preview tunnel is off (Settings → Sharing & access → Preview tunnel), when T3 Mobile's
   load never reaches this Mac, or when the page needs HTTPS or a browser outside T3's
   WebView (iOS/iPadOS secure-context APIs such as clipboard, service workers/PWA,
   WebAuthn, camera/mic, or geolocation; mobile Safari/Chrome; WebRTC; OAuth HTTPS
   callbacks; custom hostnames; or tailnet sharing outside T3).
3. Open the linked route, exercise the change, and confirm it's there. If you have no
   browser tool, check the route with `curl` or another read-only request, and name the
   interaction you didn't check. A stale deployment—or a `localhost` URL without T3's
   preview tunnel—doesn't count.
4. State any login, network, or runtime requirements. If sharing is unavailable, name
   the blocker and give the best checked showing you can.

## T3 local preview

1. Start or reuse the repo's `dev` or `start` server, bound to `127.0.0.1` (for Vite,
   `--host 127.0.0.1`), over plain HTTP if the repo allows it. A `localhost` default can
   bind only `[::1]`; T3's tunnel reaches either, but the Tailscale Serve fallback
   can't. Record its process identity, including its command and start time or session,
   and whether you started it or reused it. Keep any server you started running.
2. Check it from this Mac: `lsof -nP -iTCP:<port> -sTCP:LISTEN` shows an IPv4 listener
   (`127.0.0.1:<port>` or `*:<port>`), and `curl -sS -o /dev/null -w '%{http_code}\n'
   http://127.0.0.1:<port><path>` returns the page's status.
3. Check `preview_status` and navigate an existing automation-capable tab with
   `preview_navigate`, or open one with `preview_open`, using
   `target: { kind: "environment-port", port, path }` (adding `protocol: "https"` only
   for HTTPS dev servers). Leave that preview tab open for the user.
4. Return the link as a Markdown link, `[<page>](http://localhost:<port><path>)`, never
   in backticks or a code block, which T3 Mobile can't tap. Note that the preview tab
   is open (tap the link on T3 Mobile, use the preview tab or **Servers** panel on
   Desktop, or view the streamed tab on Web). Say the phone path is unchecked until the
   user opens it, because nothing on this Mac exercises it. State that it needs this Mac
   awake and T3 connected. Include the stop command if you started the server, or say a
   reused server keeps running. An HTTPS dev server's `https://localhost` link works on
   Desktop and Web but not T3 Mobile; share it to the phone through Tailscale Serve.
5. If T3 Mobile shows an error page for the link, repeat the step 2 check first and fix
   anything it finds. If the server answers, read the diagnostic line under the error
   (iOS only). Its fields cover everything since T3 Mobile launched, not just this load,
   and its `port` is the phone's own proxy, not this Mac's.
   - `NSURLErrorDomain -1004` with `tunnel -` and `denied 0` means no tunnel has
     failed, so this load never reached this Mac, whatever the page's message says.
     Don't restart or rebind the server for it. Share through Tailscale Serve, and tell
     the user it's a T3 Mobile bug, quoting the line.
   - Otherwise, or on Android, have the user tap **Try again**. If the same line comes
     back with unchanged counts, treat it as the case above.

## Take it down

Leave a PR preview or deployment to its owner, and name it. Find the record in the
report that shared the preview, using the host's thread search from a new thread. With
no record, report that and leave everything running.

If the record includes a Tailscale Serve mapping, follow
[Tailscale Serve teardown](tailscale-serve.md#take-it-down). Otherwise, compare the
running process identity with the recorded one. Stop the server only if this preview
started it and its identity still matches. Report any mismatch or doubt, and leave that
service running. Never kill by process name or port. Close the preview tab if this
thread owns it. If you stopped the server, confirm the port stopped responding; then
report what stopped and what still runs.
