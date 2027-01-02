"""What rolls back must agree with what stays (backend-B16-r3 F2 to F5). The round trips need PostgreSQL 16."""
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.utils import timezone

from apps.backup import space_restore_skips as skips
from apps.backup import space_restore_stale as stale
from apps.backup.space_restore_plan import SpaceArchive, file_name, restorable_labels

SPACE = SimpleNamespace(pk=1)


class Rows(list):
    """The live rows as a manager; the module's own filters are applied, so a wrong one shows."""

    def filter(self, *, makerspace_id, pk__in=None, status=None):
        return Rows(row for row in self if (pk__in is None or row.pk in pk__in) and (status is None or row.status == status))

    select_related = lambda self, *_names: self  # noqa: E731
    order_by = lambda self, *_names: sorted(self, key=lambda row: row.pk)  # noqa: E731


@pytest.fixture
def restore(tmp_path, monkeypatch):
    def run(label, archived, live, manager=None, seats=()):
        (tmp_path / "tenant").mkdir()
        (tmp_path / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 1}))
        (tmp_path / "tenant" / file_name(label)).write_text(
            json.dumps([{"pk": pk, "fields": fields} for pk, fields in archived.items()]))
        (tmp_path / "tenant" / file_name("events.EventOrderSeat")).write_text(json.dumps(list(seats)))
        monkeypatch.setattr(stale, "ended_since", lambda *_args: None)  # test_space_restore_refunds.py
        monkeypatch.setattr(stale, "keep_departures", lambda *_args: None)  # tests/test_space_restore_departures_unit.py
        monkeypatch.setattr(apps.get_model(manager or label)._meta, "base_manager", Rows(live))
        found = stale.stale_rows(SPACE, SpaceArchive(tmp_path))
        walk = skips.ArchiveSkips(stale=found)
        return found.report(), {pk: walk.admit(apps.get_model(label), {"pk": pk, "fields": fields})["fields"]
                                for pk, fields in archived.items()}
    return run


def test_a_refunded_ticket_stays_cancelled(restore):
    gone = timezone.now() - timedelta(days=3)

    def seat(pk, status, registration):
        person = SimpleNamespace(pk=pk + 100, status=registration, status_before_cancel="registered", version=4,
                                 cancelled_at=gone if registration == "cancelled" else None, member=SimpleNamespace(display_name="Ada", username="ada"), name="")
        return SimpleNamespace(pk=pk, status=status, registration=person if registration else None, voided_at=gone,
                               event=SimpleNamespace(title="Workshop"))

    archived = {pk: {"status": status, "version": 2} for pk, status in
                {101: "registered", 102: "registered", 103: "registered", 104: "attended", 105: "registered"}.items()}
    report, back = restore("events.EventRegistration", archived, [
        seat(1, "void", "cancelled"), seat(2, "claimed", "registered"), seat(3, "void", "registered"),
        seat(4, "void", "cancelled"), seat(5, "void", None)],  # 105 was deleted live
        manager="events.EventOrderSeat", seats=[{"pk": 5, "fields": {"registration": 105}}])
    assert [back[pk]["status"] for pk in archived] == ["cancelled", "registered", "registered", "attended", "cancelled"]
    # No new time to undo the cancellation begins with the restore.
    assert (back[101]["cancelled_at"], back[101]["version"]) == (gone.isoformat(), 4)
    assert report["tickets_cancelled"] == [{"pk": 101, "kind": "event registration", "name": "Workshop", "person": "Ada"},
                                           {"pk": 105, "kind": "event registration", "name": "Workshop", "person": ""}]


def test_a_spent_promo_code_stays_spent(restore):
    def code(pk, uses):
        return SimpleNamespace(pk=pk, uses=uses, event=SimpleNamespace(title="Workshop"))

    report, back = restore("events.EventPromoCode", {
        1: {"uses": 0, "max_uses": 1}, 2: {"uses": 2, "max_uses": 5}, 3: {"uses": 1, "max_uses": 1},
        4: {"uses": 1, "max_uses": 1}, 5: {"uses": 1, "max_uses": 2}},
        [code(1, 1), code(2, 0), code(3, 4), code(4, 1)])  # code 5 was deleted live
    assert {pk: (row["uses"], row["max_uses"]) for pk, row in back.items()} == {
        1: (1, 1), 2: (0, 5), 3: (4, 4), 4: (1, 1), 5: (1, 2)}
    assert [(row["pk"], row["backup"], row["uses"], row["limit"]) for row in report["promo_uses_kept"]] == [
        (1, 0, 1, 1), (2, 2, 0, 5), (3, 1, 4, 4)]


