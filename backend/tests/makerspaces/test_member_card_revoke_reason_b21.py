"""backend-B21 r3 F4: a member card keeps a code for why it was revoked, never somebody's words."""
from unittest.mock import create_autospec
from contextlib import nullcontext, suppress
from importlib import import_module
from io import StringIO
from types import SimpleNamespace

import pytest
from django.apps import apps as live_apps
from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.db import connection

from apps.audit.models import AuditLog
from apps.makerspaces import member_card_services as services
from apps.makerspaces.models import MemberCard
from apps.makerspaces.models_member_cards import MEMBER_REVOKE_REASONS
from tests.makerspaces.test_member_card_replacement import _membership
from tests.makerspaces.test_membership_j1 import manager, space
from tests.return_helpers import authenticated_client

migration = import_module("apps.card_designs.migrations.0021_member_card_revoke_reason_codes")
finish = import_module("apps.card_designs.management.commands.finish_card_reasons")


def test_the_migration_knows_every_code():
    assert set(migration.REASONS) == set(MEMBER_REVOKE_REASONS)


@pytest.mark.parametrize(("given", "kept"), [("stole from Bob", "other"), ("lost", "lost"),
                                             ("membership_revoked", "membership_revoked"), ("", "other")])
def test_only_a_code_reaches_the_row_and_the_audit(monkeypatch, given, kept):
    card = SimpleNamespace(pk=1, makerspace_id=4, makerspace=None, card_number=9, revoked_at=None, save=lambda **kw: None)
    rows = SimpleNamespace(select_for_update=lambda: SimpleNamespace(get=lambda pk: card))
    written = []
    monkeypatch.setattr(services, "MemberCard", SimpleNamespace(objects=rows))
    monkeypatch.setattr(services, "lock_makerspace", create_autospec(services.lock_makerspace, return_value=None))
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


class _Found(list):
    def first(self):
        return self[0] if self else None


class _Rows:
    """The few queryset calls of the migration over plain dictionaries."""

    def __init__(self, rows, table=None):
        self.rows, self.table = rows, rows if table is None else table

    @staticmethod
    def _is(row, wanted):
        return all(row[key[:-4]] in value if key.endswith("__in") else row[key] == value for key, value in wanted.items())

    def filter(self, **wanted):
        return _Rows([row for row in self.rows if self._is(row, wanted)], self.table)

    def exclude(self, **wanted):
        return _Rows([row for row in self.rows if not self._is(row, wanted)], self.table)

    def order_by(self, _name):
        return _Rows(self.rows[::-1], self.table)

    def values_list(self, *names, flat=False):
        return _Found(row[names[0]] if flat else tuple(row[name] for name in names) for row in self.rows)

    def select_for_update(self):
        return self

    def first(self):
        return SimpleNamespace(**self.rows[0]) if self.rows else None

    def get(self, **wanted):
        return self.filter(**wanted).first()

    def create(self, **values):
        self.table.append({"status": "active", **values})

    def update(self, **values):
        for row in self.rows:
            row.update(values)


@pytest.fixture
def upgrade(monkeypatch, settings):
    """The real migration functions with real encryption; only the tables are lists. No space is ever loaded."""
    from apps.encryption.cache import dek_cache
    dek_cache.clear()  # an earlier test may have used the same space and key number
    settings.PII_ENCRYPTION_ENABLED, settings.PII_KEY_BROKER = True, "local"
    tables = {"MakerspaceEncryptionKey": [], "MemberCard": [], "AuditLog": []}
    written = []

    def rows(_apps, _editor, _app, name):
        if name not in tables:
            raise LookupError(name)  # `Makerspace` too: today's row may have columns the database lacks
        return _Rows(tables[name])

    def refuse(*args, **kwargs):
        raise AssertionError("asks whether the space is open")

    monkeypatch.setattr(migration, "_rows", rows)
    monkeypatch.setattr(migration, "_next_version", lambda apps, editor, space, latest: latest + 1)
    monkeypatch.setattr(migration.transaction, "atomic", lambda using=None: nullcontext())
    monkeypatch.setattr("apps.encryption.services.get_or_create_active_dek", refuse)
    monkeypatch.setattr("apps.encryption.services.lock_makerspace", refuse)
    monkeypatch.setattr("apps.audit.services.record",
                        lambda actor, action, makerspace=None, meta=None, using=None, **_more: written.append((action, makerspace.pk, meta)))
    editor = SimpleNamespace(connection=SimpleNamespace(alias="default"))
    keys = migration.Keys(None, editor)
    erased, locked = set(), []
    monkeypatch.setattr(finish, "_was_erased", lambda kind, card: kind == "member_card" and card.pk in erased)
    monkeypatch.setattr(finish, "lock_shared_pii_fences", lambda spaces: locked.extend(spaces))

    def add(pk, reason, note="", space=4, audited=None):
        tables["MemberCard"].append({"pk": pk, "makerspace_id": space, "revoked_reason": reason,
                                     "revoked_note": migration.sealed(keys, pk, space, note)})
        if audited is not None:
            tables["AuditLog"].append({"action": "member_card.revoked", "target_id": str(pk), "meta": {"reason": audited}})

    return SimpleNamespace(
        erased=erased, locked=locked, cards=tables["MemberCard"], keys=tables["MakerspaceEncryptionKey"], written=written, add=add,
        close=lambda: migration.close_reasons(None, editor), restore=lambda: migration.restore_reasons(None, editor),
        read=lambda row: migration.opened(migration.Keys(None, editor), row["pk"], row["makerspace_id"], row["revoked_note"]))


