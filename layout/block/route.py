"""The saved OpenROAD route of a routed block, and the evidence that it passed (issue #488).

The v1 and v2 builders route in two passes and take metal from both DEFs. OpenROAD
writes a DEF whether or not the route is complete, so a DEF on disk shows nothing:
the builder's route step decides, by raising. ``RECEIPT`` is written only after
that step returned, and binds what it was given and the two DEFs it left.
``--reuse-route`` takes the DEFs only under a receipt that still fits both, and
routes again otherwise.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from layout.records import sha256_file

SCHEMA = "gf180-cryo-char/block-route/1"
RECEIPT = "route.json"
DEFS = ("pass1_routed.def", "routed.def")


class RouteError(RuntimeError):
    """There is no evidence that these DEFs are a passing route of these inputs."""


@dataclass(frozen=True)
class Route:
    """A passing route: its two DEFs, and the receipt's account of them."""

    out_dir: Path
    lef_dir: Path
    router_def: Path
    settings: str
    receipt: dict

    @property
    def defs(self) -> list[Path]:
        return [self.out_dir / name for name in DEFS]

    def check(self) -> str:
        """What a delivery may say of the route, once its inputs and DEFs are
        still the receipt's. Asked again after the metal was read from them."""
        if _inputs(self.lef_dir, self.router_def, self.settings) != self.receipt["inputs"]:
            raise RouteError(f"{self.out_dir}: the saved route was made from other inputs")
        found = _defs(self.out_dir)
        if found != self.receipt["defs"]:
            raise RouteError(f"{self.out_dir}: the DEFs are not the ones the passing route wrote")
        cited = ", ".join(f"{name} {digest}" for name, digest in found.items())
        return f"both OpenROAD passes routed every net with no router DRC finding ({cited})"


def _inputs(lef_dir: Path, router_def: Path, settings: str) -> dict:
    return {
        "router_def": sha256_file(router_def),
        "lefs": {path.name: sha256_file(path) for path in sorted(lef_dir.glob("*.lef"))},
        "settings": hashlib.sha256(settings.encode()).hexdigest(),
    }


def _defs(out_dir: Path) -> dict:
    missing = [name for name in DEFS if not (out_dir / name).is_file()]
    if missing:
        raise RouteError(f"{out_dir}: no {' or '.join(missing)}")
    return {name: sha256_file(out_dir / name) for name in DEFS}


def routed(
    out_dir: Path, lef_dir: Path, router_def: Path, run: Callable[[], object], *, settings: str, reuse: bool
) -> Route:
    """The saved route when ``reuse`` is set and its receipt fits, else a new one.

    ``run`` routes into ``out_dir`` and raises unless both passes left every net
    routed and no router DRC finding. ``settings`` is whatever else decides the
    route: the step's own text and the files it reads beside the DEF and LEFs."""
    receipt = out_dir / RECEIPT
    if reuse:
        try:
            try:
                document = json.loads(receipt.read_text())
            except (OSError, ValueError) as exc:
                raise RouteError(f"no readable record of a passing route ({exc})") from None
            if not isinstance(document, dict) or document.get("schema") != SCHEMA or not {"inputs", "defs"} <= set(document):
                raise RouteError(f"{receipt} is not a {SCHEMA} record")
            saved = Route(out_dir, lef_dir, router_def, settings, document)
            saved.check()
        except RouteError as exc:
            print(f"Routing again, the saved route cannot be reused: {exc}")
        else:
            print("Reusing the passing route:", out_dir)
            return saved
    receipt.unlink(missing_ok=True)
    inputs = _inputs(lef_dir, router_def, settings)
    run()
    route = Route(out_dir, lef_dir, router_def, settings, {"schema": SCHEMA, "inputs": inputs, "defs": _defs(out_dir)})
    route.check()
    receipt.write_text(json.dumps(route.receipt, indent=2, sort_keys=True) + "\n")
    return route
