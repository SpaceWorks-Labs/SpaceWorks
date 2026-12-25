"""backend-B21 r3 F4: a member card keeps a code for why it was revoked, never somebody's words."""
from importlib import import_module
from types import SimpleNamespace

import pytest
from django.apps import apps as live_apps
from django.db import connection

from apps.audit.models import AuditLog
from apps.makerspaces import member_card_services as services
from apps.makerspaces.models import MemberCard
from apps.makerspaces.models_member_cards import MEMBER_REVOKE_REASONS
from tests.makerspaces.test_member_card_replacement import _membership
from tests.makerspaces.test_membership_j1 import manager, space
from tests.return_helpers import authenticated_client

migration = import_module("apps.card_designs.migrations.0021_member_card_revoke_reason_codes")


def test_the_migration_knows_every_code():
    assert set(migration.REASONS) == set(MEMBER_REVOKE_REASONS)


@pytest.mark.parametrize(("given", "kept"), [("stole from Bob", "other"), ("lost", "lost"),
                                             ("membership_revoked", "membership_revoked"), ("", "other")])
def test_only_a_code_reaches_the_row_and_the_audit(monkeypatch, given, kept):
    card = SimpleNamespace(pk=1, makerspace_id=4, makerspace=None, card_number=9, revoked_at=None, save=lambda **kw: None)
    rows = SimpleNamespace(select_for_update=lambda: SimpleNamespace(get=lambda pk: card))
    written = []
    monkeypatch.setattr(services, "MemberCard", SimpleNamespace(objects=rows))
    monkeypatch.setattr(services, "lock_makerspace", lambda *a, **kw: None)
    monkeypatch.setattr(services, "active_qr", lambda card: None)
    monkeypatch.setattr(services, "redact", lambda card: None)
    monkeypatch.setattr("apps.card_designs.lifecycle.on_revoke", lambda kind, card: None)
    monkeypatch.setattr(services.audit, "record", lambda *a, **kw: written.append(kw["meta"]["reason"]))
    services._revoke(None, card, reason=given, note="Took a drill")
    assert card.revoked_reason == kept and written == [kept]


def _card(name):
    makerspace = space(name)
    boss = manager(makerspace, f"{name}-manager")
    return boss, services.issue_card(boss, _membership(makerspace, f"{name}-member"), printed_name="Ada")


@pytest.mark.django_db
def test_free_text_is_stored_as_other_on_the_row_and_in_the_audit():
    boss, card = _card("card-reason")
    response = authenticated_client(boss).post(f"/api/v1/admin/member-cards/{card.pk}/revoke",
                                 {"reason": "stole from Bob", "note": "Took a drill"}, format="json")
    assert response.status_code == 200, response.data
    card.refresh_from_db()
    log = AuditLog.objects.get(action="member_card.revoked", target_id=str(card.pk))
    assert card.revoked_reason == log.meta["reason"] == "other" and "Bob" not in str(log.meta)


@pytest.mark.django_db
def test_older_free_text_becomes_other_and_codes_stay():
    boss, card = _card("card-reason-old")
    services.revoke_card(boss, card, reason="stolen")
    editor = SimpleNamespace(connection=connection)
    migration.close_reasons(live_apps, editor)
    assert MemberCard.objects.get(pk=card.pk).revoked_reason == "stolen"
    MemberCard.objects.filter(pk=card.pk).update(revoked_reason="stole from Bob")
    AuditLog.objects.create(actor=boss, action="member_card.revoked", makerspace=card.makerspace,
                            target_id=str(card.pk), meta={"reason": "stole from Bob"})
    migration.close_reasons(live_apps, editor)
    card = MemberCard.objects.get(pk=card.pk)
    assert (card.revoked_reason, card.revoked_note) == ("other", "stole from Bob")
    migration.restore_reasons(live_apps, editor)
    card = MemberCard.objects.get(pk=card.pk)
    assert (card.revoked_reason, card.revoked_note) == ("stole from Bob", "")


class _Rows:
    """The few queryset calls of the migration over plain dictionaries."""

    def __init__(self, rows):
        self.rows, self.model = rows, SimpleNamespace(_meta=SimpleNamespace(db_table="cards"))

    @staticmethod
    def _is(row, wanted):
        return all(row[key[:-4]] in value if key.endswith("__in") else row[key] == value for key, value in wanted.items())

    def filter(self, **wanted):
        return _Rows([row for row in self.rows if self._is(row, wanted)])

    def exclude(self, **wanted):
        return _Rows([row for row in self.rows if not self._is(row, wanted)])

    def order_by(self, _name):
        return _Rows(self.rows[::-1])

    def values_list(self, *names, flat=False):
        found = [row[names[0]] if flat else tuple(row[name] for name in names) for row in self.rows]
        return SimpleNamespace(first=lambda: found[0] if found else None) if flat else found

    def update(self, **values):
        for row in self.rows:
            row.update(values)


