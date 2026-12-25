"""A closed or paused space and its wallet passes (servability-r2 F2, F4). No database."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from rest_framework.test import APIRequestFactory

from apps.card_designs import switches, tokens
from apps.card_designs.wallet import apple, content, google, push, service, views_apple
from apps.makerspaces.models import Makerspace

NOW = datetime(2026, 12, 25, 6, tzinfo=timezone.utc)
FAILED = object()


def _space(state="active", archived=False):
    return Makerspace(pk=1, name="Lab", lifecycle_state=state, archived_at=NOW if archived else None)


@pytest.fixture
def valid_card(monkeypatch):
    spec = SimpleNamespace(snapshot=lambda _c: {"name": "Ada", "number": "7"}, issuer=lambda _c: {"name": "Lab"},
                           desk_payload=lambda _c: "qr", standing=lambda _c: "valid", account_id=lambda _c: None)
    monkeypatch.setattr(content, "spec_for", lambda _kind: spec)
    monkeypatch.setattr(tokens, "live", lambda *_args: None)


@pytest.mark.parametrize("state, archived, standing", [
    ("active", False, "valid"), ("active", True, "revoked"), ("suspended", False, "valid"),
    ("importing", False, "valid"), ("aborted", True, "valid"), ("migrated_out", True, "valid")])
def test_only_an_archived_space_voids_its_passes(valid_card, state, archived, standing):
    card = SimpleNamespace(makerspace=_space(state, archived))
    assert content.pass_content("member_card", card)["standing"] == standing


def _pass(pk, makerspace, **values):
    return SimpleNamespace(**{"pk": pk, "makerspace_id": pk, "makerspace": makerspace, "holder_kind": "member_card",
                              "member_card": SimpleNamespace(makerspace=makerspace), "voided_at": None,
                              "last_push_failed_at": None, "last_updated_at": NOW - timedelta(days=1),
                              "content_digest": "old", "platform": "google", "serial": str(pk), "generation": 1,
                              **values})


@pytest.fixture
def sweep(monkeypatch, valid_card):
    """Run the real sweep over given passes -> the ids that were sent. FAILED makes a pass refuse."""
    def run(*rows, closed=()):
        sent = []

        @contextmanager
        def gate(makerspace_id, *, operation, counts):
            if makerspace_id in closed:
                counts["skipped"] = counts.get("skipped", 0) + 1
            yield makerspace_id not in closed

        def deliver(row, shown, _generation):
            if row.content_digest is FAILED:
                raise RuntimeError("refused")
            sent.append((row.pk, shown["standing"]))
            return True

        monkeypatch.setattr(service, "_due_passes", lambda _now: rows)
        monkeypatch.setattr(service.rotation, "batch", lambda due, _label, _limit: due)
        monkeypatch.setattr(service, "fanout_tenant_write", gate)
        monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda *_args: True)
        monkeypatch.setattr(push, "publish", lambda row, _content: row.generation + 1)
        monkeypatch.setattr(push, "deliver", deliver)
        assert service.sweep_changed() == len(sent)
        return sent
    return run


def test_a_refused_pass_does_not_stop_the_next(sweep):
    assert sweep(_pass(1, _space(), content_digest=FAILED), _pass(2, _space(), voided_at=NOW)) == [(2, "valid")]


def test_a_closed_gate_skips_only_its_own_space(sweep):
    assert sweep(_pass(1, _space()), _pass(2, _space()), closed={1}) == [(2, "valid")]


def test_the_pass_of_an_archived_space_is_sent_as_void(sweep):
    assert sweep(_pass(1, _space(archived=True))) == [(1, "revoked")]


def test_the_sweep_leaves_out_spaces_that_wait_and_takes_archived_ones(monkeypatch):
    from django.db.models import Q
    monkeypatch.setattr(switches, "live_holder_q", lambda **_kw: Q(member_card__isnull=False))
    where = str(service._due_passes(NOW).query)
    assert '"makerspaces_makerspace"."archived_at" IS NULL' in where
    assert '"makerspaces_makerspace"."lifecycle_state" IN (active)' in where
    assert '"last_updated_at" < ("makerspaces_makerspace"."archived_at")' in where


def test_google_saying_the_void_pass_is_gone_ends_the_retries(monkeypatch):
    monkeypatch.setattr(google, "google_for", lambda *_: SimpleNamespace())
    monkeypatch.setattr(google, "_access_token", lambda *_: "token")
    monkeypatch.setattr(google, "wallet_object", lambda *a, **k: {"id": "x"})
    monkeypatch.setattr(google.httpx, "patch", lambda *a, **k: httpx.Response(410))
    row = SimpleNamespace(makerspace_id=1, serial="s", voided_at=None)
    assert google.push_update(row, {"standing": "revoked"}) is True
    assert google.push_update(row, {"standing": "valid"}) is False


@pytest.mark.parametrize("space, voided, status, standing", [
    (_space("suspended"), False, 304, None), (_space("suspended"), True, 200, "valid"),
    (_space(archived=True), False, 200, "revoked"), (_space(), False, 200, "valid"),
    (_space("migrated_out", archived=True), False, 304, None)])
def test_the_phone_never_gets_a_fresh_valid_pass_of_a_space_that_is_not_open(
        monkeypatch, valid_card, space, voided, status, standing):
    built = []
    row = _pass(1, space, voided_at=NOW if voided else None)
    row.last_updated_at = NOW
    monkeypatch.setattr(views_apple, "_pass", lambda *_args: row)
    monkeypatch.setattr("apps.card_designs.holders.registered", lambda: {"member_card": None})
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda *_args: True)
    monkeypatch.setattr(apple, "build_pkpass", lambda _row, shown: built.append(shown["standing"]) or b"pass")
    answer = views_apple.ApplePassLatestView.as_view()(APIRequestFactory().get("/"), pass_type="p", serial="1")
    assert answer.status_code == status
    assert built == ([standing] if standing else [])
