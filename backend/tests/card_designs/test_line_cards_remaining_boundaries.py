from contextlib import contextmanager
from unittest.mock import create_autospec
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.card_designs import holder_access, numbering, photo_cleanup, photo_names, photos, rendering_text, views_badges
from apps.card_designs.models import CardJob
from apps.integrations.notify import NotificationResult
from apps.operations.sweep_isolation import collect


def test_photo_matching_preserves_non_latin_names_and_marks():
    index = photo_names.HolderIndex([
        {"id": 1, "name": "மீனா தேவி"}, {"id": 2, "name": "மனா தேவி"}, {"id": 3, "name": "José Lima"},
    ])
    assert index.match("தேவி_மீனா.jpeg") == ("name", [1])
    assert index.match("மனா-தேவி.jpg") == ("name", [2])
    assert index.match("jose_lima.jpg") == ("name", [3])


def test_font_lookup_retries_a_missing_face_on_the_next_render(monkeypatch):
    from apps.card_designs import fonts
    from apps.card_designs.render_memo import render_scope

    path = fonts.bundled_path("Outfit", 400)
    fetch = Mock(side_effect=[None, path])
    monkeypatch.setattr("apps.card_designs.font_store.local_path", fetch)
    monkeypatch.setattr(fonts, "is_outline", lambda family, weight: False)
    rendering_text._load_face.cache_clear()
    try:
        with render_scope():
            assert rendering_text.face("Outfit Offline Test", 400) is None
            assert rendering_text.face("Outfit Offline Test", 400) is None
        assert rendering_text.face("Outfit Offline Test", 400)[0] == "Card-OutfitOfflineTest-400"
        assert fetch.call_count == 2
    finally:
        rendering_text._load_face.cache_clear()


def test_photo_acceptance_checks_expiry_before_reading_storage(monkeypatch):
    card = Mock(pk=1, makerspace_id=2, photo_object_key="source")
    job = SimpleNamespace(pk=3, kind="photo_cleanup", state="succeeded", result_key="cleaned",
                          result_expires_at=timezone.now() - timedelta(seconds=1), params={"source_key": "source"})
    monkeypatch.setattr(photo_cleanup, "lock_makerspace", create_autospec(photo_cleanup.lock_makerspace))
    monkeypatch.setattr(type(card), "objects", Mock(), raising=False)
    type(card).objects.select_for_update.return_value.get.return_value = card
    monkeypatch.setattr(CardJob.objects, "select_for_update", Mock(return_value=Mock(get=Mock(return_value=job))))
    read = Mock()
    monkeypatch.setattr(photo_cleanup, "get_bytes", read)
    with pytest.raises(ValidationError) as caught:
        photo_cleanup._ready.__wrapped__("member_card", card, job)
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"detail": "invalid"})
    read.assert_not_called()


CLOSED_SPACE = 9


@pytest.fixture
def reminders(monkeypatch):
    """The reminder sweep without a database: due requests of given spaces, and what it does in which order."""
    seen = SimpleNamespace(steps=[], due=[], claimed=1, result=NotificationResult(True))

    def update(**values):
        assert set(values) == {"reminded_at"}
        seen.steps.append("claim")
        return seen.claimed

    @contextmanager
    def atomic():
        seen.steps.append("begin")
        try:
            yield
        except BaseException:
            seen.steps.append("undo")
            raise
        seen.steps.append("save")

    @contextmanager
    def gate(space_id, *, operation, counts):
        assert operation == "card_designs.photo_reminder"
        yield space_id != CLOSED_SPACE

    def notify(pk, *, reminder=False):
        assert reminder is True
        seen.steps.append(f"notice {pk}")
        return seen.result

    rows = Mock()
    rows.filter.return_value.update.side_effect = update
    monkeypatch.setattr(photos, "CardPhotoRequest", SimpleNamespace(objects=rows))
    monkeypatch.setattr(photos, "transaction", SimpleNamespace(atomic=atomic))
    monkeypatch.setattr(photos, "lock_makerspace", lambda pk, **kw: seen.steps.append(f"space {pk}"))
    monkeypatch.setattr(photos, "fanout_tenant_write", gate)
    monkeypatch.setattr("apps.accounts.rbac.scope_for_scheduled_work",
                        lambda found, **_more: SimpleNamespace(order_by=lambda *_a: list(seen.due)))
    monkeypatch.setattr("apps.card_designs.switches.live_holder_q", lambda: object())
    monkeypatch.setattr("apps.card_designs.notifications.photo_requested", notify)
    return seen


