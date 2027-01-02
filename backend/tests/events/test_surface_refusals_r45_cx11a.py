"""614: event-ID staff refusals stay uniform; tenant and member contracts remain."""
import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.accounts import mfa_policy
from apps.audit.models import AuditLog
from apps.events.models import Event
from apps.makerspaces.models import Makerspace
from tests.account_split.p1_helpers import staff
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.superadmin_parity_helpers import bearer
from tests.events.checkin_helpers import make_event, make_member
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_event_reimbursements]
GONE = 987654321
P = "events-programme-"
STAFF_DENIED = {"detail": "A staff role in this makerspace is required.", "code": "permission_denied"}
NOT_FOUND = {"detail": "Not found.", "code": "not_found"}
# The hackathon ProgrammeView vocabulary (`code`, `detail`, `fields`) wraps every framework refusal on its
# own routes (hackathons/api_base.py), so the same uniform 403 carries an empty `fields` map there.
PROGRAMME_VOCABULARY = {P + "admin-submissions", P + "admin-submission-detail"}


@pytest.fixture
def world():
    home = Makerspace.objects.create(name="Surface home", slug="surface-r45-home")
    space = Makerspace.objects.create(name="Surface target", slug="surface-r45-target")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"events", "event_reimbursements"})
    space.save(update_fields=["enabled_modules"])
    actor = staff(home, username="surface-r45-outsider", role="space_manager")[0]
    factor, _ = enrolled(actor)
    mfa_policy.stamp(actor, factor)
    member = make_member(space, username="surface-r45-member")
    event = make_event(space, is_public=False)
    return home, space, actor, member, event


def send(client, name, kwargs, method="get"):
    cache.clear()
    return getattr(client, method)(reverse(name, kwargs=kwargs), {}, format="json")


def off_and_restored(space, probe):
    """Authentication refusals precede module disclosure and any domain effect."""
    before = (list(Event.objects.order_by("pk").values()), AuditLog.objects.count())
    probe()
    field, original = disable(space, "events")
    try:
        probe()
    finally:
        restore(space, field, original)
    probe()
    assert (list(Event.objects.order_by("pk").values()), AuditLog.objects.count()) == before


@pytest.mark.parametrize("name,method,extra", [
    ("admin-event-reimbursement-programme", "get", {}),
    ("admin-event-reimbursement-programme", "patch", {}),
    ("admin-event-reimbursement-request-list", "get", {}),
    ("admin-event-reimbursement-request-decide", "post", {"request_id": GONE}),
    (P + "admin-gallery-amend", "post", {}),
    (P + "admin-gallery-correct-result", "post", {}),
    (P + "admin-gallery-entries-hide", "post", {"entry_id": GONE}),
    (P + "admin-submissions", "get", {}),
    (P + "admin-submission-detail", "get", {"submission_id": GONE}),
    (P + "admin-judging-signals", "get", {}),
])
@pytest.mark.parametrize("standing", [False, True], ids=["outsider", "member-without-action"])
def test_event_id_staff_missing_and_foreign_keep_identical_403(world, name, method, extra, standing):
    # 506/524/614: membership does not grant staff actions; neither answer reveals existence.
    _home, space, actor, member, event = world
    client = bearer(member if standing else actor)

    def probe():
        with no_domain_writes():
            foreign = send(client, name, {"pk": event.pk, **extra}, method)
            missing = send(client, name, {"pk": GONE, **extra}, method)
        assert response_pair(foreign) == (403, "permission_denied")
        assert response_pair(missing) == (403, "permission_denied")
        expected = {**STAFF_DENIED, "fields": {}} if name in PROGRAMME_VOCABULARY else STAFF_DENIED
        assert foreign.json() == missing.json() == expected
        assert foreign.content == missing.content

    off_and_restored(space, probe)


@pytest.mark.parametrize("name,method,extra", [
    ("admin-event-list-create", "get", {}),
    ("admin-event-list-create", "post", {}),
    ("admin-event-venue", "get", {"event_id": GONE}),
])
def test_makerspace_id_staff_outsider_keeps_identical_404(world, name, method, extra):
    # 481/494: a real target and a nonexistent makerspace remain indistinguishable.
    _home, space, actor, _member, _event = world
    client = bearer(actor)

    def probe():
        with no_domain_writes():
            foreign = send(client, name, {"makerspace_id": space.pk, **extra}, method)
            missing = send(client, name, {"makerspace_id": GONE, **extra}, method)
        assert response_pair(foreign) == (404, "not_found")
        assert response_pair(missing) == (404, "not_found")
        assert foreign.json() == missing.json() == NOT_FOUND
        assert foreign.content == missing.content

    off_and_restored(space, probe)


def test_makerspace_id_member_without_staff_action_keeps_403(world):
    _home, space, _actor, member, _event = world
    client = bearer(member)

    def probe():
        with no_domain_writes():
            response = send(client, "admin-event-list-create", {"makerspace_id": space.pk})
        assert response_pair(response) == (403, "permission_denied")
        assert response.json() == STAFF_DENIED

    off_and_restored(space, probe)


@pytest.mark.parametrize("suffix,extra", [
    ("application-reviews", {"review_id": GONE}),
    ("application-decisions-detail", {"batch_id": GONE}),
    ("applications-extend-rsvp", {"application_id": GONE}),
    ("applications-rsvp-on-behalf", {"application_id": GONE}),
])
def test_application_staff_outsider_keeps_591e_concealment(world, suffix, extra):
    _home, space, actor, _member, event = world
    client = bearer(actor)
    method = "get" if suffix in {"application-reviews", "application-decisions-detail"} else "post"

    def probe():
        with no_domain_writes():
            foreign = send(client, P + "admin-" + suffix, {"pk": event.pk, **extra}, method)
            missing = send(client, P + "admin-" + suffix, {"pk": GONE, **extra}, method)
        assert response_pair(foreign) == (404, "not_found")
        assert response_pair(missing) == (404, "not_found")
        assert foreign.content == missing.content

    off_and_restored(space, probe)


def test_member_private_event_route_keeps_404_before_module_disclosure(world):
    _home, space, _actor, member, event = world
    client = bearer(member)

    def probe():
        with no_domain_writes():
            for event_id in (event.pk, GONE):
                response = send(client, "member-event-reimbursement",
                    {"makerspace_id": space.pk, "pk": event_id})
                assert response_pair(response) == (404, "not_found")

    off_and_restored(space, probe)


def test_native_staff_fixed_tenant_refusal_keeps_403(world):
    home, space, actor, _member, event = world
    client = client_for(actor, home, native=True)

    def probe():
        with no_domain_writes():
            for event_id in (event.pk, GONE):
                response = send(client, "admin-event-reimbursement-programme", {"pk": event_id})
                assert response_pair(response) == (403, "permission_denied")

    off_and_restored(space, probe)
