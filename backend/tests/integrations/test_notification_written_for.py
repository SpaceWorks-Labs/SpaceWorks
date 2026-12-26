"""backend-B21 r3 F1: the row says who its text was written for, not only who may be reached."""
from types import SimpleNamespace

import pytest

from apps.integrations.notification_sources import SOURCES
from apps.integrations.notification_written_for import (
    MIXED_FEATURES, OWN_TEXT, STAFF_ONLY, STAFF_TEXT, own_inbox_text, written_for,
)
from tests.integrations.notice_kinds import sent_kinds


def test_every_kind_any_code_sends_says_who_its_text_is_for():
    sent, staff_text = sent_kinds(), {kind for kind, _audience in STAFF_TEXT}
    own = {kind for kind, reaches_the_person in sent if reaches_the_person}
    # The reader finds kinds under any constant name, through a wrapper, and as plain text in the call.
    assert {"events.grant_staff", "operations.attention", "events.approval_digest", "events.reminder"} <= own
    assert not own - OWN_TEXT - staff_text
    assert not (set(SOURCES) | {kind for kind, _own in sent}) - OWN_TEXT - staff_text - STAFF_ONLY
    assert not STAFF_ONLY & (OWN_TEXT | staff_text | own)
    assert (OWN_TEXT | STAFF_ONLY | staff_text) - {"notification.digest"} <= set(SOURCES)


@pytest.mark.parametrize(("audience", "kind", "expected"), [
    ("member", "events.grant_staff", "staff"), ("member", "membership.lifecycle", "recipient"),
    ("requester", "bookings.lifecycle", "recipient"), ("staff", "bookings.lifecycle", "staff"),
    ("requester", "maintenance.work_order", "staff"),
    ("member", "new.kind", "staff"), ("requester", "new.kind", "staff"), ("member", "notification.digest", "staff")])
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
                        source_id=str(space.pk),
                        rendered={"subject": "Bea signed up", "text": "Bea signed up"})
        assert envelope.audience == "member" and envelope.written_for == expected
        assert write_envelope_inbox(envelope, {"subject": "s", "text": "t"}).written_for == expected
