---
name: show-me
description: Use when finishing work the user can see or try, presenting visual choices, or asked to show a result or take down a preview.
---

# Show Me

Finish visible work with a preview the user can open from their phone. Take them
straight to what changed. Reuse [Verify](../verify/SKILL.md) evidence when it
still matches the build and state.

- **Local website** — Link directly to the changed route over private
  [Tailscale Serve](references/tailscale-serve.md) HTTPS. Check that URL,
  leave it running and include how to stop it. For removal, follow
  [teardown](references/tailscale-serve.md#take-it-down).
- **Appearance or motion** — Embed a [screenshot or short clip](references/captures.md)
  by absolute path. For a visual decision, show the options together before
  asking. Label mockups. Use [Prototype](../prototype/SKILL.md) when the choice
  depends on interaction.
- **Native app** — Show the changed screen or flow. For a hands-on build,
  follow [device delivery](references/native-device-delivery.md).
- **Other results** — Link the file or show a runnable example with real output.
  Flag side effects before inviting a rerun.

Check the delivered item for the actual change and keep private data out.
If the requested preview is unavailable, show the closest checked result
and say what remains untested. Follow host rules for browser and device use.
A preview grants no permission to publish publicly, distribute builds or
change live data.
