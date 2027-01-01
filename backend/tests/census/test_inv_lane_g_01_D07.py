"""D07 inventory lane G, part 1: another tenant's (or person's) id answers exactly like one that does not exist.

Each case builds a home and an away space through the real writers, sends the route once per proved slot with the away
value and once with a value that names nothing, and requires the same status and body with no audit row. The home call
then has to get past the lookup, so an identical refusal is never the whole route being closed.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.models import EventOrder
from apps.machines.models import Machine, MachineType
from apps.managed_hosting.models import HostingInvoice
from apps.makerspaces.models import GuestPassInvite, MakerspaceMembership, MinorProfile, ShowcaseHide
from apps.payments.donations.models_sponsors import Sponsor
from apps.space_controls.models import PlatformAnnouncement
from tests.census.inv_lane_g_01_D07 import CASES
from tests.events.checkin_helpers import make_event, register
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import place, ticketed_event, verified
from tests.hosting_requests.helpers import invited_row
from tests.makerspaces.test_guest_pass_api import _member
from tests.modules.switch_matrix_helpers import LIVE_FEATURES, MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client
from tests.return_helpers import make_member as make_manager
from tests.tenant_migration.protocol_helpers import superadmin

pytestmark = pytest.mark.django_db(transaction=True)
MISSING = 2_000_000_000


class Side:
    def __init__(self, tag):
        self.space = live_space(f"d07g1-{tag}", MODULE_KEYS, features=sorted({*LIVE_FEATURES, "membership.quizzes"}))
        self.staff = make_manager(f"d07g1-{tag}-manager", self.space)
        self.client = client_for(self.staff)
        self.member = _member(self.space, f"d07g1-{tag}-member")

    def url(self, name, **kwargs):
        return reverse(name, kwargs={"makerspace_id": self.space.pk, **kwargs})


def send(client, method, url, body=None, **headers):
    if method == "GET":
        return client.get(url, **headers)
    if method == "DELETE":
        return client.delete(url, **headers)
    return getattr(client, method.lower())(url, body or {}, format="json", **headers)


def alike(method, client, urls, body=None, *, refused=True, **headers):
    """`urls` = (away value, value that names nothing): same answer, nothing written."""
    before = AuditLog.objects.count()
    answers = [send(client, method, url, body, **headers) for url in urls]
    shown = [(response.status_code, getattr(response, "data", None)) for response in answers]
    assert shown[0] == shown[1], shown
    if refused:
        assert shown[0][0] in (403, 404), shown
    assert AuditLog.objects.count() == before, shown
    return shown[0]


def admitted(response):
    assert response.status_code not in (401, 403, 404) and response.status_code < 500, (
        response.status_code, getattr(response, "data", None))
    return response


def by_slot(home, name, fixed, slot, away_value, missing=MISSING):
    return tuple(reverse(name, kwargs={**fixed, slot: value}) for value in (away_value, missing))


def minor_list_id(home, away):
    mine, theirs = (MinorProfile.objects.create(makerspace=side.space, user=side.member, declared_under_age=True,
                                                guardian_name="Guardian", guardian_email="g@example.test")
                    for side in (home, away))
    base = home.url("admin-minors")
    shown = alike("GET", home.client, (f"{base}?id={theirs.pk}", f"{base}?id={MISSING}"), refused=False)
    assert shown[0] == 200 and shown[1]["results"] == []
    assert [row["id"] for row in home.client.get(f"{base}?id={mine.pk}").data["results"]] == [mine.pk]


def _visitor(home, away, field, make):
    visitor = verified("d07g1-visitor")
    mine, other_space = make(home, visitor), make(away, visitor)
    someone = make(home, away.member)
    base = home.url("member-join-prefill")
    client = client_for(visitor)
    for theirs in (other_space, someone):
        alike("GET", client, (f"{base}?{field}={theirs.pk}", f"{base}?{field}={MISSING}"))
    assert admitted(client.get(f"{base}?{field}={mine.pk}")).data["source_ref"] == mine.pk


def join_prefill_registration(home, away):
    _visitor(home, away, "registration_id",
             lambda side, person: register(make_event(side.space, title=f"D07 {person.pk}"), person))


def join_prefill_guest_pass(home, away):
    from apps.makerspaces import guest_pass_issue

    _visitor(home, away, "guest_pass_id",
             lambda side, person: guest_pass_issue.issue_staff_pass(side.staff, side.space, person)[0])


def _order(side, tag):
    buyer = verified(f"d07g1-buyer-{tag}")
    _space, event, staff, ticket = ticketed_event(side.space, amount=10)
    friend = verified(f"d07g1-friend-{tag}")
    response = place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 2}], attendees=[friend.email])
    assert response.status_code == 201, response.data
    order = EventOrder.objects.get(makerspace=side.space)
    return buyer, order, order.seats.get(buyer_seat=False)


def seat_give_back(home, away):
    (_b, order, seat), (_c, _other, theirs) = _order(home, "home"), _order(away, "away")
    name = "admin-event-order-seat-give-back"
    alike("POST", home.client, by_slot(home, name, {"pk": order.pk}, "seat_id", theirs.pk))
    admitted(home.client.post(reverse(name, kwargs={"pk": order.pk, "seat_id": seat.pk}), {}, format="json"))


def staff_claims(home, away):
    mine, theirs = make_event(home.space), make_event(away.space)
    name = "admin-event-reimbursement-staff-claim"
    alike("GET", home.client, by_slot(home, name, {}, "pk", theirs.pk))
    admitted(home.client.get(reverse(name, kwargs={"pk": mine.pk})))


def _invite(side, person):
    response = side.client.post(side.url("admin-guest-passes"), {"holder_email": person.email}, format="json")
    assert response.status_code < 300, response.data
    return GuestPassInvite.objects.filter(makerspace=side.space).latest("pk")


def invitation_withdraw(home, away):
    mine, theirs = _invite(home, away.member), _invite(away, home.member)
    name = "admin-guest-invitation-withdraw"
    alike("POST", home.client, by_slot(home, name, {"makerspace_id": home.space.pk}, "invitation_id", theirs.pk))
    theirs.refresh_from_db()
    assert theirs.withdrawn_at is None
    assert home.client.post(home.url(name, invitation_id=mine.pk)).status_code == 204


def operator_delete(home, away):
    machine_type = MachineType.objects.filter(makerspace__isnull=True).order_by("pk").first()
    mine, theirs = (Machine.objects.create(makerspace=side.space, machine_type=machine_type, name="D07 machine")
                    for side in (home, away))
    theirs.operators.create(user=away.member, access_level="operate")
    name = "admin-machine-operator-detail"
    alike("DELETE", home.client, by_slot(home, name, {"pk": mine.pk}, "user_pk", away.member.pk), refused=False)
    assert theirs.operators.filter(user=away.member).exists()


def _person_route(name, method, body=None):
    def run(home, away):
        fixed = {"makerspace_id": home.space.pk}
        alike(method, home.client, by_slot(home, name, fixed, "user_id", away.member.pk), body)
        admitted(send(home.client, method, home.url(name, user_id=home.member.pk), body))
    return run


def guardian_link(home, away):
    mine, theirs = (MinorProfile.objects.create(makerspace=side.space, user=side.member, declared_under_age=True,
                                                guardian_name="Guardian", guardian_email="g@example.test")
                    for side in (home, away))
    name = "admin-minor-guardian-link"
    alike("POST", home.client, by_slot(home, name, {"makerspace_id": home.space.pk}, "profile_id", theirs.pk))
    admitted(home.client.post(home.url(name, profile_id=mine.pk), {}, format="json"))


def quiz_export(home, away):
    from tests.forms_quiz.test_quiz_endpoints import create

    mine, theirs = create(home.client, home.space), create(away.client, away.space)
    name = "admin-quiz-attempts-export"
    alike("GET", home.client, by_slot(home, name, {"makerspace_id": home.space.pk}, "pk", theirs["id"]))
    admitted(home.client.get(home.url(name, pk=mine["id"])))


def showcase_hide(home, away):
    mine, theirs = (ShowcaseHide.objects.create(
        makerspace=side.space, kind="skill", skill_key="soldering",
        membership=MakerspaceMembership.objects.get(makerspace=side.space, user=side.member)) for side in (home, away))
    name = "admin-showcase-hide"
    alike("GET", home.client, by_slot(home, name, {"makerspace_id": home.space.pk}, "pk", theirs.pk))
    admitted(home.client.get(home.url(name, pk=mine.pk)))


def sponsor_event_options(home, away):
    mine, theirs = (Sponsor.objects.create(makerspace=side.space, name="D07 sponsor") for side in (home, away))
    name = "admin-sponsor-charge-event-options"
    alike("GET", home.client, by_slot(home, name, {"makerspace_id": home.space.pk}, "pk", theirs.pk))
    admitted(home.client.get(home.url(name, pk=mine.pk)))


LIST, DETAIL = "events-programme-admin-sponsors-list", "events-programme-admin-sponsors-detail"


def _command(method, version, **fields):
    """(url suffix, body, headers) of one programme command."""
    key = str(uuid4())
    headers = {"HTTP_IDEMPOTENCY_KEY": key}
    if method == "DELETE":
        return f"?expected_version={version}", None, headers
    return "", {"operation_id": key, "expected_version": version, **fields}, headers


def _sponsor(side, event):
    _suffix, body, headers = _command("POST", 0, label="D07 sponsor", track_ids=[])
    response = side.client.post(reverse(LIST, kwargs={"pk": event.pk}), body, format="json", **headers)
    assert response.status_code == 201, response.data
    return response.data["id"]


def _sponsor_list(method):
    def run(home, away):
        mine, theirs = make_event(home.space), make_event(away.space)
        fields = {"label": "D07 new", "track_ids": []} if method == "POST" else {}
        suffix, body, headers = _command(method, 0, **fields) if method == "POST" else ("", None, {})
        alike(method, home.client, by_slot(home, LIST, {}, "pk", theirs.pk), body, **headers)
        admitted(send(home.client, method, reverse(LIST, kwargs={"pk": mine.pk}) + suffix, body, **headers))
    return run


def _sponsor_detail(method):
    def run(home, away):
        mine, theirs = make_event(home.space), make_event(away.space)
        own, foreign = _sponsor(home, mine), _sponsor(away, theirs)
        suffix, body, headers = ("", None, {}) if method == "GET" else _command(
            method, 1, **({"label": "D07 renamed"} if method == "PATCH" else {}))
        for urls in (by_slot(home, DETAIL, {"sponsor_id": own}, "pk", theirs.pk),
                     by_slot(home, DETAIL, {"pk": mine.pk}, "sponsor_id", foreign)):
            alike(method, home.client, tuple(url + suffix for url in urls), body, **headers)
        admitted(send(home.client, method, reverse(DETAIL, kwargs={"pk": mine.pk, "sponsor_id": own}) + suffix,
                      body, **headers))
    return run


def _own_and_other(client, method, name, home, away, fixed, slot, own, theirs, body=None):
    """The space slot: the caller's own row under the away space is as unknown as a row that names nothing."""
    alike(method, client, tuple(reverse(name, kwargs={"makerspace_id": away.space.pk, **fixed, slot: value})
                                for value in (own, MISSING)), body)
    alike(method, client, tuple(reverse(name, kwargs={"makerspace_id": home.space.pk, **fixed, slot: value})
                                for value in (theirs, MISSING)), body)


