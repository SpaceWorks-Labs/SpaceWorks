"""FIX-923: apply_chunk bounds how long its transaction may sit idle (a hung storage call) under the batch lock."""
from unittest.mock import create_autospec
from pkgutil import resolve_name
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.card_designs import photo_batch_apply
from apps.card_designs.models_cutout import CardPhotoBatch
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db


def test_chunk_sets_a_transaction_local_idle_timeout(monkeypatch):
    space = card_space("fix923-idle")
    batch = CardPhotoBatch.objects.create(makerspace=space, kind="member_card", state=CardPhotoBatch.State.APPLYING,
                                          expires_at=timezone.now() + timedelta(days=1))
    seen = []

    def body(batch, prepared):
        with connection.cursor() as cursor:
            cursor.execute("SHOW idle_in_transaction_session_timeout")
            seen.append(cursor.fetchone()[0])
        return False

    monkeypatch.setattr(photo_batch_apply, "_apply_locked", body)
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.assert_write_allowed", create_autospec(resolve_name("apps.tenant_migration.gate_runtime.assert_write_allowed"), return_value=None))
    assert photo_batch_apply.apply_chunk(batch.pk) is False
    assert seen == ["2min"]
