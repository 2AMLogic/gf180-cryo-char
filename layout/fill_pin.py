"""The one shared pin of the GF180 density-fill script.

Every generator that fills a layout imports this module instead of keeping
its own copy of the source URL, the digest and the fetch-and-verify code.
A pin bump is then one edit, and no copy can keep verifying against a stale
digest. :func:`pinned_fill` returns the verified bytes; each caller still
writes them where it always did.

Two scripts keep a copy on purpose, because a recorded digest of the script
itself pins them and they change only with a superseding record:
``design/ro-isolation/physical.py`` (``measurements.manifest.json``) and
``design/ro-isolation/return-trial/bank/build/island_12t.py``
(``build-record.json``).
"""

from __future__ import annotations

import hashlib
from urllib.request import urlopen

FILL_SOURCE = "https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py"
FILL_SHA256 = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"


def pinned_fill(path=None):
    """The shared GF180 density-fill script, verified against its pinned digest.

    Reads the local copy `path` when one is given, else fetches ``FILL_SOURCE``.
    Raises ``ValueError`` when the bytes do not hash to ``FILL_SHA256``.
    """
    if path:
        code = path.read_bytes()
    else:
        with urlopen(FILL_SOURCE, timeout=30) as response:
            code = response.read()
    if hashlib.sha256(code).hexdigest() != FILL_SHA256:
        raise ValueError("The GF180 density-fill script differs from the pinned revision")
    return code
