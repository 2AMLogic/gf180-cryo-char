"""Layouts over the tracked-size limit live in the artifact store (issue #488).

Fixtures only: `Store` answers `klt artifact put|verify|get` the way the
broker-backed tool does, and `checkout` is a copy of this repository's records
and pins with none of its layouts, so every case runs where no store is
reachable. The size rule, custody, offline reproduction, the readers of the
five layouts, the public asset and the preview are each shown passing and
failing before any revision is delivered this way.
"""

import ast
import contextlib
import gzip
import hashlib
import io
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error

import yaml

from layout import stored

REAL = stored.ROOT
COMMIT = "0123456789abcdef0123456789abcdef01234567"
LAYOUTS = sorted({layout for layout, *_ in stored.RECORDS.values()})
A5 = "https://github.com/2AMLogic/gf180-ws-run3/releases/"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def entry(name, digest, size, media_type=stored.MEDIA_TYPE):
    return {
        "sha256": digest,
        "size": size,
        "kind": "evidence",
        "producer": {"tool": "klt", "version": "fixture", "loom.repo": "2AMLogic/gf180-cryo-char", "commit": COMMIT},
        "uri": f"artifact:evidence/2AMLogic__gf180-cryo-char/{digest[:2]}/{digest}",
        "name": name,
        "media_type": media_type,
    }


class Store:
    """A `subprocess.run` stand-in for the broker-backed `klt artifact`: `objects`
    maps the digest a key names to the bytes the store really holds."""

    def __init__(self):
        self.objects = {}
        self.calls = []
        self.refuse = False  # the broker refuses every request
        self.rewrite = None  # alters a verify report before it is printed
        self.verify_exit = None  # the exit status of verify, whatever it reports
        self.unchecked_get = False  # `get` writes what it holds without hashing it
        self.during_put = None  # called once, while a `put` is in flight

    def __call__(self, command, **kwargs):
        command = [str(part) for part in command]
        if command[:2] != ["klt", "artifact"]:
            raise AssertionError(f"unexpected command {command}")
        self.calls.append(command)
        if self.refuse:
            return subprocess.CompletedProcess(command, 1, "", '{"error": {"code": "broker_refused"}}')
        return getattr(self, command[2])(command, command[3:])

    def verbs(self):
        return [call[2] for call in self.calls]

    def put(self, command, arguments):
        def option(flag):
            return arguments[arguments.index(flag) + 1]

        meanwhile, self.during_put = self.during_put, None
        if meanwhile is not None:
            meanwhile()
        data = Path(arguments[0]).read_bytes()
        # A put succeeds without uploading if the broker says the key exists.
        self.objects.setdefault(sha(data), data)
        document = {"schema_version": 1, "entries": [entry(option("--name"), sha(data), len(data), option("--media-type"))]}
        Path(option("--manifest")).write_text(json.dumps(document, indent=2) + "\n")
        return subprocess.CompletedProcess(command, 0, "", "")

    def verify(self, command, arguments):
        entries = []
        for item in json.loads(Path(arguments[0]).read_text())["entries"]:
            held = self.objects.get(item["sha256"])
            if held is None:
                status = "missing"
            elif (sha(held), len(held)) != (item["sha256"], item["size"]):
                status = "hash_mismatch"
            else:
                status = "ok"
            entries.append({"sha256": item["sha256"], "name": item.get("name"), "size": item["size"], "status": status})
        failed = [e for e in entries if e["status"] != "ok"]
        report = {
            "schema_version": 1,
            "manifest": arguments[0],
            "status": "failed" if failed else "ok",
            "entry_count": len(entries),
            "failed_count": len(failed),
            "entries": entries,
        }
        if "--local" in arguments:
            report["mode"] = "local"
        if self.rewrite is not None:
            report = self.rewrite(report)
        text = report if isinstance(report, str) else json.dumps(report)
        code = (3 if failed else 0) if self.verify_exit is None else self.verify_exit
        return subprocess.CompletedProcess(command, code, text, "")

    def get(self, command, arguments):
        digest = arguments[0].partition("#")[2]
        held = self.objects.get(digest)
        dest = Path(arguments[arguments.index("-o") + 1])
        if held is None or not (self.unchecked_get or sha(held) == digest):
            return subprocess.CompletedProcess(command, 1, "", "hash_mismatch")
        if dest.exists() and "--force" not in arguments:
            return subprocess.CompletedProcess(command, 1, "", "output_exists")
        dest.write_bytes(held)
        return subprocess.CompletedProcess(command, 0, "", "")


BUNDLES = [key for key, (*_, kind) in stored.RECORDS.items() if kind == "bundle"]


def bundle_pins(key):
    """The pins document of the block bundle `key`'s record describes."""
    return Path(stored.RECORDS[key][1]).with_name("pins.json").as_posix()


def checkout(tmp):
    """This repository's records and pins, and none of its layouts."""
    root = Path(tmp)
    records = {record for _, record, *_ in stored.RECORDS.values()}
    for name in ("layout/toolchain.json", "signoff/klt-pin.txt", *records, *map(bundle_pins, BUNDLES)):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REAL / name, root / name)
    (root / "README.md").write_text("# fixture\n")
    return root


def cite(root, key, value):
    """Make `key`'s record name its layout by `value`: a digest, or a bundle's GDS
    entry, with the bundle's pins read from that GDS as a build leaves them."""
    _, record, field, kind = stored.RECORDS[key]
    document = json.loads((root / record).read_text())
    *parents, leaf = field.split(".")
    node = document
    for part in parents:
        node = node[part]
    node[leaf] = value
    if kind == "bundle":
        pins = root / bundle_pins(key)
        drawn = json.loads(pins.read_text())
        if drawn["gds_sha256"] != value["sha256"]:
            drawn["gds_sha256"] = value["sha256"]
            pins.write_text(json.dumps(drawn, indent=2, sort_keys=True) + "\n")
            document["files"]["pins"].update(sha256=sha(pins.read_bytes()), bytes=pins.stat().st_size)
    (root / record).write_text(json.dumps(document, indent=2) + "\n")


def git_held(root, layout):
    """The GDS entry a bundle manifest has for the tracked gzip of `layout`."""
    packed = (root / layout).read_bytes()
    raw = gzip.decompress(packed)
    return {
        "path": Path(layout).name, "sha256": sha(raw), "bytes": len(raw),
        "gzip_sha256": sha(packed), "gzip_bytes": len(packed),
    }  # fmt: skip


def store_held(root, revision):
    """The GDS entry a bundle manifest has for a stored revision."""
    return {
        "path": Path(revision.name).name, "sha256": revision.sha256, "bytes": revision.size,
        "stored": revision.manifest.relative_to(root).as_posix(),
    }  # fmt: skip


def cite_stored(root, key, revision):
    """Make `key`'s record name `revision`, in the form a record of its kind has."""
    bundle = stored.RECORDS[key][3] == "bundle"
    cite(root, key, store_held(root, revision) if bundle else revision.sha256)


def commit(root, layout, data, store=None):
    """Commit `data` as a stored revision of `layout`, as a delivery leaves it:
    manifest, summary and README link. `store`, when given, holds the object."""
    name, digest = stored.intended(layout), sha(data)
    directory = root / f"{name}.revisions"
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / f"{digest}.artifacts.json"
    manifest.write_text(json.dumps({"schema_version": 1, "entries": [entry(name, digest, len(data))]}, indent=2) + "\n")
    url = stored.public_url(name, digest)
    summary = {
        "schema": stored.SCHEMA_SUMMARY,
        "name": name,
        "sha256": digest,
        "bytes": len(data),
        "media_type": stored.MEDIA_TYPE,
        "manifest": manifest.relative_to(root).as_posix(),
        "design_revision": COMMIT,
        "pins": stored._pins(root),
        "command": "fixture",
        "checks": ["fixture"],
        "public": {"url": url, "sha256": digest, "encoding": "gzip"},
    }
    (directory / f"{digest}.summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    with (root / "README.md").open("a") as readme:
        readme.write(f"[{name} {digest[:12]}]({url})\n")
    if store is not None:
        store.objects[digest] = data
    return stored.Revision(name, digest, len(data), manifest)


def track(root, layout, data, level=9):
    """Commit `data` as the tracked gzip of `layout`; its raw and gzip digests."""
    path = root / layout
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(data, compresslevel=level, mtime=0))
    return sha(data), sha(path.read_bytes())


def tree(root):
    return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


def write_cell(path, name, boxes):
    """A GDS whose cell `name` draws `boxes` (um, on Metal1) under a top cell, or is the top."""
    import klayout.db as db

    from layout.gds import write_gds

    layout = db.Layout()
    layout.dbu = 0.001
    cell = layout.create_cell(name)
    for box in boxes:
        cell.shapes(layout.layer(34, 0)).insert(db.DBox(*box).to_itype(layout.dbu))
    if name == "sw_bank_26":
        layout.create_cell("selection_top").insert(db.CellInstArray(cell.cell_index(), db.Trans()))
    return write_gds(layout, path).read_bytes()


@contextlib.contextmanager
def replaced_after_read(path, data):
    """A concurrent writer: once `path` was first read and closed, it holds `data`."""
    real_open, pending = io.open, [True]

    def opening(file, *arguments, **options):
        handle = real_open(file, *arguments, **options)
        if pending and isinstance(file, (str, os.PathLike)) and Path(file) == path:
            pending.clear()
            read, fresh = io.BytesIO(handle.read()), path.with_name("fresh")
            handle.close()
            with real_open(fresh, "wb") as out:
                out.write(data)
            os.replace(fresh, path)
            return read
        return handle

    with mock.patch("io.open", opening), mock.patch("builtins.open", opening):
        yield
    if pending or path.read_bytes() != data:
        raise AssertionError(f"{path} was not read, or not replaced")


@contextlib.contextmanager
def worker(store, connected=True):
    """A host whose `klt` is `store`, with or without an artifact broker."""
    environment = {k: v for k, v in os.environ.items() if k != stored.ENV_BROKER}
    if connected:
        environment[stored.ENV_BROKER] = "http://broker.invalid"
    with (
        mock.patch.dict(os.environ, environment, clear=True),
        mock.patch.object(stored.subprocess, "run", store),
        mock.patch.object(stored, "_head", lambda root: COMMIT),
    ):
        yield store


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = checkout(temp.name)
        self.store = Store()


