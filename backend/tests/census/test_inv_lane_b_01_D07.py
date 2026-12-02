"""Lane B member-actor and committed-world slot probes (D07 inventory, obligation 1; decision 1081 (1), (2), (4)).

The shared slot probe sends as the STAFF actor inside the test's own transaction. Two classes of lane-B routes cannot be
proven that way, so this module runs the same differential probe (valid LOCAL command admitted first; then ONE slot replaced
by a real object of the other tenant and by a missing id; no domain write, no seeded row changed) with:

* `member`    a plain member of the home space (authenticated non-staff, both transports), module-scoped world;
* `committed` the real encryption service: tenant PII keys are minted in COMMITTED autocommit (the product refuses a key
              preparation inside an open transaction), the home control is a real committed request, and the world is
              flushed after each case (reimbursement writers: decision 1081 (4)).

Answers: a staff route keeps the decided oracle; any other route must refuse foreign and missing with the SAME typed 4xx, or
match the reviewed per-route pair of `inv_lane_b_01_D07.SLOT_ORACLE_OVERRIDES` (public-space existence is not secret).
Pins: `inv_lane_b_01_D07.record` (kind `lane_b_slots`); a pinned case that stops passing is a red test.
"""
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from django.utils import timezone

from tests.census import inv_lane_b_01_D07 as shard
from tests.census.adapters.d07_factory import from_objects, prepare
from tests.census.adapters.d07_models import local_row
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, pinned, qualifying
from tests.census.inv_probe_D07 import admitted, early, is_refusal, platform_only, refusal_pair, worlds
from tests.census.inv_slots_D07 import eligible
from tests.census.inventory_census_D07 import MISSING, answer, clients_for, send, staff
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_b]

COMMITTED_APPS = frozenset({"event_reimbursements"})


def signed_caller(op):
    """Device (signed protocol) and API-client (HMAC) routes answer a JWT caller 401 before any slot is read: they have their own
    signed probes (test_inv_lane_b_05 / 06 / 07)."""
    return op.path.startswith("/api/v1/device/") or op.bare_name.startswith("integration-")


def mine(op):
    app = app_of(op)
    if signed_caller(op) or shard.dedicated(op):
        return False
    if app not in shard.APPS:
        return False
    if app not in COMMITTED_APPS and (staff(op) or op.path.startswith("/api/v1/admin/")):
        return False  # staff routes: the shared staff probe (builders), not a member world
    if app != "events":
        return True
    return not op.path.startswith("/api/v1/admin/") and "/member/makerspaces/<int:makerspace_id>/events/<int:pk>" not in op.path


def world_kind(op):
    return "committed" if app_of(op) in COMMITTED_APPS else "member"


def ident(item):
    return case_id(item[0], item[2])


def cases(wanted="member"):
    shared = pinned("slots")  # already pinned by the shared (staff) probe: not this module's
    from tests.census.inv_lane_b_05_D07 import extra_items
    named = {(item[0].key, item[2]) for item in eligible()}
    candidates = [*eligible(), *[item for item in extra_items() if (item[0].key, item[2]) not in named]]
    chosen = [item for item in candidates if mine(item[0]) and world_kind(item[0]) == wanted and ident(item) not in shared]
    if not qualifying(lane="b"):
        keep = shard.pinned_ids()
        chosen = [item for item in chosen if ident(item) in keep]
    result = []
    for item in chosen:
        marks = [getattr(pytest.mark, "inv_" + app_of(item[0]))]
        if ident(item) in shard.OTHER_DEFECTS:
            marks.append(pytest.mark.xfail(strict=True, raises=AssertionError, reason=shard.OTHER_DEFECTS[ident(item)]))
        if ident(item) in shard.HIDDEN_SPACE_DEFECTS:
            marks.append(pytest.mark.xfail(strict=True, raises=HiddenSpaceOracleDefect, reason=shard.HIDDEN_SPACE_DEFECTS[ident(item)]))
        result.append(pytest.param(*item, id=ident(item), marks=marks))
    return result


