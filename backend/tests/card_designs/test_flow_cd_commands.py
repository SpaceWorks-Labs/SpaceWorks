"""EVT-GAP-CD: the two writing management commands of the card modules (operator shell commands: no request actor, and
not tenant-scoped on purpose, so the edit-flow cells are run / rerun)."""
import hashlib
from io import StringIO

import pytest
from django.core.management import call_command

from apps.card_designs import segmentation
from apps.id_programmes import cards as programme_cards
from apps.id_programmes.models import IdProgrammeCard
from tests.id_programmes.test_flow_ip_routes import _world

pytestmark = pytest.mark.django_db


def test_rebuild_programme_email_digests_repairs_wrong_digests_and_a_rerun_changes_nothing():
    w = _world("cdc-digest")
    other = programme_cards.add(w.sm, w.prog, name="B", email="b@example.test")
    good = {card.pk: card.email_digest for card in (w.card, other)}
    IdProgrammeCard.objects.filter(pk=w.card.pk).update(email_digest=programme_cards.email_digest("moved@example.test"))
    first = StringIO()
    call_command("rebuild_programme_email_digests", stdout=first)
    assert first.getvalue().strip() == "1 digests rebuilt"
    assert {card.pk: card.email_digest for card in IdProgrammeCard.objects.all()} == good
    again = StringIO()
    call_command("rebuild_programme_email_digests", stdout=again)
    assert again.getvalue().strip() == "0 digests rebuilt"


def test_fetch_card_photo_model_writes_the_checksummed_model_and_a_rerun_rewrites_the_same_bytes(monkeypatch, tmp_path):
    payload = b"pretend-onnx-model"
    target = tmp_path / "models" / "photo.onnx"
    monkeypatch.setattr(segmentation, "model_path", lambda: target)
    monkeypatch.setattr(segmentation, "MODEL_SHA256", hashlib.sha256(payload).hexdigest())
    calls = []

    class Response:
        content = payload

        def raise_for_status(self):
            return None

    monkeypatch.setattr("httpx.get", lambda url, **kwargs: calls.append(url) or Response())
    for _ in range(2):
        out = StringIO()
        call_command("fetch_card_photo_model", stdout=out)
        assert out.getvalue().strip() == f"Model ready at {target}"
        assert target.read_bytes() == payload
    assert len(calls) == 2


def test_fetch_card_photo_model_refuses_a_download_that_does_not_match_the_pinned_checksum(monkeypatch, tmp_path):
    target = tmp_path / "models" / "photo.onnx"
    monkeypatch.setattr(segmentation, "model_path", lambda: target)

    class Response:
        content = b"tampered"

        def raise_for_status(self):
            return None

    monkeypatch.setattr("httpx.get", lambda url, **kwargs: Response())
    with pytest.raises(RuntimeError, match="pinned checksum"):
        call_command("fetch_card_photo_model", stdout=StringIO())
    assert not target.exists()
