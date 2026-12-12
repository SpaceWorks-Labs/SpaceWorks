"""Round 33 lane C, shard 10 (decisions 627, 760, 1016): payments - the Connect callback state TTL and the collection-sheet receipt stamp.

A persisted New York world (``mk_world``). The OAuth state comes from the real ``connect.create_onboarding`` (10 elapsed minutes of life); the charge comes from the real
``services.create_payment`` and is settled through ``reconcile_payments`` with a ``ManualSettlement`` receipt, never by an insert.

* ``payments_rail.views_connect.StripeConnectCallbackView.get``  the callback consumes the state only while ``expires_at > now`` (strict): consumed at ``created + 10 min - 1us``, left alone at ``+ 10 min``
* ``payments.collection_sheet._record_row``  a row with no ``received_at`` carries the call instant as its receipt date (filed through ``reconcile_payments`` as a settlement proposal while ``billing.maker_checker`` is on); an explicit one is kept
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from django.db import transaction
from rest_framework.test import APIRequestFactory

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r33c_09_census_D04 import subject_request
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

TTL = timedelta(minutes=10)


def callback_ttl(invoke, case, patch):
    from django.conf import settings
    from apps.payments import connect
    from apps.payments.models import StripeConnectOAuthState
    from apps.payments_rail.views_connect import StripeConnectCallbackView
    world = mk_world(case)
    patch.setattr("apps.payments_rail.views_connect.hosts_other_spaces", lambda: True)
    patch.setattr(connect.PlatformStripeConnectSettings, "load", classmethod(lambda cls: NS(is_configured=True, stripe_connect_client_id="ca_census")))
    patch.setattr(settings, "STRIPE_CONNECT_REDIRECT_URI", "https://example.test/connect/callback", raising=False)
    born = case.bounds[1]
    for at, consumed in ((born + TTL - EDGE, True), (born + TTL, False)):
        freeze(patch, born)
        url = connect.create_onboarding(world.space, world.actor)
        raw = parse_qs(urlparse(url).query)["state"][0]
        row = StripeConnectOAuthState.objects.get(state_digest=connect.state_digest(raw))
        assert row.expires_at == born + TTL, (case.name, row.expires_at)
        freeze(patch, at)
        request = APIRequestFactory().get("/", {"state": raw})  # no code: a live state ends in the staff redirect, an expired one in the plain one
        response = StripeConnectCallbackView.as_view()(request)
        assert response.status_code == 302, (case.name, at, response.status_code)
        assert (StripeConnectOAuthState.objects.get(pk=row.pk).consumed_at is not None) is consumed, (case.name, at)


def record_row(invoke, case, patch):
    from apps.payments import collection_sheet
    from apps.payments.models import Payment
    from apps.payments.models_settlement import SettlementConfirmation
    from apps.payments.services import create_payment
    world = mk_world(case)
    end = case.bounds[1]
    for at, explicit in ((end - EDGE, None), (end, None), (end, end - 3 * timedelta(days=1))):
        freeze(patch, at)
        request = subject_request(world, uuid4().hex[:4])
        payment = create_payment(makerspace=world.space, subject_type="membership_request", subject_id=request.pk, member=request.user,
                                 amount=Decimal("10"), currency="usd", created_by=world.actor)
        row = {"payment_id": payment.pk, "method": "cash", "reference": "slip-" + uuid4().hex[:6]}
        if explicit is not None:
            row["received_at"] = explicit
        with transaction.atomic():
            result = invoke(world.actor, world.space, row)
        # The world keeps ``billing.maker_checker`` on, so the row is FILED as a proposal (the charge stays pending); the receipt date it carries is the one under test.
        assert result == collection_sheet.AWAITING, (case.name, at, result)
        assert Payment.objects.get(pk=payment.pk).status == "pending"
        proposal = SettlementConfirmation.objects.get(payment_id=payment.pk)
        assert proposal.received_at == (explicit or at), (case.name, at, proposal.received_at)


_K = (("payments_rail.views_connect", "StripeConnectCallbackView.get", callback_ttl), ("payments.collection_sheet", "_record_row", record_row))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset({key("payments_rail.views_connect", "StripeConnectCallbackView.get")})  # an HTTP read: autocommit, no held gate lock
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