@pytest.fixture(scope="module")
def member_world(object_world, django_db_blocker):  # noqa: F811
    """object_world plus a plain member of each tenant; the clients authenticate as the HOME member."""
    from apps.makerspaces.models import MakerspaceMembership
    from tests.events.checkin_helpers import make_member
    from django.test import override_settings
    from apps.notifications import browser_alert_crypto as crypto
    # Web push needs a configured VAPID key pair: a P-256 private scalar generated here, never a real credential.
    push = override_settings(WEB_PUSH_VAPID_PRIVATE_KEY=crypto.b64u((7).to_bytes(32, "big")),
                             WEB_PUSH_VAPID_SUBJECT="mailto:ops@example.test")
    from django.http import HttpResponse
    from apps.makerspaces import public_page_assets as assets
    from tests.census.inv_lane_b_02_D07 import NOTICE_IMAGES as objects
    store = pytest.MonkeyPatch()
    # The enhanced event website (apps/makerspaces/public_page_access.py `_request_tenant_ids`) refuses a Host that is neither a tenant
    # domain nor an infra host: the test client's host is declared an infra host the way the website suites do (round11_r30_07).
    from django.conf import settings as django_settings
    store.setattr(django_settings, "INFRA_HOSTS", ["testserver", "localhost"], raising=False)
    store.setattr(django_settings, "PUBLIC_APP_BASE_URL", "http://testserver", raising=False)
    # In-memory object store for the notice picture pipeline (the tests/comp4/test_notice_image.py pattern).
    store.setattr(assets.website_assets, "_put", lambda key, data, mime: objects.update({key: data}))
    store.setattr(assets.website_assets, "delete_object", lambda key: objects.pop(key, None) is not False)
    store.setattr(assets.limits, "add_storage", lambda owner, size: None)
    store.setattr(assets.limits, "free_storage", lambda owner, size: None)
    store.setattr("apps.makerspaces.website_serving.private_image_response",
                  lambda key: HttpResponse(objects[key], content_type="image/webp"))
    from tests.census.inv_lane_b_02_D07 import FakeCertificateClient
    store.setattr("apps.events.certificates.outputs._client", lambda endpoint: FakeCertificateClient())
    from apps.integrations.models_push import PlatformPushSettings
    from tests.census.inv_lane_b_03_D07 import firebase_send_double, firebase_web_config, service_account_json
    # Browser Firebase: a dummy service account (generated key) behind the real settings row, and the outbound FCM send doubled.
    store.setattr(PlatformPushSettings, "get_fcm_service_account", lambda self: service_account_json())
    store.setattr("apps.notifications.browser_firebase_challenge.send_challenge", firebase_send_double)
    with django_db_blocker.unblock(), push:
        PlatformPushSettings.objects.update_or_create(pk=1, defaults={
            "firebase_web_config": firebase_web_config(), "fcm_service_account": "d07-placeholder"})
        members = {tenant.pk: make_member(tenant, "d07b-member") for tenant in (object_world.home, object_world.away)}
        rows = {tenant.pk: {**object_world.rows[tenant.pk],
                            "makerspaces.MakerspaceMembership": MakerspaceMembership.objects.get(
                                user=members[tenant.pk], makerspace=tenant)}
                for tenant in (object_world.home, object_world.away)}
        yield SimpleNamespace(home=object_world.home, away=object_world.away, actor=members[object_world.home.pk],
                              clients=clients_for(members[object_world.home.pk], object_world.home), rows=rows,
                              staff_actor=object_world.actor)
        store.undo()


def values(converter, selector, model, kind, home, away):
    if kind == "tenant":
        local, foreign = home.space, away.space
    else:
        local, foreign = local_row(model, home), local_row(model, away)
    spell = (lambda row: row.slug) if converter == "slug" else (lambda row: row.pk)
    missing = "d07-missing" if converter == "slug" else UUID(int=MISSING) if converter == "uuid" else MISSING
    return spell(local), spell(foreign), missing


