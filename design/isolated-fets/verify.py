# /// script
# requires-python = ">=3.11,<3.12"
# dependencies = ["klayout==0.30.14", "gdsfactory==7.27.2", "klayout-tools==0.9.2"]
# ///
"""Replay the isolated-FET cells and record their DRC, LVS, well connections and drawn W/L."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import klayout.db as db

from generate import (  # noqa: E402
    CONTACT,
    CUT,
    DNWELL,
    HERE,
    LVPWELL,
    TOP,
    generate,
    primitive,
    rows,
    stream_options,
)

KLT = Path(sys.executable).with_name("klt")
DRC_RUNSET = "libs.tech/klayout/tech/drc/gf180mcu.drc"
LVS_RUNSET = "libs.tech/klayout/tech/lvs/gf180mcu.lvs"
OPEN_PDKS = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
RUNSET_VARS = {
    "metal_top": "11K",
    "mim_option": "B",
    "metal_level": "5LM",
    "poly_res": "1k",
    "mim_cap": "2",
    "lvs_sub": "vss",
    "thr": "1",
    "run_mode": "flat",
    "top_lvl_pins": "true",
}
# The density deck measures its rules over the whole input extent, and its
# DCF.6b forbids dummy COMP within 4 um of a DNWELL, so no isolated-NMOS cell
# can carry them. Every other deck runs on every stream; this one runs once,
# on the bank, and its markers are recorded rather than counted as a failure.
DENSITY = "density"
DENSITY_RULES = {
    "DCF.1b",
    "DCF.1d",
    "PL.8",
    "M1.4",
    "M2.4",
    "M3.4",
    "M4.4",
    "M5.4",
    "MT.3",
}
# The curated deck does not model the butted body tie the pinned FET PCell
# draws, so it flags four rules on every primitive; the native deck models
# butting (PP.3d, NP.3d, DF.11) and is clean. A control on each bare
# primitive shows the same four, so the integration adds none.
INHERENT = (
    "nplus.enclosing.comp.1",
    "nplus.space.pcomp.1",
    "pplus.enclosing.comp.1",
    "pplus.space.ncomp.1",
)
BUS_PAIR = {"d": 1, "g": 2, "s": 3, "b": 4}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_box(text):
    """The box a generator record stored as its KLayout string."""
    return db.Box(*map(int, re.findall(r"-?\d+", text)))


def run(args, *, request=None, codes=(0,)):
    proc = subprocess.run(
        [KLT, *args, "--format", "json"],
        cwd=HERE,
        input=json.dumps(request) if request else None,
        capture_output=True,
        text=True,
    )
    if proc.returncode not in codes:
        raise RuntimeError(f"{args}: {proc.stdout[-900:]} {proc.stderr[-900:]}")
    return json.loads(proc.stdout)


def native_drc(name, pdk, decks, codes, path=None):
    report = run(
        [
            "drc",
            path or f"{name}.gds",
            "--deck",
            "gf180mcu",
            "--top",
            name,
            "--engine",
            "klayout",
            "--pdk",
            "gf180mcuD",
            "--pdk-root",
            pdk.parent,
            "--deck-var",
            "variant=D",
            "--deck-var",
            f"decks={decks}",
            "--deck-var",
            "threads=1",
        ],
        codes=codes,
    )
    return report


def deck_executed(pdk, scratch, name, decks):
    """The rule ids the native deck's own log says it executed on one stream."""
    log = scratch / f"{name}-{decks.replace(',', '_')}.log"
    with log.open("w") as sink:
        subprocess.run(
            [
                "klayout",
                "-b",
                "-r",
                pdk / DRC_RUNSET,
                "-rd",
                f"input={HERE / f'{name}.gds'}",
                "-rd",
                f"report={scratch / 'unused.lvsdb'}",
                "-rd",
                "variant=D",
                "-rd",
                f"decks={decks}",
                "-rd",
                "threads=1",
            ],
            cwd=scratch,
            check=True,
            stdout=sink,
            stderr=subprocess.DEVNULL,
        )
    text = log.read_text()
    if decks != "all" and "DRC RESULT: SUCCESS (0 violations)" not in text:
        raise ValueError(
            f"{name}: the native deck reported findings with decks={decks}"
        )
    return set(re.findall(r"Executing rule (\S+)", text))


