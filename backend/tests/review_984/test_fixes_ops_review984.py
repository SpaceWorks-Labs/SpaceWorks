"""REVIEW-984 fixes: tag-out switch, notice board time and sweep, desk pagination, claim decline, export."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines import tagout
from apps.machines.tagout import TagoutSwitchOffRefused
from apps.makerspaces.capabilities import prune_features
from apps.makerspaces.local_time import local_now
from apps.makerspaces.models_lost_found import LostFoundItem
from apps.makerspaces.setup_settings import save_space
from apps.notifications.notice_sweeps import run_notice_announcements
from apps.notifications.models_notices import SpaceNotice
from apps.payments import ledger_api
from apps.payments.accounting_export import build_journal
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.l5_local.helpers import setup
from tests.machines.eta_helpers import world as machine_world
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True)]


def test_tagout_cannot_be_switched_off_while_a_machine_is_tagged_out():
    w = machine_world("r984-tag")
    w.space.enabled_features = sorted(set(w.space.enabled_features or []) | {"safety.tagout"})
    w.space.save(update_fields=["enabled_features"])
    machine = w.machines[0]
    tagout.tag_out(machine, w.staff, "Guard cracked")
    without, _dropped = prune_features([key for key in w.space.enabled_features if key != "safety.tagout"],
                                       w.space.enabled_modules)
    with pytest.raises(TagoutSwitchOffRefused) as refused:
        save_space(w.staff, w.space, {"enabled_features": without})
    assert refused.value.status_code == 409
    assert [str(row["id"]) for row in refused.value.detail["machines"]] == [str(machine.pk)]
    w.space.refresh_from_db()
    assert "safety.tagout" in w.space.enabled_features  # nothing was lifted
    w.space.enabled_features = without  # the /control/ form path validates the same rule
    with pytest.raises(DjangoValidationError) as invalid:
        w.space.clean()
    assert "enabled_features" in invalid.value.message_dict
    w.space.refresh_from_db()
    tagout.release(machine, w.staff, "Guard replaced")
    save_space(w.staff, w.space, {"enabled_features": without})
    w.space.refresh_from_db()
    assert "safety.tagout" not in w.space.enabled_features


@pytest.fixture
def board():
    space = live_space("r984-board", MODULE_KEYS)
    admin = make_staff(space, username="r984-board-admin")
    member = make_member(space, username="r984-board-member")
    return space, authenticated_client(admin), member


def _notices(space):
    return reverse("admin-space-notices", kwargs={"makerspace_id": space.pk})


def test_a_pinned_notice_scheduled_for_later_is_announced_once_when_it_goes_live(board, monkeypatch):
    space, client, member = board
    sent = []
    monkeypatch.setattr("apps.makerspaces.notifications_p2_broadcasts.notify_broadcast",
                        lambda broadcast, *, user_id, segment, **_more: sent.append(user_id))
    later = (local_now(space) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    created = client.post(_notices(space), {"title": "Open day", "pinned": True, "starts_local": later}, format="json")
    assert created.status_code == 201 and created.data["status"] == "scheduled" and created.data["announced_at"] is None
    assert run_notice_announcements()["announced"] == 0 and sent == []  # not live yet
    live_at = timezone.now() + timedelta(days=3)
    assert run_notice_announcements(now=live_at)["announced"] == 1
    assert member.pk in sent
    count = len(sent)
    assert run_notice_announcements(now=live_at + timedelta(hours=1))["announced"] == 0  # exactly once
    assert len(sent) == count
    assert AuditLog.objects.filter(makerspace=space, action="notice.announced").count() == 1


def test_notice_start_and_end_are_read_in_the_space_timezone_not_the_browser(board):
    space, client, _member = board
    space.timezone = "Asia/Tokyo"
    space.save(update_fields=["timezone"])
    body = {"title": "Closed", "starts_local": "2030-01-01T09:00", "ends_local": "2030-01-02T09:00"}
    created = client.post(_notices(space), body, format="json")
    assert created.status_code == 201, created.content
    assert created.data["starts_at"].startswith("2030-01-01T00:00:00")  # 09:00 in Tokyo is 00:00 UTC
    assert (created.data["starts_local"], created.data["ends_local"]) == ("2030-01-01T09:00", "2030-01-02T09:00")
    bad = client.post(_notices(space), {"title": "x", "starts_local": "2030-01-01T09:00+05:00"}, format="json")
    assert bad.status_code == 400
    assert SpaceNotice.objects.filter(makerspace=space).count() == 1


def test_lost_and_found_lists_paginate_with_the_true_count_and_default_to_waiting_items():
    space = live_space("r984-lf", MODULE_KEYS)
    client = authenticated_client(make_staff(space, username="r984-lf-admin"))
    for number in range(30):
        LostFoundItem.objects.create(makerspace=space, description=f"Item {number}", found_on=timezone.localdate())
    LostFoundItem.objects.filter(description__in=["Item 0", "Item 1"]).update(status="disposed", disposed_at=timezone.now())
    url = reverse("admin-lost-found", kwargs={"makerspace_id": space.pk})
    first = client.get(url).data
    assert first["count"] == 28 and len(first["results"]) == 24 and first["next"]
    assert len(client.get(url, {"page": 2}).data["results"]) == 4
    assert client.get(url, {"status": "all"}).data["count"] == 30
    assert client.get(url, {"status": "disposed"}).data["count"] == 2


def test_staff_can_decline_a_claim_request_and_the_next_member_may_ask():
    space = live_space("r984-decline", MODULE_KEYS)
    admin = authenticated_client(make_staff(space, username="r984-decline-admin"))
    first, second = (make_member(space, username=f"r984-claimant-{n}") for n in range(2))
    item = LostFoundItem.objects.create(makerspace=space, description="Scarf", found_on=timezone.localdate())
    claim = reverse("member-lost-found-claim", kwargs={"makerspace_id": space.pk, "pk": item.pk})
    decline = reverse("admin-lost-found-claim-decline", kwargs={"makerspace_id": space.pk, "pk": item.pk})
    assert admin.post(decline, {}, format="json").status_code == 400  # nobody asked
    assert authenticated_client(first).post(claim, {}, format="json").status_code == 200
    assert authenticated_client(second).post(claim, {}, format="json").status_code == 400  # blocked while pending
    declined = admin.post(decline, {}, format="json")
    assert declined.status_code == 200 and declined.data["claim_requested_by"] is None and declined.data["status"] == "found"
    assert authenticated_client(second).post(claim, {}, format="json").status_code == 200
    assert AuditLog.objects.filter(makerspace=space, action="lost_found.claim_declined").count() == 1
    assert authenticated_client(first).post(decline, {}, format="json").status_code in (403, 404)


def test_the_accounting_export_rounds_half_up_like_receipts_and_filters_dates_in_sql():
    space, manager, _payer = setup("r984-export", "finance.ledger")
    today = timezone.localdate()
    ledger_api.record_expense(space, "general", None, "10.005", "usd", "cash", "R-1", None, "manual", "e1", manager,
                              category="rent")
    ledger_api.record_expense(space, "general", None, "5.000", "usd", "cash", "R-2", None, "manual", "e2", manager,
                              category="rent", entry_date=today - timedelta(days=900))
    with CaptureQueriesContext(connection) as queries:
        lines = build_journal(space, today, today)
    assert {line.debit for line in lines} == {Decimal("10.01"), Decimal("0.00")}  # half-even would give 10.00
    ledger_sql = [q["sql"] for q in queries if "payments_ledgerentry" in q["sql"] and "FROM" in q["sql"]]
    assert ledger_sql and all('"entry_date" >=' in sql for sql in ledger_sql)


def test_pause_cannot_be_switched_off_while_a_membership_is_paused():
    from apps.makerspaces.membership_freeze import PausesActive
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.models_membership_freeze import MembershipFreeze
    space = live_space("r984-pauses-off", MODULE_KEYS)
    admin = make_staff(space, username="r984-pauses-off-admin")
    membership = MakerspaceMembership.objects.get(user=make_member(space, username="r984-pauses-off-m"), makerspace=space)
    now = timezone.now()
    freeze = MembershipFreeze.objects.create(makerspace=space, membership=membership, starts_at=now,
                                             resume_at=now + timedelta(days=5))
    without, _dropped = prune_features([k for k in space.enabled_features if k != "membership.freeze"],
                                       space.enabled_modules)
    with pytest.raises(PausesActive) as refused:
        save_space(admin, space, {"enabled_features": without})
    assert refused.value.status_code == 409 and str(refused.value.detail["count"]) == "1"
    assert [str(i) for i in refused.value.detail["memberships"]] == [str(membership.pk)]
    space.refresh_from_db()
    assert "membership.freeze" in space.enabled_features
    space.enabled_features = without  # the /control/ form path
    with pytest.raises(DjangoValidationError) as invalid:
        space.clean()
    assert "enabled_features" in invalid.value.message_dict
    space.refresh_from_db()
    MembershipFreeze.objects.filter(pk=freeze.pk).update(status="resumed", resumed_at=now)
    save_space(admin, space, {"enabled_features": without})
    space.refresh_from_db()
    assert "membership.freeze" not in space.enabled_features


def test_member_lost_and_found_and_notice_history_paginate_with_true_counts(board):
    space, client, _member = board
    for number in range(30):
        LostFoundItem.objects.create(makerspace=space, description=f"Thing {number}", found_on=timezone.localdate())
    reader = authenticated_client(make_member(space, username="r984-reader"))
    listing = reader.get(reverse("member-lost-found", kwargs={"makerspace_id": space.pk})).data
    assert listing["count"] == 30 and len(listing["results"]) == 24 and listing["next"]
    for number in range(30):
        SpaceNotice.objects.create(makerspace=space, title=f"Notice {number}", starts_at=timezone.now() - timedelta(days=1))
    SpaceNotice.objects.filter(title__in=["Notice 0", "Notice 1"]).update(removed_at=timezone.now())
    history = client.get(_notices(space)).data
    assert history["count"] == 30 and len(history["results"]) == 24
    assert len(client.get(_notices(space), {"page": 2}).data["results"]) == 6
    assert client.get(_notices(space), {"status": "removed"}).data["count"] == 2
    assert client.get(_notices(space), {"status": "live"}).data["count"] == 28
