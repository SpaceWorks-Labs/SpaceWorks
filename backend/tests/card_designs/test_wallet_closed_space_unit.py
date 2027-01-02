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
from apps.tenant_migration.models import SourceMigrationGate

NOW = datetime(2026, 12, 25, 6, tzinfo=timezone.utc)
FAILED = object()


def _space(state="active", archived=False, gate="open"):
    """`gate` is the only thing that tells a moved space from an archived one: a move archives it as well."""
    assert state in Makerspace.LifecycleState.values and gate in SourceMigrationGate.State.values
    space = Makerspace(pk=1, name="Lab", lifecycle_state=state, archived_at=NOW if archived else None)
    SourceMigrationGate(makerspace=space, state=gate)  # also sets space.source_migration_gate
    return space


@pytest.fixture
def valid_card(monkeypatch):
    spec = SimpleNamespace(snapshot=lambda _c: {"name": "Ada", "number": "7"}, issuer=lambda _c: {"name": "Lab"},
                           desk_payload=lambda _c: "qr", standing=lambda _c: "valid", account_id=lambda _c: None)
    monkeypatch.setattr(content, "spec_for", lambda _kind: spec)
    monkeypatch.setattr(tokens, "live", lambda *_args: None)


@pytest.mark.parametrize("state, archived, gate, standing", [
    ("active", False, "open", "valid"), ("active", True, "open", "revoked"), ("suspended", False, "open", "valid"),
    ("importing", False, "open", "valid"), ("aborted", True, "open", "valid"),
    ("active", True, "quiesced", "revoked"), ("active", True, "migrated_out", "valid")])
def test_only_an_archived_space_voids_its_passes(valid_card, state, archived, gate, standing):
    card = SimpleNamespace(makerspace=_space(state, archived, gate))
    assert content.pass_content("member_card", card)["standing"] == standing


def test_an_archived_space_that_never_had_a_source_gate_is_closed(monkeypatch):
    def none(self, *_args, **_kwargs):
        raise SourceMigrationGate.DoesNotExist
    monkeypatch.setattr("django.db.models.query.QuerySet.get", none)
    assert content.space_closed(Makerspace(pk=1, lifecycle_state="active", archived_at=NOW))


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


def test_the_queries_leave_out_a_space_that_moved_and_keep_one_without_a_gate():
    from apps.card_designs.models import WalletPass
    where = str(WalletPass.objects.filter(content.closed_space_q()).query)
    gate = '"tenant_migration_sourcemigrationgate"'
    assert f"LEFT OUTER JOIN {gate}" in where  # an inner join would drop every space without a gate
    assert f"NOT ({gate}.\"state\" = migrated_out AND {gate}.\"state\" IS NOT NULL)" in where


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
    (_space(archived=True, gate="migrated_out"), False, 304, None)])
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
