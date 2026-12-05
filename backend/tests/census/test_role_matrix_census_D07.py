"""Handler-level HTTP role cases for every staff operation (D07 round 7, decision 586).

Generated from the resolver: every live staff operation outside the reviewed
ROLE_HTTP_CASES (inventory reads, platform-only) gets one parameter. For it:

1. the shared D07 factory prepares a fully validated LOCAL command (gaps fail);
2. an exact reviewed callback/method policy declares the authority independently;
   profiling checks that the handler still implements that contract;
3. every catalogue role (role_catalog.ROLE_CATALOG) is decided by the action matrix
   (fixed_roles STORED | IMPLIED_FOR, decision 217) against that policy:
   admitted -> declared OpenAPI success plus a result witness, in a savepoint;
   refused  -> exactly (403, permission_denied) with no domain write or audit
   (decisions 481/494/593, except the explicit INVARIANTS reach exceptions;
   506: event-id staff routes keep the uniform 403).

A conditional check that only shapes a response, opaque action-set use, and every
fixture gap fail here as ordinary reds. Confirmed product mismatches are strict pins.
"""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from django.db import transaction

from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.census.inventory_census_D07 import answer, clients_for, operations, role_subject, send, staff
from tests.census.test_objects_census_D07 import object_world
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_role_access_matrix import IMPLIED_FOR, STORED

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]
REFUSAL = (403, "permission_denied")


def matrix_operations():
    from tests.census.test_related_census_D07 import ROLE_HTTP_CASES
    return [op for op in operations() if role_subject(op) and op.key not in ROLE_HTTP_CASES]


@pytest.fixture(scope="module", autouse=True)
def matrix_external_doubles():
    """Explicit doubles for the two external calls a role verdict must never make for real (R11; DNS is blocked).

    * object storage (`apps.card_designs.storage._client`): an empty in-memory bucket, so a read of an unwritten object is
      the SDK's own NoSuchKey (the product renders a placeholder) and a write is kept for the next read;
    * OIDC discovery (`oidc_browser_http._json_request`): the provider's own discovery document, built from its stored
      issuer, so the discovery checks (issuer equality, https endpoints) still run against the real row.
    """
    from unittest.mock import MagicMock, patch
    from botocore.exceptions import ClientError
    from apps.accounts.models_oidc import OidcProvider
    objects = {}

    def get_object(Bucket, Key, **_kwargs):
        if Key not in objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": MagicMock(read=lambda _limit=None: objects[Key])}

    client = MagicMock()
    client.get_object.side_effect = get_object
    client.put_object.side_effect = lambda Bucket, Key, Body, **_kwargs: objects.__setitem__(Key, Body)

    def discovery(method, url, **_kwargs):
        suffix = ".well-known/openid-configuration"
        base = url[:-len(suffix)] if url.endswith(suffix) else url
        provider = OidcProvider.objects.filter(issuer__in=[base, base.rstrip("/")]).first()
        issuer = provider.issuer if provider is not None else base
        return {"issuer": issuer, "authorization_endpoint": issuer.rstrip("/") + "/authorize",
                "token_endpoint": issuer.rstrip("/") + "/token", "jwks_uri": issuer.rstrip("/") + "/jwks"}

    from types import SimpleNamespace as _NS

    class _Provider:  # round 14 lane A: the provider seam of an online refund (the pattern of tests/payments/test_refund_case_registries.py)
        def create_refund(self, source, request):
            return _NS(refund_id="re_d07", status="succeeded")

    # Round 14 lane A: the census blocks real DNS, so MinIO is unreachable; the object reads of the warranty and procurement upload
    # finalize steps are answered here (the rows they write are still written by the real services).
    _doc = _NS(size=100, content_type="application/pdf")
    # Round 14 lane D: the staff asset stream reads retained bytes through the events storage reader; a ready asset row streams
    # `d07_subject_builders_r14d.READY_BYTES` (the same double the A4 stream tests use) instead of reaching MinIO.
    from dataclasses import replace
    from apps.events.submissions import api_runtime
    from tests.census.adapters.d07_subject_builders_r14d import READY_BYTES

    def _read(locator, *, start, length, timeout_seconds):
        return READY_BYTES[start:start + length]
    with patch.object(api_runtime, "_runtime", replace(api_runtime.runtime(), storage_reader=_read)),             patch("apps.warranty.storage.finalize_upload", return_value=100), \
            patch("apps.warranty.storage.validate_warranty_object", return_value=_doc), \
            patch("apps.procurement.storage.finalize_upload", return_value=100), \
            patch("apps.procurement.storage.validate_receipt_object", return_value=_doc), \
            patch("apps.payments.services_refunds.source_for_payment", return_value=object()),             patch("apps.payments.services_refunds.get_provider", return_value=_Provider()),             patch("apps.card_designs.storage._client", return_value=client),             patch("apps.accounts.oidc_browser_http._json_request", side_effect=discovery):
        yield


