# SVG construction and optical refinement

## Master files

- `viewBox="0 0 256 256"` for new square symbols (keep an existing master's own viewBox);
  lockups use their natural aspect ratio. Include `<title>`.
- No `<text>`, raster, script, event handler, external reference, editor metadata, filter or
  mask. Gradients only with written justification and approval.
- Literal hex colours taken from the project's DESIGN.md. No colour before a concept is chosen.

## Geometry

Describe the construction in words first: primitives, radii, angles, grid unit. Then draw.
Prefer `rect`, `circle` and short paths; arcs for circular shapes; few anchors; exact angles
where the idea allows; one stroke width and radius family; whole or half units. Make negative
space a real hole (`fill-rule="evenodd"`), never a white shape on top. Expand strokes to
outlines for engraving and cutting masters.

## Optical refinement

- Overshoot round and pointed forms by about 1-3 % so they look the same size as flat ones.
- Centre by eye: usually slightly above the geometric centre.
- Thin horizontals slightly against verticals.
- Fix the bone effect where a straight edge meets a curve.
- Reversed white looks heavier: check it, thin a separate file only if needed.
- Check junctions for notches, slivers and lumps.
- Small sizes: open gaps, thicken strokes, drop detail in a separate small-size drawing.

Change coordinates only for a visible reason, then render and look again.