def test_the_old_words_move_to_the_note_encrypted_and_come_back(upgrade):
    from apps.encryption.crypto import is_envelope
    upgrade.add(1, "Took tools home", audited="Took tools home")
    upgrade.add(2, "Took tools home", note="Told him twice", audited="Took tools home")
    upgrade.add(3, "lost", audited="lost")
    upgrade.add(4, "other", note="typed today", audited="other")
    cards = upgrade.cards

    upgrade.close()
    assert [row["revoked_reason"] for row in cards] == ["other", "other", "lost", "other"]
    assert is_envelope(cards[0]["revoked_note"]) and is_envelope(cards[1]["revoked_note"])
    assert [upgrade.read(row) for row in cards] == ["Took tools home", "Told him twice\nTook tools home", "", "typed today"]

    upgrade.restore()
    assert [row["revoked_reason"] for row in cards] == ["Took tools home", "Took tools home", "lost", "other"]
    assert [upgrade.read(row) for row in cards] == ["", "Told him twice", "", "typed today"]


def test_a_closed_space_without_a_key_gets_one_and_does_not_stop_the_update(upgrade, capsys):
    """r5 F1: an archived space was refused by the lock that makes a key."""
    upgrade.add(1, "Took tools home", space=9)
    assert upgrade.keys == []
    upgrade.close()
    assert upgrade.cards[0]["revoked_reason"] == "other" and upgrade.read(upgrade.cards[0]) == "Took tools home"
    assert [(key["makerspace_id"], key["version"], key["broker_backend"]) for key in upgrade.keys] == [(9, 1, "local")]
    assert upgrade.written == [("encryption.dek_created", 9, {"makerspace_id": 9, "versions": [1]})]
    assert capsys.readouterr().out == ""


def test_words_that_cannot_be_encrypted_are_counted_and_never_stored_or_shown(upgrade, monkeypatch, capsys):
    from apps.encryption.crypto import PiiUnavailable

    class Down:
        def create_dek(self, space, version):
            raise PiiUnavailable()

    upgrade.add(1, "Took tools home", space=9, audited="Took tools home")
    upgrade.add(2, "Hit a guest", space=9)
    monkeypatch.setattr("apps.encryption.services.configured_broker", Down)
    upgrade.close()
    assert [(row["revoked_reason"], row["revoked_note"]) for row in upgrade.cards] == [("other", ""), ("Hit a guest", "")]
    said = capsys.readouterr().out
    assert said.count("WARNING 1 revoked member card(s)") == 2 and "tools" not in said and "guest" not in said


@pytest.mark.parametrize(("spaces", "asked"), [([9, 9, 9], 1), ([5, 6, 7, 8, 9, 9], 3)])
def test_a_key_service_that_is_down_is_not_asked_for_every_card(upgrade, monkeypatch, settings, capsys, spaces, asked):
    """r6 F2: each question can take 14 seconds."""
    settings.PII_KEY_BROKER = "aws_kms"
    calls = []

    class Down:
        def create_dek(self, space, version):
            calls.append(space)
            raise ImproperlyConfigured("AWS KMS PII broker is unavailable.")

    monkeypatch.setattr("apps.encryption.services.configured_broker", Down)
    for pk, space in enumerate(spaces, 1):
        upgrade.add(pk, "Took tools home", space=space)
    upgrade.close()
    assert len(calls) == asked
    assert {row["revoked_reason"] for row in upgrade.cards} == {"Took tools home"}
    said = capsys.readouterr().out
    assert f"WARNING {len(spaces)} revoked member card(s)" in said and "manage.py finish_card_reasons" in said


