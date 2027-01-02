from unittest.mock import Mock

import pytest

from apps.audit import tasks_verification
from apps.audit.models_verification_runs import AuditVerificationRun
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor, make_space


@pytest.mark.django_db(transaction=True)
def test_keyword_audit_run_is_refused_before_worker_writes(monkeypatch):
    space = make_space("gate-audit-keyword")
    actor = make_actor()
    run = AuditVerificationRun.objects.create(
        makerspace=space, requested_by=actor, snapshot_max_id=0, filter_fingerprint="a" * 64,
    )
    gate = close_gate(space, actor)
    execute = Mock(return_value=None)
    monkeypatch.setattr(tasks_verification, "execute_attempt", execute)

    with pytest.raises(SourceMigrationGateClosed) as refused:
        tasks_verification.run_audit_verification.apply(kwargs={"run_id": run.pk}, throw=True)

    assert refused.value.code == "tenant_migration_quiesced"
    assert refused.value.source_state == gate.state
    execute.assert_not_called()
