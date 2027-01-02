"""Desk, borrower and pay-link commands the generated factories cannot build, seeded as their route tests do."""

from django.urls import reverse


def guardian_terms_request(_key, _settings, _monkeypatch):
    from tests.admin_api.route_helpers_cx11a_a1 import setup

    space, actor, *_ = setup(False)
    body = {"version": "race-1", "body": "Signed text"}
    return reverse("admin-guardian-terms", kwargs={"makerspace_id": space.pk}), body, space, actor, 201


def membership_create_request(_key, _settings, _monkeypatch):
    from tests.admin_api.route_helpers_cx11a_a1 import role, setup

    space, actor, *_ = setup(False)
    body = {"username": "race-created-person", "role_id": role(space).pk}
    return reverse("admin-membership-list-create", kwargs={"makerspace_id": space.pk}), body, space, actor, 201


def guest_pass_request(key, _settings, _monkeypatch):
    from apps.makerspaces.models import DayPassProduct
    from tests.admin_api.test_gap_lend2_guest_passes import space_for
    from tests.fixed_roles.helpers import staff_account
    from tests.makerspaces.guest_invite_help import known_here
    from tests.makerspaces.test_membership_j1 import user

    name, _ = key
    space = space_for("race-guest-pass")
    actor = staff_account(space, "race-gp-manager", "space_manager")
    guest = known_here(space, user("race-gp-guest"))
    body = {"holder_email": guest.email}
    if name == "admin-guest-pass-sale":
        body["product_id"] = DayPassProduct.objects.create(makerspace=space, name="Free day", amount=0).pk
    return reverse(name, args=[space.pk]), body, space, actor, 201


def waiver_accept_request(_key, _settings, _monkeypatch):
    from apps.makerspaces.models import MakerspaceWaiver
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.payments.account_helpers import make_payer

    space = live_space("admission-waiver", MODULE_KEYS)
    actor = make_payer("admission-waiver-member", space)
    MakerspaceWaiver.objects.create(makerspace=space, is_active=True, version=1, body="Desk terms")
    return reverse("member-waiver-accept", kwargs={"makerspace_id": space.pk}), {}, space, actor, 200


def pay_link_request(_key, _settings, monkeypatch):
    from apps.payments import pay_links
    from tests.l5_local.helpers import accountless
    from tests.payments.ledger_fixtures_cx11b_g5 import seed
    from tests.payments_rail.ports_cx11b_g5 import configure

    s = seed(False)
    configure(s, monkeypatch)
    payment = accountless(s.space, s.actor)
    _link, token = pay_links.create_link(actor=s.actor, makerspace_id=s.space.pk, payment_id=payment.pk)
    return reverse("pay-link-checkout", kwargs={"token": token}), {}, s.space, None, 200


def public_tool_request(key, _settings, monkeypatch):
    from apps.boxes.models import QrCode
    from apps.hardware_requests.self_checkout_workflow import checkout_tool
    from tests.hardware_requests.handout_support_cx11b_g4 import handout_world

    name, _ = key
    space, _client, actor, product, issue, returned = handout_world(False, monkeypatch)
    tool = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    body, status = {"payload": tool.payload, "evidence_id": issue.pk, "remark": "Taking it"}, 201
    if name == "public-tool-return":
        checkout_tool(space, actor, tool.payload, evidence_id=issue.pk)
        body, status = {"payload": tool.payload, "evidence_id": returned.pk, "remark": "Back"}, 200
    path = reverse(f"hardware_requests:{name}", kwargs={"makerspace_slug": space.slug})
    return path, body, space, actor, status


