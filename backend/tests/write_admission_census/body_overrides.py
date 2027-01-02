"""Real writes for generated commands whose default body previews, changes nothing or meets no fixture state.

Each function takes the factory world, the command body (a copy) and the URL kwargs, seeds what the route
needs and returns the body to send.
"""

from datetime import timedelta

from django.utils import timezone


def _set(**values):
    def change(_world, body, _kwargs):
        return {**body, **values}

    return change


def _space_pack(world, body, _kwargs):
    from apps.makerspaces.space_pack_services import preview_pack

    checksum = preview_pack(world.actor, world.space, body["pack"])["base_checksum"]
    return {**body, "dry_run": False, "base_checksum": checksum}


def _requestable_items(_world, body, _kwargs):
    from apps.inventory.models import InventoryProduct

    InventoryProduct.objects.filter(pk__in=[item["product_id"] for item in body["items"]]).update(
        is_public=True, is_archived=False, is_consumable=False, available_quantity=10, total_quantity=20)
    return body


def _renewal_due(world, body, _kwargs):
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    from tests.events.checkin_helpers import make_member
    from apps.makerspaces.models import MakerspaceMembership

    user = make_member(world.space, username="race-renewal-member")
    membership = MakerspaceMembership.objects.get(makerspace=world.space, user=user)
    plan = MembershipPlan.objects.create(makerspace=world.space, name="Race plan", slug="race-plan",
                                         interval="monthly", amount=0, currency="inr")
    MembershipTerm.objects.create(membership=membership, plan=plan, price=0, currency="inr",
                                  starts_at=timezone.now() - timedelta(days=20),
                                  ends_at=timezone.now() + timedelta(days=5))
    return {**body, "membership_ids": [membership.pk]}


def _own_membership(world, body, _kwargs):
    from apps.makerspaces.models import MakerspaceMembership

    own = MakerspaceMembership.staff_tracks.filter(makerspace=world.space, user=world.actor).values_list("pk", flat=True)
    return {**body, "membership_ids": list(own[:1])}


def _grouping_value(world, body, _kwargs):
    from apps.groupings import services

    dimension = services.create_dimension(world.actor, world.space, name="Race level")
    value = services.create_value(world.actor, dimension, name="Race value")
    return {**body, "values": {str(dimension.pk): value.pk}}


def _operator_present(_world, body, kwargs):
    from apps.machines.models import MachineOperator

    MachineOperator.objects.get_or_create(machine_id=kwargs["pk"], user_id=kwargs["user_pk"],
                                          defaults={"access_level": "operate"})
    return body


def _product_image(_world, body, kwargs):
    from apps.shop.models import ShopProduct

    product = ShopProduct.objects.get(pk=kwargs["pk"])
    ShopProduct.objects.filter(pk=product.pk).update(image_key=f"shop/{product.makerspace_id}/race.png")
    return body


def _handle_present(world, body, _kwargs):
    from apps.makerspaces.account_profile_views import account_profile, claim_handle

    account_profile.account_profile_for(world.actor)
    claim_handle(world.actor, "race-handle")
    return body


def _design_revision(_world, body, kwargs):
    from apps.card_designs.models import CardDesign

    return {**body, "revision": CardDesign.objects.get(pk=kwargs["pk"]).revision}


def _another_persons_hours(_world, body, kwargs):
    from apps.makerspaces.models import VolunteerHourEntry
    from tests.events.checkin_helpers import make_member

    entry = VolunteerHourEntry.objects.get(pk=kwargs["entry_id"])
    volunteer = make_member(entry.makerspace, username="race-volunteer")
    VolunteerHourEntry.objects.filter(pk=entry.pk).update(member=volunteer)
    return body


def _failed_job(_world, body, kwargs):
    from apps.machines.models import MachineServiceRequest
    from apps.machines.service_workflow_failure import STAFF_DECIDE

    MachineServiceRequest._base_manager.filter(pk=kwargs["pk"]).update(  # the model's manager refuses `status`
        status=MachineServiceRequest.Status.FAILED, failure_outcome=STAFF_DECIDE)
    return body


def _published_design(world, body, kwargs):
    from apps.card_designs import designs
    from apps.card_designs.models import CardDesign

    designs.publish(world.actor, CardDesign.objects.get(pk=kwargs["pk"]))  # a CSV run prints the published version
    return {**body, "dry_run": False}


def _confirmed_activation(_world, body, _kwargs):
    return {**body, "preview": False, "confirmed": True, "due_at": (timezone.now() + timedelta(days=1)).isoformat()}


# The request reaches a tenant domain the test client's host is not; only the host check is doubled.
ANY_HOST = {("admin-makerspace-payment-connect-onboard", "POST"), ("admin-makerspace-subdomain-request", "POST")}
# A move needs encryption, brokers and versioned storage; only that check of the server is doubled.
ANY_SERVER = {("admin-makerspace-selfhost-move-request", "POST")}

BODY_OVERRIDES = {
    ("admin-machine-service-request-close-failed", "POST"): _failed_job,
    ("admin-card-design-csv-merge", "POST"): _published_design,
    ("admin-event-stage-form-activate", "POST"): _confirmed_activation,
    ("event-equipment-plan", "POST"): _set(dry_run=False),
    ("admin-event-card-settings", "PUT"): _set(extras_visible_to_organizers=True),
    ("admin-membership-summary", "PUT"): _set(opted_out=True),
    ("admin-shop-order-receipt", "POST"): _set(email="race@example.test"),
    ("admin-space-pack", "POST"): _space_pack,
    ("request-submit", "POST"): _requestable_items,
    ("admin-membership-renewal-reminders", "POST"): _renewal_due,
    ("admin-staff-cards-bulk-issue", "POST"): _own_membership,
    ("admin-membership-groupings", "PUT"): _grouping_value,
    ("admin-machine-operator-detail", "DELETE"): _operator_present,
    ("admin-shop-product-image", "DELETE"): _product_image,
    ("member-profile-handle", "DELETE"): _handle_present,
    ("admin-card-design-restore", "POST"): _design_revision,
    ("admin-volunteer-hours-decide", "POST"): _another_persons_hours,
    ("events-programme-admin-shift-signup-no-show", "POST"): _set(expected_version=2),
}
