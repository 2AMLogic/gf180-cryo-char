"""The layouts the tests read, as the revision each committed record names (issue #488).

`held(KEY)` is `layout.stored.named(KEY)`: the tracked gzip while the record
names it, else the stored revision fetched under custody. A host with no
artifact broker cannot establish custody of a stored revision, so a test that
needs its bytes is skipped there and claims nothing; a configured broker that
refuses, or a fetch that fails or mismatches, is an error that stops the test.
"""

import unittest

from layout import stored


def held(key):
    try:
        return stored.named(key)
    except stored.NoBroker as exc:
        raise unittest.SkipTest(str(exc)) from None
