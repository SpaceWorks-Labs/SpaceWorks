"""RECOVER-LEND (decision 1217): the lending cells CITE-AUDIT left uncovered, loans first.

* direct-loan-return x every catalogue role (RETURN_REQUEST decides; the return photo and remark rule is held
  by the allowed case: the loan closes only with the uploaded return photo attached and the remark stored).
* member-loan-waitlist-leave: owner-only, anonymous, staff who do not own the entry, foreign slug == missing.
* kiosk work package and evidence prepare x every catalogue role on a handover station, plus a foreign operator.
* kiosk-replay-execute: a command prepared at one station is invisible to another space's station.
Every refusal asserts the exact status and code and that nothing was written.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.models import PublicToolLoan
from apps.hardware_requests.return_models import ReturnEvent
from apps.hardware_requests.models_replay import ReplayCommand
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.hardware_requests.replay_helpers import replay_env  # noqa: F401
from tests.hardware_requests.test_kiosk_online import kiosk_settings  # noqa: F401  (autouse: station keys and origins)
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.test_edit_role_matrix_invflows import may_act
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import authenticated_client, make_user

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending]
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]
NATIVE = pytest.mark.parametrize("native", [False, True], ids=["web", "native"])


# ---- direct-loan-return x every role -----------------------------------------------------------------------
@NATIVE
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_direct_loan_return(role, native, monkeypatch, settings):
    settings.STORAGE_PRESIGN_METHOD = "post"
    space, manager_client, manager, product, issue, returned = handout_world(native, monkeypatch)
    monkeypatch.setattr("apps.evidence.storage.object_exists", lambda key: True)
    made = send(manager_client, "POST", reverse("hardware_requests:direct-loans", args=[space.pk]), {
        "borrower_id": manager.pk, "evidence_id": issue.pk, "remark": "Out at the desk",
        "items": [{"product_id": product.pk, "quantity": 2}]})
    assert made.status_code == 201, made.data
    loan = PublicToolLoan.objects.get(pk=made.data["id"])
    url = reverse("hardware_requests:direct-loan-return", args=[loan.pk])
    body = {"evidence_id": returned.pk, "notes": "Back on the shelf",
            "resolutions": [{"item_id": loan.request.items.get().pk, "returned": 2}]}
    actor = staff_account(space, f"rcl-return-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    before = snapshot()
    response = send(client, "POST", url, body)
    loan.refresh_from_db()
    product.refresh_from_db()
    if may_act(role, rbac.Action.RETURN_REQUEST):
        assert response.status_code == 200, response.data
        assert loan.status == PublicToolLoan.Status.RETURNED and loan.returned_at is not None
        event = ReturnEvent.objects.get(request=loan.request)  # the return photo and the remark, the hard rule
        assert event.evidence_id == returned.pk and "Back on the shelf" in event.remark
        assert (product.available_quantity, product.issued_quantity) == (10, 0)
        return
    assert response_pair(response) == (403, "permission_denied"), (role.slug, response.data)
    assert snapshot() == before
    assert (loan.status, product.issued_quantity) == (PublicToolLoan.Status.CHECKED_OUT, 2)
    assert not AuditLog.objects.filter(actor=actor).exists()


def test_a_direct_return_needs_the_return_photo_and_a_remark_and_a_refusal_keeps_the_loan_out(monkeypatch, settings):
    """Hard rule (CLAUDE.md): no return without a return photo and a return remark. Both refusals leave the loan
    checked out, the stock issued and the writes at none."""
    settings.STORAGE_PRESIGN_METHOD = "post"
    space, client, manager, product, issue, returned = handout_world(False, monkeypatch)
    monkeypatch.setattr("apps.evidence.storage.object_exists", lambda key: True)
    made = send(client, "POST", reverse("hardware_requests:direct-loans", args=[space.pk]), {
        "borrower_id": manager.pk, "evidence_id": issue.pk, "items": [{"product_id": product.pk, "quantity": 2}]})
    loan = PublicToolLoan.objects.get(pk=made.data["id"])
    url = reverse("hardware_requests:direct-loan-return", args=[loan.pk])
    resolutions = [{"item_id": loan.request.items.get().pk, "returned": 2}]
    before = snapshot()
    no_photo = send(client, "POST", url, {"notes": "Back", "resolutions": resolutions})
    blank_remark = send(client, "POST", url, {"evidence_id": returned.pk, "notes": "   ", "resolutions": resolutions})
    assert no_photo.status_code == blank_remark.status_code == 400
    assert set(no_photo.data) == {"evidence_id"} and set(blank_remark.data) == {"notes"}
    assert snapshot() == before
    loan.refresh_from_db()
    product.refresh_from_db()
    assert (loan.status, product.issued_quantity) == (PublicToolLoan.Status.CHECKED_OUT, 2)
    assert not ReturnEvent.objects.filter(request=loan.request).exists()
    done = send(client, "POST", url, {"evidence_id": returned.pk, "notes": "Back", "resolutions": resolutions})
    assert done.status_code == 200, done.data  # the same body with both, the home control


# ---- member-loan-waitlist-leave -----------------------------------------------------------------------------
def _waiting_entry(slug, state="waiting"):
    from apps.hardware_requests.models import LoanWaitlistEntry
    from tests.hardware_requests.test_new_states import space_with
    from tests.return_helpers import make_product
    space = space_with(slug, "loans.waitlist")
    product = make_product(space, total_quantity=2, available_quantity=2)
    owner = make_user(f"{slug}-owner", access_status="active")
    entry = LoanWaitlistEntry.objects.create(makerspace=space, product=product, user=owner, quantity=1, status=state)
    return space, owner, entry


def _leave(client, space, pk):
    return client.post(f"/api/v1/member/makerspaces/{space.pk}/waitlist/{pk}/leave", {}, format="json")


def test_only_the_owner_may_leave_a_waitlist_place_and_everyone_else_sees_nothing():
    from apps.hardware_requests.models import LoanWaitlistEntry
    from tests.account_split.p1_helpers import staff
    space, owner, entry = _waiting_entry("rcl-wl-roles")
    peer = make_user("rcl-wl-roles-peer", access_status="active")
    manager, _ = staff(space, "rcl-wl-roles-mgr", role="space_manager", access_status="active")
    before = snapshot()
    anonymous = _leave(APIClient(), space, entry.pk)
    assert anonymous.status_code == 401
    for who in (peer, manager):
        refused = _leave(authenticated_client(who), space, entry.pk)
        assert (refused.status_code, refused.json().get("code")) == (404, "not_found"), (who.username, refused.content)
    assert snapshot() == before
    assert LoanWaitlistEntry.objects.get(pk=entry.pk).status == "waiting"
    own = _leave(authenticated_client(owner), space, entry.pk)
    assert own.status_code == 200 and LoanWaitlistEntry.objects.get(pk=entry.pk).status == "cancelled"
    assert AuditLog.objects.filter(action="inventory.waitlist_left", actor=owner).count() == 1


def test_a_foreign_waitlist_place_answers_exactly_like_a_missing_one_and_home_answers_200():
    from apps.hardware_requests.models import LoanWaitlistEntry
    space, owner, home = _waiting_entry("rcl-wl-home")
    other, other_owner, foreign = _waiting_entry("rcl-wl-foreign")
    client = authenticated_client(owner)
    before = snapshot()
    crossed = _leave(client, other, foreign.pk)  # the owner's own slug is not the entry's space
    through_home_slug = _leave(client, space, foreign.pk)
    missing = _leave(client, space, foreign.pk + 100000)
    assert crossed.status_code == through_home_slug.status_code == missing.status_code == 404
    assert through_home_slug.json() == missing.json()
    assert snapshot() == before
    assert LoanWaitlistEntry.objects.get(pk=foreign.pk).status == "waiting"
    assert _leave(client, space, home.pk).status_code == 200  # the home control: the same route answers a non-404


# ---- kiosk station routes x every role -----------------------------------------------------------------------
def _presign(monkeypatch):
    monkeypatch.setattr("apps.evidence.services_upload.presigned_upload",
        lambda key, content_type, max_bytes=None, *, exact_bytes=None: {
            "url": "http://storage.test/upload", "fields": {"key": f"staging/{key}"}})


def _station(space, owner, operator):
    """A handover station the owner opened, with ``operator`` signed in on it: (client, token, headers, lease status)."""
    from tests.hardware_requests.test_kiosk_online import HEADERS
    admin = APIClient()
    admin.force_authenticate(owner)
    made = admin.post(reverse("admin-kiosk-station-list-create", kwargs={"makerspace_id": space.pk}),
                      {"name": "rcl-desk", "kind": "handover"}, format="json").data
    token, client = made["public_token"], APIClient()
    client.post(reverse("kiosk-station-session", kwargs={"public_token": token}), {"pin": made["pin"]},
                format="json", **HEADERS)
    client.force_authenticate(operator)
    lease = client.post(reverse("kiosk-station-operator-lease", kwargs={"public_token": token}), **HEADERS)
    headers = dict(HEADERS)
    if lease.status_code == 201:
        headers["HTTP_X_KIOSK_OPERATOR_LEASE"] = lease.data["lease_token"]
    return client, token, headers, lease.status_code


def _world(slug):
    from tests.hardware_requests.test_kiosk_online import kiosk_space, make_staff
    space = kiosk_space(slug)
    return space, make_staff(space, "rcl-kiosk-owner")


def _holds(role, *actions):
    return all(may_act(role, a) for a in actions)


@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_the_kiosk_evidence_prepare_route(role, monkeypatch):
    _presign(monkeypatch)
    space, owner = _world(f"rcl-ev-{role.slug}"[:40])
    operator = staff_account(space, f"rcl-kiosk-{role.slug}"[:40], role.slug)
    client, token, headers, _lease = _station(space, owner, operator)
    url = reverse("kiosk-station-evidence-prepare", kwargs={"public_token": token})
    photos = EvidencePhoto.objects.count()
    issued = AuditLog.objects.filter(action="kiosk.evidence_upload_issued").count()
    response = client.post(url, {"evidence_type": "issue", "content_type": "image/jpeg"}, format="json", **headers)
    if _holds(role, rbac.Action.UPLOAD_EVIDENCE):
        assert response.status_code == 201, (role.slug, response.data)
        photo = EvidencePhoto.objects.get(pk=response.data["evidence_id"])
        assert (photo.uploaded_by_id, photo.makerspace_id, photo.consumption_state) == (operator.pk, space.pk, "legacy_unknown")  # kiosk presigns never join abandoned-upload cleanup
        return
    assert response_pair(response) == (403, "permission_denied"), (role.slug, response.data)
    assert EvidencePhoto.objects.count() == photos
    assert AuditLog.objects.filter(action="kiosk.evidence_upload_issued").count() == issued


def test_an_operator_with_standing_only_in_another_space_cannot_prepare_evidence_at_this_station(monkeypatch):
    from tests.hardware_requests.test_kiosk_online import HEADERS, kiosk_space, make_staff
    _presign(monkeypatch)
    space, owner = _world("rcl-ev-home")
    client, token, headers, lease = _station(space, owner, owner)
    url = reverse("kiosk-station-evidence-prepare", kwargs={"public_token": token})
    body = {"evidence_type": "issue", "content_type": "image/jpeg"}
    assert lease == 201 and client.post(url, body, format="json", **headers).status_code == 201  # home control
    visitor = make_staff(kiosk_space("rcl-ev-away"), "rcl-visitor")
    client.force_authenticate(visitor)
    photos = EvidencePhoto.objects.count()
    denied = client.post(url, body, format="json", **headers)  # the lease names the owner, not the visitor
    assert response_pair(denied) == (403, "permission_denied")
    assert client.post(reverse("kiosk-station-operator-lease", kwargs={"public_token": token}),
                       **HEADERS).status_code == 403
    assert EvidencePhoto.objects.count() == photos


@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_the_kiosk_work_package_route(role):
    from tests.return_helpers import make_accepted_request, make_product
    space, owner = _world(f"rcl-wp-{role.slug}"[:40])
    operator = staff_account(space, f"rcl-kiosk-{role.slug}"[:40], role.slug)
    client, token, headers, _lease = _station(space, owner, operator)
    row = make_accepted_request(space, make_product(space, name="Drill"), 2)
    url = reverse("kiosk-station-work-package", kwargs={"public_token": token})
    before = snapshot()
    response = client.post(url, {"kind": "reviewed_request", "id": row.pk}, format="json", **headers)
    # assign_box needs ASSIGN_BOX; issue and return each need their action together with UPLOAD_EVIDENCE.
    live = (_holds(role, rbac.Action.ASSIGN_BOX) or _holds(role, rbac.Action.ISSUE_REQUEST, rbac.Action.UPLOAD_EVIDENCE)
            or _holds(role, rbac.Action.RETURN_REQUEST, rbac.Action.UPLOAD_EVIDENCE))
    if live:
        assert response.status_code == 200, (role.slug, response.data)
        assert response.data["status"] == "accepted" and "requester_contact_email" not in response.data
        return
    assert response_pair(response) == (403, "permission_denied"), (role.slug, response.data)
    assert snapshot() == before


# ---- kiosk-replay-execute: the command belongs to the station that prepared it ----------------------------------
def test_a_command_prepared_at_one_station_is_missing_for_a_station_in_another_space(replay_env):
    from types import SimpleNamespace

    from apps.makerspaces import kiosk_station_services as stations
    from apps.makerspaces import station_operator_leases as leases
    from tests.events.checkin_helpers import make_staff
    from tests.hardware_requests.replay_helpers import envelope, execute, prepare
    from tests.hardware_requests.test_kiosk_online import kiosk_space
    env = replay_env
    data = envelope(env)
    assert prepare(env, data).status_code == 200
    away_space = kiosk_space("rcl-replay-away")
    user = make_staff(away_space)
    station, credential, pin = stations.create_station(away_space, actor=user, name="Away desk", kind="handover")
    station, credential, session_id, cookie, expires = stations.start_session(credential.public_token, pin=pin)
    lease, token = leases.issue_lease(station=station, credential=credential, session_id=session_id,
                                    session_expires_at=expires, user=user)
    away = APIClient()
    away.cookies[stations.COOKIE_NAME] = cookie
    away_env = SimpleNamespace(client=away, credential=credential, headers={
        **env.headers, "HTTP_X_KIOSK_OPERATOR_LEASE": token})
    before = snapshot()
    foreign = execute(away_env, data)
    unknown = execute(away_env, {**data, "client_command_id": "00000000-0000-4000-8000-000000000000"})
    assert (foreign.status_code, foreign.data["code"]) == (unknown.status_code, unknown.data["code"]) == (400, "target_missing")
    assert snapshot() == before
    assert ReplayCommand.objects.get().state == ReplayCommand.State.PREPARED
    assert execute(env, data).status_code == 200  # the home control: the preparing station gets the real result


# ---- contextual-request-self: who may propose a loan for themselves --------------------------------------------------
@pytest.mark.django_db(transaction=True)
def test_a_self_request_is_admitted_for_a_member_and_refused_for_anonymous_and_non_member_accounts(monkeypatch):
    from uuid import uuid4

    from apps.hardware_requests.models import HardwareRequest
    from tests.encryption.conftest import enabled_encryption
    with enabled_encryption():
        space, client, actor, product, _issue, _returned = handout_world(False, monkeypatch)
        from apps.encryption.tenant_preparation import prepare_tenant_key
        prepare_tenant_key(space.pk)  # the request row's protected fields need the space key
        space.public_site_enabled = space.public_inventory_enabled = True
        space.save(update_fields=["public_site_enabled", "public_inventory_enabled"])
        url = reverse("hardware_requests:contextual-request-self", args=[space.slug])

        def body():
            return {"operation_id": str(uuid4()), "items": [{"product_id": product.pk, "quantity": 1}],
                    "requested_for": "Role proof"}

        before = snapshot()
        assert APIClient().post(url, body(), format="json").status_code == 401
        stranger = authenticated_client(make_user("rcl-ctx-stranger", access_status="active"))
        refused = stranger.post(url, body(), format="json")
        assert response_pair(refused) == (403, "membership_required"), refused.data
        assert snapshot() == before and not HardwareRequest.objects.filter(makerspace=space).exists()
        created = send(client, "POST", url, body())  # the home control: a member of this space
        assert created.status_code == 201, created.data
        row = HardwareRequest.objects.get(makerspace=space)
        assert (row.requester_id, row.status) == (actor.pk, "pending_approval")