class SizeRule(Fixture):
    LAYOUT = "layout/block/v2/cryo_char_block.gds.gz"

    def produce(self, data):
        gds = self.root / "produced.gds"
        gds.write_bytes(data)
        return gds

    def test_a_gds_at_the_limit_stays_the_tracked_gzip(self):
        data = b"\0" * stored.LIMIT_BYTES
        with worker(self.store, connected=False):
            held = stored.deliver(self.produce(data), self.LAYOUT, expected=sha(data), command="build", checks=["drawn"], root=self.root)
            self.assertEqual(self.store.calls, [])
            tracked = self.root / self.LAYOUT
            self.assertEqual(gzip.decompress(tracked.read_bytes()), data)
            self.assertEqual(
                held,
                {
                    "path": "cryo_char_block.gds.gz",
                    "sha256": sha(data),
                    "bytes": stored.LIMIT_BYTES,
                    "gzip_sha256": sha(tracked.read_bytes()),
                    "gzip_bytes": tracked.stat().st_size,
                },
            )
            self.assertFalse((self.root / "layout/block/v2/cryo_char_block.gds.revisions").exists())
            cite(self.root, "block-v2", held)
            read = stored.named("block-v2", root=self.root)
            self.assertEqual((read.revision, read.path.read_bytes()), (None, tracked.read_bytes()))
            self.assertEqual(self.store.calls, [])

    def test_a_gds_replaced_while_it_is_read_cannot_bypass_the_rule(self):
        limit, over = b"\0" * stored.LIMIT_BYTES, b"\0" * (stored.LIMIT_BYTES + 1)
        track(self.root, self.LAYOUT, b"the revision delivered before the rule")
        before = tree(self.root)
        real_open, real_stat = io.open, Path.stat
        for first, second, after in itertools.product((limit, over), (limit, over), ("stat", "first open", "second open")):
            if first == second:
                continue
            with self.subTest(first=len(first), after=after):
                gds = self.produce(first)
                pending = [after]

                def replace(event):
                    """A concurrent producer: one atomic replacement, once `event` happened."""
                    if event in pending:
                        pending.clear()
                        fresh = self.root / "fresh.gds"
                        with real_open(fresh, "wb") as handle:
                            handle.write(second)
                        os.replace(fresh, gds)

                opened = iter(("first open", "second open"))

                def swapping_open(file, *arguments, **options):
                    handle = real_open(file, *arguments, **options)
                    if isinstance(file, (str, os.PathLike)) and Path(file).name == gds.name:
                        replace(next(opened, None))
                    return handle

                def swapping_stat(path, **options):
                    found = real_stat(path, **options)
                    if path.name == gds.name:
                        replace("stat")
                    return found

                self.store = Store()
                with (
                    worker(self.store),
                    mock.patch("builtins.open", swapping_open),
                    mock.patch("io.open", swapping_open),
                    mock.patch.object(Path, "stat", swapping_stat),
                ):
                    try:
                        held = stored.deliver(gds, self.LAYOUT, expected=sha(first), command="build", checks=["drawn"], root=self.root)
                    except stored.StoredError as exc:
                        held = None
                        self.assertRegex(str(exc), "not the digest the file is named by|its checks were run on")
                gds.unlink()
                if held is not None:  # only the stream that was checked is ever delivered
                    self.assertEqual(held["sha256"], sha(first))
                if held is None:  # refused: nothing in the checkout moved
                    self.assertEqual(tree(self.root), before)
                elif "stored" in held:
                    self.assertEqual(self.store.objects[held["sha256"]], over)
                    self.assertEqual((held["sha256"], held["bytes"]), (sha(over), len(over)))
                else:
                    raw = gzip.decompress((self.root / self.LAYOUT).read_bytes())
                    self.assertEqual((sha(raw), len(raw)), (held["sha256"], held["bytes"]))
                    self.assertLessEqual(len(raw), stored.LIMIT_BYTES)
                    self.assertEqual(held["gzip_sha256"], sha((self.root / self.LAYOUT).read_bytes()))
                shutil.rmtree(self.root / f"{stored.intended(self.LAYOUT)}.revisions", ignore_errors=True)
                track(self.root, self.LAYOUT, b"the revision delivered before the rule")

    def test_only_the_raw_stream_the_checks_were_run_on_is_delivered(self):
        track(self.root, self.LAYOUT, b"the revision delivered before the rule")
        for size in (stored.LIMIT_BYTES, stored.LIMIT_BYTES + 1):
            checked, other = b"\1" * size, b"\2" * size
            packed = gzip.compress(b"\1" * 100) + b"\0" * (size - stored.LIMIT_BYTES) * size
            for case, data, expected, why in (
                ("another stream", other, sha(checked), f"not the {sha(checked)[:12]} its checks were run on"),
                ("no digest", checked, None, "its checks were run on"),
                ("a gzip stream", packed, sha(packed), "is a gzip stream"),
            ):
                gds = self.produce(data)
                before = tree(self.root)
                with self.subTest(size=size, case=case), worker(self.store):
                    with self.assertRaisesRegex(stored.StoredError, why):
                        stored.deliver(gds, self.LAYOUT, expected=expected, command="build", checks=["drawn"], root=self.root)
                    self.assertEqual((tree(self.root), self.store.calls), (before, []))

    def test_one_byte_over_is_stored_whole_however_small_its_gzip(self):
        data = b"\0" * (stored.LIMIT_BYTES + 1)
        self.assertLess(len(gzip.compress(data)), stored.LIMIT_BYTES)
        track(self.root, self.LAYOUT, b"the revision delivered before the rule")
        gds = self.produce(data)
        before = tree(self.root)
        with worker(self.store):
            held = stored.deliver(gds, self.LAYOUT, expected=sha(data), command="python3 build.py --x", checks=["drawn"], root=self.root)
        name = "layout/block/v2/cryo_char_block.gds"
        manifest = f"{name}.revisions/{sha(data)}.artifacts.json"
        summary = f"{name}.revisions/{sha(data)}.summary.json"
        self.assertEqual(held, {"path": "cryo_char_block.gds", "sha256": sha(data), "bytes": len(data), "stored": manifest})
        # Git gains the manifest and the summary: no stream, no part, no LFS pointer,
        # and the gzip of the earlier revision is the file it was.
        after = tree(self.root)
        self.assertEqual(set(after) - set(before), {manifest, summary})
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertEqual(self.store.objects, {sha(data): data})
        put, verify = self.store.calls
        self.assertEqual(put[2:4], ["put", str(gds.resolve())])
        self.assertEqual(verify[2:4], ["verify", put[put.index("--manifest") + 1]])
        self.assertNotEqual(verify[3], str(self.root / manifest))
        self.assertEqual(
            json.loads((self.root / manifest).read_text())["entries"],
            [entry(name, sha(data), len(data))],
        )
        recorded = json.loads((self.root / summary).read_text())
        self.assertEqual(recorded["design_revision"], COMMIT)
        self.assertEqual(recorded["command"], "python3 build.py --x")
        self.assertEqual(recorded["checks"], ["drawn"])
        self.assertEqual(recorded["pins"]["klt"], (REAL / "signoff/klt-pin.txt").read_text().strip())
        self.assertRegex(recorded["pins"]["pdk"]["open_pdks_commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(recorded["public"]["sha256"], sha(data))
        # The delivery is not complete until the README links the public asset.
        self.assertEqual(len(stored.problems(self.root)), 1 + len(stored.RECORDS), stored.problems(self.root))
        self.assertIn("README.md does not link", stored.problems(self.root)[0])

    def test_a_refused_put_changes_nothing(self):
        track(self.root, self.LAYOUT, b"the revision delivered before the rule")
        gds = self.produce(b"\0" * (stored.LIMIT_BYTES + 1))
        before = tree(self.root)
        self.store.refuse = True  # the broker's refusal, or klt's own when it has no broker
        for connected in (True, False):
            with self.subTest(connected=connected), worker(self.store, connected=connected):
                with self.assertRaisesRegex(stored.StoredError, "klt artifact put .* exited 1"):
                    stored.deliver(gds, self.LAYOUT, expected=stored.sha256_file(gds), command="build", checks=["drawn"], root=self.root)
                self.assertEqual(tree(self.root), before)

    def test_a_revision_is_written_once_and_the_next_one_adds_a_pair(self):
        first, second = b"\1" * (stored.LIMIT_BYTES + 1), b"\2" * (stored.LIMIT_BYTES + 2)
        with worker(self.store):
            one = stored.deliver(self.produce(first), self.LAYOUT, expected=sha(first), command="build", checks=["drawn"], root=self.root)
            written = tree(self.root)
            again = stored.deliver(self.produce(first), self.LAYOUT, expected=sha(first), command="rebuild", checks=["other"], root=self.root)
            self.assertEqual((again, tree(self.root), self.store.verbs()), (one, written, ["put", "verify", "verify"]))
            two = stored.deliver(self.produce(second), self.LAYOUT, expected=sha(second), command="build", checks=["drawn"], root=self.root)
        self.assertNotEqual(one["stored"], two["stored"])
        after = tree(self.root)
        self.assertEqual({k: after[k] for k in written if k != "produced.gds"}, {k: v for k, v in written.items() if k != "produced.gds"})
        self.assertEqual([r.sha256 for r in stored.revisions(self.LAYOUT, self.root)], sorted([sha(first), sha(second)]))

    def test_the_root_block_writer_tracks_at_the_limit_and_stores_above_it(self):
        from layout.block import build as block_build

        here = self.root / "layout/block"
        (here / "pin-groups.json").write_text("{}\n")
        out = self.root / "out"
        out.mkdir()
        names = {
            "gds": "cryo_char_block.gds", "lef": "cryo_char_block.lef", "def": "cryo_char_block.def",
            "reference": "cryo_char_block.spice", "request": "lvs.req.json", "pins": "pins.json",
        }  # fmt: skip

        def install(data, swapped=None, pins_of=None):
            """Install a build of `data`; `swapped` replaces its GDS once it was built."""
            manifest = {"files": {}, "sources": {}}
            pins = json.dumps({"gds_sha256": sha(data if pins_of is None else pins_of)}).encode()
            for key, name in names.items():
                (out / name).write_bytes({"gds": data, "pins": pins}.get(key, key.encode()))
                manifest["files"][key] = {"name": name, "sha256": sha((out / name).read_bytes()), "bytes": (out / name).stat().st_size}
            if swapped is not None:
                (out / names["gds"]).write_bytes(swapped)
            with mock.patch.object(block_build, "HERE", here), mock.patch.object(stored, "ROOT", self.root):
                return json.loads(block_build.install(out, manifest).read_text())["files"]["gds"]

        with worker(self.store):
            at_limit = b"\0" * stored.LIMIT_BYTES
            tracked = install(at_limit)
            gzip_file = here / "cryo_char_block.gds.gz"
            self.assertEqual(self.store.calls, [])
            self.assertEqual((tracked["path"], tracked["gzip_sha256"]), ("cryo_char_block.gds.gz", sha(gzip_file.read_bytes())))
            self.assertEqual((tracked["name"], tracked["sha256"]), ("cryo_char_block.gds", sha(at_limit)))
            over = b"\0" * (stored.LIMIT_BYTES + 1)
            kept = gzip_file.read_bytes()
            # A GDS that is not the one the build checked, or read its pins from,
            # is not delivered at either size.
            before = tree(here)
            for data, other in ((at_limit, over), (over, at_limit), (over, b"\1" + over[1:])):
                with self.assertRaisesRegex(stored.StoredError, "its checks were run on"):
                    install(data, swapped=other)
                with self.assertRaisesRegex(ValueError, "was read from GDS"):
                    install(data, pins_of=other)
            self.assertEqual((tree(here), self.store.calls), (before, []))
            # Even a successful put must not install any part of a bundle if
            # the store cannot verify the object it claimed was already there.
            self.store.objects[sha(over)] = b"!" + over[1:]
            with self.assertRaisesRegex(stored.StoredError, "hash_mismatch"):
                install(over)
            self.assertEqual(self.store.verbs(), ["put", "verify"])
            self.assertEqual(tree(here), before)
            self.store.objects.clear()
            self.store.calls.clear()
            held = install(over)
            self.assertEqual(gzip_file.read_bytes(), kept)
            self.assertEqual((held["path"], held["sha256"], held["bytes"]), ("cryo_char_block.gds", sha(over), len(over)))
            self.assertNotIn("gzip_sha256", held)
            self.assertTrue((self.root / held["stored"]).is_file())
            # The record the writer left names the stored revision, and the reader
            # takes it from the store with the earlier gzip still beside it.
            with mock.patch.object(stored, "ROOT", self.root):
                read = stored.named("block")
            self.assertEqual((read.raw(), read.revision.manifest), (over, self.root / held["stored"]))
            self.assertEqual(self.store.verbs(), ["put", "verify", "verify", "get"])
            # A tracked gzip of the very same bytes is no more the stored revision.
            track(self.root, "layout/block/cryo_char_block.gds.gz", over)
            with mock.patch.object(stored, "ROOT", self.root):
                self.assertEqual(stored.named("block").revision, read.revision)
            self.assertEqual(self.store.verbs()[4:], ["verify", "get"])
            # Building those bytes again names the same revision, while the store holds it.
            self.assertEqual(install(over)["stored"], held["stored"])
            bundle = tree(here)
            self.store.objects.clear()
            with self.assertRaisesRegex(stored.StoredError, "did not report ok"):
                install(over)
            self.assertEqual(tree(here), bundle)

    def test_a_stored_revision_records_a_commit_only_from_a_clean_checkout(self):
        def git(*arguments):
            identity = ["-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid"]
            subprocess.run(["git", *identity, *arguments], cwd=self.root, check=True, capture_output=True)

        git("init", "-q")
        git("add", "README.md")
        git("commit", "-q", "-m", "design")
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True, text=True).stdout.strip()
        self.assertEqual(stored._head(self.root), head)  # the untracked records do not count
        (self.root / "README.md").write_text("# edited after the commit\n")
        gds = self.produce(b"\0" * (stored.LIMIT_BYTES + 1))
        with mock.patch.dict(os.environ, {stored.ENV_BROKER: "http://broker.invalid"}):
            with mock.patch.object(stored, "_klt", self.store), self.assertRaisesRegex(stored.StoredError, "tracked files differ from HEAD"):
                stored.deliver(gds, self.LAYOUT, expected=stored.sha256_file(gds), command="build", checks=["drawn"], root=self.root)
        self.assertEqual(self.store.calls, [])
        self.assertEqual(stored.revisions(self.LAYOUT, self.root), [])

    def test_the_routed_block_writers_deliver_through_the_rule(self):
        # Their builds need OpenROAD, so the writers are read rather than run: the
        # bundle's GDS entry is what `stored.deliver` returns, and nothing else
        # compresses a stream into the bundle.
        for version in ("v1", "v2"):
            with self.subTest(version=version):
                source = (REAL / f"layout/block/build_{version}.py").read_text()
                calls = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)]
                named = {ast.unparse(call.func) for call in calls}
                self.assertFalse(named & {"gzip.compress", "gzip.GzipFile"})
                delivered = [call for call in calls if ast.unparse(call.func) == "stored.deliver"]
                self.assertEqual(
                    [ast.literal_eval(call.args[1]) for call in delivered],
                    [f"layout/block/{version}/cryo_char_block.gds.gz"],
                )
                # It delivers the layout it checked, and says of the route what
                # the evidence for the DEFs it read metal from still shows.
                stated = {keyword.arg: ast.unparse(keyword.value) for keyword in delivered[0].keywords}
                self.assertEqual(stated["expected"], "gds_sha256")
                self.assertIn("gds_sha256 = write_gds_digest(layout, gds_path)", source)
                self.assertIn("route.check()", stated["checks"])
                self.assertIn('"gds": gds_entry,', source)
                self.assertNotIn('"cryo_char_block.gds.gz"', source.replace(f'"layout/block/{version}/cryo_char_block.gds.gz"', ""))