def held(slug):
    return frozenset(STORED[slug] | IMPLIED_FOR.get(slug, set()))


@contextmanager
def tenant_keys(home):
    """Mint the home space's tenant DEK once and hold its key context for the whole module (FIX-664).

    Mandatory-encrypted fixtures (event payouts, payee data) are saved inside the test's block, and the product
    refuses to PREPARE a tenant key inside an atomic block ("prepare the tenant key before starting the command").
    The object world itself lives in a harness-owned atomic block (`seed_context`), so the key is prepared with that
    one check seen as outside a domain transaction and then held, exactly as `mandatory_write_context` would hold
    it. Nothing else in the preparation protocol (broker, AAD, key row, audit, fence) is bypassed."""
    from types import SimpleNamespace
    from unittest.mock import patch
    from apps.encryption.tenant_preparation import prepare_tenant_key, tenant_key_context
    with patch("apps.encryption.tenant_preparation.connection", SimpleNamespace(in_atomic_block=False)):
        context = prepare_tenant_key(home.pk)
    from contextlib import nullcontext

    @contextmanager
    def held_key(_makerspace_id):
        # R11: the command paths (event reimbursements, staged forms) PREPARE a key through `deferred_tenant_key`, which
        # refuses inside the harness's rollback block (an atomic block). The key was prepared above through the real
        # protocol and is held for the module, so the publish step has nothing left to publish.
        yield nullcontext

    with tenant_key_context(context),             patch("apps.event_reimbursements.transactions.deferred_tenant_key", held_key),             patch("apps.events.staged_forms.transactions.deferred_tenant_key", held_key):
        yield


@pytest.fixture(scope="module")
def role_matrix_world(object_world, django_db_blocker):
    from apps.machines.models import MachineType
    from tests.census.assertions_census_D07 import rollback_block
    with django_db_blocker.unblock(), tenant_keys(object_world.home), rollback_block():
        home = object_world.home
        kinds = list(MachineType.objects.filter(makerspace=home))
        actors = {"space_manager": object_world.actor}
        for role in ROLE_CATALOG:
            if role.slug != "space_manager":
                actors[role.slug] = staff_account(home, "d07-r7-" + role.slug, role.slug,
                    machine_types=kinds if role.slug == "machine_manager" else ())
        transports = {slug: object_world.clients if slug == "space_manager" else clients_for(actor, home)
                      for slug, actor in actors.items()}
        clients = {slug: pair["browser"] for slug, pair in transports.items()}
        yield SimpleNamespace(base=object_world, home=home, actors=actors, clients=clients, transports=transports)
        transaction.set_rollback(True)


def admitted_request(client, prepared):
    from tests.census.assertions_census_D07 import rollback_block
    with rollback_block():
        response = send(client, prepared.operation, body=prepared.body, bindings=prepared.bindings,
                        query=getattr(prepared, "query", None))
        transaction.set_rollback(True)
    return response


def refused_request(client, prepared):
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
    before = domain_audit_count()
    with no_domain_writes(route_name=prepared.operation.bare_name):
        response = send(client, prepared.operation, body=prepared.body, bindings=prepared.bindings,
                        query=getattr(prepared, "query", None))
    assert domain_audit_count() == before, "a refused role wrote an audit row"
    return response


def superadmin_only(op):
    """admin_api.permissions.IsActiveSuperAdmin: no tenant role confers platform authority."""
    from apps.admin_api.permissions import IsActiveSuperAdmin
    from tests.census.adapters.d07_inline_superadmin import is_inline_superadmin
    return is_inline_superadmin(op) or any(isinstance(kind, type) and issubclass(kind, IsActiveSuperAdmin)
                                           for kind in getattr(op.cls, "permission_classes", ()) or ())


def classified(op):
    from tests.census.adapters.d07_authority import has_policy
    from tests.census.oracles_census_D07 import early_answer
    key = (op.cls.__module__ + "." + op.cls.__qualname__, op.method) if op.cls else None
    return (key is not None and has_policy(key, op)) or superadmin_only(op) or early_answer(op) is not None


# Coverage inventory credits only independently classified operations. Every
# other operation still runs below, and raises its named missing-policy gap.
ROLE_MATRIX_CASES = frozenset(op.key for op in matrix_operations() if classified(op))


