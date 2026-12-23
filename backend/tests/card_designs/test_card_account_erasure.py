"""backend-B17 (decisions 2025, 2208) and F3: deleting an account takes the person off their ID cards; the
public check shows no person; their own export carries their cards."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts import account_purge
from apps.audit.models import AuditLog
from apps.card_designs import erasure, tokens, verification
from apps.card_designs.models import CardHolderExtras, CardJob, WalletPass
from apps.data_export.datasets import DATASETS
from apps.data_export.subject_archive import project_subject_row
from apps.data_export.subject_selectors import subject_query
from apps.data_export.types import Fidelity
from apps.events.models import Event, EventIdCard
from apps.id_programmes import cards as programme_cards
from apps.id_programmes.models import IdProgrammeCard
from apps.makerspaces.models import MemberCardSettings
from tests.card_designs.flow_cd_world import rich_world

pytestmark = pytest.mark.django_db


def _world(slug, monkeypatch):
    w = rich_world(slug)
    programme_cards.decide(w.sm, w.prog, "approve", [w.pc.pk])
    MemberCardSettings.objects.update_or_create(makerspace=w.space, defaults={"public_verify": True})
    Event.objects.filter(pk=w.event.pk).update(status="published")
    IdProgrammeCard.objects.filter(pk=w.pc.pk).update(user=w.mem, verify_show_name=True,
                                                     photo_object_key="card-photos/p", photo_size_bytes=5)
    EventIdCard.objects.filter(pk=w.ec.pk).update(printed_name="Member Person", verify_show_name=True,
                                                  photo_object_key="card-photos/e", photo_size_bytes=5)
    w.deleted = []
    monkeypatch.setattr(erasure, "delete", w.deleted.append)
    return w


def _purge(user):
    user.deletion_requested_at = timezone.now() - timedelta(days=91)
    user.deletion_purge_after = timezone.now() - timedelta(days=1)
    user.is_active = False
    user.save()
    counts = {"purged": 0, "skipped": 0, "failed": 0}
    account_purge.purge_account(user.pk, counts)
    assert counts["failed"] == 0


def test_purging_an_account_blanks_every_card_and_its_stored_files(monkeypatch):
    w = _world("b17-erase", monkeypatch)
    number = IdProgrammeCard.objects.get(pk=w.pc.pk).id_number
    CardHolderExtras.objects.create(makerspace=w.space, event_card=w.ec, blood_group="O+", consent_at=timezone.now())
    wallet = WalletPass.objects.create(makerspace=w.space, programme_card=w.pc, platform="apple", serial="b17-erase")
    job = CardJob.objects.create(makerspace=w.space, kind="bulk_sheet", scope="id_programme", idempotency_key="b17",
                                 targets=[w.pc.pk], total=1, state="succeeded", result_key="card-jobs/sheet")
    live = {kind: tokens.mint(kind, card).token for kind, card in (("programme_card", w.pc), ("event_card", w.ec))}

    _purge(w.mem)

    programme = IdProgrammeCard.objects.get(pk=w.pc.pk)
    assert (programme.name, programme.email, programme.answers, programme.photo_object_key) == ("", "", "", "")
    assert (programme.id_number, programme.status) == (number, "approved")
    event = EventIdCard.objects.get(pk=w.ec.pk)
    assert (event.printed_name, event.photo_object_key, event.status) == ("", "", "active")
    assert {"card-photos/p", "card-photos/e", "card-jobs/sheet"} <= set(w.deleted)
    job.refresh_from_db()
    wallet.refresh_from_db()
    assert job.result_key == "" and wallet.voided_at is not None
    assert not CardHolderExtras.objects.filter(event_card=w.ec).exists()
    for token in live.values():
        answer = verification.check(token)
        assert answer["holder"] is None
    assert AuditLog.objects.filter(action="card.holder_erased", makerspace=w.space).count() >= 3


def test_the_public_check_shows_no_person_as_soon_as_the_account_is_deleted(monkeypatch):
    w = _world("b17-departed", monkeypatch)
    token = tokens.mint("programme_card", w.pc).token
    assert verification.check(token)["holder"]["name"]
    type(w.mem).objects.filter(pk=w.mem.pk).update(deletion_requested_at=timezone.now())
    assert verification.check(token)["holder"] is None


def test_a_person_export_carries_their_own_programme_and_event_cards_only(monkeypatch):
    w = _world("b17-export", monkeypatch)
    for model, card in ((IdProgrammeCard, w.pc), (EventIdCard, w.ec)):
        rows = subject_query(model, w.mem, w.space.pk)
        assert [row.pk for row in rows] == [card.pk]
        assert not subject_query(model, w.mem2, w.space.pk).exists()
        dataset = next(d for (fidelity, _), d in DATASETS.items()
                       if fidelity is Fidelity.PORTABLE and d.model == model._meta.label)
        projected = project_subject_row(dataset, rows.get(), w.mem.pk)
        assert not {"status_reason", "revoked_reason", "revoked_by", "invite_digest",
                    "email_digest", "photo_object_key"} & set(projected)
