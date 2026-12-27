import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.card_designs.image_adapter import provider
from apps.card_designs.models import MakerspaceImageAdapter
from apps.events.models import EventVenueFee
from apps.events.models_machine_booking_link import EventMachineBookingLink
from apps.events.models_website import EventPage
from apps.makerspaces.models import Station, SubdomainRequest
from apps.payments.models import ManualSettlement, Payment, PlatformStripeConnectSettings, StripeConnectOAuthState
from tests.encryption.conftest import enabled_encryption
from tests.events.orders_helpers import l6_space
from tests.events.test_event_workshop_machines import book, world as workshop_world
from tests.fixed_roles.helpers import staff_account
from tests.l3_local.helpers import card_event, card_space
from tests.makerspaces.test_kiosk_stations import kiosk_settings, kiosk_space  # noqa: F401
from tests.payments.account_helpers import make_payer
from tests.payments.test_machine_payments import payment_for, service_request
from tests.refusal_helpers_mod2b import refused
from tests.return_helpers import authenticated_client, make_space, settlement_payload


pytestmark = pytest.mark.django_db
MISSING_ID = 2_147_483_647


@pytest.fixture
def outsider():
    space = make_space("d07-1467-foreign")
    return authenticated_client(staff_account(space, "d07-1467-foreign-manager"))


