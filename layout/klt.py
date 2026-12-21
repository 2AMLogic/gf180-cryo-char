"""The one klt invocation, native-deck option list, rule-category listing, native and curated DRC
call, curated LVS request, LVS match check, evidence hash and ``klt.socket/1`` envelope that every
``design/<name>/verify.py`` and generator replays through (issues #137, #199, #202, #213, #228).

``klt`` is the pinned ``klayout-tools`` CLI, resolved beside the running interpreter so a
PEP 723 ``uv run --script`` finds the one its header pinned.
"""

import json
from pathlib import Path
import subprocess
import sys

from layout.records import sha256_file

KLT = Path(sys.executable).with_name("klt")
sha = sha256_file


def native_options(pdk=None, decks="all"):
    """The foundry GF180D deck options. Without ``pdk`` klt resolves the PDK from the
    environment, so its reports name the deck as ``$PDK_ROOT`` rather than a host path."""
    options = ["--engine", "klayout", "--pdk", "gf180mcuD"]
    if pdk is not None:
        options += ["--pdk-root", str(pdk.parent)]
    return options + [
        "--deck-var", "variant=D", "--deck-var", f"decks={decks}", "--deck-var", "threads=1",
    ]


def socket_descriptor(name, outline_nm, pins):
    """The ``klt.socket/1`` envelope of a placeable macro. ``outline_nm`` is its
    ``(x0, y0, x1, y1)`` and every pin's ``x``/``y`` its point, both in nm and written in µm.
    A pin names its own ``layer`` and may carry further keys behind ``name``, ``layer``,
    ``x``, ``y``; where the pins come from stays with the caller."""
    return {
        "schema": "klt.socket/1",
        "name": name,
        "outline": dict(zip(("x0", "y0", "x1", "y1"), (v / 1000 for v in outline_nm), strict=True)),
        "pins": [{**pin, "x": pin["x"] / 1000, "y": pin["y"] / 1000} for pin in pins],
    }


def write_socket(path, descriptor):
    """Write ``descriptor`` as every generator does: two-space indent and one trailing newline."""
    path.write_text(json.dumps(descriptor, indent=2) + "\n")


def run(args, *, request=None, codes=(0,), cwd=None, env=None, klt=KLT, exit=False):
    """``klt <args> --format json`` with ``request`` on stdin, in ``cwd`` under ``env`` (both
    inherited from this process when unset) and through ``klt``, the pinned executable beside
    this interpreter unless the caller names another. ``codes`` are the exit codes that carry a
    report; any other exit code, or stdout that is not JSON, raises ``RuntimeError``. With
    ``exit`` the code klt ended with is returned beside the report, for a caller that accepts
    several and reads one."""
    proc = subprocess.run(
        [klt, *args, "--format", "json"],
        cwd=cwd,
        env=env,
        input=json.dumps(request) if request else None,
        capture_output=True,
        text=True,
    )
    if proc.returncode not in codes:
        raise RuntimeError(f"{args}: {proc.stdout[-900:]} {proc.stderr[-900:]}")
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(
            f"{args}: exit {proc.returncode} printed no JSON report: {proc.stderr[-600:]}"
        ) from error
    return (proc.returncode, report) if exit else report


def extract(gds, top, output, *, pdk=None, pins=None, parasitics=False, metal_top="11K", cwd=None, env=None):
    """``klt extract`` the stream ``gds`` into the SPICE netlist ``output``, both spelled as
    given so a report records a relative name verbatim. Without ``pdk`` the PDK is resolved
    from the environment as ``native_options`` does; ``metal_top=None`` leaves the deck's own
    top metal, ``pins`` declares the extracted ports and ``parasitics`` adds the RC network."""
    args = ["extract", str(gds), "--deck", "gf180mcu", "--top", top, "--pdk", "gf180mcuD"]
    if pdk is not None:
        args += ["--pdk-root", str(Path(pdk).parent)]
    if metal_top is not None:
        args += ["--deck-option", f"metal_top={metal_top}"]
    if pins is not None:
        args += ["--pins", ",".join(pins)]
    if parasitics:
        args.append("--parasitics")
    args += ["-o", str(output)]
    return run(args, cwd=cwd, env=env)


