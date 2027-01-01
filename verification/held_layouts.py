"""The layouts the tests read, as the revision each committed record names (issue #488).

A host with no artifact broker cannot establish custody of a stored revision, so
the assertions that need its bytes are skipped there and claim nothing. Only
those: `held` and `Drawn` are asked where a test needs the bytes, never for a
whole module or class, and everything the other committed files show still runs.
A configured broker that refuses, or a fetch that fails or mismatches, is an
error that stops the test.
"""

import contextlib
import unittest

from layout import stored


@contextlib.contextmanager
def needs_bytes():
    """Skip what is inside, and no more, when only a broker could supply it."""
    try:
        yield
    except stored.NoBroker as exc:
        raise unittest.SkipTest(str(exc)) from None


def held(key):
    """`layout.stored.named(KEY)`: the tracked gzip while the record names it,
    else the stored revision fetched under custody."""
    with needs_bytes():
        return stored.named(key)


def stated(key):
    """What KEY's record states of its layout, with the revision it selects. No
    bytes of a stored revision are read, so this runs on every host: a Git-held
    gzip has both digests checked, a stored one its committed manifest."""
    binding = stored.recorded(key)
    return binding, stored.select(binding)


class Drawn:
    """A class attribute holding the KLayout database of KEY's layout, read when
    a test first uses it, so the tests that never do run without its bytes."""

    def __init__(self, key):
        self.key, self.layout = key, None

    def __get__(self, instance, owner):
        if self.layout is None:
            import klayout.db as db

            layout = db.Layout()
            layout.read(str(held(self.key).path))
            self.layout = layout
        return self.layout
