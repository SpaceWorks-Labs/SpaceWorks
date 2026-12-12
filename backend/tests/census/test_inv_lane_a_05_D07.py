"""D07 inventory lane A: member/public routes keyed by a makerspace slug answer by the reviewed pair (decision 1081, item 2).

The unmodified HOME request is admitted; then the slug is replaced by (a) a real foreign PUBLIC space, which answers the
reviewed `foreign` pair of `inv_lane_a_04_D07.ORACLE_ROWS` (a public space's existence is not secret), (b) a missing slug, which
answers 404 `not_found`, and (c) the same foreign space made NON-PUBLIC (suspended), which must answer EXACTLY like the missing
slug (status, code and body): a hidden space conceals. No domain write, no seeded row changed."""
import pytest

from tests.census.adapters.d07_factory import prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_lane_a_03_D07 import ORACLE, ident, pinned
from tests.census.inv_lane_a_04_D07 import SLOT, overrides
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import qualifying
from tests.census.inv_probe_D07 import admitted, early, platform_only, refusal_pair, worlds
from tests.census.inventory_census_D07 import answer, operations, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_a_oracle]
MISSING_SLUG = "d07-missing"
NATIVE_REFUSAL = (403, "permission_denied")


def cases():
    keep = None if qualifying(lane="a") else pinned(ORACLE)
    by_key = {op.key: op for op in operations()}
    found = [(by_key[key], selector, rule) for (key, selector), rule in overrides().items()]
    return [pytest.param(op, rule, id=ident((op, "slug", selector)), marks=getattr(pytest.mark, "inv_" + app_of(op)))
            for op, selector, rule in found if keep is None or ident((op, "slug", selector)) in keep]


@pytest.mark.parametrize("op,rule", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_foreign_public_slug_answers_its_reviewed_pair_and_a_hidden_space_conceals(op, rule, transport, object_world):
    from apps.makerspaces.models import Makerspace
    home, away = worlds(object_world)
    client = object_world.clients[transport]
    prepared = prepare(op, home, transport=transport)
    assert prepared.bindings[SLOT] == home.space.slug
    if not platform_only(op) and not early(op):
        admitted(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for world in (home, away) for row in world.objects.values()], domain_audit_count())

    def ask(slug):
        with no_domain_writes(route_name=op.bare_name):
            return send(client, op, body=prepared.body, query=prepared.query, bindings={**prepared.bindings, SLOT: slug})

    before = retained()
    foreign, missing = ask(away.space.slug), ask(MISSING_SLUG)
    assert retained() == before
    if transport == "native" and answer(foreign) == NATIVE_REFUSAL:
        # A native device grant is pinned to ONE makerspace (`Makerspace target does not match the selected makerspace.`):
        # every other slug, a real space or not, is refused alike, so no existence is told.
        # Decision 1119(b): a PUBLIC foreign slug and a missing slug answer the SAME 403 text ("could not be resolved",
        # apps/makerspaces/origin_scope.py), so a native caller learns nothing about which slugs exist. The hidden-space step below
        # proves a suspended space answers exactly like the missing slug.
        assert [answer(r) for r in (foreign, missing)] == [NATIVE_REFUSAL] * 2, [(answer(r), r.data) for r in (foreign, missing)]
        assert foreign.data["detail"] == missing.data["detail"] and "could not be resolved" in str(missing.data["detail"])
    else:
        assert answer(foreign) == rule["foreign"], (op.key, transport, rule["source"], foreign.data)
        assert answer(missing) == rule["missing"], (op.key, transport, missing.data)
    Makerspace.objects.filter(pk=away.space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    hidden = ask(away.space.slug)
    if rule["hidden"] is not None:  # reviewed exception: a paused space is told on purpose (see the rule's source)
        assert answer(hidden) == rule["hidden"], (op.key, transport, hidden.data)
    else:
        assert refusal_pair([hidden, missing]), [(answer(r), r.data) for r in (hidden, missing)]