def lvs_request(gds, top, reference, pins, *, compare, device_map=None, rename_pins=False,
                metal_top="11K", combine_devices=False, portable_paths=True):
    """The curated-deck ``klt lvs`` request the verifiers send: the stream ``gds`` against the
    ``subckt-call`` netlist ``reference``, both of top ``top``, flattened, with ``declared_pins``
    ``pins`` and ``compare_parameters`` ``compare``. ``device_map`` names the deck class of each
    reference device model and ``rename_pins`` also renames the declared pins; ``metal_top=None``
    leaves the deck's own top metal, and ``combine_devices=None`` or ``portable_paths=None``
    leaves klt its default where the others send ``False`` and ``True``."""
    layout = {"file": str(gds), "deck": "gf180mcu", "top": top}
    if metal_top is not None:
        layout["deck_options"] = {"metal_top": metal_top}
    layout["declared_pins"] = pins
    if rename_pins:
        layout["rename_declared_pins"] = True
    options = {"flatten_layout": True, "flatten_reference": True}
    if combine_devices is not None:
        options["combine_devices"] = combine_devices
    options.update(anchor_top_level_pins=True, compare_parameters=compare)
    request = {
        "layout": layout,
        "reference": {"netlist": str(reference), "top": top, "form": "subckt-call", "deck": "gf180mcu"},
        "options": options,
    }
    if device_map is not None:
        request["reference"]["device_map"] = device_map
    if portable_paths is not None:
        request["portable_paths"] = portable_paths
    return request


def lvs_comparison(report, *, label=""):
    """Read the count rows and net correspondence required for either LVS outcome."""
    where = f"{label}: " if label else ""
    if not isinstance(report, dict):
        raise ValueError(f"{where}LVS report is not a JSON object: {report!r}")
    counts = report.get("counts")
    counts = counts if isinstance(counts, dict) else {}
    invalid = []
    for kind in dict.fromkeys(["pins", "nets", "devices", *counts]):
        row = counts.get(kind)
        if (not isinstance(row, dict) or not {"layout", "reference", "matched"} <= row.keys()
                or any(type(value) is not int or value < 0 for value in row.values())):
            invalid.append(kind)
    if invalid:
        raise ValueError(f"{where}incomplete LVS {report.get('status')}, rows {invalid}: {counts}")
    correspondence = report.get("net_correspondence")
    if not isinstance(correspondence, list):
        raise ValueError(f"{where}LVS report has no net_correspondence list: {correspondence!r}")
    for entry in correspondence:
        if not isinstance(entry, dict) or not isinstance(entry.get("pin"), bool):
            raise ValueError(f"{where}net correspondence entry {entry} has no boolean pin flag")
        if entry["pin"]:
            for field in ("layout", "reference"):
                if not isinstance(entry.get(field), str):
                    raise ValueError(f"{where}pin correspondence entry {entry} has no {field} name")
    return counts, correspondence


def lvs_matched(report, pins, *, nets=None, devices=None, multi_label=False, last_label=False,
                label=""):
    """Demand of a ``klt lvs`` ``report`` that it matched ``pins`` and return its ``counts``: the
    status is ``match``, the ``pins``, ``nets`` and ``devices`` rows are all there and each names
    one nonnegative whole number for the layout, the reference and the matched side, with every
    other value in the row the same, the ``net_correspondence`` is a list (an empty or all-internal one is a valid zero-pin report) whose entries each have a boolean ``pin`` flag, the pin row numbers
    ``len(pins)`` and the ``nets`` and ``devices`` rows number ``nets`` and ``devices`` where given
    (the bounds are optional, the rows are not), and the pin correspondence pairs each of ``pins``,
    spelled case-insensitively, with the same-named layout pin. With ``multi_label`` a layout pin is
    named by several labels joined with ``|`` and its reference pin must be one of them; with
    ``last_label`` it must be the final one, the terminal itself. Any other report raises
    ``ValueError``, prefixed with ``label``."""
    counts, correspondence = lvs_comparison(report, label=label)
    where = f"{label}: " if label else ""
    bounds = {"pins": len(pins), "nets": nets, "devices": devices}
    off = [kind for kind in dict.fromkeys([*bounds, *counts])
           if len(set(counts[kind].values())) != 1
           or bounds.get(kind) is not None and counts[kind]["layout"] != bounds[kind]]
    if report.get("status") != "match" or off:
        raise ValueError(f"{where}incomplete LVS {report.get('status')}, rows {off}: {counts}")
    names = [(entry["layout"].casefold(), entry["reference"].casefold())
             for entry in correspondence if entry["pin"]]
    paired = [reference == layout.split("|")[-1] if last_label
              else reference in layout.split("|") if multi_label else reference == layout
              for layout, reference in names]
    wanted, seen = {pin.casefold() for pin in pins}, {reference for _, reference in names}
    if len(names) != len(pins) or seen != wanted or not all(paired):
        raise ValueError(
            f"{where}pin correspondence pairs {len(names)} of {len(pins)} pins, "
            f"missing {sorted(wanted - seen)}, extra {sorted(seen - wanted)}, "
            f"differently {[name for name, same in zip(names, paired) if not same]}"
        )
    return counts


