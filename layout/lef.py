"""The LEF macro abstracts every caller reads, parsed with the standard library only.

One parser for the `MACRO` blocks of a LEF library: each macro's size and origin,
the `RECT` and `POLYGON` ports of each of its pins in file order, and its
obstructions by layer, all on the 1 nm database. A caller that needs KLayout
geometry builds it from these integers, so no two callers disagree about what a
pin's rectangle is, and a script or a test reads an abstract without `klayout.db`
(issue #219).

Statements are read one per line, as every writer of these files emits them,
whatever the indentation. Whatever lies outside a `MACRO` is not read: the
library header, a technology LEF's `LAYER`, `VIA` and `SITE` blocks. A file that
is not that is refused with a `ValueError` naming its line, rather than read
into something silently wrong: a macro never closed, an `END` that closes
nothing open, a repeated macro or pin, a `PIN`, `OBS`, `PORT` or `LAYER` in the
wrong place, a shape before its `LAYER`, without its `;`, with a coordinate that
is not a number or with the wrong count of them, `VIA`, `PATH` or `ITERATE`
where only `RECT` and `POLYGON` are read, and a `SIZE` or `ORIGIN` that is
malformed or repeated.
"""

from __future__ import annotations

import re
from pathlib import Path

_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)\Z")
_OTHER_GEOMETRY = ("VIA", "PATH", "ITERATE")


def _nm(token: str) -> int:
    if not _NUMBER.match(token):
        raise ValueError(f"{token} is not a number")
    return round(float(token) * 1000)


def _statements(text: str):
    """`(line number, words)` for every line of a LEF library that is neither blank nor a comment."""
    for number, line in enumerate(text.splitlines(), 1):
        words = line.split("#", 1)[0].split()
        if words:
            yield number, words


def _macro() -> dict:
    return {"origin_nm": (0, 0), "size_nm": None, "pins": {}, "obs": {}}


