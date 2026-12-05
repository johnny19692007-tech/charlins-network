"""What the Studio pipeline can actually produce. Scout, Designer and Critic all follow this."""

DESIGN_RULES = """WHAT A STUDIO DESIGN IS (hard limits of our production pipeline):
- ONE bold illustration + up to 3 short text lines, stacked above or below it (or text beside
  the art for wide banners). HATS: one big centred illustration + exactly ONE text line under it.
- A thick white die-cut outline is added around the whole illustration in code. Don't ask the
  image model for an outer outline, and the Critic should not ask for a different outline colour.
- Printed on a transparent background: the PRODUCT COLOR is the background. To get a
  "black banner" or "yellow poster", choose that product color; don't ask for a background fill.
- No QR codes, no multiple separate stickers on one sheet, no cards/boxes/panels, no menus or
  price lists, no photos, no small print. Max ~28 characters per text line.
- The real rooster logo is stamped on separately when include_logo is true.
Good examples: a sizzling pile of jerk chicken bites with flames + "CHARLIN'S" / "REAL JAMAICAN JERK";
a scotch bonnet pepper + "MILD OR ORIGINAL?"; a jerk pan with smoke + "CHARRED & READY"."""