def claim_redeem_request(_key, _settings, _monkeypatch):
    from rest_framework.test import APIClient

    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceRole
    from tests.handout_roles import make_handout_member

    space = Makerspace.objects.create(name="Race claim", slug="race-claim")
    space.enabled_modules = [key for key in space.enabled_modules if key != "member_accounts"]
    space.save(update_fields=["enabled_modules", "updated_at"])
    staff = make_handout_member("race-claim-staff", space)
    member = User(username="race-claim-member", display_name="Walk-in", email="race-walk-in@example.test",
                  phone="+15550101010", is_walk_in=True, is_active=True, access_status=User.AccessStatus.ACTIVE)
    member.set_unusable_password()
    member.save()
    membership = MakerspaceMembership.objects.create(
        makerspace=space, user=member, role=MakerspaceMembership.Role.CUSTOM,
        assigned_role=MakerspaceRole.objects.get(makerspace=space, slug="member"))
    staff_client = APIClient()
    staff_client.force_authenticate(staff)
    issued = staff_client.post(f"/api/v1/admin/makerspaces/{space.pk}/member-claim-codes",
                               {"membership_id": membership.pk}, format="json")
    assert issued.status_code == 201, issued.data
    body = {"makerspace_slug": space.slug, "code": issued.data["code"]}
    return reverse("auth-claim-redeem"), body, space, None, 200


def password_reset_request(_key, _settings, monkeypatch):
    from django.utils import timezone

    from tests.events.checkin_helpers import make_member as make_plain_member
    from tests.return_helpers import make_member, make_space

    # A confirmed address is reset by mail, which the test settings leave unconfigured.
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)
    space = make_space("race-password-reset")
    actor = make_member("race-reset-manager", space)
    target = make_plain_member(space, username="race-reset-target")
    target.email, target.email_verified_at = "race-reset-target@example.test", timezone.now()
    target.save(update_fields=["email", "email_verified_at"])
    return reverse("admin-user-reset-password", kwargs={"pk": target.pk}), {}, space, actor, 200


def erasure_approve_request(_key, _settings, _monkeypatch):
    from apps.makerspaces.models import MembershipErasureRequest
    from tests.admin_api.route_helpers_cx11a_a1 import setup

    space, actor, _, _, memberships = setup(False)
    erasure = MembershipErasureRequest.objects.create(makerspace=space, membership=memberships[0])
    path = reverse("admin-membership-erasure-approve", kwargs={"pk": erasure.pk})
    return path, {"note": "Reviewed erasure"}, space, actor, 200


def public_page_request(_key, settings, _monkeypatch):
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.public_page_contract import empty_document
    from tests.events.collab_helpers import make_staff

    settings.INFRA_HOSTS = ["testserver", "localhost"]
    settings.PUBLIC_APP_BASE_URL = "http://testserver"
    space = Makerspace.objects.create(name="Race page", slug="race-page")
    body = {"version": 0, "document": empty_document("makerspace")}
    path = reverse("makerspace-public-page-editor", kwargs={"pk": space.pk})
    return path, body, space, make_staff(space), 200


def shelf_clear_request(_key, _settings, _monkeypatch):
    """One bound shelf pointer: clearing queues its command whether or not it is lit."""
    from tests.shelf_pointer.pointer_case import pointer_case

    case = pointer_case("admission-shelf")
    path = reverse("devices:admin-shelf-clear", args=[case["space"].pk])
    return path, {}, case["space"], case["manager"], 201


DESK_BUILDERS = {
    ("makerspace-public-page-editor", "PUT"): public_page_request,
    ("admin-shelf-clear", "POST"): shelf_clear_request,
    ("admin-guardian-terms", "POST"): guardian_terms_request,
    ("admin-membership-list-create", "POST"): membership_create_request,
    ("admin-guest-passes", "POST"): guest_pass_request,
    ("admin-guest-pass-sale", "POST"): guest_pass_request,
    ("member-waiver-accept", "POST"): waiver_accept_request,
    ("pay-link-checkout", "POST"): pay_link_request,
    ("public-tool-checkout", "POST"): public_tool_request,
    ("public-tool-return", "POST"): public_tool_request,
    ("auth-claim-redeem", "POST"): claim_redeem_request,
    ("admin-user-reset-password", "POST"): password_reset_request,
    ("admin-membership-erasure-approve", "POST"): erasure_approve_request,
}
