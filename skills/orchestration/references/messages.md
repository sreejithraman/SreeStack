# Messages between threads

Message another thread only when it still owns an outstanding responsibility, needs to act on the
message, and shared state does not already carry the fact. Past participation alone never justifies
a wake.

Before sending, read the current task record and recent direction instead of relying on a saved
recipient list. If ownership is unclear, record the routing gap and resolve it before dispatching
overlapping work or assuming access to a shared resource. A finished turn or settled thread does not
end ownership by itself; when finishing work, close completed responsibilities or record the
successor in the shared task record or handoff.

Deliver into the recipient's current turn unless the message is meant for after it. A message
queued to a running thread waits for that whole turn, which can take an hour. In T3, send with
`t3_thread_send` `mode: "auto"`, leaving out `freshContext` and `outputSchema` because each always
gets a turn of its own, and check that the result says `delivery: "steered"` or `"started"`. Queue
(`mode: "queue"`) only work meant to start after the current turn. A `"queued"` result waits for the
turn to end; use `mode: "restart"` only when the turn must stop. When your earlier sends are still
queued, promote the ones needed now into the running turn (`t3_queue` `promote_to_steer`), cancel
superseded ones, and leave intended after-turn work queued.
