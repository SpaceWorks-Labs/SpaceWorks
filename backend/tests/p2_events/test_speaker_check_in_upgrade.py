"""B03 r2 F1 (decision 2254): the 0110 upgrade step for speakers assigned before 1.0.0. PostgreSQL."""
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection
from django.utils import timezone

from apps.events import event_authority
from apps.events.event_permissions import CHECK_IN
from apps.events.models import Event, EventGrantEntitlement, EventStaffGrant
from apps.events.speaker_identity import assign_speaker, remove_speaker
from tests.p2_events.helpers import event, make_member, make_staff, space

pytestmark = pytest.mark.django_db
STEP = import_module("apps.events.migrations.0110_speaker_check_in_upgrade").give_speakers_their_source


def test_only_a_live_event_and_an_unrevoked_grant_are_repaired_once():
    home = space("spk-upgrade")
    staff = make_staff(home)
    seeded = {}
    for name in ("live", "copied", "ended", "revoked"):
        row, member = event(home, title=name), make_member(home, f"spk-up-{name}")
        speaker = assign_speaker(row, actor=staff, user=member, grant_check_in=True)
        EventGrantEntitlement.objects.filter(speaker=speaker).delete()  # as the old speaker path left it
        seeded[name] = (row, member, speaker)
    now = timezone.now()
    ended = seeded["ended"][0]
    Event.objects.filter(pk=ended.pk).update(starts_at=now - timedelta(hours=3), ends_at=now - timedelta(hours=1))
    EventStaffGrant.objects.filter(event=seeded["revoked"][0]).update(revoked_at=now)
    copied, copied_member, _ = seeded["copied"]
    grant = EventStaffGrant.objects.get(event=copied, user=copied_member)
    EventStaffGrant.objects.filter(pk=grant.pk).update(role_label="speaker")
    EventGrantEntitlement.objects.create(grant=grant, event=copied, makerspace=home, source_kind="manual",
                                         permissions=[CHECK_IN], created_by=staff)

    STEP(apps, SimpleNamespace(connection=connection))
    total = EventGrantEntitlement.objects.count()
    STEP(apps, SimpleNamespace(connection=connection))

    assert EventGrantEntitlement.objects.count() == total
    for name, allowed in (("live", True), ("copied", True), ("ended", False), ("revoked", False)):
        row, member, _ = seeded[name]
        row.refresh_from_db()
        assert event_authority.can(member, row, CHECK_IN) is allowed, name
    remove_speaker(seeded["copied"][2], actor=staff)
    assert not event_authority.can(copied_member, copied, CHECK_IN)