class Routes(unittest.TestCase):
    """`--reuse-route` in the v1 and v2 builders, with OpenROAD a stand-in that
    always writes both DEFs, as the tool does for a route that failed."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.lefs, self.router_def = self.work / "router_lefs", self.work / "router_input.def"
        self.lefs.mkdir()
        self.runs = 0
        self.complete, self.drc = 1, ""

    def openroad(self, command, **options):
        self.assertEqual(command[0], "openroad")
        self.runs += 1
        script = Path(command[-1]).read_text()
        written = Path(script.split('write_def "')[1].split('"')[0])
        written.write_text(f"DEF {written.name}, run {self.runs}\n")
        first = written.name.startswith("pass1")
        Path(script.split('-output_drc "')[1].split('"')[0]).write_text("" if first else self.drc)
        flag = script.split('puts "')[1].split(":")[0]
        options["stdout"].write(f"{flag}: {1 if first else self.complete}\n")
        return subprocess.CompletedProcess(command, 0)

    def builder(self, version):
        sys.path.insert(0, str(REAL / "layout/block"))
        builder = __import__(f"build_{version}")
        nets = "".join(f"   - {name} ( a b ) + USE SIGNAL ;\n" for name in [*sorted(builder.M5_CAPABLE_NETS), "s1"])
        self.router_def.write_text(f"DESIGN b ;\nNETS {len(builder.M5_CAPABLE_NETS) + 1} ;\n{nets}END NETS\nEND DESIGN\n")
        (self.lefs / "00_tech.lef").write_text("tech\n")
        layer_map = self.work / "gf180mcu.lyt"
        layer_map.write_text("map\n")
        placement = mock.Mock(width_nm=10, height_nm=10)

        def route(reuse):
            patches = {"KLAYOUT_LYT": layer_map, "route_masks": lambda *_, **__: {}}
            arguments = (self.work, self.lefs, self.router_def, *([placement] if version == "v2" else []))
            with mock.patch.multiple(builder, **patches), mock.patch.object(builder.subprocess, "run", self.openroad), \
                    contextlib.redirect_stdout(io.StringIO()):
                return builder.route_block(*arguments, reuse=reuse)

        return route

    def test_a_failed_route_is_never_reused(self):
        for version in ("v1", "v2"):
            route = self.builder(version)
            for failure in ({"complete": 0, "drc": ""}, {"complete": 1, "drc": "violation type: Short\n"}):
                with self.subTest(version=version, **failure):
                    self.complete, self.drc = failure["complete"], failure["drc"]
                    for reuse in (False, True, True):
                        before = self.runs
                        with self.assertRaises(RuntimeError):
                            route(reuse)
                        # Both DEFs are there, and the second run routed again all the same.
                        self.assertTrue((self.work / "or_out/routed.def").is_file())
                        self.assertTrue((self.work / "or_out/pass1_routed.def").is_file())
                        self.assertEqual(self.runs, before + 2)
                    self.complete, self.drc = 1, ""
                    route(True)
                    self.assertEqual(self.runs, before + 4)
                    # A failure after a passing route leaves nothing to reuse either.
                    self.complete = 0
                    with self.assertRaises(RuntimeError):
                        route(False)
                    with self.assertRaises(RuntimeError):
                        route(True)

    def test_a_passing_route_is_reused_for_its_own_inputs_and_defs_alone(self):
        for version in ("v1", "v2"):
            route = self.builder(version)
            made = route(False)
            defs = {path.name: sha(path.read_bytes()) for path in made.defs}
            runs = self.runs
            again = route(True)
            self.assertEqual((self.runs, again.check()), (runs, made.check()))
            for digest in defs.values():
                self.assertIn(digest, again.check())
            receipt = self.work / "or_out/route.json"
            extra = self.lefs / f"10_other_{version}.lef"
            for case, change in {
                "the router DEF": lambda: self.router_def.write_text(self.router_def.read_text() + "#\n"),
                "a LEF": lambda: (self.lefs / "00_tech.lef").write_text(f"tech {self.runs}\n"),
                "another LEF": lambda: extra.write_text("other\n"),
                "the layer map": lambda: (self.work / "gf180mcu.lyt").write_text(f"map {self.runs}\n"),
                "the first DEF": lambda: again.defs[0].write_text("another route"),
                "the second DEF": lambda: again.defs[1].write_text("another route"),
                "no first DEF": lambda: again.defs[0].unlink(),
                "no receipt": receipt.unlink,
                "half a receipt": lambda: receipt.write_text(receipt.read_text()[:40]),
                "an empty receipt": lambda: receipt.write_text("{}"),
            }.items():
                with self.subTest(version=version, case=case):
                    change()
                    runs = self.runs
                    fresh = route(True)
                    self.assertEqual(self.runs, runs + 2)
                    fresh.check()
                    route(True)
                    self.assertEqual(self.runs, runs + 2)
            # DEFs replaced while the builder read its metal from them are not vouched for.
            held = route(True)
            held.defs[1].write_text("another route")
            with self.assertRaisesRegex(RuntimeError, "not the ones the passing route wrote"):
                held.check()


class Custody(Fixture):
    LAYOUT = "flow/shuttle-stream/selection-power/core-mesh.gds.gz"
    DATA = b"core mesh, as stored"

    def setUp(self):
        super().setUp()
        self.revision = commit(self.root, self.LAYOUT, self.DATA, self.store)
        self.binding = stored.Binding(self.LAYOUT, raw=self.revision.sha256)

    def test_the_broker_s_ok_for_exactly_this_entry_is_custody(self):
        with worker(self.store):
            stored.custody(self.revision)
        self.assertEqual(self.store.calls, [["klt", "artifact", "verify", str(self.revision.manifest), "--format", "json"]])

    def test_every_other_answer_is_a_refusal(self):
        def other(**changes):
            def rewrite(report):
                report["entries"] = [{**report["entries"][0], **changes}]
                return report

            return rewrite

        def extra(report):
            report["entries"].append({**report["entries"][0], "name": "block/record/cryo_char_block.gds"})
            return report

        cases = {
            "missing object": lambda s: s.objects.clear(),
            "mismatched bytes": lambda s: s.objects.update({self.revision.sha256: b"other bytes, same key."}),
            "broker refusal": lambda s: setattr(s, "refuse", True),
            "ok for another name": lambda s: setattr(s, "rewrite", other(name="block/record/cryo_char_block.gds")),
            "ok for another digest": lambda s: setattr(s, "rewrite", other(sha256=sha(b"filled"))),
            "ok for another size": lambda s: setattr(s, "rewrite", other(size=1)),
            "ok for this entry and one more": lambda s: setattr(s, "rewrite", extra),
            "a local verify": lambda s: setattr(s, "rewrite", lambda r: {**r, "mode": "local"}),
            "an ok report from a failed run": lambda s: setattr(s, "verify_exit", 1),
            "no report": lambda s: setattr(s, "rewrite", lambda r: "ok"),
        }
        for case, arrange in cases.items():
            store = Store()
            store.objects = dict(self.store.objects)
            arrange(store)
            fetched = self.root / "fetched.gds"
            fetched.write_bytes(b"left by an earlier fetch")
            with self.subTest(case=case), worker(store):
                with self.assertRaises(stored.StoredError) as refused:
                    stored.custody(self.revision)
                self.assertNotIsInstance(refused.exception, stored.NoBroker)
                with self.assertRaises(stored.StoredError):
                    stored.resolve(self.binding, root=self.root, dest=fetched)
                self.assertFalse(fetched.exists())
                self.assertNotIn("get", store.verbs())

    def test_without_a_broker_nothing_else_stands_in_for_it(self):
        # A well-formed manifest, a complete summary, the very bytes restored at
        # the intended path (what `verify --local` would hash), a stream that
        # regenerates to the digest and the public asset are all present.
        local = self.root / self.revision.name
        local.write_bytes(self.DATA)
        with worker(self.store, connected=False):
            self.assertEqual(stored.problems(self.root)[: -len(stored.RECORDS)], [])
            self.assertEqual(stored.reproduces(self.binding, local, self.root), self.revision.sha256)
            with self.assertRaises(stored.NoBroker):
                stored.custody(self.revision)
            with self.assertRaises(stored.NoBroker):
                stored.resolve(self.binding, root=self.root)
        self.assertEqual(self.store.calls, [])


class Reproducibility(Fixture):
    LAYOUT = "flow/shuttle-stream/selection-power/core-mesh.gds.gz"
    DATA = b"core mesh, regenerated"

    def candidate(self, data):
        path = self.root / "regenerated.gds"
        path.write_bytes(data)
        return path

    def test_regenerated_bytes_are_compared_with_the_stored_entry_offline(self):
        revision = commit(self.root, self.LAYOUT, self.DATA)
        cite(self.root, "power-mesh", revision.sha256)
        binding = stored.recorded("power-mesh", self.root)
        self.assertFalse((self.root / self.LAYOUT).exists())
        with worker(self.store, connected=False):
            self.assertEqual(stored.reproduces(binding, self.candidate(self.DATA), self.root), revision.sha256)
            changed = bytearray(self.DATA)
            changed[7] ^= 1
            with self.assertRaisesRegex(stored.StoredError, f"not the {revision.sha256[:12]} recorded"):
                stored.reproduces(binding, self.candidate(bytes(changed)), self.root)
            with mock.patch.object(stored, "ROOT", self.root):
                with contextlib.redirect_stdout(io.StringIO()) as said:
                    self.assertEqual(stored.main(["reproduce", "power-mesh", str(self.candidate(self.DATA))]), 0)
                self.assertIn("no custody is claimed", said.getvalue())
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(stored.main(["reproduce", "power-mesh", str(self.candidate(bytes(changed)))]), 1)
        self.assertEqual(self.store.calls, [])

    def test_a_tracked_file_that_is_not_the_recorded_one_still_fails(self):
        raw, packed = track(self.root, self.LAYOUT, self.DATA)
        with worker(self.store, connected=False):
            # The raw digest or the file's own names it, and a regenerated
            # stream is compared with its decompressed bytes.
            by_raw, by_file = stored.Binding(self.LAYOUT, raw=raw), stored.Binding(self.LAYOUT, file=packed)
            for binding in (by_raw, by_file):
                self.assertEqual(stored.select(binding, self.root).path, self.root / self.LAYOUT)
                self.assertEqual(stored.reproduces(binding, self.candidate(self.DATA), self.root), raw)
                with self.assertRaises(stored.StoredError):
                    stored.reproduces(binding, self.candidate(self.DATA + b"\0"), self.root)
            # The same stream compressed otherwise is not the file a record
            # bound by its gzip digest, and other bytes are not the raw digest's.
            track(self.root, self.LAYOUT, self.DATA, level=1)
            self.assertEqual(stored.select(by_raw, self.root).sha256, raw)
            with self.assertRaisesRegex(stored.StoredError, f"no revision {packed[:12]}: the tracked file holds {raw[:12]}"):
                stored.select(by_file, self.root)
            track(self.root, self.LAYOUT, self.DATA + b"\0")
            for binding in (by_raw, by_file):
                with self.assertRaisesRegex(stored.StoredError, "the tracked file holds"):
                    stored.select(binding, self.root)
            cite(self.root, "power-mesh", packed)
            self.assertIn("power-mesh: ", "\n".join(stored.problems(self.root)))
            with self.assertRaises(stored.StoredError):
                stored.named("power-mesh", root=self.root)
        self.assertEqual(self.store.calls, [])


class Readers(Fixture):
    def test_path_never_disturbs_another_replay_of_the_same_revision(self):
        layout = stored.RECORDS["selection"][0]
        data = b"shared selection"
        revision = commit(self.root, layout, data, self.store)
        for key in ("selection", "power-selection"):
            cite_stored(self.root, key, revision)
        directory = self.root / "replays"

        def run(key, connected, status):
            with worker(self.store, connected), mock.patch.object(stored, "ROOT", self.root), \
                    contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(stored.main(["path", key, "--dir", str(directory)]), status)
                return out.getvalue().strip()

        first = Path(run("power-selection", True, 0))
        self.assertEqual(first.read_bytes(), data)
        before = tree(directory)
        self.assertEqual(run("selection", False, 1), "")
        self.assertEqual(tree(directory), before)

        def swap(report):
            self.assertEqual(first.read_bytes(), data)
            self.store.objects[revision.sha256] = b"wrong bytes"
            return report

        self.store.rewrite, self.store.unchecked_get = swap, True
        self.assertEqual(run("selection", True, 1), "")
        self.assertEqual(tree(directory), before)

    def test_each_record_reads_its_stored_revision_with_the_old_gzip_absent_or_stale(self):
        for key, (layout, *_) in stored.RECORDS.items():
            for stale in (None, "other bytes", "same bytes"):
                with self.subTest(key=key, stale=stale):
                    root = checkout(tempfile.mkdtemp(dir=self.root))
                    store = Store()
                    data = f"{key}, as stored".encode()
                    revision = commit(root, layout, data, store)
                    cite_stored(root, key, revision)
                    if stale:
                        # An earlier revision, or the same bytes delivered again:
                        # the record names the stored one either way.
                        track(root, layout, data if stale == "same bytes" else b"an earlier revision")
                        kept = (root / layout).read_bytes()
                    with worker(store):
                        held = stored.named(key, root=root)
                    self.assertEqual((held.raw(), held.sha256, held.revision), (data, sha(data), revision))
                    self.assertNotEqual(held.path, root / layout)
                    self.assertEqual(
                        [call[2:4] for call in store.calls],
                        [["verify", str(revision.manifest)], ["get", f"{revision.manifest}#{revision.sha256}"]],
                    )
                    if stale:
                        self.assertEqual((root / layout).read_bytes(), kept)
                    # Off the store the same record cannot be read, and says why.
                    with worker(Store(), connected=False), self.assertRaises(stored.NoBroker):
                        stored.named(key, root=root)

    def test_a_failed_or_mismatched_fetch_stops_the_reader(self):
        layout = "flow/shuttle-stream/populated-selection.gds.gz"
        revision = commit(self.root, layout, b"selection, as stored", self.store)
        cite(self.root, "selection", revision.sha256)
        dest = self.root / "fetched.gds"

        def lose_after_verify(report):
            self.store.objects.clear()
            return report

        def swap_after_verify(report):
            self.store.objects[revision.sha256] = b"selection, as swapped"
            return report

        for case, rewrite, unchecked, message in (
            ("the fetch fails", lose_after_verify, False, "exited 1 and delivered nothing"),
            ("klt refuses mismatched bytes", swap_after_verify, False, "exited 1 and delivered nothing"),
            ("mismatched bytes reach the file", swap_after_verify, True, "nothing was kept"),
        ):
            self.store.objects[revision.sha256] = b"selection, as stored"
            self.store.rewrite, self.store.unchecked_get = rewrite, unchecked
            dest.write_bytes(b"left by an earlier fetch")
            with self.subTest(case=case), worker(self.store):
                with self.assertRaisesRegex(stored.StoredError, message):
                    stored.named("selection", root=self.root, dest=dest)
                self.assertFalse(dest.exists())
                out = self.root / "selection.gds"
                out.write_bytes(b"written by an earlier get")
                with mock.patch.object(stored, "ROOT", self.root), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(stored.main(["get", "selection", str(out)]), 1)
                self.assertFalse(out.exists())

    def test_a_tracked_gzip_replaced_after_it_was_verified_never_reaches_the_reader(self):
        other = gzip.compress(b"another revision", mtime=0)
        for key, (layout, *_, kind) in stored.RECORDS.items():
            data = f"{key}, as recorded".encode()

            def deliver():
                raw, packed = track(self.root, layout, data)
                cite(self.root, key, {"bundle": git_held(self.root, layout), "raw": raw, "file": packed}[kind])
                return (self.root / layout).read_bytes()

            def run(*arguments):
                with mock.patch.object(stored, "ROOT", self.root), contextlib.redirect_stdout(io.StringIO()) as said:
                    self.assertEqual(stored.main([*map(str, arguments)]), 0)
                return said.getvalue()

            with self.subTest(key=key, reader="named"):
                packed = deliver()
                with replaced_after_read(self.root / layout, other):
                    held = stored.named(key, root=self.root)
                # The very file the record binds, and its raw GDS.
                self.assertEqual((held.path.read_bytes(), held.raw()), (packed, data))
                self.assertEqual(stored.Held(held.path, held.sha256, packed=packed).raw(), data)
            with self.subTest(key=key, reader="get"):
                deliver()
                out = self.root / "out.gds"
                with replaced_after_read(self.root / layout, other):
                    said = run("get", key, out)
                self.assertEqual(out.read_bytes(), data)
                self.assertIn(sha(data), said)
            with self.subTest(key=key, reader="path"):
                packed = deliver()
                with replaced_after_read(self.root / layout, other):
                    printed = Path(run("path", key, "--dir", self.root / "replays").strip())
                self.assertEqual(printed.read_bytes(), packed)
                self.assertEqual(printed.name, f"{Path(layout).name.removesuffix('.gds.gz')}-{sha(packed)}.gds.gz")

    def test_a_fetched_file_that_changed_is_not_read_as_the_revision(self):
        revision = commit(self.root, stored.RECORDS["selection"][0], b"selection, as stored", self.store)
        cite(self.root, "selection", revision.sha256)
        with worker(self.store):
            held = stored.named("selection", root=self.root, dest=self.root / "fetched.gds")
        self.assertEqual(held.raw(), b"selection, as stored")
        held.path.write_bytes(b"selection, as swapped")
        with self.assertRaisesRegex(stored.StoredError, "no longer the verified"):
            held.raw()

    def test_a_record_keeps_its_revision_beside_a_newer_stored_one(self):
        layout = "layout/block/v2/cryo_char_block.gds.gz"
        raw, packed = track(self.root, layout, b"block v2 as delivered")
        newer = commit(self.root, layout, b"block v2, the next revision", self.store)
        cite(self.root, "block-v2", git_held(self.root, layout))
        with worker(self.store, connected=False):
            held = stored.named("block-v2", root=self.root)
            self.assertEqual((sha(held.path.read_bytes()), held.sha256, held.revision), (packed, raw, None))
            replayed = stored.resolve(stored.Binding(layout, file=packed), root=self.root)
            self.assertEqual((sha(replayed.path.read_bytes()), replayed.revision), (packed, None))
        self.assertEqual(self.store.calls, [])
        dest, latest = self.root / "fetched.gds", stored.Binding(layout, raw=newer.sha256)
        with worker(self.store):
            self.assertEqual(stored.resolve(latest, root=self.root).raw(), b"block v2, the next revision")
            # A second fetch to the same file replaces what the first left there.
            for _ in range(2):
                self.assertEqual(stored.resolve(latest, root=self.root, dest=dest).path, dest)
            self.assertEqual(dest.read_bytes(), b"block v2, the next revision")

    def test_the_filled_stream_is_never_taken_for_the_unfilled_layout(self):
        # The store holds the filled v2 GDS under layout/artifacts.json; the bundle
        # manifest describes the unfilled one, and only an entry named by the
        # layout's own path under its .revisions directory is a revision of it.
        filled = next(
            item for item in json.loads((REAL / "layout/artifacts.json").read_text())["entries"]
            if item["name"].endswith("cryo-char-block-v2-a5/cryo_char_block.gds")
        )  # fmt: skip
        layout = "layout/block/v2/cryo_char_block.gds.gz"
        unfilled = json.loads((REAL / "layout/block/v2/manifest.json").read_text())["files"]["gds"]["sha256"]
        self.assertNotEqual(filled["sha256"], unfilled)
        with self.assertRaisesRegex(stored.StoredError, "no revision"):
            stored.select(stored.Binding(layout, raw=filled["sha256"]), REAL)
        directory = self.root / "layout/block/v2/cryo_char_block.gds.revisions"
        directory.mkdir(parents=True)
        (directory / f"{filled['sha256']}.artifacts.json").write_text(
            json.dumps({"schema_version": 1, "entries": [{**filled, "media_type": stored.MEDIA_TYPE}]})
        )
        with self.assertRaisesRegex(stored.StoredError, "the entry is named 'block/"):
            stored.select(stored.Binding(layout, raw=filled["sha256"]), self.root)
        self.assertIn("the entry is named 'block/", "\n".join(stored.problems(self.root)))

    def test_lef_staging_checks_the_bank_against_the_stored_selection(self):
        sys.path[:0] = [str(REAL / "flow/shuttle-stream"), str(REAL / "flow/shuttle-stream/selection-carrier")]
        import earlier_selection
        import stage_lefs

        def selection(width_um):
            return write_cell(self.root / "selection.gds", "sw_bank_26", [(0, 0, width_um, 101)])

        layout = "flow/shuttle-stream/populated-selection.gds.gz"
        revision = commit(self.root, layout, selection(187), self.store)
        cite(self.root, "selection", revision.sha256)
        track(self.root, layout, selection(200))  # a stale gzip, with another bank
        kept = earlier_selection.path("layout/selection/banks/sw_bank_26.lef").read_bytes()
        with worker(self.store), mock.patch.object(stored, "ROOT", self.root):
            stage_lefs.check_bank(kept)
            with self.assertRaisesRegex(ValueError, "not the saved block's bank"):
                stage_lefs.check_bank((REAL / "layout/selection/banks/sw_bank_26.lef").read_bytes())
            self.store.objects.clear()
            with self.assertRaisesRegex(stored.StoredError, "did not report ok"):
                stage_lefs.check_bank(kept)
        with worker(self.store, connected=False), mock.patch.object(stored, "ROOT", self.root):
            with self.assertRaises(stored.NoBroker):
                stage_lefs.check_bank(kept)


class Bindings(Fixture):
    """A record is answered by the representation it states, and by that alone."""

    LAYOUT = "layout/block/cryo_char_block.gds.gz"
    DATA = b"block, as drawn"

    def refused(self, *arguments):
        with mock.patch.object(stored, "ROOT", self.root), contextlib.redirect_stderr(io.StringIO()) as said:
            self.assertEqual(stored.main([*map(str, arguments)]), 1)
        return said.getvalue()

    def test_a_stored_entry_is_not_answered_by_a_gzip_of_the_same_bytes(self):
        raw, _ = track(self.root, self.LAYOUT, self.DATA)
        revision = commit(self.root, self.LAYOUT, self.DATA)
        cite_stored(self.root, "block", revision)
        with worker(self.store, connected=False), self.assertRaises(stored.NoBroker):
            stored.named("block", root=self.root)
        # Without its committed manifest the entry names nothing, whatever the gzip holds.
        revision.manifest.unlink()
        with self.assertRaisesRegex(stored.StoredError, f"no revision {raw[:12]}"):
            stored.select(stored.recorded("block", self.root), self.root)

    def test_a_replay_s_raw_file_is_not_answered_by_the_gzip_it_decompresses_from(self):
        layout = stored.RECORDS["power-mesh"][0]
        raw, packed = track(self.root, layout, self.DATA)
        cite(self.root, "power-mesh", raw)
        with self.assertRaisesRegex(stored.StoredError, "no revision"):
            stored.named("power-mesh", root=self.root)
        commit(self.root, layout, self.DATA, self.store)
        with worker(self.store):
            self.assertEqual(sha(stored.named("power-mesh", root=self.root).path.read_bytes()), raw)
            self.assertEqual(self.store.verbs(), ["verify", "get"])
            # The record of the earlier replay still gets the gzip it was given.
            cite(self.root, "power-mesh", packed)
            self.assertEqual(sha(stored.named("power-mesh", root=self.root).path.read_bytes()), packed)
            self.assertEqual(self.store.verbs(), ["verify", "get"])

    def test_a_git_held_bundle_needs_both_of_its_digests(self):
        track(self.root, self.LAYOUT, self.DATA)
        cite(self.root, "block", git_held(self.root, self.LAYOUT))
        out = self.root / "out.gds"
        regenerated = self.root / "regenerated.gds"
        regenerated.write_bytes(self.DATA)
        with mock.patch.object(stored, "ROOT", self.root), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(stored.main(["get", "block", str(out)]), 0)
        self.assertEqual(out.read_bytes(), self.DATA)
        track(self.root, self.LAYOUT, self.DATA, level=1)
        self.assertIn("block: ", self.refused("check").splitlines()[0])
        for command in (("get", "block", out), ("path", "block", "--dir", self.root), ("reproduce", "block", regenerated)):
            with self.subTest(command=command[0]):
                self.assertIn("the record names that file", self.refused(*command))
        self.assertFalse(out.exists())

    def test_replay_outputs_cannot_replace_a_tracked_layout(self):
        for layout in LAYOUTS:
            track(self.root, layout, layout.encode())
        cite(self.root, "block", git_held(self.root, self.LAYOUT))
        alias = self.root / "bundle"
        alias.symlink_to((self.root / self.LAYOUT).parent, target_is_directory=True)
        outputs = [self.root / layout for layout in LAYOUTS] + [alias / Path(self.LAYOUT).name]
        before = tree(self.root)
        for verb in ("get", "preview"):
            for out in outputs:
                with self.subTest(verb=verb, out=out):
                    self.assertIn("tracked layout", self.refused(verb, "block", out))
                    self.assertEqual(tree(self.root), before)

        revision = commit(self.root, self.LAYOUT, self.DATA, self.store)
        cite_stored(self.root, "block", revision)
        before = tree(self.root)
        with worker(self.store), self.assertRaisesRegex(stored.StoredError, "tracked layout"):
            stored.named("block", root=self.root, dest=self.root / self.LAYOUT)
        self.assertEqual(self.store.calls, [])
        self.assertEqual(tree(self.root), before)

    def test_an_entry_that_states_no_one_representation_is_refused(self):
        track(self.root, self.LAYOUT, self.DATA)
        revision = commit(self.root, self.LAYOUT, self.DATA)
        tracked, kept = git_held(self.root, self.LAYOUT), store_held(self.root, revision)
        self.assertEqual(stored.bundle(self.LAYOUT, tracked).digests, {tracked["sha256"], tracked["gzip_sha256"]})
        self.assertEqual(stored.bundle(self.LAYOUT, kept).digests, {kept["sha256"]})
        for case, entry_ in {
            "no entry": None,
            "a null digest": {**kept, "sha256": None},
            "a null gzip digest": {**tracked, "gzip_sha256": None},
            "no gzip digest": {k: v for k, v in tracked.items() if k != "gzip_sha256"},
            "no size": {**tracked, "bytes": None},
            "a raw path and no stored revision": {**tracked, "path": "cryo_char_block.gds"},
            "the gzip and a stored revision": {**tracked, "stored": kept["stored"]},
            "a stored revision and a null gzip digest": {**kept, "gzip_sha256": None},
            "another layout's stored revision": {**kept, "stored": kept["stored"].replace("block/", "block/v1/")},
            "a null stored revision": {**kept, "stored": None},
        }.items():
            with self.subTest(case=case), self.assertRaises(stored.StoredError):
                stored.bundle(self.LAYOUT, entry_)
        for held in (tracked, kept):
            with self.assertRaises(stored.StoredError):
                stored.select(stored.bundle(self.LAYOUT, {**held, "bytes": 1}), self.root)
        for key in ("selection", "power-mesh"):
            cite(self.root, key, None)
            with self.subTest(key=key), self.assertRaisesRegex(stored.StoredError, "not a sha256"):
                stored.recorded(key, self.root)


class Publication(Fixture):
    LAYOUT = "layout/block/v1/cryo_char_block.gds.gz"
    DATA = b"\3" * (stored.LIMIT_BYTES + 1)

    def setUp(self):
        super().setUp()
        self.gds = self.root / "produced.gds"
        self.gds.write_bytes(self.DATA)
        directory = self.root / "layout/block/v1/cryo_char_block.gds.revisions"
        self.manifest = directory / f"{sha(self.DATA)}.artifacts.json"
        self.summary = directory / f"{sha(self.DATA)}.summary.json"

    def deliver(self, command):
        return stored.deliver(self.gds, self.LAYOUT, expected=sha(self.DATA), command=command, checks=["drawn"], root=self.root)

    def test_refused_first_verification_publishes_nothing(self):
        before = tree(self.root)
        self.store.during_put = lambda: setattr(self.store, "refuse", True)
        with worker(self.store), self.assertRaisesRegex(stored.StoredError, "broker_refused"):
            self.deliver("first")
        self.assertEqual(self.store.verbs(), ["put", "verify"])
        self.assertEqual(tree(self.root), before)
        self.assertFalse(self.manifest.parent.exists())

    def test_delivery_uses_the_canonical_path_for_the_reader_and_retry(self):
        layout = stored.RECORDS["selection"][0]
        with worker(self.store):
            held = stored.deliver(self.gds, "./" + layout, expected=sha(self.DATA), command="build", checks=["drawn"], root=self.root)
            cite(self.root, "selection", held["sha256"])
            self.assertEqual(stored.named("selection", root=self.root).raw(), self.DATA)
            retry = stored.deliver(self.gds, layout, expected=sha(self.DATA), command="retry", checks=["drawn"], root=self.root)
        self.assertEqual(held, retry)
        self.assertEqual(self.store.verbs().count("put"), 1)

    def test_delivery_refuses_unknown_or_escaping_destinations_before_writing(self):
        root = checkout(self.root / "checkout")
        elsewhere = self.root / "elsewhere.gds.gz"
        elsewhere.write_bytes(b"keep")
        (root / self.LAYOUT).symlink_to(elsewhere)
        (root / f"{stored.intended(self.LAYOUT)}.revisions").symlink_to(self.root, target_is_directory=True)
        small = self.root / "small.gds"
        small.write_bytes(b"small")
        before = tree(self.root)
        for gds in (small, self.gds):
            for layout in ("../elsewhere.gds.gz", str(elsewhere), "unknown.gds.gz", self.LAYOUT):
                with self.subTest(gds=gds, layout=layout), worker(self.store):
                    with self.assertRaises(stored.StoredError):
                        stored.deliver(gds, layout, expected=sha(gds.read_bytes()), command="build", checks=["drawn"], root=root)
                    self.assertEqual(self.store.calls, [])
                    self.assertEqual(tree(self.root), before)

    def test_an_existing_entry_is_reused_only_whole_and_under_custody(self):
        with worker(self.store):
            first = self.deliver("first")
            written, objects = tree(self.root), dict(self.store.objects)
            self.store.objects.clear()
            with self.assertRaisesRegex(stored.StoredError, "did not report ok"):
                self.deliver("second")
            self.store.objects.update(objects)
            self.assertEqual(self.deliver("second"), first)
        with worker(self.store, connected=False), self.assertRaises(stored.NoBroker):
            self.deliver("second")
        self.assertEqual(tree(self.root), written)
        kept = self.summary.read_text()
        self.summary.unlink()
        with worker(self.store), self.assertRaisesRegex(stored.StoredError, "no readable summary"):
            self.deliver("second")
        self.assertFalse(self.summary.exists())
        self.summary.write_text(kept)
        self.assertEqual(self.store.verbs().count("put"), 1)

    def test_of_two_deliveries_at_once_one_publishes_its_own_pair(self):
        won = {}

        def winner():
            won["held"] = self.deliver("the winner")
            won["tree"] = tree(self.root)

        self.store.during_put = winner
        with worker(self.store):
            with self.assertRaisesRegex(stored.StoredError, "published by another delivery"):
                self.deliver("the loser")
            self.assertEqual(tree(self.root), won["tree"])
            self.assertEqual(json.loads(self.summary.read_text())["command"], "the winner")
            # Run again, the loser names the published revision and rewrites nothing.
            self.assertEqual(self.deliver("the loser"), won["held"])
        self.assertEqual(tree(self.root), won["tree"])

    def test_half_a_pair_is_never_completed_by_another_delivery(self):
        def manifest_alone():
            self.manifest.parent.mkdir(parents=True)
            self.manifest.write_text("another delivery's")

        self.store.during_put = manifest_alone
        with worker(self.store), self.assertRaisesRegex(stored.StoredError, "published by another delivery"):
            self.deliver("the loser")
        self.assertEqual((self.manifest.read_text(), self.summary.exists()), ("another delivery's", False))
        self.manifest.unlink()
        self.summary.write_text("another delivery's")
        self.store.calls.clear()
        with worker(self.store), self.assertRaisesRegex(stored.StoredError, "has no manifest beside it"):
            self.deliver("the loser")
        self.assertEqual((self.summary.read_text(), self.manifest.exists(), self.store.calls), ("another delivery's", False, []))

    def test_a_delivery_that_failed_to_store_or_to_write_can_be_run_again(self):
        before = tree(self.root)
        with worker(self.store):
            self.store.refuse = True
            with self.assertRaisesRegex(stored.StoredError, "exited 1"):
                self.deliver("first try")
            self.store.refuse = False
            write_text = Path.write_text

            def full(path, text, *arguments, **options):
                if path == self.manifest:
                    raise OSError(28, "No space left on device")
                return write_text(path, text, *arguments, **options)

            with mock.patch.object(Path, "write_text", full), self.assertRaisesRegex(OSError, "No space left"):
                self.deliver("second try")
            self.assertEqual(tree(self.root), before)
            self.deliver("third try")
        self.assertEqual(json.loads(self.summary.read_text())["command"], "third try")


class Documented(unittest.TestCase):
    """The replay commands in the READMEs, run with every tool a stub."""

    def run_block(self, readme, marker, failing):
        """The commands the README's shell block holding `marker` reaches when `failing` fails."""
        blocks = [b.partition("```")[0] for b in (REAL / readme).read_text().split("```sh\n")[1:]]
        (block,) = [b for b in blocks if marker in b]
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            log = here / "log"
            stub = f'#!/bin/bash\necho "$(basename "$0") $*" >> "{log}"\n[[ "$(basename "$0") $*" != *"{failing}"* ]]\n'
            for name in ("bin/python", "bin/python3", "bin/klt", "bin/cmp", "bin/cp", "bin/git", "layout/blockcheck/run.sh"):
                (here / name).parent.mkdir(parents=True, exist_ok=True)
                (here / name).write_text(stub)
                (here / name).chmod(0o755)
            environment = {"PATH": f"{here / 'bin'}:/usr/bin:/bin", "REPO": tmp, "PDK_ROOT": tmp}
            script = block.replace("/tmp/", f"{tmp}/")
            done = subprocess.run(["bash", "-c", script], cwd=tmp, env=environment, capture_output=True, text=True)
            return done.returncode, log.read_text().splitlines()

    def test_a_refused_step_stops_every_command_after_it(self):
        block, flow = "layout/block/README.md", "flow/shuttle-stream/README.md"
        for readme, marker, failing, last in (
            (block, "get block layout/_work/block.gds", "layout.stored get", "run.sh submit"),
            (block, "klt lvs lvs.req.json", "layout.stored get", "klt lvs"),
            (flow, "layout.stored path power-selection", "path power-selection", "cmp "),
            (flow, "layout.stored path power-selection", "path power-mesh", "cmp "),
            (flow, "layout.stored path power-selection", "selection_power.py build", "cmp "),
            (flow, "layout.stored reproduce power-mesh", "replay_grid.py", "layout.stored reproduce"),
            (flow, "layout.stored reproduce power-mesh", "selection_power.py mesh", "layout.stored reproduce"),
        ):
            with self.subTest(readme=readme, failing=failing):
                code, reached = self.run_block(readme, marker, "no such command")
                self.assertEqual(code, 0)
                self.assertIn(last, reached[-1])
                code, reached = self.run_block(readme, marker, failing)
                self.assertNotEqual(code, 0)
                self.assertIn(failing, reached[-1])


