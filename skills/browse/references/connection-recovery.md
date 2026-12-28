# Chrome connection recovery

1. **Try a linked environment when delegation is allowed.** If `browse` is
   missing or the extension is not connected on this host, check whether a
   linked environment has the required Chrome session and can reach the same
   target. A remote browser's localhost is on that machine. Delegate there
   only when both match, before asking the user to use a web console manually.
   If your assignment disallows delegation, return the browser gap to your
   caller instead of stopping with manual console steps for the user.
2. **Otherwise report the exact local blocker and stop** (do not retry-loop):
   if `browse` is missing, tell the user to install it with
   `curl -fsSL https://opencode.ai/browse/install | bash -s -- --agent none`
   and add the Chrome Web Store extension it opens; if the extension is not
   connected or paired, pass the exact next step from `browse status` (or
   `nextStep` from `browse status --json`).