def check_drc(name, pdk, fets, path=None):
    """Both decks on one stream: no finding beyond the primitive's own one."""
    native = native_drc(name, pdk, f"all,-{DENSITY}", (4,), path)
    if native["violation_count"]:
        raise ValueError(f"{name}: native DRC findings: {native['rule_counts']}")
    curated = run(
        ["drc", path or f"{name}.gds", "--deck", "gf180mcu", "--top", name], codes=(3,)
    )
    if curated["rule_counts"] != {rule: fets for rule in INHERENT}:
        raise ValueError(
            f"{name}: the integration added curated findings: {curated['rule_counts']}"
        )
    record = {
        "native": {
            "status": native["status"],
            "violations": native["violation_count"],
            "decks": f"all,-{DENSITY}",
            "rule_categories": len(native["coverage"]["rule_categories"]),
            "deck_content_hash": native["provenance"]["deck"]["content_hash"],
            "klayout": native["provenance"]["klayout_version"],
        },
        "curated": {
            "violations": curated["violation_count"],
            "rules": curated["rule_counts"],
        },
    }
    return record, native, curated


def control(pdk, scratch):
    """The bare primitive of each model carries exactly the one curated marker."""
    counts = {}
    for model in ("nfet_03v3", "nfet_06v0", "pfet_03v3", "pfet_06v0"):
        row = next(r for r in rows() if r["model"] == model)
        layout, cell = primitive(row, pdk, scratch)
        cell.name = f"primitive_{model}"
        path = scratch / f"{cell.name}.gds"
        layout.write(str(path), stream_options())
        report = run(
            ["drc", str(path), "--deck", "gf180mcu", "--top", cell.name], codes=(3,)
        )
        if report["rule_counts"] != {rule: 1 for rule in INHERENT}:
            raise ValueError(
                f"{model}: unexpected primitive control {report['rule_counts']}"
            )
        counts[model] = report["rule_counts"]
    return counts


def lvs(pdk, built):
    """The bank against its reference through the PDK's own LVS runset."""
    request = {
        "layout": {"file": f"{TOP}.gds", "top": TOP},
        "reference": {"netlist": f"{TOP}.spice", "top": TOP},
        "engine": "klayout-runset",
        "deck_file": str(pdk / LVS_RUNSET),
        "deck_vars": RUNSET_VARS,
        "portable_paths": True,
    }
    report = run(["lvs", "-"], request=request)
    counts = report["counts"]
    expected = {"devices": len(built), "nets": 4 * len(built), "pins": 4 * len(built)}
    if report["status"] != "match" or any(
        set(counts[key].values()) != {n} for key, n in expected.items()
    ):
        raise ValueError(f"{TOP}: incomplete LVS: {counts} {report['mismatches'][:3]}")
    return report