class Recipes(Fixture):
    """README replays run with the repository's own readers: the boundary step's
    Python and LEF staging are real, and every tool they would hand on to is a stub."""

    BLOCK = "layout/block/cryo_char_block.gds.gz"
    SELECTION = "flow/shuttle-stream/populated-selection.gds.gz"
    STAGED = {
        # recipe: (README, marker, staged directory, last command of a whole run)
        "compact carrier": ("flow/shuttle-stream/README.md", "selection-carrier/preparation.json", "carrier-lefs", "probe_carrier.py"),
        "layer pairs": ("flow/shuttle-stream/README.md", "for pair in", "trial/42-46/lefs", "exit_layers.py record"),
        "ring bench": ("flow/shuttle-stream/isolated-ring/README.md", "/tmp/kelvin.lef /tmp/carrier-lefs", "carrier-lefs", "read_antenna.py"),
    }  # fmt: skip

    def setUp(self):
        super().setUp()
        for path in (REAL / "layout").glob("*.py"):
            shutil.copyfile(path, self.root / "layout" / path.name)
        self.tmp, self.bin, self.log = self.root / "tmp", self.root / "bin", self.root / "log"
        self.tmp.mkdir()
        self.bin.mkdir()
        (self.tmp / "kelvin.lef").write_text("fixture\n")
        cells = self.root / "gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0"
        for path in (cells / "techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef", cells / "lef/gf180mcu_fd_sc_mcu7t5v0.lef"):
            path.parent.mkdir(parents=True)
            path.write_text("fixture\n")
        # Real staging, on this fixture's selection record and capacitor LEF.
        (self.root / "stage.py").write_text(
            "import hashlib, sys\nfrom pathlib import Path\n"
            f"real, root = Path({str(REAL)!r}), Path({str(self.root)!r})\n"
            "sys.path[:0] = [str(real), str(real / 'flow/shuttle-stream/selection-carrier')]\n"
            "import stage_lefs\n"
            "stage_lefs.stored.ROOT = root\n"
            "stage_lefs.MIM = hashlib.sha256(Path(sys.argv[2]).read_bytes()).hexdigest()\n"
            "stage_lefs.main()\n"
        )
        note = f'#!/bin/bash\necho "$(basename "$0") $*" >> "{self.log}"\n'
        python = (
            f'{note}if [[ "$1" == *stage_lefs.py ]]; then exec "{sys.executable}" "{self.root}/stage.py" "${{@:2}}"; fi\n'
            f'if [[ "$1" == - ]]; then exec "{sys.executable}" -; fi\n'
        )
        # The store's `verify` and `get`, on the objects under `objects/`.
        klt = (
            f"#!{sys.executable}\nimport sys\nfrom pathlib import Path\n"
            f"sys.path[:0] = [{str(REAL)!r}, {str(REAL / 'verification')!r}]\n"
            f"if sys.argv[1] != 'artifact':\n    open({str(self.log)!r}, 'a').write(' '.join(['klt', *sys.argv[1:]]) + '\\n')\n    sys.exit()\n"
            "from test_stored_layouts import Store, sha\n"
            "store = Store()\n"
            f"store.objects = {{sha(p.read_bytes()): p.read_bytes() for p in Path({str(self.root / 'objects')!r}).glob('*')}}\n"
            "done = store(['klt', *sys.argv[1:]])\n"
            "print(done.stdout, end='')\nprint(done.stderr, end='', file=sys.stderr)\nsys.exit(done.returncode)\n"
        )
        for name, text in {"python": python, "klt": klt, **dict.fromkeys(("cmp", "cp", "git", "uvx", "openroad", "klayout"), note)}.items():
            (self.bin / name).write_text(text)
            (self.bin / name).chmod(0o755)

    def replay(self, readme, marker, connected=False):
        """The exit status of the README's block holding `marker`, and the commands it reached."""
        blocks = [b.partition("```")[0] for b in (REAL / readme).read_text().split("```sh\n")[1:]]
        (block,) = [b for b in blocks if marker in b]
        self.log.write_text("")
        environment = {k: v for k, v in os.environ.items() if k not in (stored.ENV_BROKER, "CRYO_EARLIER_SELECTION")}
        environment.update(PATH=f"{self.bin}:/usr/bin:/bin", PDK_ROOT=str(self.root))
        if connected:
            environment[stored.ENV_BROKER] = "http://broker.invalid"
        done = subprocess.run(
            ["bash", "-c", block.replace("/tmp/", f"{self.tmp}/")], cwd=self.root, env=environment, capture_output=True, text=True
        )
        return done, self.log.read_text().splitlines()

    def test_the_boundary_extraction_reads_the_block_its_manifest_names(self):
        import klayout.db as db

        def block(shapes):
            return write_cell(self.root / "block.gds", "cryo_char_block", [(10 * i, 0, 10 * i + 5, 5) for i in range(shapes)])

        work = self.root / "layout/_work"
        work.mkdir()
        outputs = [work / "boundary.gds", work / "boundary.spice"]

        def extracted():
            """The top-level shapes of the stream `klt extract` was given."""
            layout = db.Layout()
            layout.read(str(outputs[0]))
            return layout.cell("cryo_char_block").shapes(layout.layer(34, 0)).size()

        def run(connected):
            for path in outputs:
                path.write_text("an earlier run's")
            return self.replay("layout/block/README.md", "boundary.gds", connected)

        track(self.root, self.BLOCK, block(1))
        cite(self.root, "block", git_held(self.root, self.BLOCK))
        done, reached = run(connected=False)
        self.assertEqual((done.returncode, extracted()), (0, 1), done.stderr)
        self.assertIn("klt extract", reached[-1])

        newer = block(2)
        cite_stored(self.root, "block", commit(self.root, self.BLOCK, newer))
        (self.root / "objects").mkdir()
        for gzip_file in ("stale", "absent"):
            if gzip_file == "absent":
                (self.root / self.BLOCK).unlink()
            for connected, why in ((False, "NoBroker"), (True, "did not report ok")):
                with self.subTest(gzip=gzip_file, connected=connected):
                    done, reached = run(connected)
                    self.assertNotEqual(done.returncode, 0)
                    self.assertIn(why, done.stderr)
                    self.assertEqual(reached, ["python -"])
                    self.assertEqual([p.exists() for p in outputs], [False, False])
            with self.subTest(gzip=gzip_file, held=True):
                (self.root / "objects/newer").write_bytes(newer)
                done, reached = run(connected=True)
                self.assertEqual((done.returncode, extracted()), (0, 2), done.stderr)
                self.assertIn("klt extract", reached[-1])
                (self.root / "objects/newer").unlink()

    def test_the_abstracts_staged_are_the_ones_that_were_checked(self):
        sys.path[:0] = [str(REAL / "flow/shuttle-stream"), str(REAL / "flow/shuttle-stream/selection-carrier")]
        import stage_lefs

        selection = write_cell(self.root / "selection.gds", "sw_bank_26", [(0, 0, 187, 101)])
        cite(self.root, "selection", commit(self.root, self.SELECTION, selection, self.store).sha256)
        bank, mim, output = self.root / "sw_bank_26.lef", self.tmp / "kelvin.lef", self.root / "lefs"
        bank.write_text("SIZE 187.0000 BY 101.0000 ;\n")
        checked = {"sw_bank_26.lef": bank.read_bytes(), "mim.lef": mim.read_bytes()}
        check, mkdir = stage_lefs.check_bank, Path.mkdir

        def replace_sources():
            bank.write_text("SIZE 247.0000 BY 101.0000 ;\n")
            mim.write_text("another capacitor\n")

        def checking(lef):
            check(lef)
            replace_sources()

        def making(path, *arguments, **options):
            mkdir(path, *arguments, **options)
            if path == output:
                replace_sources()

        for case, patch in (
            ("once checked", mock.patch.object(stage_lefs, "check_bank", checking)),
            ("once the output exists", mock.patch.object(Path, "mkdir", making)),
        ):
            bank.write_bytes(checked["sw_bank_26.lef"])
            mim.write_bytes(checked["mim.lef"])
            with (
                self.subTest(replaced=case),
                worker(self.store),
                mock.patch.object(stored, "ROOT", self.root),
                mock.patch.object(stage_lefs, "MIM", sha(checked["mim.lef"])),
                mock.patch.object(stage_lefs.earlier_selection, "enabled", lambda: True),
                mock.patch.object(stage_lefs.earlier_selection, "path", lambda name: bank),
                mock.patch.object(sys, "argv", ["stage_lefs.py", str(self.root / "gf180mcuD"), str(mim), str(output)]),
                patch,
            ):
                stage_lefs.main()
                self.assertNotEqual(bank.read_bytes(), checked["sw_bank_26.lef"])
                for name, data in checked.items():
                    self.assertEqual((output / name).read_bytes(), data)

    def test_a_refused_stage_writes_nothing_and_stops_its_replay(self):
        kept = write_cell(self.root / "selection.gds", "sw_bank_26", [(0, 0, 187, 101)])
        for recipe, (readme, marker, staged, last) in self.STAGED.items():
            lefs = self.tmp / staged
            track(self.root, self.SELECTION, kept)
            cite(self.root, "selection", sha(kept))
            with self.subTest(recipe=recipe, staged=True):
                done, reached = self.replay(readme, marker)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn(last, reached[-1])
                self.assertIn("SIZE 187.0000 BY 101.0000", (lefs / "sw_bank_26.lef").read_text())
            other = write_cell(self.root / "selection.gds", "sw_bank_26", [(0, 0, 200, 101)])
            for why, raw in (("NoBroker", kept + b"\0"), ("not the saved block's bank", other)):
                if why == "NoBroker":
                    revision = commit(self.root, self.SELECTION, raw)
                    cite(self.root, "selection", revision.sha256)
                else:
                    track(self.root, self.SELECTION, raw)
                    cite(self.root, "selection", sha(raw))
                for existing in (True, False):
                    with self.subTest(recipe=recipe, why=why, existing=existing):
                        shutil.rmtree(lefs, ignore_errors=True)
                        if existing:
                            lefs.mkdir(parents=True)
                            (lefs / "sw_bank_26.lef").write_text("an earlier run's")
                        done, reached = self.replay(readme, marker)
                        self.assertNotEqual(done.returncode, 0)
                        self.assertIn(why, done.stderr)
                        self.assertIn("stage_lefs.py", reached[-1])
                        found = tree(lefs) if lefs.exists() else None
                        self.assertEqual(found, {"sw_bank_26.lef": sha(b"an earlier run's")} if existing else None)


