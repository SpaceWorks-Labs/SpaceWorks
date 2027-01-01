"""Decision 2458: a person's own payout and payee data opens in a browser session and on their own device in the native
app; a personal access token, an OAuth app connection and an API client are refused before anything is looked up."""
from uuid import uuid4

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.apiclients.models import ApiClient
from apps.data_export.subject_views import SubjectExportDownloadView
from apps.event_reimbursements.views_member import ReimbursementView
from apps.events.judging.views_prize import MemberPrizeClaim, MyPrizes
from apps.notifications.models_inbox import NotificationInboxRow
from apps.notifications.serializers_inbox import InboxSerializer
from apps.payments.event_payouts.views_member import MemberPayoutDetailView
from tests.api_r2.test_person_credentials import _bearer, _create
from tests.events.checkin_helpers import make_member
from tests.hardware_requests import test_phase2_person_credential_boundary as credentials
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = pytest.mark.django_db(transaction=True)
SCOPES = ["account:read", "account:write"]
REFUSED = (403, "full_session_required")
MISSING = 987654321


def world(slug):
    space = live_space(slug, MODULE_KEYS)
    return space, make_member(space, username=f"{slug}-member")


def token_client(kind, person, space, monkeypatch):
    if kind == "pat":
        made = _create(person, scopes=SCOPES)
        assert made.status_code == 201, made.content
        return _bearer(made.json()["token"])
    monkeypatch.setattr(credentials, "SCOPES", SCOPES)
    return _bearer(credentials.delegated_credential("oauth", person, space))


def pair(response):
    return response.status_code, response.data.get("code")


def own_money_requests(space_id, number):
    """Every member address that answers with the caller's own payout or payee data."""
    space, event = f"/api/v1/member/makerspaces/{space_id}/", f"/api/v1/member/makerspaces/{space_id}/events/{number}/"
    return (("get", space + "prizes/"), ("post", event + f"prize-awards/{number}/split/"),
            ("post", event + f"prize-shares/{number}/confirm/"), ("post", event + f"prize-shares/{number}/decline/"),
            ("post", event + f"prize-awards/{number}/claim/"), ("post", event + f"prize-awards/{number}/claim/remove/"),
            ("get", event + "reimbursement/"), ("get", "/api/v1/member/event-payouts/"),
            ("get", f"/api/v1/member/event-payouts/{uuid4()}/"),
            ("post", space + f"account/exports/{uuid4()}/download"))


@pytest.mark.parametrize("native", [False, True])
def test_the_browser_and_the_own_device_read_their_prizes(native):
    space, person = world("own-payout-session")
    answer = member_client(person, native).get(f"/api/v1/member/makerspaces/{space.pk}/prizes/")
    assert (answer.status_code, answer.data["results"]) == (200, [])


@pytest.mark.parametrize("native", [False, True])
def test_the_session_question_does_not_stop_a_person_at_the_other_addresses(native):
    space, person = world("own-payout-person")
    client = member_client(person, native)
    for method, url in own_money_requests(space.pk, MISSING):
        if native and "/event-payouts/" in url:
            continue  # decision 1461: event payouts need a browser session, also for their owner
        answer = getattr(client, method)(url, {}, format="json")
        assert pair(answer) != REFUSED, (url, answer.data)


@pytest.mark.parametrize("kind", ["pat", "oauth"])
def test_a_token_is_refused_before_anything_is_looked_up(kind, monkeypatch):
    space, person = world(f"own-payout-{kind}")
    client = token_client(kind, person, space, monkeypatch)
    for space_id in (space.pk, MISSING):
        for method, url in own_money_requests(space_id, MISSING):
            answer = getattr(client, method)(url, {}, format="json")
            if space_id == MISSING and url.endswith("/download"):
                # Every write to a space that does not exist ends at the write admission, before any page, for anyone.
                assert pair(answer) == (404, "not_found")
                assert getattr(member_client(person, False), method)(url, {}, format="json").status_code == 404
                continue
            assert pair(answer) == REFUSED, (url, answer.data)


@pytest.mark.parametrize("view,method,kwargs", [
    (MyPrizes, "get", {"makerspace_id": MISSING}),
    (MemberPrizeClaim, "post", {"makerspace_id": MISSING, "pk": MISSING, "award_id": MISSING}),
    (ReimbursementView, "get", {"makerspace_id": MISSING, "pk": MISSING}),
    (MemberPayoutDetailView, "get", {"obligation_id": uuid4()}),
    (SubjectExportDownloadView, "post", {"makerspace_id": MISSING, "job_id": uuid4()}),
])
def test_an_api_client_is_refused_before_anything_is_looked_up(view, method, kwargs):
    _space, person = world("own-payout-client")
    request = getattr(APIRequestFactory(), method)("/", {}, format="json")
    request.api_client = ApiClient(client_id="own-payout", label="Own payout")
    force_authenticate(request, user=person)
    assert pair(view.as_view()(request, **kwargs)) == REFUSED


def test_a_token_sees_a_payout_notice_without_its_text(monkeypatch):
    space, person = world("own-payout-inbox")
    for event in ("prize_payout_recorded", "prize_split_changed", "reimbursement.award_issued", "event_cancelled"):
        NotificationInboxRow.objects.create(
            makerspace=space, user=person, event_key=uuid4(), feature="events", event=event, audience="member",
            title="A notice", summary="INR 4500.00")
    url = f"/api/v1/notifications/inbox/{space.pk}"

    def texts(client):
        answer = client.get(url)
        assert answer.status_code == 200, answer.data
        return {row["event"]: row["summary"] for row in answer.data["results"]}
    assert set(texts(member_client(person, False)).values()) == {"INR 4500.00"}
    assert set(texts(member_client(person, True)).values()) == {"INR 4500.00"}
    for kind in ("pat", "oauth"):
        client = token_client(kind, person, space, monkeypatch)
        assert texts(client) == {"prize_payout_recorded": "", "prize_split_changed": "",
                                 "reimbursement.award_issued": "", "event_cancelled": "INR 4500.00"}
    row = NotificationInboxRow.objects.get(makerspace=space, event="prize_payout_recorded")
    read = token_client("pat", person, space, monkeypatch).post(f"{url}/{row.pk}/read")
    assert (read.status_code, read.data["summary"]) == (200, "")
    assert InboxSerializer(row).data["summary"] == ""  # a caller that forgets the request does not leak the amount