def operation_worlds(op, world, wkind):
    """(home world, away world, clients) of the actor this route is meant for."""
    if wkind == "member":
        home, away = worlds(world)
        return home, away, world.clients
    rows, clients = world.rows, world.clients  # the manager is also a community member here (see the fixture): D02's own shape
    pair = [from_objects(tenant, rows[tenant.pk]["makerspaces.MakerspaceMembership"].user, rows[tenant.pk], clients)
            for tenant in (world.home, world.away)]
    return pair[0], pair[1], clients


def committed_state(op, each):
    """D02's reviewed per-family state for a reimbursement route (programme, request, award, claim, receipt ...), built by the
    real writers with this world's actor as both finance and participant, inside the caller's key context."""
    from tests.census.adapters.d02_workflow_worlds import for_operation
    from tests.census.adapters.serializer_factory_D06 import World
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    if op.bare_name == "admin-event-reimbursement-programme" and op.method == "POST":
        return  # this route CREATES the programme (201): the state builder would make it first and answer 200
    cls = op.cls
    shim = SimpleNamespace(view_key=cls.__module__ + "." + cls.__qualname__, callback=op.callback, method=op.method,
                           path=op.path, name=op.name, key=op.key, cls=cls, bare_name=op.bare_name)
    with boundary_tenant_write(each.space.pk):
        scratch = World(space=each.space, actor=each.actor, objects=dict(each.objects))
        for_operation(shim, scratch)
    each.objects.update({name: row for name, row in scratch.objects.items() if hasattr(row, "_meta")})
    # The shared chain builders name their finance and owner accounts with fixed usernames: make them unique per space so the
    # away world's chain can be built beside the home one.
    from django.db.models import F, Value
    from django.db.models.functions import Concat
    from apps.accounts.models import User
    User.objects.filter(username__in=["d07-grant-finance", "d07-grant-owner", "d07-receipt-owner"]).update(
        username=Concat(F("username"), Value("-" + str(each.space.pk))))


def committed_control(op, client, prepared):
    """The HOME control as a REAL committed request (key preparation is refused inside an open transaction)."""
    from tests.census.assertions_census_D07 import require_success, success_contract
    contract = success_contract(op)
    return require_success(op, send(client, op, body=prepared.body, bindings=prepared.bindings, query=prepared.query), contract)


class HiddenSpaceOracleDefect(AssertionError):
    """A foreign space that is NOT servable (archived/hidden) answers differently from a missing id (decision 1081 (2))."""


def hidden_space_conceals(op, selector, kind, away, client, prepared, foreign, missing_response):
    """Decision 1081 (2): the reviewed pair above holds for a PUBLIC (servable) space only; an archived space must conceal
    with the answer a missing id gets (status, code AND body)."""
    if kind != "tenant":
        return
    from django.utils import timezone
    from apps.makerspaces.models import Makerspace
    Makerspace.objects.filter(pk=away.space.pk).update(archived_at=timezone.now())
    with no_domain_writes(route_name=op.bare_name):
        hidden = send(client, op, body=prepared.body, query=prepared.query, bindings={**prepared.bindings, selector: foreign})
    if (answer(hidden), hidden.data) != (answer(missing_response), missing_response.data):
        raise HiddenSpaceOracleDefect((op.key, selector, answer(hidden), hidden.data, answer(missing_response), missing_response.data))


def probe(op, converter, selector, model, kind, transport, world):
    if shard.keeps_cache(op):
        # `send` clears the cache before every request, which would drop the challenge the body names (a proof held in the real store).
        from unittest.mock import patch
        with patch("django.core.cache.cache.clear", lambda *args, **kwargs: None):
            return _probe(op, converter, selector, model, kind, transport, world)
    return _probe(op, converter, selector, model, kind, transport, world)