def runset(pdk, scratch, name, reference):
    """The PDK LVS runset standalone: its database and extracted netlist."""
    lvsdb, netlist = scratch / f"{name}.lvsdb", scratch / f"{name}.cir"
    subprocess.run(
        [
            "klayout",
            "-b",
            "-r",
            pdk / LVS_RUNSET,
            "-rd",
            f"input={HERE / f'{name}.gds'}",
            "-rd",
            f"schematic={reference}",
            "-rd",
            f"topcell={name}",
            *(arg for k, v in RUNSET_VARS.items() for arg in ("-rd", f"{k}={v}")),
            "-rd",
            f"report={lvsdb}",
            "-rd",
            f"target_netlist={netlist}",
        ],
        cwd=scratch,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    database = db.LayoutVsSchematic()
    database.read(str(lvsdb))
    return database, netlist.read_text()


def layer_index(database, layer):
    return next(
        i
        for i in database.layer_indexes()
        if (database.layer_info(i).layer, database.layer_info(i).datatype) == layer
    )


def boxes(database, net, index):
    region = database.polygons_of_net(net, index, True, db.ICplxTrans())
    return [p.bbox() for p in region.each()]


def extracted(database, netlist, record, placed):
    """Per built code: the transistor's nets and drawn W/L from the extracted
    netlist, and for each isolated NMOS the three nets its wells sit on."""
    transistors = {}
    for match in re.finditer(
        r"^M\S+ (\S+) (\S+) (\S+) (\S+) (\S+) L=([\d.]+)U W=([\d.]+)U", netlist, re.M
    ):
        d, g, s, b, model, length, width = match.groups()
        transistors[int(d.split("_")[0][1:])] = dict(
            model=model, w=float(width), l=float(length), d=d, g=g, s=s, b=b
        )
    top = database.netlist().circuit_by_name(TOP)
    deep, well, contact = (
        layer_index(database, layer) for layer in (DNWELL, LVPWELL, CONTACT)
    )
    on_deep, on_well, guard = {}, {}, []
    for net in top.each_net():
        for shape in boxes(database, net, deep):
            on_deep.setdefault(str(shape), net.name)
        for shape in boxes(database, net, well):
            on_well.setdefault(str(shape), net.name)
        if net.name == "vss":
            guard = boxes(database, net, contact)
    out = {}
    for code, (ox, oy, _, _) in placed.items():
        entry = dict(transistors[code])
        if "dnwell" in record["cells"][code]["wells"]:
            island = parse_box(record["cells"][code]["wells"]["dnwell"])
            island.move(ox, oy)
            around = db.Box(island).enlarged(4500, 4500)
            out[code] = dict(
                entry,
                well_connections={
                    "dnwell": sorted(
                        {n for k, n in on_deep.items() if parse_box(k).inside(island)}
                    ),
                    "lvpwell": sorted(
                        {n for k, n in on_well.items() if parse_box(k).inside(island)}
                    ),
                    "guard_contacts": sum(
                        1 for b in guard if b.inside(around) and not b.inside(island)
                    ),
                },
            )
        else:
            out[code] = entry
    return out


def pins(record, placed, rails):
    """Every bank pin with its label layer, centre and force/sense pair."""
    out = {}
    for code, (ox, oy, _, _) in placed.items():
        for role, (x, y) in record["cells"][code]["pins"].items():
            if role in BUS_PAIR:
                out[f"c{code}_{role}"] = {
                    "layer": "42/10",
                    "x_nm": x + ox,
                    "y_nm": y + oy,
                    "bus_pair": BUS_PAIR[role],
                }
    for name, rail in rails.items():
        out[name] = {"layer": "36/10", "x_nm": rail["pin"][0], "y_nm": rail["pin"][1]}
    return out


def verify(pdk, scratch, record, placed, rails, reports):
    """Every check on the regenerated views; returns the verification record."""
    built = sorted(record["cells"])
    checks = {}
    for code in built:
        name = f"isofet_{code}"
        entry, native, curated = check_drc(name, pdk, 1)
        checks[code] = entry
        if reports:
            (reports / f"drc-native-{name}.json").write_text(
                json.dumps(native, indent=1) + "\n"
            )
            (reports / f"drc-curated-{name}.json").write_text(
                json.dumps(curated, indent=1) + "\n"
            )
    full = native_drc(TOP, pdk, "all", (3,))
    if not set(full["rule_counts"]) <= DENSITY_RULES:
        raise ValueError(
            f"{TOP}: findings beyond the density deck with the full deck: {full['rule_counts']}"
        )
    bank, native, curated = check_drc(TOP, pdk, len(built))
    bank["full_deck"] = {"status": full["status"], "rules": full["rule_counts"]}
    executed = {
        decks: deck_executed(pdk, scratch, TOP, decks)
        for decks in ("all", f"all,-{DENSITY}")
    }
    bank["executed_rules"] = {decks: len(rules) for decks, rules in executed.items()}
    bank["density_rules"] = sorted(executed["all"] - executed[f"all,-{DENSITY}"])
    if not bank["density_rules"] or not set(bank["density_rules"]) <= DENSITY_RULES | {
        "DCF.2b",
        "DCF.4",
        "DCF.5",
        "DCF.6a",
        "DCF.6b",
        "DCF.6c",
        "DCF.6d",
        "DCF.8a",
        "DCF.11a",
        "DCF.12",
    }:
        raise ValueError(
            f"Unexpected rules removed with the density deck: {bank['density_rules']}"
        )
    if reports:
        for stem, report in (
            ("drc-native-bank-full-deck", full),
            ("drc-native-bank", native),
            ("drc-curated-bank", curated),
        ):
            (reports / f"{stem}.json").write_text(json.dumps(report, indent=1) + "\n")
    report = lvs(pdk, built)
    if reports:
        (reports / "lvs-bank.json").write_text(json.dumps(report, indent=1) + "\n")
    database, netlist = runset(pdk, scratch, TOP, HERE / f"{TOP}.spice")
    cells = extracted(database, netlist, record, placed)
    for code, entry in cells.items():
        target = next(r for r in rows() if r["code"] == code)
        if (entry["model"], entry["w"], entry["l"]) != (
            target["model"],
            target["w"],
            target["l"],
        ):
            raise ValueError(
                f"{code}: extracted W/L {entry} differs from the map {target}"
            )
        nets = (f"c{code}_d", f"c{code}_g", f"c{code}_s", f"c{code}_b")
        if (entry["d"], entry["g"], entry["s"], entry["b"]) != nets:
            raise ValueError(f"{code}: extracted terminals {entry}")
        wells = entry.get("well_connections")
        if "dnwell" in record["cells"][code]["wells"] and (
            wells["dnwell"] != ["vdd"]
            or wells["lvpwell"] != [f"c{code}_b"]
            or wells["guard_contacts"] < 50
        ):
            raise ValueError(f"{code}: well connections {wells}")
    outline = parse_box(record["bounding_box_nm"])
    return dict(
        cells={
            str(code): dict(
                status="built",
                model=target["model"],
                target_w_um=target["w"],
                target_l_um=target["l"],
                source_w_um=target["source_w"],
                source_l_um=target["source_l"],
                extracted_w_um=e["w"],
                extracted_l_um=e["l"],
                terminals=dict(d=e["d"], g=e["g"], s=e["s"], b=e["b"]),
                well_connections=e.get("well_connections"),
                pins={k: list(v) for k, v in record["cells"][code]["pins"].items()},
                bounding_box_nm=record["cells"][code]["bounding_box_nm"],
                wells={k: v for k, v in record["cells"][code]["wells"].items()},
                placed_nm=[placed[code][0], placed[code][1]],
                drc=checks[code],
            )
            for code, e in cells.items()
            for target in [next(r for r in rows() if r["code"] == code)]
        },
        bank=dict(
            bounding_box_nm=record["bounding_box_nm"],
            area_um2=outline.width() * outline.height() / 1e6,
            pins=pins(record, placed, rails),
            drc=bank,
            lvs=dict(
                status=report["status"],
                counts=report["counts"],
                deck_content_hash=report["provenance"]["deck"]["content_hash"],
            ),
        ),
        controls=control(pdk, scratch),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    if OPEN_PDKS not in (pdk / "SOURCES").read_text():
        raise ValueError(f"{pdk} is not the pinned open_pdks {OPEN_PDKS}")
    reports = HERE / "reports"
    if args.record:
        reports.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        record = generate(pdk, scratch / "build", scratch / "pcell")
        names = [
            *(f"isofet_{c}.gds" for c in record["cells"]),
            f"{TOP}.gds",
            f"{TOP}.spice",
        ]
        for name in names:
            fresh = (scratch / "build" / name).read_bytes()
            if args.record:
                (HERE / name).write_bytes(fresh)
            elif (HERE / name).read_bytes() != fresh:
                raise ValueError(f"Regeneration differs for {name}")
        result = dict(
            open_pdks=OPEN_PDKS,
            klt=subprocess.check_output([KLT, "--version"], text=True).strip(),
            sha256={name: sha(HERE / name) for name in names},
            cut={str(k): v for k, v in CUT.items()},
            **verify(
                pdk,
                scratch,
                record,
                record["placed"],
                record["rails"],
                reports if args.record else None,
            ),
        )
    report = HERE / "verification.json"
    if args.record:
        report.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    elif json.loads(report.read_text()) != result:
        raise ValueError("The physical evidence differs from the recorded results")
    print(
        f"Verified {len(result['cells'])} isolated-FET cells and the bank: "
        "native and curated DRC, transistor LVS, well connections and drawn W/L."
    )


if __name__ == "__main__":
    main()
