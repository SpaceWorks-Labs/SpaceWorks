"""The new surfaces participate in the real route and source-gate inventories."""

import pytest
from drf_spectacular.generators import SchemaGenerator

pytestmark = pytest.mark.django_db


def test_new_claim_routes_and_policy_hooks_pass_the_complete_guard():
    from apps.accounts.claim_route_guard import validate_claim_route_matrix
    validate_claim_route_matrix()


def test_bounce_ingress_is_a_declared_anonymous_tenant_writer():
    from apps.tenant_migration.gate_policy_http import HTTP_ANONYMOUS_PARTICIPANTS
    from apps.tenant_migration.source_gate_guards import validate_source_gate_coverage

    anonymous = {entry.target for entry in validate_source_gate_coverage()["http"]}
    assert {
        "apps.integrations.views_bounce.BounceWebhookView.post",
        "apps.integrations.views_bounce.ProviderBounceWebhookView.post",
    } <= anonymous & HTTP_ANONYMOUS_PARTICIPANTS.keys()


def test_legacy_whatsapp_ingress_replays_frozen_tenant_after_reopen(settings):
    from cryptography.fernet import Fernet
    from django.utils import timezone

    from apps.accounts.models import User
    from apps.integrations.models_endpoints import ChannelConfiguration
    from apps.integrations.notification_ingress import accept_legacy, process
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    from tests.messaging.canonical_helpers import verified_endpoint
    from tests.return_helpers import make_space
    from tests.tenant_migration.source_gate_helpers import close_gate

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    user = User.objects.create_user(username="legacy-inbound", phone_e164="+14155552671")
    spaces = [make_space(f"legacy-inbound-{index}") for index in range(3)]
    sender_key = "meta:101:102"
    endpoints = [verified_endpoint(user, ChannelConfiguration.objects.create(
        makerspace=space, channel="whatsapp", provider="meta", sender_key=sender_key,
    )) for space in spaces]
    gate = close_gate(spaces[1], user)
    moment = timezone.now().replace(microsecond=0)
    receipt = accept_legacy(channel="whatsapp", provider="meta", sender_key=sender_key, kind="inbound",
        dedupe_id="wamid.legacy-inbound", payload={"destination": user.phone_e164, "timestamp": str(int(moment.timestamp()))})

    receipt.refresh_from_db()
    assert (receipt.state, receipt.last_error, receipt.protection_applied) == (
        "held", "correlation_or_tenant_hold", True,
    )
    for endpoint in endpoints:
        endpoint.refresh_from_db()
    assert [endpoint.last_inbound_at for endpoint in endpoints] == [moment, None, moment]

    SourceMigrationGate.objects.filter(pk=gate.pk).update(state="open", owner_id=None)
    assert process(receipt.pk) is True
    receipt.refresh_from_db()
    assert (receipt.state, receipt.last_error, receipt.protection_applied) == ("processed", "", True)
    for endpoint in endpoints:
        endpoint.refresh_from_db()
    assert [endpoint.last_inbound_at for endpoint in endpoints] == [moment, moment, moment]


def test_wp3_openapi_declares_requests_responses_and_errors():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    operations = {
        '/api/v1/integrations/makerspace/{makerspace_id}/bounce-webhook': ('post',),
        '/api/v1/integrations/makerspace/{makerspace_id}/timing-policy': ('get', 'patch'),
        '/api/v1/notifications/broadcasts/{makerspace_id}': ('get', 'post'),
        '/api/v1/notifications/announcements/{makerspace_id}': ('get',),
        '/api/v1/admin/spaces/{id}/recurring-bookings/': ('post',),
        '/api/v1/public/{makerspace_slug}/my-bookings/{public_token}/reschedule/': ('post',),
        '/api/v1/public/{makerspace_slug}/my-bookings/calendar/': ('get', 'post', 'delete'),
    }
    for path, methods in operations.items():
        for method in methods:
            operation = schema['paths'][path][method]
            # Decision 1119(c): the signed bounce callback answers a missing space as 403, so it declares no 404.
            required = {'400', '403'} if path.endswith('/bounce-webhook') else {'400', '403', '404'}
            assert required <= operation['responses'].keys(), (path, method)
            if method in {'post', 'patch'} and 'calendar/' not in path:
                assert 'requestBody' in operation, (path, method)
            assert any(code.startswith('2') for code in operation['responses'])
