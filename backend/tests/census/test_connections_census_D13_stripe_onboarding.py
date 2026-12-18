"""The locked Connect service reads the payment rail switch before issuing state."""
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.fernet import Fernet
from django.db import transaction

from apps.audit.models import AuditLog
from apps.makerspaces.guards import SurfaceOff
from apps.payments.connect import create_onboarding
from apps.payments.models import PlatformStripeConnectSettings, StripeConnectOAuthState
from tests.census.assertions_census_D07 import rollback_block
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world
from tests.fixed_roles.helpers import staff_account

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments_ledger]


def test_connect_onboarding_reads_locked_payment_switch_before_creating_state(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    space = world("d13-connect-onboarding", {"payments"})
    actor = staff_account(space, "d13-connect-manager", "space_manager")
    redirect = "https://api.example.test/api/v1/payments/connect/callback"
    settings.STRIPE_CONNECT_REDIRECT_URI = redirect
    platform = PlatformStripeConnectSettings.load()
    platform.set_stripe_secret_key("sk_test_d13")
    platform.set_stripe_webhook_secret("whsec_test_d13")
    platform.stripe_connect_client_id = "ca_d13"
    platform.save()
    states = StripeConnectOAuthState.objects.filter(makerspace=space)
    audits = AuditLog.objects.filter(makerspace=space, action="payments.connect_onboarding_started")

    def call():
        try:
            with rollback_block():
                url = urlsplit(create_onboarding(space, actor))
                query = parse_qs(url.query)
                raw_state, = query.pop("state")
                assert (url.scheme, url.netloc, url.path) == ("https", "connect.stripe.com", "/oauth/authorize")
                assert query == {"response_type": ["code"], "client_id": ["ca_d13"],
                                 "redirect_uri": [redirect], "scope": ["read_write"]}
                state = states.get()
                assert (state.initiated_by_id, state.state_digest) == (actor.pk, sha256(raw_state.encode()).hexdigest())
                assert (audits.get().actor_id, audits.get().target_id) == (actor.pk, str(space.pk))
                transaction.set_rollback(True)
        except SurfaceOff as exc:
            return exc.status_code, exc.detail["code"], exc.detail["module"]
        return "authorization_state_created"

    reader_cycle(
        space, "payments", call, expected_on="authorization_state_created",
        expected_off=(404, "module_disabled", "payments"),
        readers={("apps/payments/connect.py", "create_onboarding")},
        retained=(states, audits),
    )