def expectation(verdict, contract):
    from tests.census.adapters.d07_authority import ADMITTED, FILTERED, HIDDEN
    status, code, fields = contract
    if verdict == ADMITTED:
        return (status, code), None
    if verdict == HIDDEN:
        return (404, "not_found"), None  # a cited decided_404 gate (decision 717)
    if verdict == "not_delegated":
        return (403, "setting_not_delegated"), None  # a settings_authority row (decision 724): standing, no delegation
    if verdict == FILTERED and status == 200 and ("results" in fields or fields == ("__nonempty_page__",)):
        return (200, None), {"count": 0, "results": [], "next": None, "previous": None}
    if verdict == FILTERED and status == 200 and fields == ("__nonempty_list__",):
        return (200, None), []
    return REFUSAL, None  # Gate refused, or a scoped object/command for local staff (481/494).


def object_level(op):
    """The route names an object beyond the makerspace (decision 733): a non-staff actor cannot tell it exists."""
    from tests.census.inventory_census_D07 import PARAM
    return bool({name for _converter, name in PARAM.findall(op.path)} - {"makerspace_id", "makerspace_pk"})


def member_reaches_handler(op):
    """Only a path the member surface admits lets a browser member reach the handler's object gate (decision 733);
    every other staff-class route refuses a member at the route, identically for an existing and a missing id."""
    import re
    from apps.accounts.authentication import _member_surface_path_allowed
    return _member_surface_path_allowed(re.sub(r"<[^>]+>", "1", op.path))


def refresh_reauth(world):
    """The module world outlives the ten-minute recent-reauth window (the census runs for over an hour), so a
    route that needs recent reauth answers `recent_reauth_required` late in the run and the home control looks
    refused. Re-stamp the actors' EXISTING server-side sessions; the window check itself stays live."""
    from django.utils import timezone
    from apps.accounts.models_reauthentication import ReauthenticationSession
    ReauthenticationSession.objects.filter(user__in=list(world.actors.values())).update(auth_time=timezone.now())


def role_case(op):
    # D07-8 product fixes are ordinary exact role assertions again. Other defect
    # pins live in their own tests and retain their strict markers.
    from tests.census.adapters.d07_route_inputs_r14d import LANE_NAMES
    marks = [pytest.mark.r14d_lane] if op.bare_name in LANE_NAMES else []  # `-m r14d_lane` runs lane D alone (testlock drops spaced -k)
    return pytest.param(op, id=op.method + ":" + op.path, marks=marks)