def test_a_service_that_answers_again_starts_the_count_again_and_lost_local_keys_do_not_count(monkeypatch, settings):
    monkeypatch.setattr(migration.transaction, "atomic", lambda using: nullcontext())
    editor = SimpleNamespace(connection=SimpleNamespace(alias="default"))

    def answer(good):
        def ask(_apps, _editor, space):
            if space not in good:
                raise ImproperlyConfigured("no")
            return b"k" * 32, 1
        return ask

    def tried(broker, spaces, good):
        settings.PII_KEY_BROKER = broker
        monkeypatch.setattr(migration, "active_key", answer(good))
        keys, got = migration.Keys(None, editor), []
        for space in spaces:
            with suppress(Exception):
                got.append((space, keys.active(space))[0])
        return got
    assert tried("aws_kms", [1, 2, 3, 4, 5, 6], {3, 6}) == [3, 6]
    assert tried("aws_kms", [1, 2, 3, 4], {4}) == []
    assert tried("local", [1, 2, 3, 4], {4}) == [4]


def test_the_command_finishes_the_kept_reasons(upgrade):
    upgrade.add(1, "Took tools home", space=9)
    upgrade.add(2, "Hit a guest", note="Told him twice", space=5)
    upgrade.add(3, "lost", space=5)
    out = StringIO()
    call_command("finish_card_reasons", stdout=out)
    assert [row["revoked_reason"] for row in upgrade.cards] == ["other", "other", "lost"]
    assert [upgrade.read(row) for row in upgrade.cards] == ["Took tools home", "Told him twice\nHit a guest", ""]
    assert sorted(upgrade.locked) == [5, 9] and "No typed reason is left" in out.getvalue()


def test_the_command_leaves_a_card_that_was_erased_meanwhile_as_it_is(upgrade, monkeypatch):
    """r8 F2: the list is read first; the person deletes their account before their card's turn."""
    upgrade.add(1, "Hit a guest", space=9)
    monkeypatch.setattr(finish, "lock_shared_pii_fences",
                        lambda spaces: upgrade.cards[0].update(revoked_reason="other", revoked_note=""))
    call_command("finish_card_reasons", stdout=StringIO())
    assert (upgrade.cards[0]["revoked_reason"], upgrade.cards[0]["revoked_note"]) == ("other", "")


def test_the_command_never_gives_an_erased_person_a_note(upgrade):
    """r8 F1: erased before the update could move the words, so they are still in the reason."""
    upgrade.add(1, "Hit a guest", space=9)
    upgrade.erased.add(1)
    call_command("finish_card_reasons", stdout=StringIO())
    assert (upgrade.cards[0]["revoked_reason"], upgrade.cards[0]["revoked_note"]) == ("other", "")
    assert upgrade.keys == []


def test_the_command_seals_each_card_with_the_key_of_that_moment(upgrade, monkeypatch):
    """r8 F2: a key change that ends during the run retires the key of the first card."""
    upgrade.add(1, "Took tools home", space=9)
    upgrade.add(2, "Hit a guest", space=9)

    def lock(spaces):
        for key in upgrade.keys:
            key["status"] = "rotated"  # the next question finds no active key and makes the next one

    monkeypatch.setattr(finish, "lock_shared_pii_fences", lock)
    call_command("finish_card_reasons", stdout=StringIO())
    assert sorted(row["revoked_note"].split(":")[3] for row in upgrade.cards) == ["1", "2"]
    assert [upgrade.read(row) for row in upgrade.cards] == ["Took tools home", "Hit a guest"]


@pytest.mark.parametrize(("reason", "after"), [("Hit a guest", "other"), ("lost", "lost"), ("", "")])
def test_deleting_the_account_also_empties_a_kept_typed_reason(monkeypatch, reason, after):
    """r8 F1."""
    from apps.card_designs.holders_member import redact
    saved = []
    monkeypatch.setattr(MemberCard, "save", lambda self, update_fields=None, **kwargs: saved.extend(update_fields))
    card = MemberCard(pk=1, makerspace_id=9, card_number=4, revoked_reason=reason, revoked_note="Told him twice")
    redact(card)
    assert (card.revoked_reason, card.revoked_note) == (after, "") and {"revoked_reason", "revoked_note"} <= set(saved)


