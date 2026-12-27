"""line-install-02-r5: work-path.py, merge-continuity.py and their callers.

Tests that need O_NOFOLLOW, dir_fd, FIFOs and symlinks are skipped off Linux and run on Linux CI.
"""
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "scripts/installer"
POSIX = hasattr(os, "O_NOFOLLOW") and os.name == "posix"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_").removesuffix(".py"), INSTALLER / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def continuity_keys():
    spec = importlib.util.spec_from_file_location("continuity_contract", ROOT / "backend/cloud_contracts/continuity.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CONTINUITY_KEYS


class Workspace(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.ops = self.root / "ops"
        self.work = self.ops / "work"
        self.work.mkdir(parents=True)
        self.outside = self.root / "outside"
        (self.outside / "bundle").mkdir(parents=True)
        (self.outside / "archive.tar").write_bytes(b"OUTSIDE-ARCHIVE")
        (self.outside / "bundle/f").write_bytes(b"OUTSIDE-BUNDLE")

    def work_path(self, *args, timeout=10):
        return subprocess.run([sys.executable, "-I", str(INSTALLER / "work-path.py"), str(self.ops), *args],
                              capture_output=True, timeout=timeout)

    def assert_outside_intact(self):
        self.assertEqual((self.outside / "archive.tar").read_bytes(), b"OUTSIDE-ARCHIVE")
        self.assertEqual((self.outside / "bundle/f").read_bytes(), b"OUTSIDE-BUNDLE")


class WorkPathNames(unittest.TestCase):
    def test_only_plain_names_are_walked(self):
        module = load("work-path.py")
        for rel in ("", ".", "..", "a/../b", "/abs", "a//b", ".hidden", "a/", "a/./b", "a\nb"):
            with self.subTest(rel=rel), self.assertRaises(ValueError):
                module.parts(rel)
        self.assertEqual(module.parts("restore-x/bundle/database.dump"), ["restore-x", "bundle", "database.dump"])


@unittest.skipUnless(POSIX, "Linux CI: O_NOFOLLOW, dir_fd and symlinks")
class WorkPathWalk(Workspace):
    def test_read_streams_a_regular_file(self):
        (self.work / "restore-x").mkdir()
        (self.work / "restore-x/pre-restore.dump").write_bytes(b"DUMP" * 1000)
        result = self.work_path("read", "restore-x/pre-restore.dump")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"DUMP" * 1000)

    def test_read_refuses_a_symlink_at_each_component(self):
        (self.work / "restore-x").mkdir()
        (self.work / "restore-x/pre-restore.dump").symlink_to(self.outside / "archive.tar")
        (self.work / "restore-y").symlink_to(self.outside)
        (self.work / "restore-z").mkdir()
        (self.work / "restore-z/bundle").symlink_to(self.outside / "bundle")
        for rel in ("restore-x/pre-restore.dump", "restore-y/archive.tar", "restore-z/bundle/f"):
            with self.subTest(rel=rel):
                result = self.work_path("read", rel)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b"")

    def test_read_refuses_the_work_directory_itself_as_a_symlink(self):
        self.work.rmdir()
        self.work.symlink_to(self.outside)
        result = self.work_path("read", "archive.tar")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")

    def test_read_of_a_fifo_returns_at_once(self):
        (self.work / "restore-x").mkdir()
        os.mkfifo(self.work / "restore-x/pre-restore.dump")
        result = self.work_path("read", "restore-x/pre-restore.dump", timeout=5)
        self.assertEqual(result.returncode, 1)

    def test_removal_through_a_swapped_workspace_leaves_outside_files(self):
        (self.work / "restore-x").symlink_to(self.outside)
        for args in (("remove", "restore-x/archive.tar"), ("remove-tree", "restore-x/bundle")):
            with self.subTest(args=args):
                result = self.work_path(*args)
                self.assertEqual(result.returncode, 1, result.stderr)
        self.assert_outside_intact()
        self.assertTrue((self.work / "restore-x").is_symlink())

    def test_removal_in_a_real_workspace_removes_exactly_the_named_entries(self):
        work = self.work / "restore-x"
        (work / "bundle/sub").mkdir(parents=True)
        (work / "archive.tar").write_bytes(b"plain")
        (work / "swap-journal.jsonl").write_bytes(b"keep")
        (work / "bundle/manifest.json").write_bytes(b"m")
        (work / "bundle/sub/g").write_bytes(b"g")
        (work / "bundle/sub/dirlink").symlink_to(self.outside / "bundle")
        (work / "bundle/filelink").symlink_to(self.outside / "archive.tar")
        (work / "identity").symlink_to(self.outside / "archive.tar")
        self.assertEqual(self.work_path("remove", "restore-x/archive.tar", "restore-x/identity",
                                        "restore-x/missing").returncode, 0)
        self.assertEqual(self.work_path("remove-tree", "restore-x/bundle").returncode, 0)
        self.assertEqual(self.work_path("remove-tree", "restore-x/bundle").returncode, 0)  # missing is fine
        self.assertEqual(sorted(p.name for p in work.iterdir()), ["swap-journal.jsonl"])
        self.assert_outside_intact()
        # A directory is never removed by plain remove.
        (work / "dir").mkdir()
        self.assertEqual(self.work_path("remove", "restore-x/dir").returncode, 1)
        self.assertTrue((work / "dir").is_dir())

    def test_tree_removal_opens_only_directories_and_never_follows(self):
        # r6 F2: os.fwalk opened each subdirectory without O_NOFOLLOW/O_DIRECTORY, so a swapped-in
        # link to a device node was opened (driver side effects) before being rejected.
        module = load("work-path.py")
        bundle = self.work / "restore-x/bundle"
        (bundle / "a/b").mkdir(parents=True)
        (bundle / "a/b/f").write_bytes(b"f")
        (bundle / "dirlink").symlink_to(self.outside / "bundle")
        (bundle / "a/filelink").symlink_to(self.outside / "archive.tar")
        real_open, flags = os.open, []

        def recording_open(path, mode, *args, **kwargs):
            flags.append(mode)
            return real_open(path, mode, *args, **kwargs)

        with patch.object(module.os, "open", recording_open):
            module.remove(str(self.ops), "restore-x/bundle", tree=True)
        self.assertEqual(len(flags), 6)  # walk: ops, work, restore-x; tree: bundle, a, b
        for mode in flags:
            self.assertEqual(mode & os.O_NOFOLLOW, os.O_NOFOLLOW)
            self.assertEqual(mode & os.O_DIRECTORY, os.O_DIRECTORY)
        self.assertFalse(bundle.exists())
        self.assertTrue((self.work / "restore-x").is_dir())
        self.assert_outside_intact()

    def test_tree_removal_refuses_a_subdirectory_swapped_for_a_link(self):
        # r6 F2: the swap lands between the parent listing's stat and the child's open.
        module = load("work-path.py")
        bundle = self.work / "restore-x/bundle"
        (bundle / "sub").mkdir(parents=True)
        real_stat = os.stat

        def swapping_stat(path, *args, **kwargs):
            info = real_stat(path, *args, **kwargs)
            if path == "sub" and (bundle / "sub").is_dir():
                (bundle / "sub").rmdir()
                (bundle / "sub").symlink_to(self.outside / "bundle")
            return info

        with patch.object(module.os, "stat", swapping_stat), self.assertRaises(OSError):
            module.remove(str(self.ops), "restore-x/bundle", tree=True)
        self.assertTrue((bundle / "sub").is_symlink())
        self.assert_outside_intact()