def _probe(op, converter, selector, model, kind, transport, world):
    wkind = world_kind(op)
    home, away, clients = operation_worlds(op, world, wkind)
    client = clients[transport]
    if wkind == "member":
        for hook in shard.PRESEED:
            hook(op, home, world)
        from tests.census.inv_lane_b_05_D07 import AWAY_PRESEED
        for hook in AWAY_PRESEED:  # the other tenant's own rows for a slot whose generic fixture cannot be built
            hook(op, away, world)
    if wkind == "committed":
        from tests.census.adapters.d02_construction_keys import construction_keys
        for each in (home, away):
            with construction_keys(each.space):
                committed_state(op, each)
    local, foreign, missing = values(converter, selector, model, kind, home, away)
    assert foreign != local
    if wkind == "committed":
        from tests.census.adapters.d02_construction_keys import construction_keys
        with construction_keys(home.space):
            prepared = prepare(op, home, transport=transport)
    else:
        prepared = prepare(op, home, transport=transport)
    assert str(prepared.bindings.get(selector)) == str(local), (op.key, selector, prepared.bindings)
    if transport == "native" and shard.browser_only(op):
        # A route that is browser-only BY DESIGN refuses every native session before it reads a slot: the proof is that a foreign and a
        # missing value get the same refusal (status, code and body), and that the refusal is the documented one.
        refused = []
        for target in (foreign, missing):
            with no_domain_writes(route_name=op.bare_name):
                refused.append(send(client, op, body=prepared.body, query=prepared.query, bindings={**prepared.bindings, selector: target}))
        assert [answer(r) for r in refused] == [(403, "permission_denied")] * 2, [(answer(r), r.data) for r in refused]
        # (the origin scope of apps/makerspaces/origin_scope.py can answer before browser_firebase_permissions.py:23, so the text is not pinned)
        assert refused[0].data == refused[1].data, [r.data for r in refused]
        return
    if not platform_only(op) and not early(op):
        (committed_control if wkind == "committed" else admitted)(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for each in (home, away) for row in each.objects.values()], domain_audit_count())

    before, responses = retained(), []
    for target in (foreign, missing):
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, body=prepared.body, query=prepared.query,
                                  bindings={**prepared.bindings, selector: target}))
        assert retained() == before
    override = shard.override_for(op, selector)
    if transport == "native" and kind == "tenant":
        # A native token is bound to ONE selected makerspace (origin scope, apps/makerspaces/origin_scope.py:129-141; decisions 733 and
        # 1119(b)): any other makerspace target, foreign or missing, is refused before the view runs, with the same 403 and the same
        # body, so the proof is "foreign == missing" (status, code and body).
        # (a route with no JWT authenticator, such as a bearer-link feed, never reaches the scope check and answers its own identical 404.)
        if all(is_refusal(r) for r in responses) and answer(responses[0])[1] and refusal_pair(responses):
            return
        # A PUBLIC route the origin scope does not cover reaches its own lookup, whose foreign/missing answers may differ because a public
        # space's existence is not secret (decision 1081 (2)): then the reviewed pair of the browser transport governs it.
        assert override is not None and op.path.startswith("/api/v1/public/"), [(answer(r), r.data) for r in responses]
        assert [answer(r) for r in responses] == [tuple(override[0]), tuple(override[1])], (override[2], [answer(r) for r in responses])
        hidden_space_conceals(op, selector, kind, away, client, prepared, foreign, responses[1])
        return
    if override is not None:
        assert [answer(r) for r in responses] == [tuple(override[0]), tuple(override[1])], (override[2], [answer(r) for r in responses])
        hidden_space_conceals(op, selector, kind, away, client, prepared, foreign, responses[1])
        return
    if staff(op):
        from tests.census.oracles_census_D07 import foreign_answer
        expected = foreign_answer(op, transport) if kind == "tenant" or selector in {"pk", "product_pk"} else (404, "not_found")
        assert [answer(r) for r in responses] == [expected, expected], [(answer(r), r.data) for r in responses]
        return
    assert all(is_refusal(r) for r in responses), [answer(r) for r in responses]
    assert refusal_pair(responses), [(answer(r), r.data) for r in responses]


@pytest.mark.parametrize("op,converter,selector,model,kind", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_b_member_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, member_world, request):
    if transport == "native" and ident((op, converter, selector)) in shard.NATIVE_OTHER_DEFECTS:
        request.applymarker(pytest.mark.xfail(strict=True, raises=AssertionError,
                                              reason=shard.NATIVE_OTHER_DEFECTS[ident((op, converter, selector))]))
    probe(op, converter, selector, model, kind, transport, member_world)
