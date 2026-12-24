"""backend-B21 r3 F1: the row says who its text was written for, not only who may be reached."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.conf import settings

from apps.integrations.notification_sources import SOURCES
from apps.integrations.notification_written_for import (
    MIXED_FEATURES, STAFF_TEXT, own_inbox_text, written_for,
)

GRANT = re.compile(r'^GRANT_SOURCE\s*=\s*"([^"]+)"', re.MULTILINE)


def test_every_grant_source_is_staff_text():
    found = {kind for path in (Path(settings.BASE_DIR) / "apps").rglob("*.py")
             for kind in GRANT.findall(path.read_text(encoding="utf-8"))}
    assert {"events.grant_staff", "bookings.grant_alert"} <= found
    assert {(kind, "member") for kind in found} <= STAFF_TEXT
    assert {kind for kind, _audience in STAFF_TEXT} <= set(SOURCES)


@pytest.mark.parametrize(("audience", "kind", "expected"), [
    ("member", "events.grant_staff", "staff"), ("member", "membership.lifecycle", "recipient"),
    ("requester", "bookings.lifecycle", "recipient"), ("staff", "bookings.lifecycle", "staff"),
    ("requester", "maintenance.work_order", "staff")])
def test_the_stored_answer_follows_the_text(audience, kind, expected):
    assert written_for(audience, kind) == expected


def test_an_older_inbox_row_is_copied_only_without_doubt():
    row = lambda **values: SimpleNamespace(**{"written_for": "", "audience": "member", "feature": "members", **values})  # noqa: E731
    assert own_inbox_text(row()) and own_inbox_text(row(feature="events", written_for="recipient"))
    assert not any(own_inbox_text(row(feature=feature)) for feature in MIXED_FEATURES)
    assert not own_inbox_text(row(audience="staff")) and not own_inbox_text(row(written_for="staff"))


@pytest.mark.django_db
def test_a_grant_holders_envelope_and_inbox_row_are_stored_as_staff_text():
    from apps.accounts.models import User
    from apps.integrations.notification_outbox import emit
    from apps.makerspaces.models import Makerspace
    from apps.notifications.inbox import write_envelope_inbox
    space = Makerspace.objects.create(name="Grants", slug="written-for-grants")
    user = User.objects.create_user(username="written-for-door")
    for kind, expected in (("events.grant_staff", "staff"), ("events.crew", "recipient")):
        envelope = emit(makerspace=space, recipient=user, feature="events", stream="events", event="published",
                        audience="member", dedup_key=f"written-for:{kind}", source_kind=kind,
                        rendered={"subject": "Bea signed up", "text": "Bea signed up"})
        assert envelope.audience == "member" and envelope.written_for == expected
        assert write_envelope_inbox(envelope, {"subject": "s", "text": "t"}).written_for == expected
