"""Local membership and kiosk subjects for the D07 role controls."""
from datetime import timedelta
from uuid import uuid4


GUEST = "admin-guest-passes"
SALE = "admin-guest-pass-sale"
TERMS = "admin-guardian-terms"
INVITATIONS = "admin-invitation-requests"
INVITE = "admin-invitation-request-invite"
STATIONS = "admin-kiosk-station-list-create"
REVEAL = "admin-kiosk-station-reveal"
CASES = {(GUEST, "GET"), (GUEST, "POST"), (SALE, "POST"), (TERMS, "GET"),
         (INVITATIONS, "GET"), (INVITE, "POST"), (STATIONS, "GET"), (REVEAL, "POST")}


def guest_pass(world, name, method):
    # 1290 sweep: use a real guest account and day pass product, or issue a visible free pass; backend/apps/admin_api/views_guest_passes.py:38-53,72-117,159-177
    from apps.accounts.models import User
    from apps.makerspaces.guest_pass_issue import issue_staff_pass
    from apps.makerspaces.local_time import local_now
    from tests.makerspaces.test_guest_passes import _product

    username = f"d07-pass-{uuid4().hex[:10]}"
    holder = User.objects.create_user(username=username, email=f"{username}@example.test")
    if method == "GET":
        row, created = issue_staff_pass(world.actor, world.space, holder)
        assert created
        return {}, None, row
    # Staff find only people already tied to this space (decision 2292b): an earlier pass for another day ties this guest.
    _tie, created = issue_staff_pass(world.actor, world.space, holder,
                                     day=local_now(world.space).date() + timedelta(days=1))
    assert created
    body = {"holder_email": holder.email, "day": local_now(world.space).date().isoformat(),
            "operation_id": str(uuid4())}
    if name == SALE:
        product = _product(world.space)
        return {}, {**body, "product_id": product.pk}, product
    return {}, body, holder


def command(op, world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    name, method = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if name in {GUEST, SALE}:
            return guest_pass(world, name, method)
        if name == TERMS:
            # 1290 sweep: publish terms through the versioned consent writer; backend/apps/admin_api/views_community_minors.py:203-223 and backend/apps/makerspaces/minors.py:160-184
            from apps.makerspaces.minors import publish_terms

            terms = publish_terms(world.actor, world.space, "D07 guardian consent", f"d07-{uuid4().hex[:8]}")
            return {}, None, terms
        if name in {INVITATIONS, INVITE}:
            # 1290 sweep: submit a pending invitation request and select the local Member role; backend/apps/makerspaces/invitation_request_services.py:13-32 and backend/apps/admin_api/views_invitation_requests.py:49-78
            from apps.makerspaces.invitation_request_services import submit_invitation_request
            from apps.makerspaces.models import MakerspaceRole

            row = submit_invitation_request(world.space, name="D07 invitation",
                                            email=f"d07-{uuid4().hex}@example.test")
            if name == INVITATIONS:
                return {}, None, row
            role = MakerspaceRole.objects.get(makerspace=world.space, slug="member")
            return {"pk": row.pk}, {"role_id": role.pk}, row

        # 1290 sweep: seed a managed scanner and a real password proof for PIN reveal; backend/apps/makerspaces/station_views_admin.py:92-103,148-169 and station_credentials.py:64-83
        from apps.makerspaces.kiosk_station_services import create_station
        from tests.census.adapters.d07_sweep_batch05_events import PASSWORD

        station, credential, pin = create_station(world.space, actor=world.actor, name="D07 scanner", kind="scanner")
        world.objects["d07_kiosk_station"] = station
        if name == STATIONS:
            return {}, None, station
        # Update only the database copy, which the authenticated request reloads.
        actor = type(world.actor).objects.get(pk=world.actor.pk)
        actor.set_password(PASSWORD)
        actor.save(update_fields=["password"])
        return {"pk": station.pk}, {"current_password": PASSWORD}, (credential.version, pin)


def assert_control(op, response, witness):
    # 1290 sweep: assert the seeded row or actual PIN in addition to the schema witness; backend/apps/admin_api/views_guest_passes.py:90-117,173-177 and backend/apps/makerspaces/station_views_admin.py:164-168
    name, method = op.bare_name, op.method
    data = response.data
    if name == GUEST and method == "GET":
        assert witness.pk in {row["id"] for row in data["results"]}
    elif name == GUEST:
        assert (data["holder_id"], data["kind"]) == (witness.pk, "day")
    elif name == SALE:
        assert (data["amount"], data["currency"], data["payment_status"]) == (
            str(witness.amount), witness.currency, "pending")
    elif name in {TERMS, INVITATIONS, STATIONS}:
        assert witness.pk in {row["id"] for row in (data["results"] if name in {STATIONS, INVITATIONS} else data)}
    elif name == INVITE:
        assert (data["id"], data["status"]) == (witness.pk, "invited")
    else:
        version, pin = witness
        assert data == {"pin": pin, "version": version}
        assert response["Cache-Control"] == "private, no-store"
