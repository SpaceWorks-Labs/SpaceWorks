"""All unsafe contracts in the shared object registry, on both real transports.

Each command gets a committed world with no fixture transaction around HTTP.
The registry supplies subjects/statuses; this independent table supplies actions.
"""
import pytest
from decimal import Decimal
from django.db import connection
from django.test import TransactionTestCase

from tests.census.audit_contract_census_D11 import assert_delta, audit_rows
from tests.census.completion_worlds_census_D11 import warm_browser
from tests.census.fixtures_census_D02 import seed_context
from tests.events.conftest import event_test_host  # noqa: F401 - actual platform test host
from tests.modules.switch_matrix_object_contracts import MODULES, OPERATIONS
from tests.modules.switch_matrix_object_helpers import object_world, request, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch

pytestmark = pytest.mark.area_audit
WRITES = tuple(op for op in OPERATIONS if op.method not in {"GET", "HEAD", "OPTIONS"})
EXPECTED = {
    ("events-programme-admin-certificate-signatories", "POST"): ["event.certificate_signatory_saved"],
    ("events-programme-admin-certificate-signatory-detail", "DELETE"): ["event.certificate_signatory_removed"],
    ("events-programme-admin-certificate-signatory-policy", "POST"): [],
    ("admin-event-tickets", "POST"): ["event.ticket_created"],
    ("admin-event-invites", "POST"): ["event.invite_created"],
    ("admin-event-promos", "POST"): ["event.promo_created"],
    ("admin-event-addon-detail", "PATCH"): ["event.addon_updated"],
    ("admin-event-addon-detail", "DELETE"): ["event.addon_deleted"],
    ("admin-event-sales-settings", "PUT"): ["event.sales_settings_updated"],
    ("admin-event-check-in-station", "DELETE"): [],
    ("admin-event-website-content", "PUT"): ["event.website_saved"],
    ("admin-event-card-settings", "PUT"): ["event_card.extras_access_changed"],
    ("admin-bookable-space-detail", "PATCH"): ["booking.space_updated"],
    ("admin-bookable-space-booking-rules", "PATCH"): ["booking.space_rules_updated"],
    ("admin-booking-website", "PUT"): ["booking.website_saved"],
    ("admin-booking-website-release", "POST"): ["booking.website_released"],
    ("container-detail", "PATCH"): ["container.updated"],
    ("admin-machine-detail", "PATCH"): ["machine.updated"],
    ("admin-machine-tagout", "POST"): ["machine_downtime.started"],
    ("admin-shop-product", "PATCH"): ["shop.product_updated"],
    ("admin-shop-product", "DELETE"): ["shop.product_archived"],
    ("admin-shop-variant", "DELETE"): ["shop.variant_archived"],
    ("admin-shop-variant-stock", "POST"): ["shop.stock_restocked"],
}
EXEMPTIONS = {
    ("admin-event-check-in-station", "DELETE"):
        "No binding/credential exists in this subject; services_station.disable returns None without a change.",
    ("events-programme-admin-certificate-signatory-policy", "POST"):
        "Existing false policy is saved as false; signatory_commands.set_approval_required emits only on change.",
}


def test_every_shared_object_write_has_an_exact_action_contract():
    assert {(op.name, op.method) for op in WRITES} == set(EXPECTED)
    assert len(WRITES) == len(EXPECTED)
    assert {key for key, actions in EXPECTED.items() if not actions} == set(EXEMPTIONS)
    assert all(reason.strip() and "\n" not in reason for reason in EXEMPTIONS.values())


def check_effect(op, objects, response):
    """Pin the persisted result, including no-op subjects, beyond the audit count."""
    from apps.events.certificates.models import EventCertificatePublicationPolicy
    from apps.events.certificates.signatory_models import EventCertificateSignatory
    from apps.events.models import EventInvite, EventPromoCode, EventTicketType
    from apps.events.models_orders import EventSalesSettings
    from apps.events.models_id_cards import EventCardSettings
    from apps.events.models_station import EventStationBinding
    from apps.bookings.serializers_space_write import BookableSpaceBookingRulesSerializer
    from apps.shop.models import ShopStockMovement

    name, method, row = op.name, op.method, objects[op.target]
    if "certificate-signator" in name:
        if name.endswith("policy"):
            assert EventCertificatePublicationPolicy.objects.get(event=row).signatory_approval_required is False
        elif method == "DELETE":
            assert EventCertificateSignatory.objects.filter(event=row).count() == 0
        else:
            assert list(EventCertificateSignatory.objects.filter(event=row).values_list("slot", "name")) == [
                (1, "Changed signatory")]
    elif name in {"admin-event-tickets", "admin-event-invites", "admin-event-promos"}:
        model = {"admin-event-tickets": EventTicketType, "admin-event-invites": EventInvite,
                 "admin-event-promos": EventPromoCode}[name]
        assert model.objects.filter(event=row).count() == 1
        created = model.objects.get(event=row)
        assert created.makerspace_id == row.makerspace_id
        for key, value in op.body:
            actual = getattr(created, key)
            assert actual == (Decimal(value) if isinstance(actual, Decimal) else value)
    elif name == "admin-event-sales-settings":
        assert EventSalesSettings.objects.get(event=row).updated_by_id == response.wsgi_request.user.pk
    elif name == "admin-event-card-settings":
        assert EventCardSettings.objects.get(event=row).extras_visible_to_organizers is True
    elif name == "admin-event-check-in-station":
        assert EventStationBinding.objects.filter(event=row).count() == 0
        assert response.data == {"configured": False}
    elif "website" in name:
        page = objects["event_page" if op.target == "event" else "room_page"]
        page.refresh_from_db()
        assert page.revision == 2
        if name.endswith("release"):
            assert page.released is True
        else:
            assert page.sections.count() == 0
    elif name == "admin-bookable-space-booking-rules":
        row.refresh_from_db()
        assert response.data == BookableSpaceBookingRulesSerializer(row).data
    elif method == "DELETE" and op.target == "addon":
        assert type(row).objects.filter(pk=row.pk).count() == 0
    elif method == "DELETE":
        row.refresh_from_db()
        assert row.is_active is False and row.archived_at is not None
        if op.target == "shop_product":
            variant = objects["shop_variant"]
            variant.refresh_from_db()
            assert variant.is_active is False and variant.archived_at == row.archived_at
    elif name == "admin-machine-tagout":
        # The 201 body is the machine's tag-out STATE (no `id`): one open tag-out period, started with the given reason.
        from apps.machines import tagout
        from apps.machines.models import MachineDowntime
        period = MachineDowntime.objects.get(machine=row, kind=tagout.KIND, ended_at__isnull=True)
        assert (period.reason, response.data["tagged_out"], response.data["current"]["id"]) == (
            "Switch proof", True, period.pk)
    elif name == "admin-shop-variant-stock":
        row.refresh_from_db()
        assert row.on_hand == 1
        movement = ShopStockMovement.objects.get(variant=row)
        assert (movement.kind, movement.quantity, movement.balance_after) == ("restock", 1, 1)
    else:
        row.refresh_from_db()
        assert response.data["id"] == row.pk
        for key, value in op.body:
            assert getattr(row, key) == value


