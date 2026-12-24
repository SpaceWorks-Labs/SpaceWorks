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
    migration.close_reasons(live_apps, editor)
    assert MemberCard.objects.get(pk=card.pk).revoked_reason == "other"