def rename_spot_inputs(root, rename):
    """Keep both citations of the unfilled GDS together in the fixture's Spot records."""
    for path in (root / "layout/block/records").glob("*/record.json"):
        record = json.loads(path.read_text())
        inputs = record.get("input", {})
        if not inputs.get("unfilled"):
            continue
        digest = inputs["unfilled"]["sha256"]
        renamed = rename(digest)
        if renamed != digest:
            inputs["unfilled"]["sha256"] = renamed
            inputs["fill"]["sha256"]["unfilled"] = renamed
            path.write_text(json.dumps(record))


def git_baseline(source, root):
    """Copy the reader modules and their inputs, starting all six records on
    the historical gzip streams. A stored revision of even the same bytes
    would take precedence for the selection, so never import revision pairs."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
         "README.md", "design", "flow", "layout", "rtl", "signoff", "spec", "verification",
         ":!layout/precheck", ":!layout/diecheck", ":!**/*.gds.revisions/**"],
        cwd=source, check=True, capture_output=True, text=True,
    ).stdout
    for name in filter(None, listed.split("\0")):
        if (source / name).is_file():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, root / name)
    baseline_raw = {}
    for key, (layout, _, _, kind) in stored.RECORDS.items():
        if kind == "file":
            value = stored.sha256_file(root / layout)
        elif kind == "bundle":
            # The copied DEF and SPICE belong to the current delivery. Before
            # resetting its GDS, capture every digest its Spot check can cite.
            value = git_held(root, layout)
            for digest in stored.recorded(key, root).digests:
                baseline_raw[digest] = value["sha256"]
        else:
            value = git_held(root, layout)["sha256"]
        cite(root, key, value)
    rename_spot_inputs(root, lambda digest: baseline_raw.get(digest, digest))


class Isolation(Fixture):
    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        for layout in LAYOUTS:
            data = layout.encode()
            track(self.root, layout, data)
            revision = commit(self.root, layout, data)
            summary = json.loads(revision.summary.read_text())
            summary["command"] = "original build"
            revision.summary.write_text(json.dumps(summary))
            for key, (path, *_) in stored.RECORDS.items():
                if path == layout:
                    cite_stored(self.root, key, revision)
        self.assertEqual(stored.problems(self.root), [])

    def test_the_fixture_leaves_a_stored_checkout_intact_even_for_the_same_digest(self):
        before = tree(self.root)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            git_baseline(self.root, copy)
            for key in stored.RECORDS:
                self.assertIsInstance(stored.select(stored.recorded(key, copy), copy), stored.Held)
            for layout in LAYOUTS:
                commit(copy, layout, layout.encode())
        self.assertEqual(tree(self.root), before)

    def test_the_baseline_keeps_the_spot_record_for_a_stored_block_with_a_changed_def(self):
        layout, manifest, *_ = stored.RECORDS["block-v2"]
        revision = commit(self.root, layout, b"new v2 stream")
        cite_stored(self.root, "block-v2", revision)
        path = self.root / manifest
        bundle = json.loads(path.read_text())
        definition = path.parent / bundle["files"]["def"]["path"]
        definition.write_bytes(b"updated DEF\n")
        bundle["files"]["def"].update(sha256=sha(definition.read_bytes()), bytes=definition.stat().st_size)
        path.write_text(json.dumps(bundle))
        spot = Path("layout/block/records/new-v2/record.json")
        (self.root / spot).parent.mkdir(parents=True)
        inputs = {
            "def": bundle["files"]["def"],
            "unfilled": {"sha256": revision.sha256},
            "fill": {"sha256": {"unfilled": revision.sha256}},
        }
        (self.root / spot).write_text(json.dumps({"status": "pass", "input": inputs}))
        before = tree(self.root)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            git_baseline(self.root, copy)
            raw = stored.named("block-v2", root=copy).sha256
            self.assertNotEqual(raw, revision.sha256)
            copied = json.loads((copy / spot).read_text())["input"]
            self.assertEqual(copied["def"]["sha256"], stored.sha256_file(copy / definition.relative_to(self.root)))
            self.assertEqual(copied["unfilled"]["sha256"], raw)
            self.assertEqual(copied["fill"]["sha256"]["unfilled"], raw)
        self.assertEqual(tree(self.root), before)


class Offline(unittest.TestCase):
    """The repository's own test modules, discovered in a copy of this checkout
    whose records name stored revisions, on a host with no broker."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        git_baseline(REAL, self.root)

    def rewrite(self, name, change):
        path = self.root / name
        path.write_text(change(path.read_text()))

    def discover(self, module, *names):
        environment = {k: v for k, v in os.environ.items() if k != stored.ENV_BROKER}
        command = [sys.executable, "-m", "unittest", "discover", "-s", "verification", "-p", module, "-v"]
        for name in names:
            command += ["-k", name]
        done = subprocess.run(command, cwd=self.root, env=environment, capture_output=True, text=True)
        return done.returncode, done.stderr

    def deliver(self, key, data):
        cite_stored(self.root, key, commit(self.root, stored.RECORDS[key][0], data))

    def test_stored_bundles_skip_their_gds_and_nothing_else(self):
        for key, where, module, names in (
            ("block", "layout/block", "test_block.py", ("CommittedBlockTests", "BlockRecordTests")),
            ("block-v1", "layout/block/v1", "test_block_v1.py", ()),
            ("block-v2", "layout/block/v2", "test_block_v2.py", ()),
        ):
            layout = stored.RECORDS[key][0]
            # Deliver the fixture's raw GDS beside its identical gzip.
            self.deliver(key, gzip.decompress((self.root / layout).read_bytes()))
            self.assertEqual(stored.problems(self.root), [])
            with self.subTest(module=module):
                code, said = self.discover(module, *names)
                self.assertEqual(code, 0, said)
                self.assertRegex(said, r"(?m)manifest_binds\w* .*\(view='the GDS itself'\) \.\.\. skipped")
                self.assertRegex(said, r"(?m)block_check_record_passes_for_the\w* .*\.\.\. ok$")
                # No class or module was skipped whole.
                self.assertNotRegex(said, r"(?m)^(setUpClass|unittest\.loader)")
                changed = f"{where}/cryo_char_block.{'def' if key == 'block' else 'v'}"
                self.rewrite(changed, lambda text: text + "\n")
                code, said = self.discover(module, "manifest_binds")
                self.assertEqual(code, 1, said)
                self.assertRegex(said, r"(?m)^FAIL: test_\w*manifest_binds")

    def test_a_null_digest_in_a_spot_record_is_no_evidence_for_a_stored_bundle(self):
        rename_spot_inputs(self.root, lambda digest: None)
        for key, module in (("block", "test_block.py"), ("block-v1", "test_block_v1.py"), ("block-v2", "test_block_v2.py")):
            self.deliver(key, f"{key}, another stream".encode())
            with self.subTest(module=module):
                code, said = self.discover(module, "block_check_record_passes")
                self.assertEqual(code, 1, said)
                self.assertIn("no passing Spot record for the delivered", said)

    def test_selection_and_power_move_to_the_store_one_at_a_time(self):
        staging = "test_lef_staging_takes_the_bank_the_saved_block_holds"
        width = "test_the_kept_bank_abstract_is_the_width_of_the_saved_bank"
        powered = "test_placement_finds_the_pins_the_kept_interface_builds"
        record = (self.root / "flow/shuttle-stream/populated-selection.json").read_text()
        self.deliver("selection", b"another selection")
        self.assertEqual(stored.problems(self.root), [])
        code, said = self.discover("test_earlier_selection.py", staging, width, "published_die_record")
        self.assertEqual(code, 0, said)
        self.assertRegex(said, r"Ran 3 tests")
        self.assertIn("OK (skipped=2)", said)
        # The bank's recorded width is checked before its bytes are wanted.
        code, said = self.discover("test_selector_escapes.py", "routing_fill_is_what", "no_keepout", "legal_escape")
        self.assertEqual((code, "OK (skipped=2)" in said), (0, True), said)
        # Now the reverse: the selection readback is Git-held again and the power inputs are not.
        self.rewrite("flow/shuttle-stream/populated-selection.json", lambda _: record)
        self.deliver("power-mesh", b"another mesh")
        self.assertEqual(stored.problems(self.root), [])
        code, said = self.discover("test_earlier_selection.py", staging, width, powered)
        self.assertEqual(code, 0, said)
        self.assertIn("OK (skipped=1)", said)
        self.assertRegex(said, rf"(?m){powered} .* skipped")

    def test_power_replay_still_checks_each_git_input_without_a_broker(self):
        self.deliver("power-mesh", b"another mesh")
        module = "test_selection_power.py"
        code, said = self.discover(module)
        self.assertEqual(code, 0, said)
        self.assertIn("OK (skipped=1)", said)
        for name in (
            "flow/readout/cryo_char_ctrl.gds",
            "flow/readout/cryo_char_ctrl.lef",
            "flow/shuttle-stream/selection-power/connections.csv",
        ):
            with self.subTest(name=name):
                path = self.root / name
                saved = path.read_bytes()
                path.write_bytes(saved + b"\n")
                code, said = self.discover(module)
                path.write_bytes(saved)
                self.assertEqual(code, 1, said)
                self.assertIn(sha(saved), said)


