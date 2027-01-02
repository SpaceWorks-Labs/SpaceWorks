"""sensitive-routes F1 (decisions 2304, 2344): loan and custody histories say "A colleague" for staff of another unit.

The case marked `django_db` needs PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.hardware_requests.timeline_service_names import hide_colleagues
from apps.hardware_requests.timeline_service_requests import _event
from apps.makerspaces import colleague_names
from tests.admin_api.unit_scope_3_support import A, ACTOR, limits, three  # noqa: F401

NEAR, FAR, BORROWER = 4, 9, 11
HIDDEN = {"username": "A colleague", "role": ""}


@pytest.fixture
def unit(limits, monkeypatch):  # noqa: F811
    limits.asked = 0

    def visible(actor, space_id, action):
        assert (actor, space_id) == (ACTOR, 7)
        limits.asked += 1
        return {NEAR} if action in limits.narrow else None
    monkeypatch.setattr(colleague_names, "visible_user_ids", visible)
    return limits


def _user(pk):
    return User(pk=pk, username=f"user{pk}", role="user")


def _page():
    people = [_event("box_scan", None, _user(pk), 1, {}) for pk in (ACTOR.pk, NEAR, FAR, BORROWER)]
    return [*people, _event("asset_outcome", None, None, 1, {}),
            _event("problem_report", None, None, 1, {"resolved_by": {"id": FAR, "username": "user9", "role": "user"}}),
            _event("problem_report", None, None, 1, {"resolved_by": None}),
            *(_event("audit", None, None, 1, {"meta": {"uploaded_by_id": pk, "stage": "issue"}}) for pk in (NEAR, FAR))]


def _read(page):
    return ([row["actor"] for row in page[:5]], [row["detail"]["resolved_by"] for row in page[5:7]],
            [row["detail"]["meta"] for row in page[7:]])


def _named(pk):
    return {"username": f"user{pk}", "role": "user"}


def test_a_page_names_only_known_colleagues_and_the_borrower_and_keeps_no_account_id(unit):
    unit.narrow = {A.VIEW_AUDIT}
    actors, resolvers, metas = _read(hide_colleagues(_page(), ACTOR, 7, borrower_id=BORROWER))
    assert actors == [_named(ACTOR.pk), _named(NEAR), HIDDEN, _named(BORROWER), None]
    assert resolvers == [HIDDEN, None]
    assert metas == [{"uploaded_by_id": NEAR, "stage": "issue"}, {"stage": "issue"}]
    assert unit.asked == 1  # once a page, not once a row


def test_whole_space_staff_read_every_name_and_still_no_account_id(unit):
    actors, resolvers, metas = _read(hide_colleagues(_page(), ACTOR, 7))
    assert actors == [_named(ACTOR.pk), _named(NEAR), _named(FAR), _named(BORROWER), None]
    assert resolvers == [_named(FAR), None]
    assert metas[1] == {"uploaded_by_id": FAR, "stage": "issue"}


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_reads_no_name_of_other_staff_in_either_history():
    from tests.hardware_requests.test_loan_unit_scope import _loan
    from tests.return_helpers import make_product
    world, lead, boss, unlimit = three("tl-names", modules=("evidence_uploads",))
    product = make_product(world.space)
    reviewed, mine = (_loan(world, member, product, direct=False) for member in (world.far, world.near))
    own = _loan(world, world.near, product, direct=False)
    type(own).objects.filter(pk=own.pk).update(issued_by=world.lead)

    def actors(client, loan):
        timeline = client.get(reverse("hardware_requests:request-timeline", kwargs={"pk": loan.pk}))
        custody = client.get(reverse("hardware_requests:admin-inventory-chain-of-custody", kwargs={"pk": product.pk}))
        assert (timeline.status_code, custody.status_code) == (200, 200)
        rows = timeline.json()["events"] + [
            row for row in custody.json()["events"] if row["detail"].get("request_id") == loan.pk]
        assert all(row["actor"] is None or set(row["actor"]) == {"username", "role"} for row in rows)
        return {row["actor"]["username"] for row in rows if row["kind"] in ("issue_evidence", "request_accepted")}
    assert actors(lead, reviewed) == actors(lead, mine) == {"A colleague"}
    assert actors(lead, own) == {world.lead.username}
    assert actors(boss, reviewed) == actors(boss, mine) == {world.boss.username}
    unlimit()
    assert actors(lead, reviewed) == {world.boss.username}