def _answers(method):
    def run(home, away):
        mine = register(make_event(home.space), home.member)
        theirs = register(make_event(away.space), away.member)
        client, name = client_for(home.member), "member-event-registration-answers"
        body = {"answers": {}} if method == "PATCH" else None
        _own_and_other(client, method, name, home, away, {}, "pk", mine.pk, theirs.pk, body)
        admitted(send(client, method, home.url(name, pk=mine.pk), body))
    return run


def guardian_leave(home, away):
    mine, theirs = (MinorProfile.objects.create(makerspace=side.space, user=_member(side.space, f"d07g1-{side.space.pk}-child"),
                                                declared_under_age=True, guardian_user=side.member)
                    for side in (home, away))
    client, name = client_for(home.member), "member-guardian-leave"
    _own_and_other(client, "POST", name, home, away, {}, "profile_id", mine.pk, theirs.pk)
    admitted(client.post(home.url(name, profile_id=mine.pk), {}, format="json"))


def invitation_list(home, away):
    person = verified("d07g1-invitee")
    _invite(home, person)
    client, name = client_for(person), "member-guest-invitations"
    assert admitted(client.get(home.url(name))).data, "the home invitation is listed at home"
    missing = reverse(name, kwargs={"makerspace_id": MISSING})
    alike("GET", client, (away.url(name), missing))