def parse_macros(source: Path | str) -> dict[str, dict]:
    """Every `MACRO` of a LEF library, given as its text or its path, by name in file order.

    A macro is `{"origin_nm": (x, y), "size_nm": (w, h) or None, "pins": {name: ports},
    "obs": {layer: shapes}}`. `origin_nm` is `(0, 0)` unless declared. `ports` holds one
    `(layer, kind, coordinates)` per `RECT` or `POLYGON` of the pin in file order and
    `shapes` one `(kind, coordinates)` per shape of the obstruction on that layer, where
    a `RECT` gives `(x1, y1, x2, y2)` and a `POLYGON` `((x, y), ...)`, in nanometres.
    """
    text = Path(source).read_text() if isinstance(source, Path) else source
    macros = {}
    macro = name = pin = layer = None
    obs, port, declared = False, False, set()
    for number, words in _statements(text):
        head, rest = words[0], words[1:]
        try:
            if macro is None:
                if head == "MACRO":
                    if len(rest) != 1:
                        raise ValueError("a MACRO without exactly one name")
                    if rest[0] in macros:
                        raise ValueError(f"the repeated MACRO {rest[0]}")
                    name = rest[0]
                    macro = macros[name] = _macro()
                    declared = set()
                continue
            if head == "MACRO":
                raise ValueError(f"a MACRO inside MACRO {name}")
            if head == "END":
                if not rest:
                    if not (port or obs):
                        raise ValueError("an END that closes neither a PORT nor an OBS")
                    obs = port = False
                    layer = None
                elif pin is not None:
                    if port:
                        raise ValueError(f"a PORT of PIN {pin} that is not closed by a bare END")
                    if rest != [pin]:
                        raise ValueError(f"an END that does not close PIN {pin}")
                    pin, layer = None, None
                elif obs:
                    raise ValueError("an OBS that is not closed by a bare END")
                elif rest == [name]:
                    macro = None
                else:
                    raise ValueError(f"an END that does not close MACRO {name}")
            elif head == "PIN":
                if len(rest) != 1 or pin is not None or obs:
                    raise ValueError("a PIN inside a PIN or an OBS, or without exactly one name")
                if rest[0] in macro["pins"]:
                    raise ValueError(f"the repeated PIN {rest[0]}")
                pin, layer = rest[0], None
                macro["pins"][pin] = []
            elif head == "OBS":
                if rest or pin is not None or obs:
                    raise ValueError("an OBS inside a PIN or an OBS")
                obs, layer = True, None
            elif head == "PORT":
                if rest or pin is None or port:
                    raise ValueError("a PORT outside a PIN or inside a PORT")
                port, layer = True, None
            elif head == "LAYER":
                if len(rest) != 2 or rest[1] != ";" or not (port or obs):
                    raise ValueError(
                        "a LAYER outside a PORT or an OBS, or without its ;"
                    )
                layer = rest[0]
            elif head in ("RECT", "POLYGON"):
                if not rest or rest[-1] != ";":
                    raise ValueError(f"a {head} without its ;")
                values = [_nm(v) for v in rest[:-1]]
                if head == "RECT":
                    if len(values) != 4:
                        raise ValueError(f"a RECT with {len(values)} coordinates")
                    shape = ("RECT", tuple(values))
                else:
                    if len(values) < 6 or len(values) % 2:
                        raise ValueError(f"a POLYGON with {len(values)} coordinates")
                    shape = ("POLYGON", tuple(zip(values[0::2], values[1::2])))
                if layer is None:
                    raise ValueError(f"a {head} before its LAYER")
                if pin is not None:
                    macro["pins"][pin].append((layer, *shape))
                else:
                    macro["obs"].setdefault(layer, []).append(shape)
            elif head in _OTHER_GEOMETRY and (pin is not None or obs):
                raise ValueError(f"an unsupported {head}")
            elif head == "SIZE":
                if (
                    len(rest) != 4
                    or rest[1] != "BY"
                    or rest[3] != ";"
                    or "SIZE" in declared
                    or pin is not None
                    or obs
                ):
                    raise ValueError(
                        "a SIZE that is malformed, repeated, or inside a PIN or an OBS"
                    )
                macro["size_nm"] = (_nm(rest[0]), _nm(rest[2]))
                declared.add("SIZE")
            elif head == "ORIGIN":
                if (
                    len(rest) != 3
                    or rest[2] != ";"
                    or "ORIGIN" in declared
                    or pin is not None
                    or obs
                ):
                    raise ValueError(
                        "an ORIGIN that is malformed, repeated, or inside a PIN or an OBS"
                    )
                macro["origin_nm"] = (_nm(rest[0]), _nm(rest[1]))
                declared.add("ORIGIN")
        except ValueError as exc:
            raise ValueError(f"line {number}: {exc}: {' '.join(words)}") from None
    if macro is not None:
        raise ValueError(f"MACRO {name} is never closed by END {name}")
    return macros


def parse_macro(source: Path | str, name: str | None = None) -> dict:
    """The macro `name` of a LEF library, or the library's only macro when `name` is None.

    Raises `ValueError` when the library has no macro `name`, and, without a name,
    when the library does not hold exactly one macro.
    """
    macros = parse_macros(source)
    if name is None:
        if len(macros) != 1:
            raise ValueError(
                f"expected one MACRO, found {len(macros)}: {sorted(macros)}"
            )
        return next(iter(macros.values()))
    if name not in macros:
        raise ValueError(f"no MACRO {name} among {sorted(macros)}")
    return macros[name]


def macro_box_nm(macro: dict) -> tuple[int, int, int, int]:
    """The box a macro's `SIZE` reserves about its origin: `(-ox, -oy, w - ox, h - oy)`."""
    if macro["size_nm"] is None:
        raise ValueError("a MACRO without a SIZE reserves no box")
    (ox, oy), (w, h) = macro["origin_nm"], macro["size_nm"]
    return -ox, -oy, w - ox, h - oy
