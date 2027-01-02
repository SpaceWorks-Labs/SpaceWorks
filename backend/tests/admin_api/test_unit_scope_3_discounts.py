"""unit-scope-3 F1 (decision 2242): member discounts are changed by whole-space staff only.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse

from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, MONEY, SPACE, forbids, limits, refused, three,
)


def test_a_change_is_refused_before_the_rule_is_looked_up(limits, monkeypatch):
    from apps.payments import views_pricing_discounts as discounts
    monkeypatch.setattr(discounts, "_space", lambda *args: SPACE)
    request = NS(user=ACTOR, data={})
    assert discounts._write_space(request, 7) is SPACE
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert refused(discounts._write_space, request, 7)
    assert refused(discounts.DiscountDetailView()._rule, request, 7, 1)
    assert refused(discounts.DiscountArchiveView().post, request, 7, 1)


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_reads_their_units_discounts_and_changes_none():
    from apps.payments.models import PriceDiscount
    world, lead, boss, unlimit = three("us3-disc", *MONEY)
    rule = lambda name, **fields: PriceDiscount.objects.create(  # noqa: E731
        makerspace=world.space, name=name, percent_bps=1000, created_by=world.boss, **fields)
    everyone = rule("All", audience="all_members")
    mine = rule("Near", audience="member", member=world.near.user)
    theirs = rule("Far", audience="member", member=world.far.user)
    url = world.url("pricing-discounts")
    ids = lambda client: {row["id"] for row in client.get(url).json()}  # noqa: E731
    assert ids(lead) == {everyone.pk, mine.pk} and ids(boss) == {everyone.pk, mine.pk, theirs.pk}
    assert forbids(lead.post(url, {"name": "X", "audience": "member", "member": world.far.user_id,
                                   "percent_bps": 500}, format="json"))
    # Their own unit's rule, a far one and a missing one read the same: nothing can be probed.
    for pk in (mine.pk, theirs.pk, 999999):
        one = reverse("pricing-discounts", kwargs={"makerspace_id": world.space.pk}) + f"/{pk}"
        assert forbids(lead.patch(one, {"name": "Taken"}, format="json"))
        assert forbids(lead.post(f"{one}/archive"))
    theirs.refresh_from_db()
    assert theirs.name == "Far" and theirs.archived_at is None
    assert boss.patch(f"{url}/{theirs.pk}", {"name": "Changed"}, format="json").status_code == 200
    unlimit()
    assert ids(lead) == {everyone.pk, mine.pk, theirs.pk}
