"""backend-B24-r5 F2: evidence/0010 goes back with an unusable photo in the table, and forward again."""
from importlib import import_module

import pytest
from django.db import IntegrityError, connection, migrations, transaction
from django.db.migrations.executor import MigrationExecutor

from apps.evidence.models import EvidenceObjectRetentionState as State

OLD, NEW = [("evidence", "0009_receipt_evidence_type")], [("evidence", "0010_unusable_evidence_state")]


def test_going_back_changes_the_rows_before_the_older_check_returns():
    step = import_module("apps.evidence.migrations.0010_unusable_evidence_state")
    last = step.Migration.operations[-1]
    assert isinstance(last, migrations.RunPython)
    assert last.reversible and last.reverse_code is step.back_to_unfinished


@pytest.mark.django_db(transaction=True)
def test_back_and_forward_keep_the_row_and_its_reason():
    from tests.evidence.test_object_retention import make_manager, make_photo, make_space
    space = make_space("b24-r5-migration")
    photo = make_photo(space, make_manager("b24-r5-manager", space), key="evidence/b24/r5")
    State.objects.create(evidence=photo, status="unusable", last_error="invalid_image")
    leaves = [node for node in MigrationExecutor(connection).loader.graph.leaf_nodes() if node[0] == "evidence"]
    row = State.objects.filter(evidence_id=photo.pk).values_list("status", "last_error")
    try:
        MigrationExecutor(connection).migrate(OLD)
        assert row.get() == ("expiring", "invalid_image")
        with pytest.raises(IntegrityError), transaction.atomic():
            State.objects.filter(evidence_id=photo.pk).update(status="unusable")
    finally:
        MigrationExecutor(connection).migrate(NEW)
        MigrationExecutor(connection).migrate(leaves)
    assert row.get() == ("expiring", "invalid_image")
    State.objects.filter(evidence_id=photo.pk).update(status="unusable")
    with pytest.raises(IntegrityError), transaction.atomic():
        State.objects.filter(evidence_id=photo.pk).update(status="expired")