def invitation_accept(home, away):
    person, other = verified("d07g1-invitee"), verified("d07g1-other")
    mine, theirs = _invite(home, person), _invite(home, other)
    client, name = client_for(person), "member-guest-invitation-accept"
    _own_and_other(client, "POST", name, home, away, {}, "invitation_id", mine.pk, theirs.pk)
    admitted(client.post(home.url(name, invitation_id=mine.pk), {}, format="json"))


def seat_claim_read(home, away):
    (buyer, order, seat), (_b, far_order, far_seat) = _order(home, "home"), _order(away, "away")
    client, name = client_for(buyer), "member-order-seat-claim"
    own = {"order_id": order.pk, "seat_id": seat.pk}
    for slot, theirs, space in (("order_id", far_order.pk, home.space), ("seat_id", far_seat.pk, home.space)):
        alike("GET", client, tuple(reverse(name, kwargs={"makerspace_id": space.pk, **own, slot: value})
                                   for value in (theirs, MISSING)))
    alike("GET", client, tuple(reverse(name, kwargs={"makerspace_id": pk, **own}) for pk in (away.space.pk, MISSING)))
    admitted(client.get(home.url(name, **own)))


def _walk_in(side, tag):
    from django.contrib.auth import get_user_model

    person = get_user_model().objects.create_user(username=f"d07g1-walk-in-{tag}", email=f"walk-{tag}@example.test",
                                                  is_walk_in=True)
    role = MakerspaceMembership.objects.get(makerspace=side.space, user=side.member).assigned_role
    MakerspaceMembership.objects.create(makerspace=side.space, user=person, assigned_role=role, role="custom",
                                        status="active")
    return person


