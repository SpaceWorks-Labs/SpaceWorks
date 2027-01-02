"""Time probes for renewal review, sponsorship options and seed timestamps."""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from django.db import transaction

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def renew_admission(invoke, case, patch):
    from django.http import Http404
    from rest_framework.views import exception_handler

    from tests.accounts.account_factories import make_membership
    from tests.return_helpers import make_issued_request, make_product

    world, end = seed_world(case.now), case.bounds[1]
    loan = make_issued_request(world.space, world.actor, [(make_product(world.space), 1)])
    make_membership(loan.requester, world.space)
    view = NS(request=NS(user=loan.requester), kwargs={"pk": loan.pk})
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        assert invoke(view, world.space.pk) is None
    for actor, pk in ((world.actor, loan.pk), (loan.requester, loan.pk + 1)):
        with pytest.raises(Http404) as refused:
            invoke(NS(request=NS(user=actor), kwargs={"pk": pk}), world.space.pk)
        response = exception_handler(refused.value, {})
        assert (response.status_code, response.data["detail"].code) == (404, "not_found")


def review_covered(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.makerspaces.models import MembershipTerm

    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        world = mk_world(case)
        MembershipTerm.objects.filter(pk=world.term.pk).update(renewal_covered_at=end - timedelta(days=1))
        term = MembershipTerm.objects.get(pk=world.term.pk)
        freeze(patch, at)
        with transaction.atomic():
            assert invoke(term, world.actor) is None
        term.refresh_from_db()
        assert term.renewal_credit_review_at == at
        assert term.renewal_covered_at == end - timedelta(days=1)
        freeze(patch, at + EDGE)
        with transaction.atomic():
            assert invoke(term, world.actor) is None
        term.refresh_from_db()
        assert term.renewal_credit_review_at == at
        assert AuditLog.objects.filter(makerspace=world.space, target_id=str(term.pk),
                                       action="membership.renewal_credit_review_opened").count() == 1


def sponsor_events(case, patch):
    from django.urls import reverse

    from apps.events.models import Event
    from apps.payments.donations.models import Sponsor
    from tests.return_helpers import authenticated_client

    world, end = seed_world(case.now), case.bounds[1]
    sponsor = Sponsor.objects.create(makerspace=world.space, name="Sponsor", created_by=world.actor)
    starts = (end - EDGE, end, end + timedelta(hours=1))
    events = [Event.objects.create(makerspace=world.space, title=f"Option {index}", starts_at=at,
                                   ends_at=at + timedelta(hours=2), status="published") for index, at in enumerate(starts)]
    earlier, boundary, future = [row.pk for row in events]
    client = authenticated_client(world.actor)
    url = reverse("admin-sponsor-charge-event-options", kwargs={"makerspace_id": world.space.pk, "pk": sponsor.pk})
    for at, expected in ((end - EDGE, [earlier, boundary, future]), (end, [boundary, future, earlier]),
                         (end + EDGE, [future, boundary, earlier])):
        freeze(patch, at)
        response = client.get(url)
        assert (response.status_code, response.data.get("code")) == (200, None)
        assert [int(item["id"]) for item in response.data["results"]] == expected


def overlap_clocks(invoke, case, patch):
    from apps.accounts.models import User
    from apps.accounts.models_mfa import UserMFA
    from apps.operations.management.commands.seed_e2e import Command

    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        result = invoke(Command(), uuid4().hex[:10])
        admin = User.objects.get(username=result["control"]["username"])
        person = User.objects.get(email=result["enrollment"]["email"])
        assert UserMFA.objects.get(user=admin).enabled_at == at
        assert person.email_verified_at == at
        assert len(set(result["enrollment"]["refresh"])) == 8


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("tenant_migration.http_tenant_authority", "_member_renew", renew_admission),
        ("makerspaces.membership_renewal_credit", "restore_covered_renewal", review_covered),
        ("operations.management.commands.seed_e2e", "Command._overlap_accounts", overlap_clocks),
    )
}
CASES[key("payments.donations.views_sponsors", "ChargeEventOptionsView.get")] = sponsor_events
DATABASE_CASES = set(CASES)