NATIVE_CATEGORIES = 763


def rule_categories(dest, pdk=None, *, decks="all", expected=NATIVE_CATEGORIES, env=None):
    """``klt drc --list-rule-categories``: the rule categories the foundry GF180D deck declares for
    ``decks``, written to ``dest`` as klt printed them and returned beside that path as
    ``(Path(dest), names)``. Without ``pdk`` klt resolves the PDK from the environment, under
    ``env`` when given, as ``native_options`` does. The names must be unique and, unless
    ``expected`` is ``None``, number ``expected``: a narrowed deck leaves its count to the listing
    its own runs are then held to."""
    listing = subprocess.run(
        [KLT, "drc", "--deck", "gf180mcu", *native_options(pdk, decks), "--list-rule-categories"],
        capture_output=True, text=True, check=True, env=env,
    )
    names = listing.stdout.split()
    if len(names) != len(set(names)):
        raise ValueError("the foundry deck lists a rule category twice")
    if expected is not None and len(names) != expected:
        raise ValueError(
            f"the foundry deck lists {len(names)} rule categories, expected {expected}"
        )
    Path(dest).write_text(listing.stdout)
    return Path(dest), names


def native_drc(gds, top, categories, *, pdk=None, decks="all", codes=(0,), cwd=None, env=None,
               output=None, clean=True):
    """``klt drc`` the stream ``gds`` of top cell ``top`` against the foundry GF180D deck ``decks``,
    vouching with ``--expect-rule-categories-file`` that it declared exactly the categories of the
    manifest ``categories``. ``pdk``, ``decks``, ``codes``, ``cwd``, ``env`` and ``output`` are
    ``native_options``'s and ``run``'s; with ``output`` the report is also written to that file.
    With ``clean`` the report must be clean without a violation and have checked exactly the
    manifest's categories, as many as there are names, else ``ValueError``; a caller that reads the
    report itself passes ``clean=False``. Returns the report."""
    args = ["drc", str(gds), "--deck", "gf180mcu", "--top", top, *native_options(pdk, decks),
            "--expect-rule-categories-file", str(categories)]
    if output is not None:
        args += ["-o", str(output)]
    report = run(args, codes=codes, cwd=cwd, env=env)
    if clean:
        checked = report["coverage"]["rules_checked"]
        manifest = Path(categories)
        if cwd is not None and not manifest.is_absolute():
            manifest = Path(cwd) / manifest  # klt reads it from ``cwd``, so must we
        declared = manifest.read_text().split()
        if (report["status"] != "clean" or report["violation_count"] != 0
                or len(checked) != len(declared) or set(checked) != set(declared)):
            raise ValueError(
                f"{top}: native DRC {report['status']} with {report['violation_count']} violations "
                f"and {len(checked)} of {len(declared)} rule categories checked: "
                f"{report.get('rule_counts')}"
            )
    return report


def curated_drc(gds, top, *, codes=(0,), cwd=None, env=None, output=None):
    """``klt drc`` the stream ``gds`` of top cell ``top`` against the curated gf180mcu deck, with
    ``codes``, ``cwd``, ``env`` and ``output`` as ``native_drc`` takes them. Returns the report
    unread: what the curated deck may flag is each caller's own, a control's or a library's."""
    args = ["drc", str(gds), "--deck", "gf180mcu", "--top", top]
    if output is not None:
        args += ["-o", str(output)]
    return run(args, codes=codes, cwd=cwd, env=env)