def data_export_download(home, away):
    jobs = {}
    for side, tag in ((home, "home"), (away, "away")):
        person = _walk_in(side, tag)
        url = side.url("admin-member-data-export", user_id=person.pk)
        assert side.client.post(url, {"reason": "Asked at the desk"}, format="json").status_code == 202
        jobs[tag] = (person, side.client.get(url).data["latest"]["id"])
    (mine, job), (theirs, far_job) = jobs["home"], jobs["away"]
    name, fixed = "admin-member-data-export-download", {"makerspace_id": home.space.pk}
    nothing = str(uuid4())
    alike("POST", home.client, tuple(reverse(name, kwargs={**fixed, "user_id": mine.pk, "job_id": value})
                                     for value in (far_job, nothing)))
    alike("POST", home.client, tuple(reverse(name, kwargs={**fixed, "user_id": value, "job_id": far_job})
                                     for value in (theirs.pk, MISSING)))
    admitted(home.client.post(home.url(name, user_id=mine.pk, job_id=job), {}, format="json"))


def walk_in_link(home, away):
    mine, theirs = _walk_in(home, "home"), _walk_in(away, "away")
    name = "admin-walk-in-account-link"
    alike("POST", home.client, by_slot(home, name, {"makerspace_id": home.space.pk}, "user_id", theirs.pk))
    admitted(home.client.post(home.url(name, user_id=mine.pk), {}, format="json"))


def guardian_claim(home, away):
    """The claim takes a mailed token: an unknown one answers the same in another space as in one's own."""
    client, name = client_for(home.member), "member-guardian-consents"
    token = {"token": "d07-unknown-token-value"}
    alike("POST", client, (away.url(name), reverse(name, kwargs={"makerspace_id": MISSING})), token)
    own = client.post(home.url(name), token, format="json")
    assert own.data["code"] == "guardian_link_invalid"


def station_session(home, away):
    from django.core.cache import cache
    from tests.events.test_event_checkin_station import STATION_HEADERS, rotate_station, start_station, station_url

    home.settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    home.settings.EVENT_STATION_PIN_PEPPER = "d07-station-pepper-of-at-least-32-bytes"
    home.settings.CORS_ALLOWED_ORIGINS = [STATION_HEADERS["HTTP_ORIGIN"]]
    cache.clear()
    soon = {"starts_at": timezone.now() - timedelta(hours=1), "ends_at": timezone.now() + timedelta(hours=1)}
    mine, theirs = (rotate_station(make_event(side.space, **soon), side.staff) for side in (home, away))
    client, started = start_station(mine)
    assert started.status_code < 300, started.data
    name = "event-check-in-station-session"
    alike("GET", client, (station_url(name, theirs["public_token"]), station_url(name, uuid4())), **STATION_HEADERS)
    admitted(client.get(station_url(name, mine["public_token"]), **STATION_HEADERS))


def _platform_only(home, name, pk):
    """Space staff learn nothing about a platform row; the platform owner gets past the lookup."""
    urls = tuple(reverse(name, kwargs={"pk": value}) for value in (pk, MISSING))
    assert alike("POST", home.client, urls)[0] == 403
    admitted(authenticated_client(superadmin(f"d07g1-root-{name}")).post(urls[0], {}, format="json"))


