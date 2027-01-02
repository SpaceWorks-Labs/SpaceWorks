"""A personal access token's secret is disclosed only once."""
from hashlib import sha256

import pytest
from apps.apiclients.models_tokens import PersonalAccessToken
from django.urls import reverse
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.adapters.d02_telemetry import for_request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.modules.switch_matrix_helpers import live_space

from apps.audit.models import AuditLog
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth, pytest.mark.area_audit]
CASES = ("apps.apiclients.views_tokens.AccessTokenListCreateView:POST",)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_token_key_cannot_repeat_the_secret_or_create_a_different_token(transport):
    space = live_space("d02-person-token", {"member_accounts"})
    user = community_member(space, "d02-person-token-owner").user
    world = world_for(space, user)
    client = world.clients[transport]
    if transport == "native":
        client.credentials(**{name: value for name, value in client._credentials.items()
                              if name != "HTTP_X_MAKERSPACE_ID"})
    path = reverse("auth-access-tokens")
    request = prepare_replay(world, path, transport=transport, values={
        "name": "D02 account reader", "scopes": ["account:read"], "expires_in_days": 30,
    })
    request.telemetry = for_request(world, path, request.prepared.world.native_grant, selected=False)
    changed = request.changed({"name": "D02 replacement reader"})
    key = request.headers["HTTP_IDEMPOTENCY_KEY"]
    assert changed.headers["HTTP_IDEMPOTENCY_KEY"] == key
    rows = PersonalAccessToken.objects.filter(user=user)
    audits = AuditLog.objects.filter(actor=user, action="access_token.created")
    assert rows.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (201, None), answer(first)
    row = rows.get()
    token = first.data["token"]
    assert (first.data["id"], row.name, row.scopes, row.makerspace_id) == (
        row.pk, "D02 account reader", ["account:read"], None)
    assert token.startswith("swpat_") and sha256(token.encode()).hexdigest() == row.token_digest
    assert first["Cache-Control"] == "private, no-store"
    audit = audits.get()
    assert (audit.target_id, audit.meta["token_creation_key"]) == (str(row.pk), sha256(key.encode()).hexdigest())

    before = request.effects()
    replay, conflict = request.send(), changed.send()
    assert answer(replay) == answer(conflict) == (409, "token_already_created")
    assert replay.data == conflict.data
    assert set(replay.data) == {"detail", "code", "token_id"}
    assert replay.data["token_id"] == row.pk
    assert token not in replay.content.decode() and token not in conflict.content.decode()
    assert rows.count() == audits.count() == 1
    unchanged(before)