class Committed(Fixture):
    def test_offline_check_rejects_an_invalid_artifact_producer(self):
        from klayout_tools.artifact_store import ArtifactError, load_manifest

        revision = commit(self.root, stored.RECORDS["selection"][0], b"selection")
        document = load_manifest(str(revision.manifest))
        document["entries"][0]["producer"] = {}
        revision.manifest.write_text(json.dumps(document))
        with self.assertRaisesRegex(ArtifactError, "producer"):
            load_manifest(str(revision.manifest))
        self.assertIn("producer", "\n".join(stored.problems(self.root)))

    def test_this_checkout_s_revisions_and_records_are_consistent(self):
        from klayout_tools.artifact_store import load_manifest

        self.assertEqual(stored.problems(), [])
        self.assertEqual(len(LAYOUTS), 5)
        for layout in LAYOUTS:
            self.assertTrue((REAL / layout).is_file(), layout)
            for revision in stored.revisions(layout):
                load_manifest(str(revision.manifest))  # CI also checks the pinned client's schema offline.
            # A raw stream restored at its manifest name cannot be added by accident.
            ignored = subprocess.run(["git", "check-ignore", "-q", stored.intended(layout)], cwd=REAL)
            self.assertEqual(ignored.returncode, 0, stored.intended(layout))

    def test_a_bundle_s_pins_were_read_from_the_gds_its_manifest_names(self):
        for key in BUNDLES:
            layout = stored.RECORDS[key][0]
            pins = self.root / bundle_pins(key)
            track(self.root, layout, b"as built")
            for held in ("tracked", "stored"):
                if held == "tracked":
                    cite(self.root, key, git_held(self.root, layout))
                else:
                    cite_stored(self.root, key, commit(self.root, layout, b"as built, and over the limit"))
                mine = [fault for fault in stored.problems(self.root) if fault.startswith(f"{key}:")]
                self.assertEqual(mine, [])
                built = pins.read_text()
                for other in (sha(b"another stream"), None):
                    with self.subTest(key=key, held=held, other=other):
                        pins.write_text(json.dumps({**json.loads(built), "gds_sha256": other}))
                        (fault,) = [fault for fault in stored.problems(self.root) if fault.startswith(f"{key}:")]
                        self.assertIn(f"pins.json was read from GDS {str(other)[:12]}", fault)
                pins.write_text(built)

    def test_the_readme_keeps_the_a5_release_links(self):
        readme = (REAL / "README.md").read_text()
        for link in ("download/A.5/A.5-overview.png", "tag/A.5", "download/A.5/chip_top.gds.gz", "download/A.5/SHA256SUMS"):
            self.assertIn(A5 + link, readme)

    def test_a_delivery_must_publish_state_and_link_its_public_asset(self):
        layout = "layout/block/cryo_char_block.gds.gz"
        revision = commit(self.root, layout, b"block, as stored")
        url = stored.public_url(revision.name, revision.sha256)
        self.assertEqual(
            url,
            "https://github.com/2AMLogic/gf180-cryo-char/releases/download/stored-layouts/"
            f"cryo_char_block-{revision.sha256[:12]}.gds.gz",
        )
        unresolved = len(stored.RECORDS)  # the fixture's records name layouts it does not hold

        def faults():
            found = stored.problems(self.root)
            return found[: len(found) - unresolved]

        self.assertEqual(faults(), [])
        summary = json.loads(revision.summary.read_text())
        readme = (self.root / "README.md").read_text()

        def broken(**changes):
            revision.summary.write_text(json.dumps({**summary, **changes}))
            try:
                return "\n".join(faults())
            finally:
                revision.summary.write_text(json.dumps(summary))

        self.assertIn("uncompressed sha256, not the entry's", broken(public={**summary["public"], "sha256": sha(b"other")}))
        self.assertIn("does not name the public release asset", broken(public={"url": url.replace("stored-layouts", "latest")}))
        self.assertIn("does not name the public release asset", broken(public=None))
        self.assertIn("names no design revision", broken(design_revision="main"))
        self.assertIn("no tool and PDK pins", broken(pins={"klt": "klayout-tools"}))
        self.assertIn("names no producing command", broken(command=" "))
        self.assertIn("lists no checks", broken(checks=[]))
        self.assertIn("the summary's sha256 is", broken(sha256=sha(b"other")))
        (self.root / "README.md").write_text("# fixture\n")
        self.assertIn(f"README.md does not link the public release asset {url}", "\n".join(faults()))
        (self.root / "README.md").write_text(readme)
        revision.summary.unlink()
        self.assertIn("no readable summary beside the manifest", "\n".join(faults()))
        revision.summary.write_text(json.dumps(summary))
        stray = revision.manifest.with_name("cryo_char_block.gds.gz")
        stray.write_bytes(b"a stream beside the manifests")
        self.assertIn("neither a revision's manifest nor its summary", "\n".join(faults()))
        stray.unlink()
        committed = revision.manifest.read_text()
        untyped = json.loads(committed)
        del untyped["entries"][0]["media_type"]
        revision.manifest.write_text(json.dumps(untyped))
        self.assertIn(f"the entry's media_type is None, not {stored.MEDIA_TYPE!r}", "\n".join(faults()))
        revision.manifest.write_text(committed)
        self.assertEqual(faults(), [])
        revision.manifest.rename(revision.manifest.with_name(f"{sha(b'other')}.artifacts.json"))
        self.assertIn("not the digest the file is named by", "\n".join(faults()))


