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
LAYOUTS = sorted({layout for layout, _, _ in stored.RECORDS.values()})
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

        data = Path(arguments[0]).read_bytes()
        self.objects[sha(data)] = data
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


def checkout(tmp):
    """This repository's records and pins, and none of its layouts."""
    root = Path(tmp)
    for name in ("layout/toolchain.json", "signoff/klt-pin.txt", *{record for _, record, _ in stored.RECORDS.values()}):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REAL / name, root / name)
    (root / "README.md").write_text("# fixture\n")
    return root


def cite(root, key, digest):
    """Make `key`'s record name `digest`."""
    _, record, field = stored.RECORDS[key]
    document = json.loads((root / record).read_text())
    *parents, leaf = field.split(".")
    node = document
    for part in parents:
        node = node[part]
    node[leaf] = digest
    (root / record).write_text(json.dumps(document, indent=2) + "\n")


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
            held = stored.deliver(self.produce(data), self.LAYOUT, command="build", checks=["drawn"], root=self.root)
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
            cite(self.root, "block-v2", held["sha256"])
            self.assertEqual(stored.named("block-v2", root=self.root).path, tracked)
            self.assertEqual(self.store.calls, [])

    def test_one_byte_over_is_stored_whole_however_small_its_gzip(self):
        data = b"\0" * (stored.LIMIT_BYTES + 1)
        self.assertLess(len(gzip.compress(data)), stored.LIMIT_BYTES)
        track(self.root, self.LAYOUT, b"the revision delivered before the rule")
        gds = self.produce(data)
        before = tree(self.root)
        with worker(self.store):
            held = stored.deliver(gds, self.LAYOUT, command="python3 build.py --x", checks=["drawn"], root=self.root)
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
        (put,) = self.store.calls
        self.assertEqual(put[2:4], ["put", str(gds.resolve())])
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
                    stored.deliver(gds, self.LAYOUT, command="build", checks=["drawn"], root=self.root)
                self.assertEqual(tree(self.root), before)

    def test_a_revision_is_written_once_and_the_next_one_adds_a_pair(self):
        first, second = b"\1" * (stored.LIMIT_BYTES + 1), b"\2" * (stored.LIMIT_BYTES + 2)
        with worker(self.store):
            one = stored.deliver(self.produce(first), self.LAYOUT, command="build", checks=["drawn"], root=self.root)
            written = tree(self.root)
            again = stored.deliver(self.produce(first), self.LAYOUT, command="rebuild", checks=["other"], root=self.root)
            self.assertEqual((again, tree(self.root), self.store.verbs()), (one, written, ["put"]))
            two = stored.deliver(self.produce(second), self.LAYOUT, command="build", checks=["drawn"], root=self.root)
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

        def install(data):
            manifest = {"files": {}, "sources": {}}
            for key, name in names.items():
                (out / name).write_bytes(data if key == "gds" else key.encode())
                manifest["files"][key] = {"name": name, "sha256": sha((out / name).read_bytes()), "bytes": (out / name).stat().st_size}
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
            self.assertEqual(self.store.verbs(), ["put", "verify", "get"])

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
                stored.deliver(gds, self.LAYOUT, command="build", checks=["drawn"], root=self.root)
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
                self.assertIn('"gds": gds_entry,', source)
                self.assertNotIn('"cryo_char_block.gds.gz"', source.replace(f'"layout/block/{version}/cryo_char_block.gds.gz"', ""))