def test_the_old_words_move_to_the_note_encrypted_and_come_back(monkeypatch, settings):
    from apps.encryption import services as encryption
    from apps.encryption.crypto import is_envelope
    settings.PII_ENCRYPTION_ENABLED = True
    key = SimpleNamespace(dek=b"k" * 32, key=SimpleNamespace(version=1))
    monkeypatch.setattr(encryption, "get_or_create_active_dek", lambda space: key)
    monkeypatch.setattr(encryption, "get_dek", lambda space, version: key.dek)
    note = migration.sealed("cards", 2, 4, "Told him twice")
    cards = [{"pk": 1, "makerspace_id": 4, "revoked_reason": "Took tools home", "revoked_note": ""},
             {"pk": 2, "makerspace_id": 4, "revoked_reason": "Took tools home", "revoked_note": note},
             {"pk": 3, "makerspace_id": 4, "revoked_reason": "lost", "revoked_note": ""},
             {"pk": 4, "makerspace_id": 4, "revoked_reason": "other", "revoked_note": "typed today"}]
    logs = [{"action": "member_card.revoked", "target_id": str(pk), "meta": {"reason": reason}}
            for pk, reason in ((1, "Took tools home"), (2, "Took tools home"), (3, "lost"), (4, "other"))]
    monkeypatch.setattr(migration, "_cards", lambda apps, editor: _Rows(cards))
    monkeypatch.setattr(migration.models, "QuerySet", lambda model, using: _Rows(logs))
    fake = SimpleNamespace(get_model=lambda app, name: None)
    editor = SimpleNamespace(connection=SimpleNamespace(alias="default"))
    read = lambda row: migration.opened("cards", row["pk"], 4, row["revoked_note"])  # noqa: E731

    migration.close_reasons(fake, editor)
    assert [row["revoked_reason"] for row in cards] == ["other", "other", "lost", "other"]
    assert is_envelope(cards[0]["revoked_note"]) and is_envelope(cards[1]["revoked_note"])
    assert [read(row) for row in cards] == ["Took tools home", "Told him twice\nTook tools home", "", "typed today"]

    migration.restore_reasons(fake, editor)
    assert [row["revoked_reason"] for row in cards] == ["Took tools home", "Took tools home", "lost", "other"]
    assert [read(row) for row in cards] == ["", "Told him twice", "", "typed today"]


def test_a_long_note_leaves_room_for_the_old_words():
    note = migration.joined("n" * 500, "Took tools home")
    assert len(note) == 500 and note.endswith("n\nTook tools home")


def test_only_the_staff_answer_has_the_note_and_the_codes_are_described():
    from apps.makerspaces import member_card_serializers as serializers
    from apps.makerspaces.member_card_own_serializer import OwnMemberCardSerializer
    assert "revoked_note" in serializers.MemberCardAdminSerializer().fields
    assert "revoked_note" not in serializers.MemberCardSerializer().fields
    assert "revoked_note" not in OwnMemberCardSerializer().fields
    words = serializers.MemberCardRevokeSerializer().fields["reason"].help_text
    assert all(code in words for code in MEMBER_REVOKE_REASONS)


@pytest.mark.parametrize(("manages", "shown"), [(True, True), (False, False)])
def test_the_note_is_masked_for_staff_who_only_scan(monkeypatch, manages, shown):
    from apps.makerspaces import member_card_serializers as module
    monkeypatch.setattr(module.MemberCardSerializer, "to_representation", lambda self, card: {"revoked_note": "Took a drill"})
    monkeypatch.setattr(module, "pii_visible", lambda viewer, space: True)
    monkeypatch.setattr(module.rbac, "can", lambda viewer, action, space: manages)
    context = {"request": SimpleNamespace(user=object())}
    data = module.MemberCardAdminSerializer(context=context).to_representation(SimpleNamespace(makerspace_id=4))
    assert (data["revoked_note"] == "Took a drill") is shown and data["revoked_note"]


@pytest.mark.django_db
def test_the_staff_list_shows_the_note():
    boss, card = _card("card-note")
    services.revoke_card(boss, card, reason="other", note="Took a drill")
    response = authenticated_client(boss).get(f"/api/v1/admin/makerspaces/{card.makerspace_id}/member-cards?status=revoked")
    assert response.status_code == 200 and response.data["results"][0]["revoked_note"] == "Took a drill"