@unittest.skipUnless(POSIX, "Linux CI: O_NOFOLLOW, dir_fd and symlinks")
class RecordSnapshotWalk(Workspace):
    def run_snapshot(self, action, target):
        module = load("record-snapshot.py")
        real_fstat = os.fstat

        def root_owned(descriptor):
            info = list(real_fstat(descriptor))
            info[4] = 0  # stand in for the root container's ownership
            return os.stat_result(info)

        with patch.object(sys, "argv", ["record-snapshot.py", action, str(self.ops), target]), \
                patch.object(module.os, "geteuid", return_value=0), patch.object(module.os, "fstat", root_owned):
            module.main()

    def test_snapshot_round_trip_by_work_name(self):
        (self.ops / "compose-topology.json").write_bytes(b'{"a": 1}\n')
        (self.work / "import-abc").mkdir()
        self.run_snapshot("snapshot", "import-abc")
        record = self.work / "import-abc/records.json"
        self.assertEqual(stat.S_IMODE(record.stat().st_mode), 0o600)
        (self.ops / "compose-topology.json").write_bytes(b"changed")
        self.run_snapshot("restore", "import-abc")
        self.assertEqual((self.ops / "compose-topology.json").read_bytes(), b'{"a": 1}\n')

    def test_snapshot_refuses_a_work_name_swapped_for_a_symlink(self):
        (self.ops / "compose-topology.json").write_bytes(b"{}")
        (self.work / "import-abc").symlink_to("..")
        with self.assertRaises(OSError):
            self.run_snapshot("snapshot", "import-abc")
        self.assertFalse((self.ops / "records.json").exists())

    def test_restore_refuses_a_snapshot_that_is_a_symlink(self):
        (self.ops / "compose-topology.json").write_bytes(b"current")
        target = self.root / "root-private.json"
        target.write_text(json.dumps({"compose-topology.json": {}}))
        target.chmod(0o600)
        (self.work / "import-abc").mkdir()
        (self.work / "import-abc/records.json").symlink_to(target)
        with self.assertRaises(OSError):
            self.run_snapshot("restore", "import-abc")
        self.assertEqual((self.ops / "compose-topology.json").read_bytes(), b"current")

    def test_restore_of_a_fifo_snapshot_does_not_block(self):
        (self.work / "import-abc").mkdir()
        os.mkfifo(self.work / "import-abc/records.json")
        with self.assertRaises(ValueError):
            self.run_snapshot("restore", "import-abc")


