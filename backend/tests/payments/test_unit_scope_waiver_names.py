"""sensitive-routes F2 (decision 2344): the fee waivers of a loan name no colleague of another unit.

The case marked `django_db` needs PostgreSQL; the other does not.
"""
from types import SimpleNamespace as NS

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.makerspaces import colleague_names
from apps.payments.models_pricing_rules import LoanFeeWaiver
from apps.payments.pricing.serializers_rules import LoanFeeWaiverSerializer
from tests.admin_api.unit_scope_3_support import A, ACTOR, MONEY, limits, three  # noqa: F401

NEAR, FAR = 4, 9


@pytest.mark.parametrize("held", [A.RETURN_REQUEST, A.ISSUE_REQUEST, A.VIEW_FINANCE])
def test_a_waiver_names_only_a_known_colleague_whatever_opened_the_loan(held, limits, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(colleague_names, "visible_user_ids", lambda actor, space_id, action:
                        asked.append((space_id, action)) or ({NEAR} if action in limits.narrow else None))
    monkeypatch.setattr("apps.accounts.pii_presentation.is_platform_superadmin", lambda viewer: False)
    limits.held = {held}
    rows = [LoanFeeWaiver(pk=pk, makerspace_id=7, request_id=1, created_by=User(pk=pk, display_name=f"Name {pk}"),
                          created_at=timezone.now(), revokes_id=1, reason="Goodwill") for pk in (ACTOR.pk, NEAR, FAR)]

    def read():
        data = LoanFeeWaiverSerializer(rows, many=True, context={"request": NS(user=ACTOR)}).data
        return [(row["created_by"], row["created_by_name"]) for row in data]
    everyone = [(pk, f"Name {pk}") for pk in (ACTOR.pk, NEAR, FAR)]
    assert read() == everyone
    limits.narrow = {held}
    asked.clear()
    assert read() == [*everyone[:2], (None, "A colleague")]
    assert asked == [(7, held)]  # once a page


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_reads_no_name_of_who_waived_in_either_route():
    from tests.return_helpers import make_issued_request, make_product
    world, lead, boss, unlimit = three("waiver-names", *MONEY)
    loan = make_issued_request(world.space, world.boss, [(make_product(world.space), 1)])
    LoanFeeWaiver.objects.create(makerspace=world.space, request=loan, reason="Goodwill", created_by=world.boss)
    charges = world.url("loan-charges", request_id=loan.pk)

    def read(client):
        answers = client.get(charges), client.get(charges.replace("/charges", "/fee-waivers"))
        assert [answer.status_code for answer in answers] == [200, 200]
        rows = [answers[0].json()["waivers"][0], answers[1].json()[0]]
        return {(row["created_by"], row["created_by_name"]) for row in rows}
    name = world.boss.display_name or world.boss.get_full_name() or world.boss.username
    assert read(lead) == {(None, "A colleague")}
    assert read(boss) == {(world.boss.pk, name)}
    unlimit()
    assert read(lead) == {(world.boss.pk, name)}