@pytest.mark.parametrize("label", sorted(stale.CAMPAIGNS))
def test_a_broadcast_is_never_sent_twice(restore, label):
    place, name = stale.CAMPAIGNS[label]

    def live(pk, status, version=2):
        return SimpleNamespace(pk=pk, status=status, version=version,
                               **{place: SimpleNamespace(**{name: "Room"})})

    fields = {"version": 2, "available_at": "2026-12-01T00:00:00Z"} if label == "events.EventBroadcast" else {}
    archived = {pk: {"status": status, "created_at": "2026-11-30", **fields} for pk, status in
                {1: "queued", 2: "sending", 3: "sent", 4: "draft", 5: "sending"}.items()}
    rows = [live(1, "sent"), live(2, "sending"), live(3, "sent"), live(4, "sent")]  # 5 was deleted live
    if fields:
        archived.update({6: {"status": "scheduled", **fields}, 7: {"status": "scheduled", **fields},
                         8: {"status": "scheduled", **fields}})
        rows += [live(6, "sent", 3), live(7, "scheduled"), live(8, "scheduled", 4)]
    report, back = restore(label, archived, rows)
    stopped = [1, 2, 5, 6, 8] if fields else [1, 2, 5]
    assert [pk for pk in archived if back[pk]["status"] == "cancelled"] == stopped
    assert [row["pk"] for row in report["broadcasts_cancelled"]] == stopped
    assert report["broadcasts_cancelled"][0] == {"pk": 1, "name": "Room", "written_at": "2026-11-30", "backup": "queued", "now": "sent"}
    assert all(back[pk].get("available_at") is None for pk in stopped)


def test_every_kind_of_campaign_is_covered():
    """A model with a campaign's delivery cursor would send again after a restore."""
    from apps.integrations.broadcasts_models import BroadcastCampaign

    kinds = {model._meta.label for model in apps.get_models() if issubclass(model, BroadcastCampaign)}
    assert kinds == set(stale.CAMPAIGNS) and kinds <= set(restorable_labels())


@pytest.fixture
def world(tmp_path):
    from tests.backup.space_restore_helpers import build_space_archive, make_user, seed_space
    from tests.encryption.conftest import enabled_encryption

    with enabled_encryption():
        person = make_user("stale-person")
        space, _request = seed_space("stale-space", person)
        yield SimpleNamespace(space=space, person=person, archive=lambda: build_space_archive(space, tmp_path / "archive"))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("ended", [True, False], ids=["ended since", "started since"])
def test_a_pause_stays_with_the_term_it_moves(world, ended):
    from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
    from apps.makerspaces.models_membership_freeze import MembershipFreeze
    from tests.backup.test_person_projection import _restore

    now = timezone.now()
    membership = MakerspaceMembership.objects.filter(makerspace=world.space, user=world.person).first()
    membership = membership or MakerspaceMembership.objects.create(makerspace=world.space, user=world.person, status="active")
    term = MembershipTerm.objects.create(membership=membership, status="active",
                                         plan=MembershipPlan.objects.create(makerspace=world.space, name="Monthly"),
                                         starts_at=now - timedelta(days=20), ends_at=now + timedelta(days=10))

    def pause():
        return MembershipFreeze.objects.create(makerspace=world.space, membership=membership, term=term,
                                               starts_at=now - timedelta(days=5), resume_at=now + timedelta(days=5))

    freeze = pause() if ended else None
    archive = world.archive()
    if ended:
        MembershipFreeze.objects.filter(pk=freeze.pk).update(status="resumed", resumed_at=now, shifted_seconds=432000)
        MembershipTerm.objects.filter(pk=term.pk).update(ends_at=now + timedelta(days=15))
    else:
        freeze = pause()
    _restore(world.space, archive)
    freeze.refresh_from_db()
    term.refresh_from_db()
    assert freeze.status == ("resumed" if ended else "active") and freeze.term_id == term.pk
    assert term.ends_at == now + timedelta(days=15 if ended else 10)


@pytest.mark.django_db(transaction=True)
def test_a_spent_code_and_a_sent_booking_message_survive_the_round_trip(world):
    from apps.events.models import Event, EventPromoCode
    from tests.backup.test_person_projection import _restore

    event = Event.objects.get(makerspace=world.space)
    code = EventPromoCode.objects.create(makerspace=world.space, event=event, percent_off=50, max_uses=1)
    space = apps.get_model("bookings.BookableSpace").objects.create(makerspace=world.space, name="Room")
    message = apps.get_model("bookings.BookingBroadcast").objects.create(
        makerspace=world.space, space=space, created_by=world.person, subject="Hi", body="Text", status="sending",
        window_start=timezone.now(), window_end=timezone.now() + timedelta(hours=1))
    archive = world.archive()
    EventPromoCode.objects.filter(pk=code.pk).update(uses=1)
    type(message).objects.filter(pk=message.pk).update(status="sent")
    report = _restore(world.space, archive)
    code.refresh_from_db()
    message.refresh_from_db()
    assert code.uses == 1 and message.status == "cancelled"
    assert len(report["promo_uses_kept"]) == len(report["broadcasts_cancelled"]) == 1
