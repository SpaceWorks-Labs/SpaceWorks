"""Regression coverage for outside-service probes and rollback record storage."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "scripts/installer"


@unittest.skipUnless(INSTALLER.is_dir(), "requires repository installer scripts")
class InstallerRecordTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def load(self, name):
        path = self.root / name
        shutil.copyfile(INSTALLER / name, path)
        spec = importlib.util.spec_from_file_location(path.stem, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_probe_classifies_only_local_names_and_private_ip_literals(self):
        probe = self.load("probe-external.py")
        for host in ("localhost", "::1", "db", "redis", "127.2.3.4", "10.255.255.255", "192.168.1.1", "172.31.0.0"):
            with self.subTest(host=host):
                self.assertTrue(probe.is_private(host))
        for host in ("10.example.test", "127.0.0.1.example.test", "192.168.1.256", "10.0.0.01",
                     "172.15.0.0", "172.32.0.0", "169.254.1.1"):
            with self.subTest(host=host):
                self.assertFalse(probe.is_private(host))

    def test_smtp_probe_refuses_before_connecting_if_public_credentials_lack_tls(self):
        probe = self.load("probe-external.py")
        env = {"SW_PROBE_SMTP_HOST": "smtp.example.test", "SW_PROBE_SMTP_PORT": "587",
               "SW_PROBE_SMTP_PASSWORD": "fixture-password", "SW_PROBE_SMTP_TLS": "0"}
        with patch.dict(os.environ, env, clear=True), patch.object(probe.smtplib, "SMTP") as smtp:
            with self.assertRaisesRegex(probe.Fail, "^A mail server on another network must use STARTTLS"):
                probe.check_email()
            smtp.assert_not_called()

    @unittest.skipUnless(os.name == "posix", "requires POSIX ownership, file modes and directory fsync")
    def test_topology_restore_retries_with_a_stale_staging_file(self):
        snapshots = self.load("record-snapshot.py")
        ops = self.root / "ops"
        ops.mkdir()
        snapshot = self.root / "snapshot.json"
        topology = ops / "compose-topology.json"
        topology.write_bytes(b'{"fixture": 1}\n')
        topology.chmod(0o640)
        with patch.object(sys, "argv", ["record-snapshot.py", "snapshot", str(ops), str(snapshot)]):
            with patch.object(snapshots.os, "geteuid", return_value=0):
                snapshots.main()
        topology.write_bytes(b"old")
        stale = topology.with_suffix(".restore-new")
        stale.touch()
        original_fstat, recorded = os.fstat, snapshot.stat().st_ino

        def match_snapshot_owner(descriptor):
            info = original_fstat(descriptor)
            if info.st_ino == recorded:
                attrs = list(info)
                attrs[4] = 0
                return os.stat_result(attrs)
            return info

        with patch.object(sys, "argv", ["record-snapshot.py", "restore", str(ops), str(snapshot)]):
            with patch.object(snapshots.os, "geteuid", return_value=0), patch.object(snapshots.os, "fstat", match_snapshot_owner):
                snapshots.main()
        self.assertEqual(topology.read_bytes(), b'{"fixture": 1}\n')
        self.assertEqual(stat.S_IMODE(topology.stat().st_mode), 0o640)
        self.assertEqual(sorted(p.name for p in ops.iterdir()), ["compose-topology.json", "compose-topology.restore-new"])

    @unittest.skipUnless(os.name == "posix" and os.geteuid() == 0, "requires root on Linux")
    def test_topology_restore_accepts_only_the_recorded_bytes(self):
        import contextlib
        import io
        snapshots = self.load("record-snapshot.py")
        ops = self.root / "ops"
        ops.mkdir()
        topology = ops / "compose-topology.json"

        def call(*args):
            output = io.StringIO()
            with patch.object(sys, "argv", ["record-snapshot.py", *map(str, args)]), contextlib.redirect_stdout(output):
                snapshots.main()
            return output.getvalue().strip()

        topology.write_bytes(b"older")
        call("snapshot", ops, self.root / "older.json")
        topology.write_bytes(b"current")
        digest = call("snapshot", ops, self.root / "records.json")
        os.replace(self.root / "older.json", self.root / "records.json")  # the replay
        with self.assertRaises(ValueError):
            call("restore", ops, self.root / "records.json", digest)
        self.assertEqual(topology.read_bytes(), b"current")
        (self.root / "records.json").unlink()
        self.assertEqual(call("snapshot", ops, self.root / "records.json"), digest)
        topology.write_bytes(b"changed")
        call("restore", ops, self.root / "records.json", digest)
        self.assertEqual(topology.read_bytes(), b"current")

    @unittest.skipUnless(os.name == "posix", "requires POSIX ownership, file modes and directory fsync")
    def test_rollback_metadata_is_group_readable_without_leaking_backup_secrets(self):
        shutil.copyfile(INSTALLER / "retention-receipts.py", self.root / "retention-receipts.py")
        records = self.load("update-rollback-record.py")
        install = self.root / "install"
        install.mkdir()
        group = install.stat().st_gid
        if os.geteuid() == 0:
            group = 12345
            os.chown(install, 12345, group)

        backups = install / "backups"
        backups.mkdir(mode=0o700)
        backup = "pre-h1-20261214T010203Z-12.dump"
        host = "host-config-20261214T010203Z-12"
        prior, target = "1.0.0-main.1.aaaaaaaaaaaa", "1.0.0-main.2.bbbbbbbbbbbb"
        repository = "SpaceWorks-Labs/SpaceWorks"
        (backups / host).mkdir(mode=0o700)
        entries = {
            backup: "dump-fixture-secret",
            backup + ".state.json": '{"schema": 2}',
            f"{host}/.env": "SMTP_PASSWORD=environment-fixture-secret",
            f"{host}/VERSION": "1.0.0\n",
            f"{host}/docker-compose.prod.yml": "services: {}\n",
            f"{host}/files": "present .env\n",
        }
        for name, contents in entries.items():
            path = backups / name
            path.write_text(contents, encoding="utf-8")
            path.chmod(0o600)
        records.main("prepare", str(install), repository, prior, target, "fixture|42", backup, host)
        records.main("abort", str(install), repository)

        journal = install / ".spaceworks-rollback.json"
        log = install / "deployment.log"
        for path in (journal, log):
            with self.subTest(path=path.name):
                info = path.stat()
                self.assertEqual(info.st_uid, os.geteuid())
                self.assertEqual(info.st_gid, group)
                self.assertEqual(stat.S_IMODE(info.st_mode), 0o640)
                content = path.read_text(encoding="utf-8")
                self.assertNotIn("environment-fixture-secret", content)
                self.assertNotIn("dump-fixture-secret", content)
                self.assertIn(backup, content)
        self.assertEqual(json.loads(journal.read_text(encoding="utf-8"))["phase"], "prepared")
        self.assertIn(f"rollback_aborted {target} -> {prior} backups/{backup}", log.read_text(encoding="utf-8"))