@unittest.skipUnless(POSIX, "Linux CI: O_NOFOLLOW, dir_fd and symlinks")
class CallersUseTheWalk(Workspace):
    def capacity(self, plain):
        module = load("capacity.py")
        argv = ["capacity.py", "--phase", "restore", "--root", str(self.root), "--work", str(self.work),
                "--docker-root", str(self.root), "--docker-free", str(1 << 50), "--temp", str(self.root),
                "--plain", str(plain)]
        metrics = io.StringIO(json.dumps({"database_bytes": 0, "object_bytes": 0}))
        with patch.object(sys, "argv", argv), patch.object(sys, "stdin", metrics), \
                patch.object(module, "admit", autospec=True) as admit:
            module.main()
        return admit

    def test_capacity_reads_the_plaintext_only_through_the_walk(self):
        (self.work / "restore-x").mkdir()
        with tarfile.open(self.work / "restore-x/archive.tar", "w") as archive:
            member = tarfile.TarInfo("database.dump")
            member.size = 3
            archive.addfile(member, io.BytesIO(b"abc"))
        admit = self.capacity(self.work / "restore-x/archive.tar")
        admit.assert_called_once()
        # extracted = 3 bytes + 4096 overhead: the tar, the bundle and root's own checked dump.
        self.assertEqual(admit.call_args.args[0][-1][1], (3 + 4096) * 3)
        (self.work / "restore-y").symlink_to(self.outside)
        with tarfile.open(self.outside / "archive.tar", "w"):
            pass
        with self.assertRaises(OSError):
            self.capacity(self.work / "restore-y/archive.tar")
        with self.assertRaises(ValueError):
            self.capacity(self.root / "elsewhere/archive.tar")

    def test_a_verified_copy_keeps_only_the_expected_bytes(self):
        import hashlib
        (self.work / "restore-x").mkdir()
        (self.work / "restore-x/database.dump").write_bytes(b"GOOD DUMP")
        digest = hashlib.sha256(b"GOOD DUMP").hexdigest()
        target = self.root / "private.dump"
        good = self.work_path("copy", "restore-x/database.dump", str(target), digest, "9")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual((target.read_bytes(), stat.S_IMODE(target.stat().st_mode)), (b"GOOD DUMP", 0o600))
        target.unlink()
        for bytes_now, size in ((b"EVIL DUMP", "9"), (b"GOOD DUMP and more", "9"), (b"GOOD", "9"), (b"GOOD DUMP", "8")):
            with self.subTest(bytes_now=bytes_now, size=size):
                (self.work / "restore-x/database.dump").write_bytes(bytes_now)
                self.assertNotEqual(self.work_path("copy", "restore-x/database.dump", str(target), digest, size).returncode, 0)
                self.assertFalse(target.exists())
        target.symlink_to(self.outside / "planted")
        (self.work / "restore-x/database.dump").write_bytes(b"GOOD DUMP")
        self.assertNotEqual(self.work_path("copy", "restore-x/database.dump", str(target), digest, "9").returncode, 0)
        self.assertFalse((self.outside / "planted").exists())

    def test_root_reads_and_writes_the_install_directory_without_following_links(self):
        tool = [sys.executable, "-I", str(INSTALLER / "root-files.py")]
        install = self.root / "install"
        install.mkdir()

        def call(root, *args, data=b""):
            return subprocess.run([*tool, str(root), *args], input=data, capture_output=True, timeout=10)

        self.assertEqual(call(install, "create", ".env", data=b"A=1\n").returncode, 0)
        self.assertEqual(stat.S_IMODE((install / ".env").stat().st_mode), 0o600)
        self.assertNotEqual(call(install, "create", ".env", data=b"B=1\n").returncode, 0)
        self.assertEqual(call(install, "read", ".env").stdout, b"A=1\n")
        victim = self.outside / "victim"
        victim.write_bytes(b"host file")
        (install / ".env").unlink()
        (install / ".env").symlink_to(victim)
        self.assertNotEqual(call(install, "read", ".env").returncode, 0)
        self.assertEqual(call(install, "replace", ".env", data=b"C=1\n").returncode, 0)
        self.assertEqual((victim.read_bytes(), (install / ".env").read_bytes()), (b"host file", b"C=1\n"))
        self.assertFalse((install / ".env").is_symlink())
        os.link(install / ".env", self.root / "second-name")
        self.assertNotEqual(call(install, "read", ".env").returncode, 0)
        for name in ("../escape", "a/b", "", ".."):
            self.assertNotEqual(call(install, "create", name, data=b"x").returncode, 0)
        (self.root / "linked").symlink_to(install)
        self.assertNotEqual(call(self.root / "linked", "create", "new", data=b"x").returncode, 0)
        self.assertEqual(sorted(entry.name for entry in install.iterdir()), [".env"])

    def test_import_journal_begin_refuses_a_swapped_snapshot(self):
        journal = load("import-journal.py")
        backup = ".env.pre-restore-20260101T000000Z-1"
        (self.root / backup).write_bytes(b"SECRET_KEY='x'\n")
        (self.work / "import-abc").mkdir()
        (self.work / "import-abc/records.json").symlink_to(self.outside / "archive.tar")
        argv = ["journal", "begin", str(self.root), str(self.ops), str(self.work / "import-abc"), backup,
                "sha256:" + "a" * 64]
        with patch.object(sys, "argv", argv), self.assertRaises(OSError):
            journal.main()
        self.assertFalse((self.root / ".spaceworks-import-pending.json").exists())
        argv[4] = str(self.root / "elsewhere/import-abc")
        with patch.object(sys, "argv", argv), self.assertRaises(ValueError):
            journal.main()


