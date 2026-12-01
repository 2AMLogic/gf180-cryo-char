# /// script
# requires-python = ">=3.11,<3.12"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Replay the generator byte for byte, then LVS and both DRC decks on every cell and the bank."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from klayout import db

HERE = Path(__file__).resolve().parent
KLT = Path(sys.executable).with_name("klt")
BANK = "moscap_bank"
RUNSET = "libs.tech/klayout/tech/lvs/gf180mcu.lvs"
OUTPUTS = (
    "moscap_cells.gds",
    "moscap_bank.gds",
    "moscap_cells.spice",
    "moscap_bank.spice",
    "geometry.json",
    "moscap_bank.fill.json",
)
# Replayed byte for byte with the outputs, but a descriptor rather than physical
# evidence: the record's digests stay with the six streams and netlists they were taken on.
REPLAYED = OUTPUTS + ("moscap_bank.socket.json",)
# The foundry bulk tie butts P+ against N+; the curated deck marks that abutment with
# four rules whose names depend on which implant is the tie. The native deck has
# explicit butted-implant rules (CO.5a/CO.5b) and is clean.
BULK_TIE_MARKERS = {
    "nplus.enclosing.comp.1",
    "nplus.space.pcomp.far.1",
    "nplus.space.pcomp.1",
    "pplus.enclosing.comp.far.1",
    "pplus.enclosing.comp.1",
    "pplus.space.ncomp.1",
}
RUNSET_PATH = None


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args, request=None, codes=(0,)):
    proc = subprocess.run(
        [KLT, *args, "--format", "json"],
        cwd=HERE,
        input=json.dumps(request) if request else None,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode not in codes:
        raise RuntimeError(f"{args[:4]}: {proc.stdout[-900:]} {proc.stderr[-900:]}")
    return json.loads(proc.stdout)


def native(pdk, decks):
    return [
        "--engine",
        "klayout",
        "--pdk",
        "gf180mcuD",
        "--pdk-root",
        str(pdk.parent),
        "--deck-var",
        "variant=D",
        "--deck-var",
        f"decks={decks}",
        "--deck-var",
        "threads=1",
    ]


def lvs(gds, top, netlist, scratch, reference=None):
    """Compare with the PDK's own LVS runset, which recognises every device flavour,
    and read the netlist it extracted so body terminals can be asserted too."""
    target = scratch / f"{top}.cir"
    request = {
        "engine": "klayout-runset",
        "layout": {"file": str(gds), "top": top},
        "reference": {"netlist": str(reference or netlist), "top": top},
        "deck_file": str(RUNSET_PATH / RUNSET),
        "deck_vars": {
            "variant": "D",
            "metal_top": "11K",
            "top_lvl_pins": "true",
            "target_netlist": str(target),
        },
        "portable_paths": True,
    }
    report = run(["lvs", "-"], request, codes=(0, 3))
    bodies, sizes = {}, set()
    for line in target.read_text().splitlines():
        card = line.split()
        if card and card[0].startswith("M") and card[0] != "M":
            kind = "pfet" if card[5].startswith("pfet") else "nfet"
            bodies.setdefault(kind, set()).add(card[4])
            sizes.add((float(card[7][2:-1]), float(card[6][2:-1]), card[5]))
    return report, report["counts"], bodies, sizes


def matched(gds, top, netlist, pins, bodies, scratch, drawn=None):
    report, counts, extracted, sizes = lvs(gds, top, netlist, scratch)
    expected = {"nets": len(pins), "pins": len(pins)}
    if report["status"] != "match" or any(
        set(counts[k].values()) != {v} for k, v in expected.items()
    ):
        raise ValueError(f"{top}: LVS did not match: {report['status']} {counts}")
    pairs = {
        n["layout"].casefold(): n["reference"].casefold()
        for n in report["net_correspondence"]
        if n.get("pin")
    }
    if pairs != {p.casefold(): p.casefold() for p in pins}:
        raise ValueError(f"{top}: pin correspondence differs: {pairs}")
    if extracted != bodies:
        raise ValueError(
            f"{top}: body terminals extracted on {extracted}, expected {bodies}"
        )
    result = {
        "status": report["status"],
        "counts": counts,
        "bodies": {k: sorted(v) for k, v in extracted.items()},
        "klayout": report["environment"]["engine_version"],
    }
    if drawn:
        # The extracted cards carry the drawn width, length and model of every device.
        if sizes != {(drawn["w_um"], drawn["l_um"], drawn["device"])}:
            raise ValueError(f"{top}: extracted W/L/model {sizes} differ from the map")
        result["drawn"] = {
            "w_um": drawn["w_um"],
            "l_um": drawn["l_um"],
            "model": drawn["device"],
            "fingers": drawn["fingers"],
            "devices": drawn["parallel"],
            "finger_span_um": drawn["finger_span_um"],
            "ld_um": drawn["ld_um"],
        }
    return result


def mismatched(gds, top, netlist, scratch, reference=None):
    report, _, _, _ = lvs(gds, top, netlist, scratch, reference)
    if report["status"] == "match":
        raise ValueError(f"{top}: the negative control compared equal")
    return {"status": report["status"], "category_counts": report["category_counts"]}


def floating_body(gds, top, netlist, scratch, body):
    """The runset reconciles a body left on the global substrate with the reference's
    named body net, so an opened tap shows in the extracted netlist, not in the compare."""
    report, _, extracted, _ = lvs(gds, top, netlist, scratch)
    if extracted.get("nfet") != {"SUB"} or body in extracted.get("nfet", set()):
        raise ValueError(
            f"{top}: the opened tap did not leave the body on SUB: {extracted}"
        )
    return {"compare": report["status"], "extracted_body": "SUB"}


def drc(gds, top, pdk, categories, decks):
    curated = run(["drc", str(gds), "--deck", "gf180mcu", "--top", top], codes=(0, 3))
    report = run(
        [
            "drc",
            str(gds),
            "--deck",
            "gf180mcu",
            "--top",
            top,
            *native(pdk, decks),
            "--expect-rule-categories-file",
            str(categories),
        ],
        codes=(0, 3),
    )
    declared = set(report["coverage"]["rules_checked"])
    if (
        report["status"] != "clean"
        or report["violation_count"] != 0
        or not declared >= set(categories.read_text().splitlines())
    ):
        raise ValueError(
            f"{top}: native DRC: {report['status']} {report['rule_counts']}"
        )
    return {
        "curated": {
            "status": curated["status"],
            "violations": curated["violation_count"],
            "rules": curated["rule_counts"],
        },
        "native": {
            "status": report["status"],
            "violations": 0,
            "checked_categories": len(declared),
            "deck": report["provenance"]["deck"]["name"],
            "klayout": report["provenance"]["klayout_version"],
        },
    }


def pcell_control(gds, geometry):
    """The bare PCell variants inside the cells stream: the curated deck's only findings
    there are the bulk tie's butted implants, four per instance."""
    found = {}
    for code, row in geometry["cells"].items():
        if row["status"] != "built":
            continue
        report = run(
            ["drc", str(gds), "--deck", "gf180mcu", "--top", row["pcell"]], codes=(0, 3)
        )
        expected = 4 if row["bulk"] == "Bulk Tie" else 0
        if (
            report["violation_count"] != expected
            or sorted(report["rule_counts"].values()) not in ([], [1] * 4)
            or not set(report["rule_counts"]) <= BULK_TIE_MARKERS
        ):
            raise ValueError(
                f"{row['pcell']}: unexpected curated findings {report['rule_counts']}"
            )
        found[code] = report["violation_count"]
    return found


def body_pin(row):
    """The cell pin that carries the body: the body pin, else the strapped S/D/B pin."""
    return next((p for p in row["pins"] if p.endswith(("_b", "_sdb"))), None) or next(
        p for p in row["pins"] if p.endswith("_sdb")
    )


def bus_vias(layout, cell, y):
    return [
        shape
        for shape in cell.shapes(layout.layer(35, 0)).each()
        if shape.bbox().center().y == y
    ]


def opened(gds, dest, cell, pick, name):
    """Erase the picked via1s from one cell and write the faulted stream."""
    layout = db.Layout()
    layout.read(str(gds))
    vias = pick(layout)
    if not vias:
        raise ValueError(f"{name}: no via to open")
    for shape in vias:
        layout.cell(cell).shapes(layout.layer(35, 0)).erase(shape)
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(str(dest), options)
    return len(vias)


def main():
    global RUNSET_PATH
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument(
        "--fill-script",
        type=Path,
        help="offline copy of the pinned GF180 density-fill script",
    )
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    RUNSET_PATH = pdk
    geometry = json.loads((HERE / "geometry.json").read_text())
    built = {c: v for c, v in geometry["cells"].items() if v["status"] == "built"}
    layout_dbu = 0.001
    cells_gds, bank_gds = HERE / "moscap_cells.gds", HERE / "moscap_bank.gds"
    cells_spice, bank_spice = HERE / "moscap_cells.spice", HERE / "moscap_bank.spice"
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        replay = subprocess.run(
            [
                "uv",
                "run",
                "--script",
                str(HERE / "generate.py"),
                "--pdk",
                str(pdk),
                "--out",
                str(scratch),
                *(["--fill-script", str(args.fill_script)] if args.fill_script else []),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if replay.returncode:
            raise RuntimeError(f"the generator failed: {replay.stderr[-900:]}")
        for name in REPLAYED:
            if (scratch / name).read_bytes() != (HERE / name).read_bytes():
                raise ValueError(f"{name} differs from a fresh regeneration")
        categories = scratch / "categories.txt"
        categories.write_text(
            subprocess.check_output(
                [
                    KLT,
                    "drc",
                    "--deck",
                    "gf180mcu",
                    *native(pdk, "all"),
                    "--list-rule-categories",
                ],
                text=True,
            )
        )
        if len(categories.read_text().splitlines()) != 763:
            raise ValueError("the pinned deck no longer declares 763 rule categories")
        control = pcell_control(cells_gds, geometry)
        results = {"cells": {}, "bank": {}, "controls": {}}
        for code, row in built.items():
            results["cells"][code] = {
                "lvs": matched(
                    cells_gds,
                    f"s{code}",
                    cells_spice,
                    list(row["pins"]),
                    {
                        "nfet" if row["device"].startswith("nfet") else "pfet": {
                            body_pin(row)
                        }
                    },
                    scratch,
                    row,
                ),
                "drc": drc(cells_gds, f"s{code}", pdk, categories, "all,-density"),
                "curated_control": control[code] * row["parallel"],
            }
            if (
                results["cells"][code]["drc"]["curated"]["violations"]
                != results["cells"][code]["curated_control"]
            ):
                raise ValueError(
                    f"s{code}: curated findings differ from the bare PCell control"
                )
        results["bank"] = {
            "lvs": matched(
                bank_gds,
                BANK,
                bank_spice,
                list(geometry["bank"]["pins_nm"]),
                {
                    "nfet": {"sub"},
                    "pfet": {
                        p
                        for r in built.values()
                        if r["device"].startswith("pfet")
                        for p in r["pins"]
                        if p.endswith(("_b", "_sdb"))
                    },
                },
                scratch,
            ),
            "drc": drc(bank_gds, BANK, pdk, categories, "all"),
            "curated_control": sum(
                c["curated_control"] for c in results["cells"].values()
            ),
        }
        if (
            results["bank"]["drc"]["curated"]["violations"]
            != results["bank"]["curated_control"]
        ):
            raise ValueError("bank: curated findings differ from the PCell control")
        flavour = scratch / "flavour.spice"
        flavour.write_text(
            cells_spice.read_text().replace("nfet_06v0_nvt", "nfet_06v0")
        )
        width = scratch / "width.spice"
        width.write_text(
            re.sub(
                r"(M\d+ s424_\S+ s424_g s424_\S+ s424_b nfet_03v3 W=)0\.36U",
                r"\g<1>0.42U",
                cells_spice.read_text(),
            )
        )
        # The p-substrate is one global net, so a single open body via leaves the
        # strapped capacitor's SD bus tied through the other taps. Open all five.
        code = geometry["cells"]["417"]
        pitch = round(code["pitch_um"] / layout_dbu)

        def all_body_taps(layout):
            row = bus_vias(
                layout,
                layout.cell("s417"),
                round(code["pins"]["s417_sdb"][1] / layout_dbu),
            )
            if len(row) != 3 * code["parallel"]:
                raise ValueError(f"body-tap control: {len(row)} bus vias")
            return [
                max(
                    (
                        v
                        for v in row
                        if k * pitch <= v.bbox().center().x < (k + 1) * pitch
                    ),
                    key=lambda v: v.bbox().center().x,
                )
                for k in range(code["parallel"])
            ]

        def ring_tap(layout):
            vias = list(layout.cell("s424").shapes(layout.layer(35, 0)).each())
            lowest = min(v.bbox().center().y for v in vias)
            return [v for v in vias if v.bbox().center().y == lowest]

        results["controls"] = {
            "native_vt_model_swapped_for_6v": mismatched(
                cells_gds, "s442", cells_spice, scratch, flavour
            ),
            "finger_width_0_36_written_as_0_42": mismatched(
                cells_gds, "s424", cells_spice, scratch, width
            ),
        }
        for name, (top, pick, count) in {
            "all_five_body_taps_opened": ("s417", all_body_taps, 5),
            "guard_ring_tap_opened": ("s424", ring_tap, 1),
        }.items():
            faulted = scratch / f"{name}.gds"
            if opened(cells_gds, faulted, top, pick, name) != count:
                raise ValueError(f"{name}: unexpected via count")
            if top == "s417":
                results["controls"][name] = mismatched(
                    faulted, top, cells_spice, scratch
                )
            else:
                results["controls"][name] = floating_body(
                    faulted, top, cells_spice, scratch, "s424_b"
                )
    results["pdk_open_pdks_commit"] = geometry["pdk_open_pdks_commit"]
    results["npfet_review_recorded"] = geometry["npfet_review_recorded"]
    results["sha256"] = {name: sha(HERE / name) for name in OUTPUTS}
    report = HERE / "verification.json"
    if args.record:
        report.write_text(json.dumps(results, indent=2) + "\n")
    elif json.loads(report.read_text()) != results:
        raise ValueError("The physical evidence differs from the recorded results")
    print(
        f"Reproduced {len(results['cells'])} cell LVS matches, the bank LVS match, "
        "every DRC result, the PCell control and four negative controls."
    )


if __name__ == "__main__":
    main()