class Preview(Fixture):
    LAYOUT = "flow/shuttle-stream/populated-selection.gds.gz"
    DATA = b"selection, as stored"

    def serve(self, body):
        requested = []

        def urlopen(url, timeout=None):
            requested.append(url)
            if isinstance(body, Exception):
                raise body
            return contextlib.closing(io.BytesIO(body))

        return requested, mock.patch.object(stored.urllib.request, "urlopen", urlopen)

    def test_the_tracked_gzip_is_rendered_while_the_record_names_it(self):
        raw, _ = track(self.root, self.LAYOUT, self.DATA)
        commit(self.root, self.LAYOUT, b"a newer stored revision")
        cite(self.root, "selection", raw)
        requested, served = self.serve(urllib.error.URLError("no network"))
        with served, worker(self.store, connected=False):
            self.assertEqual(stored.preview("selection", self.root / "out.gds", root=self.root), self.LAYOUT)
        self.assertEqual((requested, self.store.calls), ([], []))
        self.assertFalse((self.root / "out.gds").exists())

    def test_a_stored_revision_is_rendered_from_its_public_asset(self):
        revision = commit(self.root, self.LAYOUT, self.DATA)
        cite(self.root, "selection", revision.sha256)
        track(self.root, self.LAYOUT, b"an earlier revision")  # stale, and not rendered
        out = self.root / "flow/shuttle-stream/populated-selection.gds"
        requested, served = self.serve(gzip.compress(self.DATA))
        with served, worker(self.store, connected=False), mock.patch.object(stored, "ROOT", self.root):
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                self.assertEqual(stored.main(["preview", "selection", str(out)]), 0)
        self.assertEqual(printed.getvalue().strip(), str(out))
        self.assertEqual(out.read_bytes(), self.DATA)
        self.assertEqual(requested, [stored.public_url(revision.name, revision.sha256)])
        self.assertEqual(self.store.calls, [])  # a picture's input, never custody

    def test_a_wrong_or_missing_public_asset_fails_before_anything_is_rendered(self):
        revision = commit(self.root, self.LAYOUT, self.DATA)
        cite(self.root, "selection", revision.sha256)
        out = self.root / "out.gds"
        for case, body, message in (
            ("wrong digest", gzip.compress(b"selection, as swapped"), "nothing is rendered"),
            ("truncated", gzip.compress(self.DATA)[:-4], "cannot be downloaded as a gzip stream"),
            ("not published", urllib.error.HTTPError("url", 404, "Not Found", None, None), "cannot be downloaded"),
        ):
            _, served = self.serve(body)
            out.write_bytes(b"rendered by an earlier run")
            with self.subTest(case=case), served, worker(self.store, connected=False):
                with self.assertRaisesRegex(stored.StoredError, message):
                    stored.preview("selection", out, root=self.root)
                with mock.patch.object(stored, "ROOT", self.root), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(stored.main(["preview", "selection", str(out)]), 1)
                self.assertFalse(out.exists())
        # A summary stating another digest for its asset is refused before any download.
        summary = json.loads(revision.summary.read_text())
        summary["public"]["sha256"] = sha(b"selection, as swapped")
        revision.summary.write_text(json.dumps(summary))
        requested, served = self.serve(gzip.compress(self.DATA))
        with served, self.assertRaisesRegex(stored.StoredError, "uncompressed sha256, not the entry's"):
            stored.preview("selection", out, root=self.root)
        self.assertEqual(requested, [])

    def test_the_workflow_resolves_its_input_before_it_renders(self):
        workflow = yaml.safe_load((REAL / ".github/workflows/layout-preview.yml").read_text())
        paths = workflow[True]["push"]["paths"]  # YAML reads the key `on` as a boolean
        for watched in (
            self.LAYOUT,
            "flow/shuttle-stream/populated-selection.json",
            "flow/shuttle-stream/populated-selection.gds.revisions/**",
        ):
            self.assertIn(watched, paths)
        self.assertEqual(stored.RECORDS["selection"][:2], (self.LAYOUT, "flow/shuttle-stream/populated-selection.json"))
        steps = workflow["jobs"]["publish"]["steps"]
        (resolve,) = [i for i, step in enumerate(steps) if step.get("id") == "selection"]
        (render,) = [i for i, step in enumerate(steps) if "klayout-tools@" in step.get("uses", "")]
        self.assertLess(resolve, render)
        # A failed resolution must fail the step: the assignment carries the exit status.
        self.assertIn(
            'layout="$(python3 -m layout.stored preview selection flow/shuttle-stream/populated-selection.gds)"\n',
            steps[resolve]["run"],
        )
        self.assertEqual(steps[render]["with"]["layout"], "${{ steps.selection.outputs.layout }}")
        self.assertEqual(steps[render]["with"]["publish-release-tag"], "layout-latest")


if __name__ == "__main__":
    unittest.main()