def announcement_retry(home, away):
    row = PlatformAnnouncement.objects.create(title="D07", body="D07", starts_at=timezone.now())
    _platform_only(home, "admin-platform-announcement-retry-email", row.pk)


def extra_refund(home, away):
    home.settings.MANAGED_PLANS_ENABLED = True  # with plans off the route is 404 for everybody
    row = HostingInvoice.objects.create(
        number="D07G1-1", makerspace=away.space, makerspace_id_snapshot=away.space.pk,
        makerspace_name=away.space.name, description="Hosting", amount_minor=100, currency="INR",
        due_on=timezone.localdate())
    _platform_only(home, "admin-platform-hosting-invoice-extra-refund", row.pk)


def resend_link(home, away):
    home.settings.PUBLIC_SPACE_REQUESTS_ENABLED = True  # open for the view and for the service behind it
    row, _raw = invited_row()
    _platform_only(home, "admin-platform-hosting-request-resend-link", row.pk)


def email_test(home, away):
    url = reverse("admin-platform-email-test")
    assert home.client.post(url, {}, format="json").status_code == 403
    admitted(authenticated_client(superadmin("d07g1-root-mail")).post(url, {}, format="json"))


def _refuses(name, client, body):
    response = client.post(reverse(name), body, format="json")
    assert response.status_code in (400, 401, 403, 404, 410), (response.status_code, response.data)


def email_change(home, away):
    _refuses("auth-email-change", APIClient(), {"new_email": "new@example.test"})
    _refuses("auth-email-change", client_for(home.member), {})


def email_change_confirm(home, away):
    _refuses("auth-email-change-confirm", APIClient(), {"token": "d07-unknown"})
    _refuses("auth-email-change-confirm", client_for(home.member), {"token": "d07-unknown"})


def security_sign_in(home, away):
    _refuses("auth-security-alerts-sign-in", APIClient(), {"token": "d07-unknown"})


def walk_in_contact(home, away):
    _refuses("auth-walk-in-contact-confirm", APIClient(), {"token": "d07-unknown"})


PROBES = {
    "data-export-download": data_export_download,
    "walk-in-link": walk_in_link,
    "guardian-claim": guardian_claim,
    "station-session": station_session,
    "announcement-retry": announcement_retry,
    "extra-refund": extra_refund,
    "resend-link": resend_link,
    "email-test": email_test,
    "email-change": email_change,
    "email-change-confirm": email_change_confirm,
    "security-sign-in": security_sign_in,
    "walk-in-contact": walk_in_contact,
    "minor-list-id": minor_list_id,
    "join-prefill-registration": join_prefill_registration,
    "join-prefill-guest-pass": join_prefill_guest_pass,
    "seat-give-back": seat_give_back,
    "staff-claims": staff_claims,
    "invitation-withdraw": invitation_withdraw,
    "operator-delete": operator_delete,
    "data-export-read": _person_route("admin-member-data-export", "GET"),
    "data-export-start": _person_route("admin-member-data-export", "POST", {"reason": "Asked at the desk"}),
    "erasure-record": _person_route("admin-member-erasure-record", "POST", {"reason": "Asked by e-mail"}),
    "guardian-link": guardian_link,
    "quiz-export": quiz_export,
    "showcase-hide": showcase_hide,
    "sponsor-event-options": sponsor_event_options,
    "sponsors-list-read": _sponsor_list("GET"),
    "sponsors-list-create": _sponsor_list("POST"),
    "sponsor-read": _sponsor_detail("GET"),
    "sponsor-change": _sponsor_detail("PATCH"),
    "sponsor-delete": _sponsor_detail("DELETE"),
    "answers-read": _answers("GET"),
    "answers-change": _answers("PATCH"),
    "guardian-leave": guardian_leave,
    "invitation-list": invitation_list,
    "invitation-accept": invitation_accept,
    "seat-claim-read": seat_claim_read,
}


def test_every_declared_case_has_a_probe():
    assert set(PROBES) == set(CASES)


@pytest.mark.parametrize("ident", sorted(CASES))
def test_foreign_answers_like_missing(ident, settings, monkeypatch):
    home, away = Side("home"), Side("away")
    home.settings, home.monkeypatch = settings, monkeypatch
    PROBES[ident](home, away)
