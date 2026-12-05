"""GF180D package power strap landings, in 0.5 nm DEF units."""

PAD_REACH = 900  # Half-width of the 2x2 via landing pad.
METAL4_SPACING = 560  # 0.28 µm between the landing and adjacent stripes.


def ring_landing(x, stripes, max_shift):
    """Fit the widest legal Via3/Via4 stack, then minimize its displacement."""
    for cuts, half_width in ((4, PAD_REACH), (2, 280)):
        clearance = half_width + METAL4_SPACING
        candidates = {x}
        for left, right in stripes:
            candidates.update((left - clearance, right + clearance))
        for candidate in sorted(candidates, key=lambda at: (abs(at - x), at)):
            if abs(candidate - x) <= max_shift and all(
                candidate + clearance <= left or right <= candidate - clearance
                for left, right in stripes
            ):
                return candidate, cuts
    raise ValueError(f"No legal Metal5 ring landing within {max_shift} DEF units of {x}")


def via_name(level, cuts):
    if cuts == 2:
        return f"Via{level}_2CUT_V"
    shape = "10_60_10_60" if level == 4 else "0_60_10_60"
    return f"Via{level}_2X2_{shape}_H_H"