class Custody(Fixture):
    LAYOUT = "flow/shuttle-stream/selection-power/core-mesh.gds.gz"
    DATA = b"core mesh, as stored"

    def setUp(self):
        super().setUp()
        self.revision = commit(self.root, self.LAYOUT, self.DATA, self.store)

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
            with self.subTest(case=case), worker(store):
                with self.assertRaises(stored.StoredError) as refused:
                    stored.custody(self.revision)
                self.assertNotIsInstance(refused.exception, stored.NoBroker)
                with self.assertRaises(stored.StoredError):
                    stored.resolve(self.LAYOUT, self.revision.sha256, root=self.root, dest=self.root / "fetched.gds")
                self.assertFalse((self.root / "fetched.gds").exists())
                self.assertNotIn("get", store.verbs())

    def test_without_a_broker_nothing_else_stands_in_for_it(self):
        # A well-formed manifest, a complete summary, the very bytes restored at
        # the intended path (what `verify --local` would hash), a stream that
        # regenerates to the digest and the public asset are all present.
        local = self.root / self.revision.name
        local.write_bytes(self.DATA)
        with worker(self.store, connected=False):
            self.assertEqual(stored.problems(self.root)[: -len(stored.RECORDS)], [])
            self.assertEqual(stored.reproduces(self.LAYOUT, self.revision.sha256, local, self.root), self.revision.sha256)
            with self.assertRaises(stored.NoBroker):
                stored.custody(self.revision)
            with self.assertRaises(stored.NoBroker):
                stored.resolve(self.LAYOUT, self.revision.sha256, root=self.root)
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
        self.assertFalse((self.root / self.LAYOUT).exists())
        with worker(self.store, connected=False):
            self.assertEqual(stored.reproduces(self.LAYOUT, revision.sha256, self.candidate(self.DATA), self.root), revision.sha256)
            changed = bytearray(self.DATA)
            changed[7] ^= 1
            with self.assertRaisesRegex(stored.StoredError, f"not the {revision.sha256[:12]} recorded"):
                stored.reproduces(self.LAYOUT, revision.sha256, self.candidate(bytes(changed)), self.root)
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
            # Either digest of the committed file names it, and a regenerated
            # stream is compared with its decompressed bytes.
            for digest in (raw, packed):
                self.assertEqual(stored.select(self.LAYOUT, digest, self.root).path, self.root / self.LAYOUT)
                self.assertEqual(stored.reproduces(self.LAYOUT, digest, self.candidate(self.DATA), self.root), raw)
                with self.assertRaises(stored.StoredError):
                    stored.reproduces(self.LAYOUT, digest, self.candidate(self.DATA + b"\0"), self.root)
            # The same stream compressed otherwise is not the file a record
            # bound by its gzip digest, and other bytes are not the raw digest's.
            track(self.root, self.LAYOUT, self.DATA, level=1)
            self.assertEqual(stored.select(self.LAYOUT, raw, self.root).sha256, raw)
            with self.assertRaisesRegex(stored.StoredError, f"no revision {packed[:12]}: the tracked file holds {raw[:12]}"):
                stored.select(self.LAYOUT, packed, self.root)
            track(self.root, self.LAYOUT, self.DATA + b"\0")
            for digest in (raw, packed):
                with self.assertRaisesRegex(stored.StoredError, "the tracked file holds"):
                    stored.select(self.LAYOUT, digest, self.root)
            cite(self.root, "power-mesh", packed)
            self.assertIn("power-mesh: ", "\n".join(stored.problems(self.root)))
            with self.assertRaises(stored.StoredError):
                stored.named("power-mesh", root=self.root)
        self.assertEqual(self.store.calls, [])


