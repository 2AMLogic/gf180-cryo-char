"""Pin the recorded per-finger via cut plan independently of how ``connect.py`` chose it (issue #93)."""

FALLBACK = [[2, 4], [3, 2], [4, 2]]
FALLBACK_FINGERS = 2
TOTAL_CUTS = 904


def check(pads):
    """Require the full plan on every finger but two, the two-cut fallback on those, 904 cuts in all."""
    fallback = 0
    total = 0
    for pad in pads.values():
        for finger in pad["fingers"]:
            cuts = [list(cut) for cut in finger["cuts"]]
            full = [[n, 4] for n in range(2, int(finger["ring_layer"][-1]))]
            assert cuts in (full, FALLBACK), (finger["pad_m2"], cuts)
            fallback += cuts == FALLBACK
            total += sum(count for _, count in cuts)
    assert fallback == FALLBACK_FINGERS, f"{fallback} fingers took the two-cut fallback"
    assert total == TOTAL_CUTS, f"{total} cuts planned"