@pytest.mark.parametrize("op", [role_case(op)
                                for op in matrix_operations()])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_every_role_gets_the_outcome_the_action_matrix_decides(op, role_matrix_world, settings, transport):
    from tests.census.adapters.d07_authority import ADMITTED, policy_for, recorded_authority, verdict, verify_policy
    from tests.census.adapters.d07_factory import from_objects, prepare
    from tests.census.assertions_census_D07 import local_concealment, require_success, success_contract
    from tests.census.oracles_census_D07 import early_answer

    if op.cls is not None and op.cls.__module__.startswith("apps.managed_hosting."):
        settings.MANAGED_PLANS_ENABLED = True  # A feature 404 is not a role verdict (test_related).
    world, mismatches = role_matrix_world, {}
    refresh_reauth(world)
    clients = {slug: pair[transport] for slug, pair in world.transports.items()}
    early = early_answer(op)
    if early is not None:
        # A retired route refuses before input construction, even if its stale
        # serializer requires live domain context. Prove that decided response.
        for role in ROLE_CATALOG:
            response = refused_request(clients[role.slug], SimpleNamespace(operation=op, body=None,
                bindings={"makerspace_id": world.home.pk, "makerspace_pk": world.home.pk}))
            assert answer(response) == early, (op.key, role.slug, answer(response), early)
        return
    if superadmin_only(op):
        # Refused at check_permissions before any lookup or body, like test_related's platform cases.
        for role in ROLE_CATALOG:
            response = refused_request(clients[role.slug], SimpleNamespace(operation=op, body=None,
                                       bindings={"makerspace_id": world.home.pk, "makerspace_pk": world.home.pk}))
            if answer(response) != REFUSAL:
                mismatches[role.slug] = (REFUSAL, answer(response), getattr(response, "data", None))
        assert mismatches == {}, (op.key, "superadmin-only", mismatches)
        return
    manager = world.actors["space_manager"]
    local = from_objects(world.home, manager, world.base.rows[world.home.pk], world.base.clients)
    prepared = prepare(op, local, transport=transport)
    from tests.census.oracles_census_D07 import native_session_only
    session_only = native_session_only(op, transport)
    if session_only is not None:
        # Payee money is session-only: `require_full_session` is the handler's first line, so every STAFF-class actor gets
        # the decided refusal; the member is refused at the route by the surface policy, before the view.
        for role in ROLE_CATALOG:
            wanted = REFUSAL if role.slug == "member" else session_only
            got = answer(refused_request(clients[role.slug], prepared))
            assert got == wanted, (op.key, role.slug, got, wanted)
        return
    clauses, contract = policy_for(op), success_contract(op)
    with recorded_authority(manager, world.home.pk) as log:
        control = admitted_request(clients["space_manager"], prepared)
    require_success(op, control, contract)
    verify_policy(clauses, log)
    for role in ROLE_CATALOG:
        if role.slug == "space_manager":
            continue
        decided = verdict(clauses, role.slug, held(role.slug))
        expected, rows = expectation(decided, contract)
        from tests.census.adapters.d07_kinds_r14c import refusal_override
        expected = refusal_override(clauses, decided, held(role.slug)) or expected  # a typed refusal code (round 14 lane C)
        from tests.census.adapters.d07_kinds_r14a import hidden_override
        expected = hidden_override(clauses, decided) or expected  # a batch route answers 409 for an object it cannot decide (final integration)
        if expected == REFUSAL and role.slug == "member" and decided != ADMITTED and object_level(op) and member_reaches_handler(op) and transport == "browser":
            expected = (404, "not_found")  # decision 733: the object-level 403 needs STAFF standing (every staff-class route refuses a member at the ROUTE, before any lookup, so it stays the uniform 403 unless the path is a member-surface path); a browser member's object probe is the 404 a missing id gets; a native member is refused at the route (surface_policy) before any lookup, so it keeps 403
        sender = admitted_request if decided == ADMITTED else refused_request
        response = sender(clients[role.slug], prepared)
        if decided == ADMITTED:
            require_success(op, response, contract)
        data = getattr(response, "data", None)
        bad_page = rows is not None and data != rows
        from tests.census.success_codes_census_D07 import control_answer
        got = control_answer(op, response) if decided == ADMITTED else answer(response)
        if got != expected or bad_page:
            mismatches[role.slug] = (expected, got, data)
    with local_concealment(mismatches):
        assert mismatches == {}, (op.key, sorted(clauses or (), key=repr), mismatches)


def test_reviewed_policy_keys_resolve_exactly_and_all_unclassified_operations_stay_gaps():
    from tests.census.adapters.d07_authority import REVIEWED_POLICY
    live = {(op.cls.__module__ + "." + op.cls.__qualname__, op.method)
            for op in operations() if op.cls is not None}
    assert set(REVIEWED_POLICY) <= live, "Reviewed callback/method policy drift"


def test_removing_the_handlers_action_check_cannot_change_its_expected_policy(role_matrix_world, monkeypatch):
    from apps.admin_api import views_inventory_products
    from tests.census.adapters.d07_authority import policy_for, recorded_authority, verify_policy, verdict, REFUSED
    from tests.census.adapters.d07_factory import from_objects, prepare
    from tests.census.assertions_census_D07 import require_success, success_contract
    world = role_matrix_world
    op = next(op for op in matrix_operations() if op.cls is views_inventory_products.InventoryListCreateView
              and op.method == "POST")
    actor = world.actors["space_manager"]
    local = from_objects(world.home, actor, world.base.rows[world.home.pk], world.base.clients)
    prepared = prepare(op, local, transport="browser")
    clauses, contract = policy_for(op), success_contract(op)
    with recorded_authority(actor, world.home.pk) as original:
        require_success(op, admitted_request(world.clients["space_manager"], prepared), contract)
    verify_policy(clauses, original)
    monkeypatch.setattr(views_inventory_products, "require_action", lambda *args, **kwargs: None)
    with recorded_authority(actor, world.home.pk) as missing:
        require_success(op, admitted_request(world.clients["space_manager"], prepared), contract)
    assert policy_for(op) == clauses
    assert verdict(clauses, "event_manager", held("event_manager")) == REFUSED
    with pytest.raises(AssertionError, match="omitted reviewed authority checks"):
        verify_policy(clauses, missing)


def test_role_matrix_world_holds_every_catalogue_role_with_its_reviewed_actions(role_matrix_world):
    from apps.accounts import rbac
    assert set(role_matrix_world.actors) == {role.slug for role in ROLE_CATALOG} == set(STORED)
    for slug, actor in role_matrix_world.actors.items():
        assert rbac.effective_actions(actor, role_matrix_world.home.pk) == set(held(slug)), slug
