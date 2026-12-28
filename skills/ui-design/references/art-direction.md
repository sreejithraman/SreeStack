<!-- Modified for SreeStack. -->

# Art direction for a distinct identity

Read this for a new interface or a substantial change in visual direction. It
is a calibration guide, not a house style. The brief, an established brand, and
the product's actual constraints take precedence.

## Find the point of view

Approach the work like a design studio responsible for giving this product an
identity that could not be swapped unchanged onto an unrelated product.
Identify the subject, audience, and primary job before choosing a look. Draw
from the subject's materials, language, tools, history, and visual vernacular,
and work with representative content rather than neutral filler.

For an opening composition, lead with the element that is most characteristic
of the subject's world rather than reaching for a generic hero treatment.

When the brief leaves the subject materially ambiguous, propose a concrete
interpretation and confirm it before committing to the direction. Continue with
reversible exploration while confirmation is outstanding.

Write a compact direction and token plan before building or drawing:

- **One primary reference** (when working from references): name concrete traits taken
  from it and at most one or two named details borrowed from others—averaging several
  references reproduces generic defaults. Use
  [extract-taste's measurement step](../../extract-taste/SKILL.md#1-measure) to measure
  a reference into real values rather than recalling it from memory (without creating or
  editing a repo canvas during read-only plan or review work). Take principles, never
  someone else's assets, copy, or licensed fonts.
- Palette anchors named by job (including dark appearance when supported, designed by
  surface step rather than color inversion)
- Typeface choices and type roles
- A layout idea, shape/spacing scale, and dominant alignment
- One or two principles or one deliberate craft anchor specific to this brief

These are anchors, not required counts; use only the decided values across initial
frames, and expand them into a usable semantic system only as the interface demands. For
implementation, continue with `web.md` or `apple-platforms.md`, whichever owns the
surface.

## Express the identity

Make the direction concrete through:

1. **Typeface.** Its construction, contrast, width, and historical associations
   influence the voice.
2. **Color.** Hue, saturation, contrast, and proportion establish mood and emphasis.
3. **Shape.** Corner treatment and geometry can make a system feel precise,
   utilitarian, soft, or expressive.
4. **Language.** Vocabulary and rhythm affect character as strongly as visual choices.

If the direction is unclear, study the visual world around the subject and the
interfaces the audience already understands. Use competitors to learn conventions,
then make the product's own position explicit.

## Detect the generic answer

Common generated-design tells are useful warnings because they expose decisions
made from habit rather than the brief:

- A generic gradient, oversized statistic, or glowing accent doing all the
  identity work
- Identical rounded cards wrapping every section
- Numbered markers for content that is not actually a sequence
- A small label or eyebrow above every heading
- One word in every headline set in a different color, italic, or weight
- All-caps labels used as a default rather than for a clear voice or function
- Repeated fade-and-slide entrances or hover movement on every card
- Decorative borders, pills, icons, or abstract shapes with no structural job
- A default typeface and default component kit left to carry the personality

None of these treatments is forbidden. Keep one when the brief, content, or
interaction makes it the right choice. Revise it when it could move unchanged
to an unrelated product.

Typography can carry identity, but it should remain a system. Choose one family
or a deliberately contrasting pair, assign clear roles, and tune weight,
spacing, line length, and leading for the face and content. Avoid typographic
decoration that competes with the words or creates labels the content does not
need.

## Restraint and critique

Spend boldness in one place. Let one composition, type treatment, image,
interaction, or material decision be memorable while the surrounding system
stays disciplined.

Work in two passes before implementation. First form the direction and token plan. Then
compare every choice with the brief and generic-design tells above, asking: “Could this
belong unchanged to an unrelated product?” Replace the transferable defaults and keep
the choices that earn their place. For plan, review, or advisory work with no rendered
screens, leave the product unchanged, complete both passes before handoff, and report
rendered screenshot critique as pending with concrete acceptance checks.

When screens or direction frames are rendered, inspect the rendered screenshots—not just
source code—against the brief, token plan, and generic-design tells. For a new identity
or substantial visual redirection, have an [independent reviewer](../../review/references/models.md)
who neither drew nor directed the screens give a read-only
critique of the rendered screenshots with the brief and token plan for transferable
defaults, off-plan values, and elements whose job cannot be named; return proposed fixes
in advisory work (keeping any permitted renders in scratch), or fix until clean or
explicitly justified when editing. If independent delegation is unavailable, run the
critique yourself and report the missing independence as a coverage gap.

Use Coco Chanel's remove-one-accessory advice as a final editing mnemonic:
before finishing, remove one decorative element and check whether the hierarchy
became clearer. Restore it only if it carries meaning or identity the design
lost.

When motion is part of the direction, use `animate` to decide whether it belongs
and to implement timing, interruption, input, and reduced-motion behavior.
