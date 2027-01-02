"""EVT-GAP-D: the member speaker-claim route on a dead invitation (the closed state of `member-event-speaker-claim`).

Live proof: `test_speakers.py::test_api_routes_list_search_assign_invite_remove_and_claim`. An expired, a removed and an
already-claimed invitation answer the SAME 404 `not_found` as a token that never existed, and write nothing.
"""
from datetime import timedelta
from urllib.parse import unquote

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import EventSpeaker
from apps.events.speaker_identity import invite_speaker, remove_speaker
from tests.p2_events.helpers import account, client_for, event, make_staff, space

pytestmark = pytest.mark.django_db
URL = "/api/v1/member/event-speaker-claims/"


def _token(url):
    return unquote(url.split("#token=", 1)[1])


def _claim(user, token):
    return client_for(user).post(URL, {"token": token}, format="json")


def test_expired_removed_claimed_and_unknown_tokens_all_answer_the_same_404_and_write_nothing():
    home = space("evtgd-spk")
    staff = make_staff(home)
    expired, expired_url = invite_speaker(event(home), actor=staff, name="Late")
    EventSpeaker.objects.filter(pk=expired.pk).update(claim_expires_at=timezone.now() - timedelta(minutes=1))
    gone, gone_url = invite_speaker(event(home, title="Other"), actor=staff, name="Gone")
    remove_speaker(gone, actor=staff)
    used, used_url = invite_speaker(event(home, title="Third"), actor=staff, name="Used")
    first = _claim(account("evtgd-spk-first"), _token(used_url))
    assert (first.status_code, first.data["event"]["id"]) == (200, used.event_id)
    audits = AuditLog.objects.count()
    answers = [_claim(account(f"evtgd-spk-late-{i}"), token) for i, token in enumerate(
        (_token(expired_url), _token(gone_url), _token(used_url), "not-a-real-token"))]
    assert {(r.status_code, r.data["code"]) for r in answers} == {(404, "not_found")}
    assert len({str(r.data) for r in answers}) == 1
    assert AuditLog.objects.count() == audits