class ObjectAuditCases:
    def setUp(self):
        super().setUp()
        self.enterContext(seed_context(transactional=True))
        from apps.encryption.models import PiiGlobalWriteFence
        from apps.events.certificates.models import EventCertificatePublicationPolicy
        # TransactionTestCase flushes migration-seeded rows. The suite's restoring
        # fixture requires a django_db marker, which these unittest classes lack.
        # Restore the singleton, never reopen a fence that was explicitly closed.
        fence, _created = PiiGlobalWriteFence.objects.get_or_create(pk=1)
        assert fence.state == "open"
        self.space, self.api, self.subjects = object_world(self.native)
        if not self.native:
            warm_browser(self.api, self.subjects["batch"].created_by)
        # An unchanged-setting probe must start with an existing policy. Otherwise
        # the production get_or_create creates an unaudited row (tested separately).
        EventCertificatePublicationPolicy.objects.create(event=self.subjects["event"])

    def send(self, op):
        assert connection.get_autocommit() and not connection.in_atomic_block, "D11 HTTP needs committed setup (613)"
        return request(self.api, op, self.subjects)

    def prove(self, op):
        key = MODULES[op.target]
        original = switch(self.space, key)
        before = audit_rows()
        with no_domain_writes():
            response = self.send(op)
        assert response_pair(response) == (404, op.module_code), getattr(response, "data", None)
        assert_delta(before, [])
        switch(self.space, key, original=original)
        before = audit_rows()
        response = self.send(op)
        assert response_pair(response) == (op.status, op.code), getattr(response, "data", None)
        check_effect(op, self.subjects, response)
        assert_delta(before, EXPECTED[(op.name, op.method)])

    def test_changed_signatory_policy_emits_once(self):
        from apps.accounts.models import User
        from apps.events.certificates.models import EventCertificatePublicationPolicy
        from apps.events.certificates.signatory_models import EventCertificateSignatory
        event = self.subjects["event"]
        actor = User.objects.get(username="sx-real-object-manager")
        # Keep the starting approval policy valid: every signatory has an account.
        EventCertificateSignatory.objects.filter(event=event).update(member=actor)
        EventCertificatePublicationPolicy.objects.filter(event=event).update(signatory_approval_required=True)
        op = next(op for op in WRITES if op.name.endswith("signatory-policy"))
        before = audit_rows()
        response = self.send(op)
        assert response_pair(response) == (200, None)
        assert EventCertificatePublicationPolicy.objects.get(event=event).signatory_approval_required is False
        assert_delta(before, ["event.certificate_signatory_approval_policy_changed"])

    def test_configured_station_disable_emits_once(self):
        from cryptography.fernet import Fernet
        from apps.accounts.models import User
        from apps.events.services_station import rotate
        event = self.subjects["event"]
        actor = User.objects.get(username="sx-real-object-manager")
        with self.settings(API_CLIENT_ENC_KEY=Fernet.generate_key().decode("ascii"),
                           EVENT_STATION_PIN_PEPPER="d11-test-only-station-pepper-32-bytes"):
            credential, _pin = rotate(event, actor=actor)
        op = next(op for op in WRITES if op.name == "admin-event-check-in-station")
        before = audit_rows()
        response = self.send(op)
        assert response_pair(response) == (200, None)
        credential.refresh_from_db()
        assert credential.is_enabled is False
        assert response.data["enabled"] is False
        assert_delta(before, ["event.station_disabled"])


class TestBrowserObjectAudits(ObjectAuditCases, TransactionTestCase):
    native = False


class TestNativeObjectAudits(ObjectAuditCases, TransactionTestCase):
    native = True


def operation_test(op):
    def test(self):
        self.prove(op)
    return test


for _cls in (TestBrowserObjectAudits, TestNativeObjectAudits):
    for _op in WRITES:
        setattr(_cls, "test_" + _op.method.lower() + "_" + _op.name.replace("-", "_"), operation_test(_op))

# pytest collects module-level unittest aliases, including this loop variable.
del _cls, _op