class MergeContinuity(unittest.TestCase):
    def setUp(self):
        self.module = load("merge-continuity.py")
        self.values = {name: f"v-{name.lower()}" for name in self.module.CONTINUITY_KEYS}

    def test_pinned_names_match_the_backend_contract(self):
        self.assertEqual(self.module.CONTINUITY_KEYS, continuity_keys())

    def test_names_are_an_exact_allowlist(self):
        for payload in ({**self.values, "MAKERSPACE_BACKEND_IMAGE": "evil/image"},
                        {**self.values, "SPACEWORKS_OPS_HOST_DIR": "/etc"},
                        {name: value for name, value in self.values.items() if name != "SECRET_KEY"},
                        [], "SECRET_KEY=x"):
            with self.subTest(payload=str(payload)[:60]), self.assertRaises(ValueError):
                self.module.validated(payload)
        self.assertEqual(self.module.validated(dict(self.values)), self.values)

    def test_values_cannot_inject_lines_or_controls(self):
        # r6 F1: a backslash (Compose keeps "\\" doubled; an older parser runs a trailing "\" into the
        # next line) and every code point str.splitlines() breaks on are refused, besides controls.
        for value in ("a\nMAKERSPACE_IMAGE_TAG=evil", "a\rb", "a\x00b", "a\tb", "a\x1bb", "a\x7fb", 7, None,
                      "x" * 32769, "x\\", "c\\d", "\\", "a\u2028b", "a\u2029b", "a\x85b", "a\x0bb", "a\x0cb",
                      "a\x1cb", "a\x1db", "a\x1eb", "a\u00a0b", "\ufeffa", "a\ud800b"):
            with self.subTest(value=repr(value)[:30]), self.assertRaises(ValueError):
                self.module.validated({**self.values, "SECRET_KEY": value})
        # Dotenv-quoted, never shell-sourced: ordinary punctuation stays legitimate.
        self.module.validated({**self.values, "SECRET_KEY": "a$b'c\"e(f)g;h`i #j"})

    def test_the_two_value_breakout_is_refused(self):
        # r6 F1: "x\" would end the first value on an older parser at the next line's quote, leaving
        # an unquoted MAKERSPACE_BACKEND_IMAGE= as the last assignment.
        with self.assertRaises(ValueError):
            self.module.validated({**self.values, "ACCOUNT_PII_MASTER_KEY_PREVIOUS": "x\\",
                                   "PII_MASTER_KEY_PREVIOUS": "MAKERSPACE_BACKEND_IMAGE=attacker/img #"})

    def test_repeated_json_names_are_refused(self):
        with self.assertRaises(ValueError):
            json.loads('{"SECRET_KEY": "a", "SECRET_KEY": "b"}', object_pairs_hook=self.module.unique_object)

    def test_merge_changes_only_continuity_lines(self):
        text = "# keep\r\nMAKERSPACE_IMAGE_TAG='1.0.0'\nSECRET_KEY='old'\nOTHER=x\n"
        values = {**self.values, "SECRET_KEY": "n'e w"}
        lines = self.module.merge(text, values).split("\n")
        self.assertEqual(lines[:4], ["# keep\r", "MAKERSPACE_IMAGE_TAG='1.0.0'", "SECRET_KEY='n\\'e w'", "OTHER=x"])
        appended = [line.split("=", 1)[0] for line in lines[4:] if line]
        self.assertEqual(appended, sorted(set(values) - {"SECRET_KEY"}))
        self.assertEqual(lines[-1], "")
        # Every continuity line is one quoted token: no backslash except the one escaping each "'".
        tricky = {name: f"'{name}$x\"#'" for name in self.module.CONTINUITY_KEYS}
        merged = self.module.merge(text, self.module.validated(tricky)).split("\n")
        shape = re.compile(r"^[A-Z_]+='(?:[^'\\]|\\')*'$")
        continuity = [line for line in merged if line.split("=", 1)[0] in tricky]
        self.assertEqual(len(continuity), len(tricky))
        for line in continuity:
            self.assertRegex(line, shape)

    def test_a_repeated_continuity_key_in_the_target_is_refused(self):
        with self.assertRaises(ValueError):
            self.module.merge("SECRET_KEY=a\nSECRET_KEY=b\n", self.values)

    @unittest.skipUnless(POSIX, "Linux CI: O_NOFOLLOW output")
    def test_cli_writes_a_private_new_file_and_refuses_bad_payloads(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = root / ".env"
        env.write_bytes(b"DEBUG=0\nSECRET_KEY='old'\n")
        payload = root / "payload.json"

        def run(values, output):
            payload.write_text(json.dumps(values))
            return subprocess.run([sys.executable, "-I", str(INSTALLER / "merge-continuity.py"), str(env),
                                   str(payload), str(output)], capture_output=True, timeout=10)

        bad = run({**self.values, "MAKERSPACE_BACKEND_IMAGE": "evil"}, root / "bad.env")
        self.assertEqual(bad.returncode, 1)
        self.assertFalse((root / "bad.env").exists())
        newline = run({**self.values, "CRON_SECRET": "a\nDEBUG=1"}, root / "newline.env")
        self.assertEqual(newline.returncode, 1)
        self.assertFalse((root / "newline.env").exists())
        good = run(self.values, root / "good.env")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(stat.S_IMODE((root / "good.env").stat().st_mode), 0o600)
        self.assertTrue((root / "good.env").read_text().startswith("DEBUG=0\nSECRET_KEY='v-secret_key'\n"))
        self.assertEqual(env.read_bytes(), b"DEBUG=0\nSECRET_KEY='old'\n")
        (root / "taken.env").symlink_to(root / "elsewhere")
        self.assertEqual(run(self.values, root / "taken.env").returncode, 1)
        self.assertFalse((root / "elsewhere").exists())


class Toolchain(unittest.TestCase):
    def test_new_helpers_ship_through_the_protected_recovery_toolchain(self):
        sources = {name: (ROOT / name).read_text(encoding="utf-8") for name in (
            "scripts/installer/recovery-toolchain.py", "scripts/install-host-bundle.sh",
            "scripts/installer/restore-owner.sh", "scripts/import-backup.sh",
            "backend/apps/backup/privileged_script_inventory.py")}
        for helper in ("work-path.py", "merge-continuity.py", "env-file.sh", "retention-run.sh", "restore-private.sh",
                       "verify-archive-dump.py", "root-files.py"):
            with self.subTest(helper=helper):
                self.assertIn(f'"{helper}"', sources["scripts/installer/recovery-toolchain.py"])
                self.assertIn(f"scripts/installer/{helper}", sources["scripts/install-host-bundle.sh"])
                self.assertIn(f"'installer/{helper}'", sources["backend/apps/backup/privileged_script_inventory.py"])
        self.assertIn("installer/work-path.py", sources["scripts/installer/restore-owner.sh"])
        self.assertIn("installer/merge-continuity.py", sources["scripts/import-backup.sh"])
