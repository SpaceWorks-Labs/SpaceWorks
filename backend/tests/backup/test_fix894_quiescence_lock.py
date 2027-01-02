"""FIX-894 (D03 round 8): the backup quiescence switch reads the recovery singleton FOR UPDATE."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.backup.archive_builder import BackupBuildError, _set_backup_quiescence
from apps.backup.models import DeploymentRecoveryState

pytestmark = pytest.mark.django_db


def test_quiescence_is_set_once_and_refused_when_not_normal():
    _set_backup_quiescence(True)
    assert DeploymentRecoveryState.load().mode == DeploymentRecoveryState.Mode.QUIESCED
    with pytest.raises(BackupBuildError):
        _set_backup_quiescence(True)
    _set_backup_quiescence(False)
    assert DeploymentRecoveryState.load().mode == DeploymentRecoveryState.Mode.NORMAL


def test_the_mode_read_takes_a_row_lock():
    with CaptureQueriesContext(connection) as queries:
        _set_backup_quiescence(True)
    assert any("FOR UPDATE" in q["sql"] and "backup_deploymentrecoverystate" in q["sql"] for q in queries.captured_queries)