def test_a_card_that_is_already_blank_is_not_written_again(monkeypatch):
    """The kept record of a departed member stays as it was: same reason, same time of the last change."""
    from apps.card_designs.holders_member import redact
    monkeypatch.setattr(MemberCard, "save", lambda *args, **kwargs: pytest.fail("a blank card was written"))
    redact(MemberCard(pk=1, makerspace_id=9, card_number=4, revoked_reason="membership_revoked"))


def test_the_command_finds_nothing_to_do_the_second_time(upgrade, monkeypatch):
    from apps.encryption import services
    works = services.configured_broker

    def down():
        raise ImproperlyConfigured("no key")

    upgrade.add(1, "Took tools home", space=9)
    monkeypatch.setattr(services, "configured_broker", down)
    with pytest.raises(CommandError, match="1 card"):
        call_command("finish_card_reasons")
    monkeypatch.setattr(services, "configured_broker", works)
    call_command("finish_card_reasons", stdout=StringIO())
    once = dict(upgrade.cards[0])
    assert once["revoked_reason"] == "other" and upgrade.read(once) == "Took tools home"
    call_command("finish_card_reasons", stdout=StringIO())
    assert upgrade.cards == [once]


def test_the_next_key_number_skips_tables_that_do_not_exist_yet(monkeypatch):
    def rows(_apps, _editor, _app, name):
        if name != "MemberCard":
            raise LookupError(name)
        found = SimpleNamespace(order_by=lambda: SimpleNamespace(
            values_list=lambda *names, flat: SimpleNamespace(distinct=lambda: ["2", "3"])))
        return SimpleNamespace(filter=lambda **wanted: found)
    monkeypatch.setattr(migration, "_rows", rows)
    assert migration._next_version(None, None, 4, 1) == 4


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
@pytest.mark.parametrize("holder", [5, 6, None])
def test_the_note_is_masked_for_staff_who_only_scan_and_for_the_holder(monkeypatch, manages, shown, holder):
    from apps.makerspaces import member_card_serializers as module
    monkeypatch.setattr(module.MemberCardSerializer, "to_representation", lambda self, card: {"revoked_note": "Took a drill"})
    monkeypatch.setattr(module, "pii_visible", lambda viewer, space: True)
    monkeypatch.setattr(module.rbac, "can", lambda viewer, action, space: manages)
    context = {"request": SimpleNamespace(user=SimpleNamespace(pk=5))}
    data = module.MemberCardAdminSerializer(context=context).to_representation(SimpleNamespace(
        makerspace_id=4, membership=holder and SimpleNamespace(user_id=holder)))
    assert (data["revoked_note"] == "Took a drill") is (shown and holder != 5) and data["revoked_note"]


@pytest.mark.django_db
def test_an_archived_space_without_a_key_keeps_the_old_words(settings):
    """r5 F1 on real tables: no key, closed, encryption on."""
    from django.utils import timezone

    from apps.encryption.models import MakerspaceEncryptionKey
    from apps.makerspaces.models import Makerspace
    settings.PII_ENCRYPTION_ENABLED = False
    boss, card = _card("card-reason-closed")
    services.revoke_card(boss, card, reason="other", note="")
    MemberCard.objects.filter(pk=card.pk).update(revoked_reason="stole from Bob", revoked_note="")
    Makerspace.objects.filter(pk=card.makerspace_id).update(archived_at=timezone.now())
    assert not MakerspaceEncryptionKey.objects.filter(makerspace_id=card.makerspace_id).exists()
    settings.PII_ENCRYPTION_ENABLED = True
    editor = SimpleNamespace(connection=connection)
    migration.close_reasons(live_apps, editor)
    reason, stored = MemberCard.objects.values_list("revoked_reason", "revoked_note").get(pk=card.pk)
    assert reason == "other" and "Bob" not in stored
    assert migration.opened(migration.Keys(live_apps, editor), card.pk, card.makerspace_id, stored) == "stole from Bob"


@pytest.mark.django_db
def test_the_staff_list_shows_the_note():
    boss, card = _card("card-note")
    services.revoke_card(boss, card, reason="other", note="Took a drill")
    response = authenticated_client(boss).get(f"/api/v1/admin/makerspaces/{card.makerspace_id}/member-cards?status=revoked")
    assert response.status_code == 200 and response.data["results"][0]["revoked_note"] == "Took a drill"
