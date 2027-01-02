"""backend-B17 r2 F5: accounts erased before card erasure existed are cleaned by an upgrade step."""
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.card_designs import erasure
from apps.id_programmes.models import IdProgrammeCard
from tests.card_designs.flow_cd_world import rich_world

pytestmark = pytest.mark.django_db


def test_the_upgrade_step_erases_once_and_reports_counts_only(monkeypatch):
    w = rich_world("b17-backfill")
    monkeypatch.setattr(erasure, "delete", lambda _key: None)
    IdProgrammeCard.objects.filter(pk=w.pc.pk).update(user=w.mem)
    now = timezone.now()
    User.objects.filter(pk=w.mem.pk).update(deletion_requested_at=now, account_purged_at=now, is_active=False)

    first, second = StringIO(), StringIO()
    call_command("erase_purged_card_details", stdout=first)
    erased = AuditLog.objects.filter(action="card.holder_erased", meta__card_id=w.pc.pk,
                                     meta__holder_kind="programme_card")
    assert IdProgrammeCard.objects.get(pk=w.pc.pk).name == "" and erased.count() == 1
    total = AuditLog.objects.filter(action="card.holder_erased").count()
    call_command("erase_purged_card_details", stdout=second)

    assert AuditLog.objects.filter(action="card.holder_erased").count() == total
    assert "cards=0" in second.getvalue() and w.mem.username not in first.getvalue()
