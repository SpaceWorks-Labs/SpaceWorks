"""GAP-MACH2B tenancy sweep: member-side machine routes. A plain HOME member addresses an object of a FOREIGN space."""
import pytest

from tests.flows.sweep_tenancy_member_support_gm2x import member_worlds
from tests.flows.sweep_tenancy_support_gmach import prove_tenancy

pytestmark = pytest.mark.django_db
J, SS = {"pk": "foreign:job"}, {"pk": "foreign:supsession"}
# (route name, METHOD, spec {url param: token}, body)
CASES = [
    ("member-machine-job-approve-quote", "POST", J, {"digest": "0" * 64}),
    ("member-machine-job-consumables", "POST", J, {}),
    ("member-machine-job-decline-quote", "POST", J, {}),
    ("member-machine-job-resubmit", "POST", J, {}),
    ("member-machine-service-cancel", "POST", J, {}),
    ("member-machine-session-start", "POST", {"machine_id": "foreign:machine"}, {}),
    ("member-machine-session-stop", "POST", {"pk": "foreign:session"}, {}),
    ("member-supervised-session-open", "POST", {"machine_id": "foreign:machine"}, {}),
    ("member-supervised-supervisees", "POST", SS, "supuser"),
    ("member-supervised-supervisee-remove", "DELETE", {**SS, "user_id": "foreign:supuser"}, None),
    ("member-supervised-use-start", "POST", SS, "supuser"),
    ("member-supervised-use-end", "POST", {"pk": "foreign:supuse"}, {}),
    ("member-supervised-session-close", "POST", SS, {}),
]


@pytest.fixture
def sweep():
    return member_worlds()


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c[0]}-{c[1]}")
def test_foreign_id_and_missing_id_are_the_same_refusal_on_every_member_machine_route(case, sweep):
    _home, _foreign, tokens, client, _staff = sweep
    name, method, spec, body = case
    if body == "supuser":
        body = {"user_id": tokens["home:supuser"]}
    prove_tenancy(client, name, method, spec, tokens, body)


EMAIL = {"makerspace_id": "home_makerspace", "stream": "stream", "audience": "audience", "key": "key",
         "machine_type_id": "foreign:mtype"}
STAFF_CASES = [
    ("admin-machine-service-payment-waive", "POST", {"pk": "foreign:payment"}, None),
    ("admin-machine-type-email-template-detail", "PATCH", EMAIL, {"subject": "S", "body": "B"}),
    ("admin-machine-type-email-template-reset", "POST", EMAIL, None),
    ("admin-loan-repairs", "POST", {"makerspace_id": "home_makerspace", "request_id": "foreign:request"}, {"accountability_id": 1, "note": "n"}),
    ("machine-type-template-detail", "DELETE", {"makerspace_id": "home_makerspace", "key": "foreign:tkey"}, None),
    ("machine-type-template-apply", "POST", {"makerspace_id": "home_makerspace", "key": "foreign:tkey"}, {}),
]


@pytest.mark.parametrize("case", STAFF_CASES, ids=lambda c: f"{c[0]}-{c[1]}")
def test_foreign_id_and_missing_id_are_the_same_refusal_on_the_remaining_machine_staff_routes(case, sweep):
    _home, _foreign, tokens, _client, staff = sweep
    name, method, spec, body = case
    # admin-loan-repairs: the home control cannot be proven in this world (no damaged return line), so foreign == missing only
    prove_tenancy(staff, name, method, spec, tokens, body, control=name != "admin-loan-repairs")


PRESENCE = [("presence-start", "POST", {"duration_minutes": 30}), ("presence-end", "POST", {}),
            ("presence-renew", "POST", {"duration_minutes": 30}), ("presence-preferences", "PATCH", {"hide_on_display": True})]


@pytest.mark.parametrize("case", PRESENCE, ids=lambda c: c[0])
def test_presence_routes_on_another_space_never_touch_another_members_rows(case, sweep):
    """Presence rows are keyed by (account, space) and a space slug is public, so the call is the caller's own business there;
    what must hold is that it never ends, hides or renews ANOTHER member's session or preference in that space."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.machines.models import MachineServiceRequest
    from apps.presence.models import PresencePreference, PresenceSession
    from tests.flows.sweep_tenancy_support_gmach import send

    _home, foreign, tokens, client, _staff = sweep
    name, method, body = case
    other = MachineServiceRequest.objects.get(pk=foreign.ids["job"]).member
    now = timezone.now()
    session = PresenceSession.objects.create(member=other, account=other, makerspace=foreign.w.space,
                                             started_at=now - timedelta(minutes=5), expires_at=now + timedelta(minutes=55))
    pref = PresencePreference.objects.create(makerspace=foreign.w.space, account=other, hide_on_display=False)
    from apps.presence.policy import presets
    if "duration_minutes" in body:
        body = {"duration_minutes": presets(foreign.w.space)[0]}
    response = send(client, name, method, {"makerspace_slug": tokens["foreign:slug"]}, body)
    print("PRESENCEOBS", name, response.status_code, response.content[:160])
    if name in ("presence-end", "presence-preferences"):
        assert response.status_code == 200, response.content
    session.refresh_from_db()
    pref.refresh_from_db()
    assert (session.ended_at, session.hide_on_display, session.expires_at) == (None, False, now + timedelta(minutes=55))
    assert pref.hide_on_display is False
    assert PresenceSession.objects.filter(makerspace=foreign.w.space).exclude(account=other).count() <= 1