def test_overlapping_photo_reminder_caller_needs_to_win_the_claim(reminders):
    reminders.due, reminders.claimed = [SimpleNamespace(pk=1, makerspace_id=2)], 0
    assert photos.send_due_reminders() == 0
    assert reminders.steps == ["begin", "space 2", "claim", "save"]


def test_a_won_photo_reminder_saves_the_stamp_and_the_notice_together(reminders):
    reminders.due = [SimpleNamespace(pk=1, makerspace_id=2)]
    assert photos.send_due_reminders() == 1
    assert reminders.steps == ["begin", "space 2", "claim", "notice 1", "save"]


def test_a_photo_reminder_whose_notice_failed_stays_due_and_the_run_says_so(reminders):
    reminders.due = [SimpleNamespace(pk=1, makerspace_id=2)]
    reminders.result = NotificationResult(False, failed_counts={"outbox": 1})
    with collect() as failures:
        assert photos.send_due_reminders() == 0
    assert reminders.steps == ["begin", "space 2", "claim", "notice 1", "undo"]
    assert failures.count == 1


def test_photo_requests_of_a_closed_space_are_not_stamped_and_do_not_use_up_the_limit(reminders):
    reminders.due = [SimpleNamespace(pk=pk, makerspace_id=CLOSED_SPACE) for pk in (1, 2, 3)] + [
        SimpleNamespace(pk=pk, makerspace_id=2) for pk in (4, 5)]
    assert photos.send_due_reminders(limit=1) == 1
    assert reminders.steps == ["begin", "space 2", "claim", "notice 4", "save"]


def test_role_badge_detail_routes_share_the_role_feature_gate(monkeypatch):
    design = SimpleNamespace(domain="event_card", makerspace=object(), card_role="crew")
    monkeypatch.setattr(views_badges, "design_for", lambda *args: design)
    monkeypatch.setattr(views_badges, "require_edit", lambda actor, design: design)
    monkeypatch.setattr(views_badges, "badge_designer_on", lambda space: True)
    monkeypatch.setattr(views_badges, "role_badges_on", lambda space: False)
    with pytest.raises(NotFound) as caught:
        views_badges._badge_design(SimpleNamespace(user=object()), 1)
    assert (caught.value.status_code, caught.value.get_codes()) == (404, "not_found")


def test_number_pattern_fits_the_full_counter_and_membership_number_range():
    with pytest.raises(ValidationError) as caught:
        numbering.validate("ID", "{SEQ}-{MEMBER}-{U1}-{YYYY}")
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"pattern": "invalid"})


def test_my_cards_stops_loading_after_the_limit_of_visible_cards(monkeypatch):
    now = timezone.now()
    rows = Mock()

    def iterate(chunk_size):
        assert chunk_size == holder_access.MAX_CARDS
        for index in range(holder_access.MAX_CARDS):
            yield SimpleNamespace(pk=index, issued_at=now)
        raise AssertionError("queried more cards after the visible cap")

    rows.iterator.side_effect = iterate
    actor = object()
    source = Mock(return_value=rows)
    spec = SimpleNamespace(switched_on=lambda card: True, standing=lambda card: "valid")
    prepare = Mock()
    monkeypatch.setattr(holder_access, "registered", lambda: {"member_card": spec})
    monkeypatch.setattr(holder_access, "_member_cards", source)
    monkeypatch.setattr(holder_access.batch_cards, "prepare", prepare)
    results = holder_access.my_cards(actor)
    assert len(results) == holder_access.MAX_CARDS
    source.assert_called_once_with(actor)
    assert prepare.call_count == 1
