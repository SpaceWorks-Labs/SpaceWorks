"""The rollback rehearsal looks for the backup that the updater writes for a 0.9.3 server.

0.9.3 already has this host layout, so ``transition_pre_h1`` returns early and ``create_update_backup``
makes the copy: ``pre-update-*.sql.gz`` for the bundled database, never ``pre-h1-*.dump``.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_the_rehearsal_expects_the_updaters_own_backup_name():
    assert 'backup_name="pre-update-$(date -u +%Y%m%dT%H%M%SZ)-$$.sql.gz"' in read("scripts/installer/update-backup.sh")
    rehearsal = read("scripts/ci/install-rehearsal-rollback.sh")
    assert "pre-h1" not in rehearsal
    assert "-name 'pre-update-*.sql.gz'" in rehearsal
    assert re.search(r"backups/pre-update-\.\*\\\.sql\\\.gz\$", rehearsal)