class Readers(Fixture):
    def test_each_record_reads_its_stored_revision_with_the_old_gzip_absent_or_stale(self):
        for key, (layout, _, _) in stored.RECORDS.items():
            for stale in (False, True):
                with self.subTest(key=key, stale=stale):
                    root = checkout(tempfile.mkdtemp(dir=self.root))
                    store = Store()
                    data = f"{key}, as stored".encode()
                    revision = commit(root, layout, data, store)
                    cite(root, key, revision.sha256)
                    if stale:
                        track(root, layout, b"an earlier revision")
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
                with mock.patch.object(stored, "ROOT", self.root), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(stored.main(["get", "selection", str(self.root / "selection.gds")]), 1)
                self.assertFalse((self.root / "selection.gds").exists())

    def test_a_record_keeps_its_revision_beside_a_newer_stored_one(self):
        layout = "layout/block/v2/cryo_char_block.gds.gz"
        raw, packed = track(self.root, layout, b"block v2 as delivered")
        newer = commit(self.root, layout, b"block v2, the next revision", self.store)
        cite(self.root, "block-v2", raw)
        with worker(self.store, connected=False):
            held = stored.named("block-v2", root=self.root)
            self.assertEqual((held.path, held.sha256, held.revision), (self.root / layout, raw, None))
            self.assertEqual(stored.resolve(layout, packed, root=self.root).path, self.root / layout)
        self.assertEqual(self.store.calls, [])
        dest = self.root / "fetched.gds"
        with worker(self.store):
            self.assertEqual(stored.resolve(layout, newer.sha256, root=self.root).raw(), b"block v2, the next revision")
            # A second fetch to the same file replaces what the first left there.
            for _ in range(2):
                self.assertEqual(stored.resolve(layout, newer.sha256, root=self.root, dest=dest).path, dest)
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
            stored.select(layout, filled["sha256"], REAL)
        directory = self.root / "layout/block/v2/cryo_char_block.gds.revisions"
        directory.mkdir(parents=True)
        (directory / f"{filled['sha256']}.artifacts.json").write_text(
            json.dumps({"schema_version": 1, "entries": [{**filled, "media_type": stored.MEDIA_TYPE}]})
        )
        with self.assertRaisesRegex(stored.StoredError, "the entry is named 'block/"):
            stored.select(layout, filled["sha256"], self.root)
        self.assertIn("the entry is named 'block/", "\n".join(stored.problems(self.root)))

    def test_lef_staging_checks_the_bank_against_the_stored_selection(self):
        import klayout.db as db

        from layout.gds import write_gds

        sys.path[:0] = [str(REAL / "flow/shuttle-stream"), str(REAL / "flow/shuttle-stream/selection-carrier")]
        import earlier_selection
        import stage_lefs

        def selection(width_um):
            layout = db.Layout()
            layout.dbu = 0.001
            top = layout.create_cell("selection_top")
            bank = layout.create_cell("sw_bank_26")
            bank.shapes(layout.layer(36, 0)).insert(db.Box(0, 0, width_um * 1000, 101000))
            top.insert(db.CellInstArray(bank.cell_index(), db.Trans()))
            return write_gds(layout, self.root / "selection.gds").read_bytes()

        layout = "flow/shuttle-stream/populated-selection.gds.gz"
        revision = commit(self.root, layout, selection(187), self.store)
        cite(self.root, "selection", revision.sha256)
        track(self.root, layout, selection(200))  # a stale gzip, with another bank
        kept = earlier_selection.path("layout/selection/banks/sw_bank_26.lef")
        with worker(self.store), mock.patch.object(stored, "ROOT", self.root):
            stage_lefs.check_bank(kept)
            with self.assertRaisesRegex(ValueError, "not the saved block's bank"):
                stage_lefs.check_bank(REAL / "layout/selection/banks/sw_bank_26.lef")
            self.store.objects.clear()
            with self.assertRaisesRegex(stored.StoredError, "did not report ok"):
                stage_lefs.check_bank(kept)
        with worker(self.store, connected=False), mock.patch.object(stored, "ROOT", self.root):
            with self.assertRaises(stored.NoBroker):
                stage_lefs.check_bank(kept)


class Committed(Fixture):
    def test_this_checkout_s_revisions_and_records_are_consistent(self):
        self.assertEqual(stored.problems(), [])
        self.assertEqual(len(LAYOUTS), 5)
        for layout in LAYOUTS:
            self.assertTrue((REAL / layout).is_file(), layout)
            # A raw stream restored at its manifest name cannot be added by accident.
            ignored = subprocess.run(["git", "check-ignore", "-q", stored.intended(layout)], cwd=REAL)
            self.assertEqual(ignored.returncode, 0, stored.intended(layout))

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
