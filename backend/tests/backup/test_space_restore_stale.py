"""What rolls back must agree with what stays (backend-B16-r3 F2 to F5). The round trips need PostgreSQL 16."""
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.utils import timezone

from apps.backup import space_restore_skips as skips
from apps.backup import space_restore_stale as stale
from apps.backup.space_restore_plan import SpaceArchive, file_name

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
    assert report["tickets_cancelled"] == [{"pk": 101, "name": "Workshop", "person": "Ada"},
                                           {"pk": 105, "name": "Workshop", "person": ""}]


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
    from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
    from apps.makerspaces.models_membership_freeze import MembershipFreeze
    from tests.backup.test_person_projection import _restore

    now = timezone.now()
    membership = MakerspaceMembership.objects.filter(makerspace=world.space, user=world.person).first()
    membership = membership or MakerspaceMembership.objects.create(makerspace=world.space, user=world.person, status="active")
    term = MembershipTerm.objects.create(makerspace=world.space, membership=membership, status="active",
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