@pytest.fixture
def managed_hosting(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".managed.test"
    settings.INFRA_HOSTS = {"testserver"}


def _staff_clients(space):
    local = staff_account(space, f"{space.slug}-inventory", "inventory_manager")
    manager = staff_account(space, f"{space.slug}-manager")
    return authenticated_client(local), authenticated_client(manager)


def _send(client, method, route, args, data=None):
    url = reverse(route, args=args)
    # The host middleware reads the raw Host header, which the test client omits unless it is sent.
    if method == "get":
        return client.get(url, HTTP_HOST="testserver")
    return getattr(client, method)(url, data, format="json", HTTP_HOST="testserver")


def _concealed(hidden, missing):
    refused(hidden, 404, "not_found")
    refused(missing, 404, "not_found")
    assert hidden.content == missing.content


def _off(response, kind, key, *, detail=None):
    refused(response, 404, f"{kind}_disabled")
    assert response.json() == {
        "detail": detail or f"{key} is turned off for this makerspace.",
        "code": f"{kind}_disabled",
        kind: key,
    }


def _switch_order(space, kind, key, send, missing, local, outsider, *, detail=None):
    field = f"enabled_{kind}s"
    original = getattr(space, field)
    assert key in original
    setattr(space, field, [item for item in original if item != key])
    space.save(update_fields=[field])
    _off(send(local), kind, key, detail=detail)
    _concealed(send(outsider), missing(outsider))

    setattr(space, field, original)
    space.save(update_fields=[field])
    refused(send(local), 403, "permission_denied")


@pytest.mark.parametrize("action, status", [
    ("mark-offline", Payment.Status.PAID_OFFLINE),
    ("waive", Payment.Status.WAIVED),
])
def test_machine_payment_distinguishes_staff_without_action_from_an_outsider(action, status, outsider):
    space = make_space("d07-1467-machine-pay")
    local, manager = _staff_clients(space)
    payer = make_payer("d07-1467-machine-payer", space)
    payment = payment_for(service_request(space, payer), payer)
    route = f"admin-machine-service-payment-{action}"
    body = settlement_payload() if action == "mark-offline" else {}
    payments = Payment.objects.filter(pk=payment.pk).values()
    before = payments.get()
    receipts = ManualSettlement.objects.filter(payment=payment)
    audits = AuditLog.objects.filter(makerspace=space)
    audit_count = audits.count()

    refused(_send(local, "post", route, [payment.pk], body), 403, "permission_denied")
    _concealed(_send(outsider, "post", route, [payment.pk], body),
               _send(outsider, "post", route, [MISSING_ID], body))
    assert payments.get() == before and not receipts.exists()
    assert audits.count() == audit_count

    allowed = _send(manager, "post", route, [payment.pk], body)
    assert allowed.status_code == 200, allowed.content
    assert allowed.json()["status"] == payments.get()["status"] == status
    assert receipts.count() == (1 if action == "mark-offline" else 0)


def test_stripe_onboarding_checks_payments_before_refusing_local_staff(managed_hosting, settings, outsider):
    space = make_space("d07-1467-stripe")
    space.enabled_modules = sorted({*space.enabled_modules, "payments"})
    space.save(update_fields=["enabled_modules"])
    local, manager = _staff_clients(space)
    route = "admin-makerspace-payment-connect-onboard"

    def send(client, pk=space.pk):
        return _send(client, "post", route, [pk], {})

    states = StripeConnectOAuthState.objects.filter(makerspace=space)
    audits = AuditLog.objects.filter(makerspace=space)
    audit_count = audits.count()
    _switch_order(space, "module", "payments", send, lambda client: send(client, MISSING_ID), local, outsider)
    _concealed(send(outsider), send(outsider, MISSING_ID))
    assert not states.exists() and audits.count() == audit_count

    settings.STRIPE_CONNECT_REDIRECT_URI = "https://api.managed.test/api/v1/payments/connect/callback"
    platform = PlatformStripeConnectSettings.load()
    platform.set_stripe_secret_key("sk_test_platform")
    platform.set_stripe_webhook_secret("whsec_test_platform")
    platform.stripe_connect_client_id = "ca_test_platform"
    platform.save()

    allowed = send(manager)
    assert allowed.status_code == 200, allowed.content
    assert allowed.json()["authorize_url"].startswith("https://connect.stripe.com/oauth/authorize?")
    assert states.get().initiated_by.username == f"{space.slug}-manager"
    assert audits.filter(action="payments.connect_onboarding_started").count() == 1


def test_subdomain_request_refuses_local_staff_before_creating_anything(managed_hosting, outsider):
    space = make_space("d07-1467-subdomain")
    local, manager = _staff_clients(space)
    route = "admin-makerspace-subdomain-request"
    body = {"requested_label": "d07-subdomain"}
    requests = SubdomainRequest.objects.filter(makerspace=space)
    audits = AuditLog.objects.filter(makerspace=space)
    audit_count = audits.count()

    refused(_send(local, "post", route, [space.pk], body), 403, "permission_denied")
    _concealed(_send(outsider, "post", route, [space.pk], body),
               _send(outsider, "post", route, [MISSING_ID], body))
    assert not requests.exists() and audits.count() == audit_count

    allowed = _send(manager, "post", route, [space.pk], body)
    assert allowed.status_code == 201, allowed.content
    assert allowed.json()["id"] == requests.get().pk
    assert requests.get().requested_label == body["requested_label"]
    assert audits.filter(action="makerspace.subdomain_requested").count() == 1


@pytest.mark.parametrize("method, route, status", [
    ("get", "admin-event-venue-fee", "configured"),
    ("put", "admin-event-venue-fee", "configured"),
    ("post", "admin-event-venue-fee-charge", "free"),
])
def test_venue_fee_feature_answers_before_event_authority(method, route, status, outsider):
    space = l6_space("d07-1467-venue")
    local, manager = _staff_clients(space)
    event = card_event(space)
    payer = make_payer("d07-1467-venue-payer", space)
    fees = EventVenueFee.objects.filter(event=event)
    if method != "put":
        fees.create(makerspace=space, event=event, payer=payer, mode="free")
    body = {"payer_id": payer.pk, "mode": "free"} if method == "put" else {}
    before = list(fees.values())

    def send(client, pk=event.pk):
        return _send(client, method, route, [pk], body)

    _switch_order(space, "feature", "events.venue_fees", send, lambda client: send(client, MISSING_ID),
                  local, outsider, detail="This events feature is turned off.")
    assert list(fees.values()) == before

    allowed = send(manager)
    assert allowed.status_code == 200, allowed.content
    assert allowed.json()["id"] == fees.get().pk
    assert allowed.json()["status"] == fees.get().status == status


@pytest.mark.parametrize("method", ["get", "put"])
def test_event_website_feature_answers_before_event_authority(method, outsider):
    space = l6_space("d07-1467-website", features=("events.website",))
    local, manager = _staff_clients(space)
    event = card_event(space)
    body = {"revision": 0, "sections": [], "sessions": [], "tagline": "Workshop site"}

    def send(client, pk=event.pk):
        return _send(client, method, "admin-event-website-content", [pk], body)

    _switch_order(space, "feature", "events.website", send, lambda client: send(client, MISSING_ID),
                  local, outsider, detail="This events feature is turned off.")
    assert not EventPage.objects.filter(event=event).exists()

    allowed = send(manager)
    assert allowed.status_code == 200, allowed.content
    assert allowed.json()["revision"] == (2 if method == "put" else 0)


@pytest.mark.parametrize("method", ["get", "post"])
def test_workshop_machines_module_answers_before_event_authority(method, outsider):
    space, manager, member, event, _, times = workshop_world("d07-1467-workshop")
    local = authenticated_client(staff_account(space, "d07-1467-workshop-inventory", "inventory_manager"))
    booking = book(times[0], member, event) if method == "post" else None
    body = {"booking_id": booking.pk} if booking else {}
    route = "admin-event-workshop-machines"

    def send(client, args=(space.pk, event.pk)):
        with enabled_encryption():
            return _send(client, method, route, args, body)

    _switch_order(space, "module", "machines", send, lambda client: send(client, [MISSING_ID, MISSING_ID]),
                  local, outsider)
    assert not EventMachineBookingLink.objects.filter(event=event).exists()

    allowed = send(authenticated_client(manager))
    if method == "post":
        assert allowed.status_code == 201, allowed.content
        assert allowed.json()["current_booking_id"] == booking.pk
    else:
        assert allowed.status_code == 200, allowed.content
        assert allowed.json()["results"] == []


@pytest.mark.parametrize("method", ["get", "post"])
def test_kiosk_feature_answers_before_makerspace_authority(method, outsider):
    space = kiosk_space("d07-1467-kiosk")
    local, manager = _staff_clients(space)
    body = {"name": "Front desk", "kind": "handover"}

    def send(client, pk=space.pk):
        return _send(client, method, "admin-kiosk-station-list-create", [pk], body)

    _switch_order(space, "feature", "inventory.kiosk", send, lambda client: send(client, MISSING_ID), local, outsider)
    stations = Station.objects.filter(makerspace=space)
    assert not stations.exists()

    allowed = send(manager)
    if method == "post":
        assert allowed.status_code == 201, allowed.content
        assert allowed.json()["id"] == stations.get().pk
    else:
        assert allowed.status_code == 200, allowed.content
        assert allowed.json() == {"count": 0, "next": None, "previous": None, "results": []}


@pytest.mark.parametrize("method, route", [
    ("get", "admin-image-adapter"),
    ("patch", "admin-image-adapter"),
    ("post", "admin-image-adapter-test"),
])
def test_image_adapter_feature_answers_before_makerspace_authority(method, route, outsider, monkeypatch):
    space = card_space("d07-1467-image-adapter", features=("cards.photo_cutout",))
    local, manager = _staff_clients(space)
    adapters = MakerspaceImageAdapter.objects.filter(makerspace=space)
    body = {"use_platform_provider": False} if method == "patch" else {}
    if method == "post":
        row = MakerspaceImageAdapter(makerspace=space, provider_url="https://eraser.example.test")
        row.set_secret("test-provider-secret")
        row.save()
        monkeypatch.setattr(provider.client, "test_connection", lambda config: {"ok": True})
    before = list(adapters.values())

    def send(client, pk=space.pk):
        return _send(client, method, route, [pk], body)

    _switch_order(space, "feature", "cards.photo_cutout", send, lambda client: send(client, MISSING_ID), local, outsider)
    assert list(adapters.values()) == before

    allowed = send(manager)
    assert allowed.status_code == 200, allowed.content
    if method == "post":
        assert allowed.json()["ok"] is adapters.get().last_test_ok is True
    else:
        assert allowed.json()["use_platform_provider"] is (method == "get")