def socket_check(gds, socket, top, *, cwd=None, env=None):
    """``klt socket-check`` the stream ``gds`` against the ``klt.socket/1`` descriptor ``socket``
    of top cell ``top``, in ``cwd`` under ``env``. Returns the report; a check that does not
    pass raises ``ValueError`` with the failing checks."""
    report = run(["socket-check", gds, "--socket", socket, "--top", top], cwd=cwd, env=env, codes=(0, 3))
    if report["status"] != "pass":
        raise ValueError(f"{top}: socket check {report['status']}: {report['checks']}")
    return report


def lef_abstract(
    gds, socket, top, out, *, macro_name=None, cell_library="gf180mcu_fd_sc_mcu7t5v0", pdk=None,
    symmetry=None, obs_mode=None, expected_pins=None, cwd=None, env=None,
):
    """``klt lef-abstract`` the GF180D stream ``gds`` into the LEF macro ``out``, named
    ``macro_name`` (``top`` by default) in ``cell_library``. Without ``pdk`` klt resolves the
    PDK from the environment as ``native_options`` does; ``symmetry`` and ``obs_mode`` are
    passed only when given. Returns the report once the self-check passes and every pin is
    routable, and the abstract covers ``expected_pins`` pins when given; else ``ValueError``."""
    args = [
        "lef-abstract", gds, "--socket", socket, "--macro-name", top if macro_name is None else macro_name,
        "--cell-library", cell_library, "--pdk", "gf180mcuD",
    ]
    if pdk is not None:
        args += ["--pdk-root", str(pdk.parent)]
    args += ["--top", top]
    if symmetry is not None:
        args += ["--symmetry", symmetry]
    if obs_mode is not None:
        args += ["--obs-mode", obs_mode]
    args += ["-o", out]
    report = run(args, cwd=cwd, env=env, codes=(0, 3))
    if expected_pins is not None and report["pin_count"] != expected_pins:
        raise ValueError(f"{top}: the LEF abstract covers {report['pin_count']} pins, expected {expected_pins}")
    if report["unroutable_pins"]:
        raise ValueError(f"{top}: unroutable LEF pins: {report['unroutable_pins']}")
    if report["self_check"]["status"] != "pass":
        raise ValueError(f"{top}: LEF self-check {report['self_check']['status']}: {report['self_check']}")
    return report


# Neither survives a replay and neither is evidence: the wall clock klt took, and the other
# PDK roots it searched, which depend on where the host installed the PDK.
VOLATILE_FIELDS = (("timing",), ("provenance", "pdk", "ambiguous_sources"))


def _without(payload, path):
    """A copy of a JSON object minus the value at ``path``, a tuple of nested keys."""
    if len(path) == 1:
        return {k: v for k, v in payload.items() if k != path[0]}
    return {
        k: _without(v, path[1:]) if k == path[0] and isinstance(v, dict) else v
        for k, v in payload.items()
    }


def envelope(payload, pdk_root, *, volatile=VOLATILE_FIELDS):
    """Render a klt envelope: the ``volatile`` paths dropped from a copy of ``payload``, the
    PDK install root spelled ``$PDK_ROOT`` when supplied, two-space indent, trailing newline."""
    for path in volatile:
        payload = _without(payload, path)
    text = json.dumps(payload, indent=2)
    if pdk_root is not None:
        text = text.replace(f"{pdk_root}/", "$PDK_ROOT/")
    return text + "\n"


def store_envelopes(envelopes, dest, *, record, pdk_root=None, volatile=VOLATILE_FIELDS,
                    scratch=None):
    """Under ``record`` write each rendered envelope (name -> text) into ``dest``; on a replay
    compare it with the committed file there, normalised as ``envelope`` renders it, and raise
    ``ValueError`` naming every envelope that is missing, unreadable or different. With
    ``scratch`` every envelope is first staged there."""
    stale = []
    for name, text in envelopes.items():
        if scratch is not None:
            (scratch / name).write_text(text)
        path = dest / name
        if record:
            path.write_text(text)
            continue
        try:
            recorded = envelope(json.loads(path.read_text()), pdk_root, volatile=volatile)
        except (OSError, ValueError, AttributeError):
            recorded = None
        if recorded != text:
            stale.append(name)
    if stale:
        raise ValueError(f"Envelopes differ from the recorded results: {stale}")
