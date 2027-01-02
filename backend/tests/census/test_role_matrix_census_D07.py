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

# 1273 lane 5: the adapters and assertion helpers are not test files, so a failed bare `assert` in them reports no values; rewrite them
# (before they are imported below) so every red says what it compared. Effective when this module is collected first or alone.
pytest.register_assert_rewrite("tests.census.adapters", "tests.census.assertions_census_D07")

from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.census.adapters import d07_round10_controls as round10
from tests.census.adapters import d07_space_payload as space_payload
from tests.census.adapters import d07_sweep_batch02_rows as batch02
from tests.census.adapters import d07_sweep_batch03_rows as batch03  # 1290 sweep: register booking and admin witnesses; backend/apps/bookings/services_arrival.py:46-62 and backend/apps/admin_api/api_client_views.py:85-95
from tests.census.adapters import d07_sweep_batch04_bookings as batch04_bookings  # 1290 sweep: register reservation and website fixture builders; backend/apps/bookings/views_arrival.py:40-73 and views_website_admin.py:65-109
from tests.census.adapters import d07_sweep_batch04_cards as batch04_cards  # 1290 sweep: register card design, holder and artwork controls; backend/apps/card_designs/views_design_actions.py:50-70 and views_assets.py:55-66
from tests.census.adapters import d07_sweep_batch04_lists as batch04_lists  # 1290 sweep: register scoped list witnesses; backend/apps/inventory/views_consumables.py:76-89 and backend/apps/operations/views_consumable_shortages.py:40-46
# 1290 sweep: route event subjects, credentials, and actor-bound commands through the existing role matrix; backend/apps/events/views_checkin_offline.py:63-84 and id_cards_views.py:164-194
from tests.census.adapters import d07_sweep_batch05_cards as batch05_cards
from tests.census.adapters import d07_sweep_batch05_events as batch05_events
# 1290 sweep: register live event, series, reimbursement and file subjects; backend/apps/events/services_registration_state.py:86-184 and backend/apps/event_reimbursements/views_admin.py:91-158
from tests.census.adapters import d07_sweep_batch06_events as batch06_events
from tests.census.adapters import d07_sweep_batch06_media as batch06_media
from tests.census.adapters import d07_sweep_batch06_reimbursements as batch06_reimbursements
from tests.census.adapters import d07_sweep_batch06_series as batch06_series
# 1290 sweep: register local event, card, membership and equipment controls; backend/apps/events/views_website_admin.py:68-133 and backend/apps/id_programmes/views_cards.py:37-66,150-226
from tests.census.adapters import d07_sweep_batch07 as batch07
# 1290 sweep: register scoped machine jobs, attachments, stock and session controls; backend/apps/admin_api/views_machine_service_common.py:96-120 and views_machine_sessions.py:154-215
from tests.census.adapters import d07_sweep_batch08 as batch08
# 1290 sweep: register scoped machine, hosted billing, settings and card controls; backend/apps/admin_api/views_machine_session_settings.py:26-63 and backend/apps/managed_hosting/views_space.py:27-84
from tests.census.adapters import d07_sweep_batch09 as batch09
# 1290 sweep: register card, member import and membership lifecycle controls; backend/apps/makerspaces/member_card_admin_views.py:75-91 and backend/apps/admin_api/views_member_memberships.py:144-209
from tests.census.adapters import d07_sweep_batch10 as batch10
from tests.census.adapters import d07_sweep_batch11 as batch11  # 1290 sweep: register tenant-local staff, people and asset fixtures; backend/apps/events/views_website_admin.py:123-133 and backend/apps/presence/views_display_admin.py:56-63
from tests.census.adapters import d07_sweep_batch12 as batch12  # 1290 sweep: register scoped shop, booking, staff and notice controls; backend/apps/shop/checkout.py:151-202 and backend/apps/notifications/notices.py:199-234
# 1290 sweep: register batch 13's live tenant subjects and separate credential contracts; backend/apps/admin_api/views_users.py:45-81 and backend/apps/accounts/views_device.py:60-89,145-165
from tests.census.adapters import d07_sweep_batch13 as batch13
from tests.census.adapters import d07_sweep_batch13_accounts as batch13_accounts
from tests.census.adapters import d07_sweep_batch13_legacy_staff as batch13_staff
from tests.census.adapters import d07_sweep_batch14 as batch14  # 1290 sweep: register enrolled device, printer and shelf subjects; backend/apps/devices/services_enrollment.py:62-132 and services_shelf_check.py:21-56
from tests.census.adapters import d07_sweep_batch15 as batch15  # 1290 sweep: register the live application, desk, credential and campaign fixtures; backend/apps/events/hackathons/views_decisions.py:30-94 and programme/broadcast_views.py:25-104
from tests.census.adapters import d07_sweep_batch16 as batch16  # 1290 sweep: register the event configuration, judge and mentor fixtures; backend/apps/events/judging/views_l21b.py:23-62 and backend/apps/events/mentoring/views_operations.py:15-59
from tests.census.adapters import d07_sweep_batch17 as batch17  # 1290 sweep: register live judging, prize, contributor and stage controls; backend/apps/events/judging/results_workflow.py:19-75 and backend/apps/events/submissions/views_stages.py:35-49
from tests.census.adapters import d07_sweep_batch18 as batch18  # 1290 sweep: register live submission, certificate, payout and lending fixtures; backend/apps/events/submissions/views_stages.py:73-115 and backend/apps/hardware_requests/queue_views.py:94-192
from tests.census.adapters import d07_sweep_batch19 as batch19  # 1290 sweep: register live import, payment, procurement and QR subjects; backend/apps/admin_api/views_bulk.py:59-73 and backend/apps/boxes/api_views_qr.py:140-216
from tests.census.adapters import d07_sweep_batch20 as batch20  # 1290 sweep: register inventory, provider and discovery fixtures; backend/apps/operations/views_stocktake.py:90-161 and backend/apps/events/views_registration_queue.py:66-89
from tests.census.adapters.d07_sweep_account_protocols import assert_account_protocol, is_account_protocol
from tests.census.adapters.d07_sweep_login_protocols import assert_login_protocol, is_login_protocol  # 1290 sweep: register signed credential controls; backend/apps/accounts/views_login.py:52-76 and views_social_login.py:97-181
from tests.census.inventory_census_D07 import answer, clients_for, operations, role_subject, send, staff
from tests.census.test_objects_census_D07 import object_world
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_role_access_matrix import IMPLIED_FOR, STORED

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]
REFUSAL = (403, "permission_denied")
OIDC_CALLBACK = "social-oidc-browser-callback"
GITHUB_CALLBACK = "social-github-browser-callback"
COMMITTED_PAYOUT_ROUTES = frozenset({  # 1290 sweep: limit autocommit key preparation to the affected payout routes; backend/apps/encryption/tenant_preparation.py:64-68
    "finance-event-payout-detail",  # 1290 sweep: prepare and retain the linked payout and payee under encryption; backend/apps/payments/event_payouts/views_finance.py:31-42
    "finance-event-payee-request-correction", "finance-event-payee-reveal", "finance-event-payee-verify",  # 1290 sweep: limit autocommit key preparation to the affected payout routes; backend/apps/encryption/tenant_preparation.py:64-68
    "finance-event-payout-amend", "finance-event-payout-record", "finance-event-payout-release-hold",  # 1290 sweep: limit autocommit key preparation to the affected payout routes; backend/apps/encryption/tenant_preparation.py:64-68
    "finance-event-payout-export", "finance-event-payout-export-download",  # 1290 sweep: limit autocommit key preparation to the affected payout routes; backend/apps/encryption/tenant_preparation.py:64-68
})  # 1290 sweep: limit autocommit key preparation to the affected payout routes; backend/apps/encryption/tenant_preparation.py:64-68
# 1290 sweep: run the same HTTP matrix outside the harness transaction for storage upload; backend/apps/makerspaces/event_asset_transaction.py:58-60,75-107
EVENT_ASSET_UPLOADS = frozenset({"admin-event-website-assets", "admin-series-website-assets"})
COMMITTED_MATRIX_ROUTES = COMMITTED_PAYOUT_ROUTES | EVENT_ASSET_UPLOADS | batch18.COMMITTED_ROUTES  # 1290 sweep: use the encryption-on role matrix for real payout subjects; backend/apps/payments/event_payouts/transactions.py:19-24,73-79
MACHINE_PAYMENT_ROUTES = {"admin-machine-service-payment-mark-offline", "admin-machine-service-payment-waive"}
JUDGE_WITHDRAWALS = {"events-programme-admin-judge-assignments-recuse", "events-programme-admin-judge-assignments-skip"}
ROLE_DETAIL = ("events-programme-admin-roles", "GET")
INCLUDED_HOURS = ("admin-member-included-hours", "GET")
# 1290 sweep: scope the new world cases by method and route so sibling operations keep their fixtures; backend/apps/bookings/views_website_admin.py:68-113 and backend/apps/card_designs/views_designs.py:74-102
BATCH04_CASES = batch04_bookings.CASES | batch04_cards.CASES | batch04_lists.CASES
# 1290 sweep: isolate new route subjects while preserving the full matrix roster; backend/apps/events/services_series_templates.py:169-187 and backend/apps/event_reimbursements/transactions.py:79-115
BATCH06_CASES = (batch06_events.CASES | batch06_series.CASES | batch06_reimbursements.CASES
                 | batch06_media.COVERS | {batch06_media.STAGE})


def matrix_operations():
    from tests.census.test_badge_print_roles_census_D07 import BADGE_PRINT_ROLE_CASES
    from tests.census.test_event_staff_roles_census_D07 import EVENT_STAFF_ROLE_CASES
    from tests.census.test_lending_money_roles_census_D07 import LENDING_MONEY_ROLE_CASES
    from tests.census.test_member_desk_roles_census_D07 import MEMBER_DESK_ROLE_CASES
    from tests.census.test_event_sponsor_roles_census_D07 import SPONSOR_ROLE_CASES
    from tests.census.test_machine_quiz_roles_census_D07 import MACHINE_QUIZ_ROLE_CASES
    from tests.census.test_related_census_D07 import ROLE_HTTP_CASES
    from tests.census.test_report_export_roles_census_D07 import REPORT_ROLE_CASES
    from tests.census.test_screen_privacy_roles_census_D07 import SCREEN_PRIVACY_ROLE_CASES
    dedicated = (REPORT_ROLE_CASES | MACHINE_QUIZ_ROLE_CASES | SPONSOR_ROLE_CASES
                 | SCREEN_PRIVACY_ROLE_CASES | BADGE_PRINT_ROLE_CASES
                 | EVENT_STAFF_ROLE_CASES | LENDING_MONEY_ROLE_CASES | MEMBER_DESK_ROLE_CASES)
    return [op for op in operations() if role_subject(op) and op.key not in ROLE_HTTP_CASES
            and (op.bare_name, op.method) not in dedicated]


def needs_committed_matrix(op):
    # 1290 sweep: keep booking website uploads inside the real durable boundary on both transports; backend/apps/bookings/services_website_assets.py:16-35 and backend/apps/makerspaces/resource_clone.py:127-143
    # 1290 sweep: normalized cover claims must survive a later attachment rollback; backend/apps/events/programme/cover_finalize.py:33-42
    return (op.bare_name in COMMITTED_MATRIX_ROUTES | batch02.BADGE_PRINT_ROUTES
            or (op.bare_name, op.method) in batch04_bookings.WEBSITE_MEDIA
            # 1290 sweep: seed the uploaded event asset at the real outermost boundary; backend/apps/makerspaces/event_asset_transaction.py:58-60,75-107
            or (op.bare_name, op.method) in batch07.events.ASSETS
            or (op.bare_name, op.method) in batch11.series.ASSETS  # 1290 sweep: commit the series image upload before probing the asset; backend/apps/makerspaces/event_asset_transaction.py:58-60,75-107
            or (op.bare_name, op.method) in batch12.COMMITTED  # 1290 sweep: let the notice image pipeline reserve and finalize in durable transactions; backend/apps/makerspaces/public_page_assets.py:53-89
            or (op.bare_name, op.method) in batch20.rows.ASSETS  # 1290 sweep: reserve and finalize the page upload at its own durable boundary; backend/apps/makerspaces/public_page_assets.py:53-89
            # 1273 lane 5: the stage-file seed opens boundary_tenant_write around a real upload chain; its source-gate advisory
            # lock would otherwise stay held by the harness transaction at dispatch (conftest census_http_gate_lock_guard)
            or (op.bare_name, op.method) == batch06_media.STAGE
            or (op.bare_name in batch06_media.COVER_PREFIXES and op.method == "PUT"))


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

    def head_object(Bucket, Key, **_kwargs):  # the staged-upload size read (evidence.storage.object_size) answers from the same bucket
        if Key not in objects:
            raise ClientError({"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
        return {"ContentLength": len(objects[Key]), "VersionId": "d07-matrix"}

    client = MagicMock()
    client.head_object.side_effect = head_object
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
        import base64
        from django.test import override_settings
        # 1273 lane 5: the event credential protocol (apps/events/credentials/crypto.prepare) needs valid keys; the census world never set them
        with override_settings(EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION=1,
                               EVENT_REGISTRATION_CREDENTIAL_KEYS={"1": base64.b64encode(b"r" * 32).decode()},
                               EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY=base64.b64encode(b"d" * 32).decode()):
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


def build_role_matrix_world(base):  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
    from apps.machines.models import MachineType  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
    home = base.home  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
    kinds = list(MachineType.objects.filter(makerspace=home))  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
    actors = {"space_manager": base.actor}  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
    for role in ROLE_CATALOG:  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
        if role.slug != "space_manager":  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
            actors[role.slug] = staff_account(home, "d07-r7-" + role.slug, role.slug,  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
                machine_types=kinds if role.slug == "machine_manager" else ())  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
    transports = {slug: base.clients if slug == "space_manager" else clients_for(actor, home)  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
                  for slug, actor in actors.items()}  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
    clients = {slug: pair["browser"] for slug, pair in transports.items()}  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
    return SimpleNamespace(base=base, home=home, actors=actors, clients=clients, transports=transports)  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38


@pytest.fixture(scope="module")
def role_matrix_world(object_world, django_db_blocker):
    from tests.census.assertions_census_D07 import rollback_block
    with django_db_blocker.unblock(), tenant_keys(object_world.home), rollback_block():
        yield build_role_matrix_world(object_world)  # 1290 sweep: share the original role roster and transports with the committed world; backend/apps/payments/event_payouts/authority.py:31-38
        transaction.set_rollback(True)


def admitted_request(client, prepared, *, committed=False):  # 1290 sweep: dispatch the payout control before any harness atomic block; backend/apps/encryption/tenant_preparation.py:64-68
    if committed:  # 1290 sweep: dispatch the payout control before any harness atomic block; backend/apps/encryption/tenant_preparation.py:64-68
        assert transaction.get_autocommit() and not transaction.get_connection().in_atomic_block  # 1290 sweep: dispatch the payout control before any harness atomic block; backend/apps/encryption/tenant_preparation.py:64-68
        return send(client, prepared.operation, body=prepared.body, bindings=prepared.bindings,  # 1290 sweep: dispatch the payout control before any harness atomic block; backend/apps/encryption/tenant_preparation.py:64-68
                    query=prepared.query)  # 1290 sweep: dispatch the payout control before any harness atomic block; backend/apps/encryption/tenant_preparation.py:64-68
    from tests.census.assertions_census_D07 import rollback_block
    with rollback_block():
        response = send(client, prepared.operation, body=prepared.body, bindings=prepared.bindings,
                        query=getattr(prepared, "query", None))
        transaction.set_rollback(True)
    return response


TRANSACTIONAL_READS = frozenset({"admin-event-stage-assignment-list", "admin-event-stage-file-download",
                                 "admin-event-stage-response-detail", "auth-claim-redeem"})


def refused_request(client, prepared):
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
    # 1290 sweep: release the read handler's xact lock before the next probe while keeping both write guards; backend/apps/events/staged_forms/views_admin.py:63-69
    from contextlib import nullcontext
    from tests.census.assertions_census_D07 import rollback_block

    # 1273 lane 5: these handlers take a transaction-scoped gate/advisory lock of their own; inside the module-long harness
    # transaction it would still be held for the next probe, so each probe runs and rolls back in its own block.
    transactional_read = prepared.operation.bare_name in TRANSACTIONAL_READS
    before = domain_audit_count()
    with rollback_block() if transactional_read else nullcontext():
        with no_domain_writes(route_name=prepared.operation.bare_name):
            response = send(client, prepared.operation, body=prepared.body, bindings=prepared.bindings,
                            query=getattr(prepared, "query", None))
        if transactional_read:
            assert domain_audit_count() == before, "a refused role wrote an audit row"
            transaction.set_rollback(True)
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
    # 1290 sweep: the credential cases assert their own signed-in or sign-in protocol for every role; backend/apps/accounts/views_device.py:102-141 and views_social_identities.py:53-101
    # 1290 sweep: count the exact compatibility and credential verdicts as executed coverage; backend/apps/admin_api/views_users.py:45-81 and backend/apps/accounts/views_registration.py:61-117
    return (batch13_accounts.handles(op) or batch13_staff.handles(op)
            or is_account_protocol(op) or is_login_protocol(op) or op.bare_name == OIDC_CALLBACK
            or (key is not None and has_policy(key, op))
            or superadmin_only(op) or early_answer(op) is not None)  # 1290 sweep: require the per-role sign-in protocol; backend/apps/accounts/views_login.py:52-76 and views_social_login.py:97-181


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
    marks = [pytest.mark.r14d_lane] if getattr(op, "bare_name", None) in LANE_NAMES else []  # `-m r14d_lane` runs lane D alone (testlock drops spaced -k)
    return pytest.param(op, id=op.method + ":" + op.path, marks=marks)


@pytest.mark.parametrize("op", [role_case(op)
                                for op in matrix_operations() if not needs_committed_matrix(op)])  # 1290 sweep: run upload role cases at their real outer transaction boundary; backend/apps/makerspaces/resource_clone.py:127-143 and event_asset_transaction.py:58-60
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_every_role_gets_the_outcome_the_action_matrix_decides(op, role_matrix_world, settings, transport):
    assert_role_matrix(op, role_matrix_world, settings, transport)  # 1290 sweep: share the role checks across fixtures with different transaction boundaries; backend/apps/payments/event_payouts/transactions.py:19-24,75


# 1290 sweep: test populated screening queues and redact finance-only fields; backend/apps/event_reimbursements/views_admin.py:39-76 and projections.py:36-50,68-113
SCREENING_QUEUES = {"admin-event-reimbursement-claim-list", "admin-event-reimbursement-request-list"}
CLAIM_DETAIL = "admin-event-reimbursement-claim-detail"
ORG_HOURS = {"admin-org-hours-bank", "admin-org-hours-bank-ledger"}
TO_BUY_MARKER = "D07 procurement counts witness"


def seed_sweep_control(op, local, transport, *, fixture_storage=None, event_editor=None, role_world=None, settings=None):
    from dataclasses import replace
    from tests.census.adapters.d07_factory import prepare

    name = op.bare_name
    # 1290 sweep: build the exact live subject and request before either transport dispatches; backend/apps/bookings/views_staff_tools.py:62-90 and views_website_admin.py:68-109, backend/apps/card_designs/views_designs.py:52-70, backend/apps/payments/donations/views_staff_area.py:79-94
    case = name, op.method
    query = None
    if case in round10.CASES:
        return round10.prepare_control(op, local, transport, settings)
    if name in MACHINE_PAYMENT_ROUTES or name in JUDGE_WITHDRAWALS or case in {ROLE_DETAIL, INCLUDED_HOURS}:
        return seed_role_control(op, local, transport)
    if case in batch04_bookings.CASES and name in batch04_bookings.BOOKINGS:
        bindings, body, witness = batch04_bookings.booking_command(local, name)
    elif name in batch04_bookings.BROADCASTS and op.method == "POST":
        bindings, body, witness = batch04_bookings.broadcast_command(local, name)
    elif case in batch04_bookings.WEBSITE:
        bindings, body, witness = batch04_bookings.website_command(local, case, fixture_storage)
    elif case in batch04_cards.CASES:
        bindings, body, witness = batch04_cards.command(op, local, event_editor, fixture_storage)
    elif case in batch04_lists.CASES:
        bindings, body, witness = {}, None, batch04_lists.seed(op, local)
    # 1290 sweep: use the real collaborator-side tenant and private credential fixture; backend/apps/events/views_collaborators.py:49-76 and views_certificate_templates.py:146-188
    elif case in batch05_events.CASES:
        away = batch05_events.away_world(role_world.base) if case in batch05_events.COLLABORATION else None
        bindings, body, witness = batch05_events.command(op, local, actors=role_world.actors, away=away)
    elif case in batch05_cards.CASES:
        bindings, body, witness = batch05_cards.command(op, local, fixture_storage)
    # 1290 sweep: pass the exact live path selectors, request facts and selected file revision; backend/apps/events/staged_forms/views_uploads.py:60-65 and backend/apps/event_reimbursements/views_admin.py:91-158
    elif case in batch06_events.CASES:
        bindings, body, query, witness = batch06_events.command(op, local, event_editor)
    elif case in batch06_series.CASES:
        away = batch05_events.away_world(role_world.base) if case in batch06_series.COLLABORATION else None
        bindings, body, witness = batch06_series.command(op, local, away)
    elif case in batch06_reimbursements.CASES:
        bindings, body, witness = batch06_reimbursements.command(op, local)
    elif case in batch06_media.COVERS:
        bindings, body, witness = batch06_media.cover_command(op, local, fixture_storage)
    elif case == batch06_media.STAGE:
        bindings, query = batch06_media.stage_file_command(local, fixture_storage)
        body, witness = None, None
    elif case in batch07.CASES:
        # 1290 sweep: validate the route-local subjects and input on both JWT transports; backend/apps/events/staged_forms/views_admin.py:139-152 and backend/apps/admin_api/views_machine_access.py:156-184
        return batch07.prepare_control(op, local, transport, fixture_storage)
    elif case in batch08.CASES:
        # 1290 sweep: bind the actual job, machine and member selected by the route; backend/apps/admin_api/views_machine_jobs.py:123-199 and views_machine_sessions.py:154-215
        return batch08.prepare_control(op, local, transport, fixture_storage)
    elif case in batch09.CASES:
        # 1290 sweep: bind the route-local subject and the body selected for its lifecycle state; backend/apps/admin_api/views_member_activity.py:95-106 and backend/apps/card_designs/views_jobs.py:54-76
        return batch09.prepare_control(op, local, transport, fixture_storage)
    elif case in batch10.CASES:
        # 1290 sweep: address live members, staff rows, cards and review records; backend/apps/admin_api/views_member_memberships.py:187-209,256-266 and views_member_unit_links.py:130-161
        return batch10.prepare_control(op, local, transport)
    elif case in batch11.CASES:
        return batch11.prepare_control(op, local, transport, role_world.actors, fixture_storage)  # 1290 sweep: send valid scoped subjects and request facts; backend/apps/makerspaces/origin_scope.py:151-155 and backend/apps/shop/services_cash.py:103-115
    elif case in batch12.CASES:
        return batch12.prepare_control(op, local, transport, fixture_storage)  # 1290 sweep: send live local subjects and booking windows; backend/apps/bookings/views_admin_booking_create.py:60-84 and backend/apps/card_designs/views_staff_cards.py:42-76
    elif case in batch13.CASES:
        return batch13.prepare_control(op, local, transport, fixture_storage)  # 1290 sweep: bind local collectors, files, channels, exports and adapters; backend/apps/payments/views_collection_sheet.py:57-70 and backend/apps/devices/adapter_access.py:97-116
    elif case in batch14.CASES:
        return batch14.prepare_control(op, local, transport)  # 1290 sweep: bind live devices and the local print and shelf targets; backend/apps/devices/adapter_access.py:97-140 and services_printer_jobs.py:13-47
    elif case in batch15.CASES:
        return batch15.prepare_control(op, local, transport)  # 1290 sweep: bind live local rows and reviewed command inputs; backend/apps/events/hackathons/views_stages.py:38-111 and views_checkin_lists.py:44-102
    elif case in batch16.CASES:
        return batch16.prepare_control(op, local, transport)  # 1290 sweep: bind current event state and validated body/query facts; backend/apps/events/judging/finalists.py:84-143 and backend/apps/events/mentoring/help_workflow.py:130-196
    elif case in batch17.CASES:
        return batch17.prepare_control(op, local, transport)  # 1290 sweep: route the selected current event aggregate and its command through the same matrix; backend/apps/events/judging/results_workflow.py:19-75 and backend/apps/events/contributions/role_workflow.py:126-167
    elif case in batch18.CASES:
        return batch18.prepare_control(op, local, transport, fixture_storage)  # 1290 sweep: validate prepared local subjects on their mounted routes; backend/apps/events/certificates/library_views.py:147-171 and backend/apps/hardware_requests/handover_views.py:41-80
    elif case in batch19.CASES:
        return batch19.prepare_control(op, local, transport, fixture_storage, settings)  # 1290 sweep: validate the selected local subjects and provider configuration; backend/apps/integrations/notification_slack_views.py:177-191 and backend/apps/payments/views_pricing_items.py:69-79
    elif case in batch20.CASES:
        return batch20.prepare_control(op, local, transport, settings)  # 1290 sweep: pass the complete local stock, picker and provider facts to the shared validator; backend/apps/operations/views_stocktake.py:90-161 and backend/apps/integrations/notification_slack_views.py:197-218
    else:
        return seed_existing_sweep_control(op, local, transport, fixture_storage=fixture_storage)
    prepared = prepare(op, local, transport=transport, bindings=bindings, values=body)
    return (replace(prepared, query=query) if query is not None else prepared), witness


def seed_role_control(op, world, transport, *, judge=None):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_sweep_batch15 import prepare_command

    name = op.bare_name
    body = None
    with boundary_tenant_write(world.space.pk):
        if name in MACHINE_PAYMENT_ROUTES:
            from datetime import timedelta
            from decimal import Decimal
            from django.utils import timezone
            from apps.payments.models import Payment
            from apps.payments.services import create_payment

            machine = batch08.jobs.new_machine(world)
            member = batch06_events.member(world, "service-payment")
            job = batch08.jobs.make_job(world, machine, member)
            witness = create_payment(
                makerspace=world.space, subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
                subject_id=job.pk, member=member, amount=Decimal("10.00"), currency="usd",
                created_by=world.actor,
            )
            bindings = {"pk": witness.pk}
            if name.endswith("mark-offline"):
                body = {"settlement": {"method": "cash", "reference": "D07 receipt",
                                       "received_at": (timezone.now() - timedelta(minutes=1)).isoformat()}}
        elif name in JUDGE_WITHDRAWALS:
            from tests.census.adapters.d02_workflow_worlds import envelope

            judging = batch16.judging
            bindings, _, _, witness = judging.control(judging.LIST, world, judge or world.actor)
            bindings["assignment_id"] = witness.pk
            body = envelope(witness.version, reason="D07 judge withdrawal")
        elif (name, op.method) == ROLE_DETAIL:
            from tests.census.adapters.d07_sweep_batch17_contributions import role_control

            bindings, _, _, witness = role_control(("roles-approve", "POST"), world)
        else:
            witness = batch10.memberships.new_member(world)
            bindings = {"makerspace_id": world.space.pk, "user_id": witness.user_id}
    return prepare_command(op, world, transport, bindings, body, None, route_defaults=False), witness


def matrix_policy(op, default):
    case = op.bare_name, op.method
    if case == ("admin-donation-settings", "GET"):
        return frozenset({("identity", frozenset()), ("any", frozenset({"manage_donations", "view_finance"}))})
    if op.bare_name in {"ledger", "ledger-export"}:
        return frozenset({("any_except", frozenset({"view_inventory", "refuse_handout_only"}))})
    if op.bare_name in {"admin-audit-verifications", "admin-audit-verification-detail"}:
        # A run counts every row of the space, so it also needs a reader of every audit area: audit/areas.py keeps the
        # platform area for manage_makerspace, and the Inventory Manager reads only part of the log (219(e)).
        return default | {("all", frozenset({"manage_makerspace"}))}
    if case == ROLE_DETAIL:
        # The organizer answer projection also requires VIEW_AUDIT, even with no answers.
        return default | {("all", frozenset({"view_audit"}))}
    if op.bare_name in JUDGE_WITHDRAWALS:
        return frozenset({("grant", frozenset({"manage_events"}))})
    if case == INCLUDED_HOURS:
        return frozenset({("any", frozenset({"manage_members", "manage_bookings"}))})
    if op.bare_name in MACHINE_PAYMENT_ROUTES:
        return frozenset({("filter", frozenset({"manage_machines"}))})
    if case in batch19.procurement.DETAIL:
        # The fixture is hardware. Printing authority alone cannot read or change it.
        kind = ("any", frozenset({"manage_makerspace", "edit_inventory"}))
        if op.method == "GET":
            return frozenset({kind})
        return frozenset({kind, ("all", frozenset({"edit_inventory"}))})
    return default


def assert_matrix_witness(op, prepared, response, witness):
    case = op.bare_name, op.method
    if op.bare_name == batch03.SPONSOR_RESUME:
        assert response["Content-Length"] == str(len(witness))
        assert sorted(part.strip() for part in response["Cache-Control"].split(",")) == ["no-store", "private"]
    elif op.bare_name in JUDGE_WITHDRAWALS:
        expected = "recused" if op.bare_name.endswith("recuse") else "skipped"
        assert response.data == {"id": witness.pk, "event_id": witness.event_id, "version": witness.version + 1,
                                 "state": expected, "allowed_actions": []}
    elif case == ROLE_DETAIL:
        assert (response.data["id"], response.data["event_id"], response.data["state"]) == (
            witness.pk, witness.event_id, witness.state)
    elif case == INCLUDED_HOURS:
        assert response.data == {"member_id": witness.user_id, "enabled": True, "pools": []}
    elif op.bare_name in MACHINE_PAYMENT_ROUTES:
        from apps.payments.maker_checker import requires_confirmation
        from apps.payments.models import Payment

        expected = Payment.Status.WAIVED
        if op.bare_name.endswith("mark-offline"):
            expected = Payment.Status.PENDING if requires_confirmation(witness.makerspace) else Payment.Status.PAID_OFFLINE
        assert (response.data["id"], response.data["status"]) == (witness.pk, expected)
    else:
        batch03.assert_control(op, prepared, response, witness)


# Routes whose control needs a state (a failed job, an ended shift), not only a row.
STATE_SEEDED = frozenset({
    "admin-card-design-restore", "admin-machine-service-request-close-failed", "admin-membership-erasure-approve",
    "admin-shop-order-receipt", "events-programme-admin-shift-signup-no-show", "admin-room-outages",
    "admin-volunteer-hours-decide",
})


def seed_existing_sweep_control(op, local, transport, *, fixture_storage=None):
    from tests.census.adapters.d07_factory import prepare

    name = op.bare_name
    # 1290 sweep: prepare the requested state through real writers before dispatching every role; backend/apps/bookings/views_admin_space_detail.py:155-160,215-268 and backend/apps/bookings/views_arrival.py:53-57
    if name in batch03.BOOKING_ROUTES or (name in batch03.MEDIA_ROUTES and op.method != "GET"):
        if name in batch03.BOOKING_ROUTES:
            bindings, body = batch03.booking_command(local, name)
        else:
            bindings, body = batch03.media_command(local, name, fixture_storage)
        return prepare(op, local, transport=transport, bindings=bindings, values=body), None
    # 1290 sweep: give the role probes the same shared queued campaign and live selectors; backend/apps/events/views_broadcasts.py:79-92 and backend/apps/warranty/views.py:37-44
    if (name, op.method) == ("admin-event-broadcast-cancel", "POST"):
        return prepare(op, local, transport=transport, bindings=batch03.broadcast_cancel(local)), None
    # 1290 sweep: stream only the consenting owner's retained document; backend/apps/events/judging/sponsors.py:65-88
    if name == batch03.SPONSOR_RESUME:
        bindings, content = batch03.sponsor_resume(local, fixture_storage)
        return prepare(op, local, transport=transport, bindings=bindings), content
    bindings = batch03.administrative_rows(op, local)
    body = batch03.COMMAND_FACTS.get((name, op.method))
    if bindings or body is not None:
        return prepare(op, local, transport=transport, bindings=bindings, values=body), None
    # 1290 sweep: bind artifacts written by the workflows before sending the real protected read; backend/apps/admin_api/views_member_request_files.py:34-47 and backend/apps/events/certificates/views.py:77-90,106-125
    if name == batch02.APPLICATION_FILE_ROUTE:
        return prepare(op, local, transport=transport, bindings=batch02.application_file(local, fixture_storage)), None
    if name in batch02.BADGE_PRINT_ROUTES:
        return prepare(op, local, transport=transport, bindings=batch02.badge_print_job(op, local)), None
    # 1290 sweep: exercise issued requests and live reimbursement transitions with the matching selectors and command body; backend/apps/hardware_requests/handover_views.py:96-113 and backend/apps/event_reimbursements/views_admin.py:50-56,79-88
    if name in batch02.RETURN_ROUTES | batch02.REIMBURSEMENT_ROUTES:
        if name in batch02.RETURN_ROUTES:
            bindings, body = batch02.return_command(local, fixture_storage)
        else:
            bindings, body = batch02.reimbursement_command(local, name)
        return prepare(op, local, transport=transport, bindings=bindings, values=body), None
    if name in SCREENING_QUEUES | {CLAIM_DETAIL}:
        # 1290 sweep: address a real claim or request on the same event as the concealed rows; backend/apps/event_reimbursements/views_admin.py:39-76
        from tests.census.adapters.d07_grant_rows import screening_rows
        bindings, witness = screening_rows(local, name)
        return prepare(op, local, transport=transport, bindings=bindings), witness
    if name == "admin-organized-event-list" and transport == "browser":
        # 1290 sweep: only the control actor's organization organizes the event; backend/apps/events/views_admin_organized.py:28-35,52-66
        from apps.events.models import EventOrganizer
        from tests.events.test_event_organizers import grant, link, make_org
        event = local.objects["event"]
        organization = make_org("d07-organized-list")
        link(organization, local.space)
        grant(organization, local.actor, ["manage_events"])
        EventOrganizer.objects.create(event=event, organization=organization)
        return prepare(op, local, transport=transport), event
    if name == "to-buy-counts":
        # 1290 sweep: the search isolates one hardware row for the authorized count; backend/apps/procurement/views_counts.py:42-50
        from dataclasses import replace
        from apps.procurement.models import ToBuyItem
        ToBuyItem.objects.create(makerspace=local.space, kind="hardware", status="requested", name=TO_BUY_MARKER,
                                 quantity=1, created_by=local.actor)
        prepared = prepare(op, local, transport=transport)
        return replace(prepared, query={**(prepared.query or {}), "q": TO_BUY_MARKER}), None
    if name in STATE_SEEDED:
        from tests.census.adapters import d07_generated_state
        state = d07_generated_state.seed(op, local)
        prepared = prepare(op, local, transport=transport, bindings=state.bindings or None, values=state.values or None)
        if state.finish:
            state.finish(prepared)
        return prepared, None
    return prepare(op, local, transport=transport), None


def assert_screening_response(response, witness, *, route):
    # 1290 sweep: prove exact successful screening projection and pagination against a known row; backend/apps/event_reimbursements/views_admin.py:39-76 and projections.py:36-50,68-113
    assert answer(response) == (200, None)
    if route == CLAIM_DETAIL:
        row = response.data
        assert row["receipt_metadata"] and row["allowed_actions"] == ["recommend"]
    else:
        page = response.data
        assert set(page) == {"count", "next", "previous", "results", "state_counts"}
        assert (page["count"], page["next"], page["previous"]) == (1, None, None)
        assert len(page["results"]) == 1
        assert {k: v for k, v in page["state_counts"].items() if v} == {witness.state: 1}
        assert {"draft", "open"}.isdisjoint(page["state_counts"])
        row = page["results"][0]
    assert (row["id"], row["state"]) == (witness.pk, witness.state)
    if route == "admin-event-reimbursement-request-list":
        assert {"budget", "award", "owner_label", "category_estimates"} <= row.keys()
        assert {"itinerary", "need_statement", "distance_km", "reason"}.isdisjoint(row)
    else:
        assert {"allowed_actions", "owner_label", "claimed_minor", "current_revision"} <= row.keys()
        assert {"draft", "revisions", "decisions"}.isdisjoint(row)
        assert row["current_revision"] == witness.current_revision_id  # 1290 sweep: prove the submitted revision is visible; backend/apps/event_reimbursements/projections.py:95-100


def counts_payload(requested):
    # 1290 sweep: pin the complete map for authorized and out-of-scope reads; backend/apps/procurement/views_counts.py:42-50 and models.py:20-25
    return {"total": requested, "status_counts": {"requested": requested, "approved": 0, "ordered": 0,
                                                  "received": 0, "cancelled": 0}}


def assert_sweep_probes(op, world, clients, transport, prepared, witness):  # 1290 sweep: assert additional refusal and readonly branches; backend/apps/event_reimbursements/views_admin.py:70-76
    from dataclasses import replace

    def probe(slug, wanted, **changes):
        response = refused_request(clients[slug], replace(prepared, **changes))
        assert answer(response) == wanted, (op.key, slug, response.data)
        return response.data

    name = op.bare_name
    # 1290 sweep: compare hidden lookups to a missing row without writing or auditing; backend/apps/admin_api/views_email_logs.py:107-116 and backend/apps/payments/views_refunds_offline.py:54-62,100-108
    if name in {"admin-email-log-retry", "payment-deposit-release", "payment-reconciliation-refund-offline", "payment-refund-amend"}:
        selector = "pk" if name == "admin-email-log-retry" else "payment_id"
        hidden = probe("booking_manager", (404, "not_found"))
        missing = probe("booking_manager", (404, "not_found"), bindings={**prepared.bindings, selector: 2**62})
        assert hidden == missing
    if name == CLAIM_DETAIL:
        # 1290 sweep: an event reviewer sees the same body for draft, open and missing claims; backend/apps/event_reimbursements/views_admin.py:70-76
        draft = probe("event_manager", (404, "not_found"))
        open_claim = witness.event.reimbursement_claims.get(state="open")
        opened = probe("event_manager", (404, "not_found"), bindings={**prepared.bindings, "claim_id": open_claim.pk})
        missing = probe("event_manager", (404, "not_found"), bindings={**prepared.bindings, "claim_id": 2**62})
        assert draft == opened == missing
        submitted = refused_request(clients["event_manager"], replace(prepared,
            bindings={**prepared.bindings, "claim_id": witness.pk}))
        assert_screening_response(submitted, witness, route=name)
    if name == "admin-event-reimbursement-programme" and op.method == "POST":
        # 1290 sweep: the finance gate wins over an invalid command; backend/apps/event_reimbursements/views_admin.py:25-28 and http.py:73-76
        probe("event_manager", (403, "finance_required"), body={"expected_version": "invalid"})
    if name == "admin-makerspace-public-stats-settings" and op.method in {"PATCH", "PUT"}:
        # 1290 sweep: no widget authority is refused before field validation; backend/apps/makerspaces/public_stats_settings_views.py:49-56
        probe("booking_manager", REFUSAL, body={"period": "invalid"})
    if name == "finance-event-payout-list" and transport == "browser":
        # 1290 sweep: a browser actor without standing cannot distinguish a foreign space from a missing one; backend/apps/payments/event_payouts/authority.py:32-39 and backend/apps/accounts/surface_policy.py:144-167
        foreign = probe("space_manager", (404, "not_found"), bindings={**prepared.bindings, "makerspace_id": world.base.away.pk})
        missing = probe("space_manager", (404, "not_found"), bindings={**prepared.bindings, "makerspace_id": 2**62})
        assert foreign == missing
    if name in ORG_HOURS:
        # 1290 sweep: check switch precedence and the unlinked/missing concealment contract on all four verbs; backend/apps/bookings/views_organization_hours.py:41-62,78-112
        from apps.makerspaces.models import Makerspace
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        from tests.census.assertions_census_D07 import rollback_block
        from tests.events.test_event_organizers import make_org

        invalid_body = {"allowance_minutes": "invalid", "minutes": "invalid"}
        probe("event_manager", REFUSAL, body=invalid_body)
        unlinked = make_org("d07-hours-unlinked")
        unlinked_data = probe("event_manager", (404, "not_found"),
                              bindings={**prepared.bindings, "organization_id": unlinked.pk})
        missing_data = probe("event_manager", (404, "not_found"),
                             bindings={**prepared.bindings, "organization_id": 2**62})
        assert unlinked_data == missing_data
        for field, key, code in (("enabled_modules", "bookings", "module_disabled"),
                                 ("enabled_features", "bookings.organization_bookings", "feature_disabled")):
            with rollback_block():
                with boundary_tenant_write(world.home.pk):
                    home = Makerspace.objects.get(pk=world.home.pk)
                    Makerspace.objects.filter(pk=home.pk).update(**{field: sorted(set(getattr(home, field)) - {key})})
                probe("event_manager", (404, code), body=invalid_body)
                transaction.set_rollback(True)


def ready_payout_export(local):
    # 1290 sweep: download a ready batch written through the real export service; backend/apps/payments/event_payouts/exports.py:41-77,91-92
    from apps.payments.event_payouts import exports
    from tests.census.adapters.d02b_chain import boundary, cmd, session, verified

    obligation = verified(local)
    data = cmd(obligation_ids=[obligation.pk])
    with boundary(local):
        batch = exports.create(request=session(local.actor, data, reauth=True), makerspace_id=local.space.pk, data=data)
    return {"batch_id": batch["id"]}


@contextmanager
def sweep_io(op):
    # 1290 sweep: keep providers local while the application executes its real storage and quota workflows; backend/apps/makerspaces/event_asset_work.py:65-89 and backend/apps/machines/type_documents.py:24-82
    from unittest.mock import Mock, patch
    from tests.census.adapters.d07_subject_builders_r14c import MACHINE_DOCUMENT_ROUTES, MACHINE_PDF

    objects = {}
    # 1290 sweep: keep the real public image finalizer and private download on local provider doubles; backend/apps/events/programme/cover_finalize.py:41-81 and staged_forms/upload_reads.py:100-122
    case = op.bare_name, op.method
    if case in batch20.IO_CASES:
        with batch20.io(case) as store:  # 1290 sweep: keep object storage and outbound provider calls local; backend/apps/makerspaces/public_page_assets.py:73-89 and backend/apps/integrations/notification_slack_http.py:39-92
            yield store
        return
    if case == batch18.certificates.FINALIZE:
        with batch18.certificates.artwork_io() as store:  # 1290 sweep: stage and promote real PNG bytes in the local provider; backend/apps/events/certificate_artwork_storage.py:86-110
            yield store
        return
    if case == batch18.finance.ATTACHMENT:
        with batch18.finance.attachment_io() as store:  # 1290 sweep: serve retained bytes through the live range gateway; backend/apps/payments/event_payouts/downloads.py:43-65
            yield store
        return
    if case == batch18.loans.JOB:
        # 1290 sweep: exercise durable queue creation in the supported brokerless deployment profile; backend/apps/operations/durable_dispatch.py:4-13 and backend/apps/admin_api/views_bulk.py:129-141
        from django.test import override_settings

        with override_settings(CLOUD_TASK_PROFILE="brokerless"):
            yield None
        return
    if case in batch17.KEY_CASES:
        with batch17.credential_io():  # 1290 sweep: keep fixed test credentials in scope through setup and dispatch; backend/apps/events/credentials/workflow.py:81-103,116-130
            yield None
        return
    if case == batch16.SEED_INSTALL:
        with batch16.setup.artwork_io():  # 1290 sweep: serve seed artwork from the local object-store double; backend/apps/events/certificates/seed_installation.py:56-90
            yield None
        return
    if case in batch15.IO_CASES:
        with batch15.io(op):  # 1290 sweep: keep credential keys and PDF objects local through fixture setup and dispatch; backend/apps/events/certificates/print_workflow.py:177-195 and outputs.py:21-39
            yield None
        return
    if case in batch14.IO_CASES:
        with batch14.io(case):  # 1290 sweep: fake just the download signer and the configured webhook hostname; backend/apps/devices/services_adapter_artifacts.py:216-223 and services_adapter_webhook.py:57-60
            yield None
        return
    if case in batch13.IO_CASES:  # 1290 sweep: retain actual issue evidence for the lending report; backend/apps/hardware_requests/handover_workflow.py:91-145 and backend/apps/operations/reports_ab_loans.py:18-37
        with batch13.io(case) as store:  # 1290 sweep: use a local bucket and Telegram provider with live authorization; backend/apps/makerspaces/application_files.py:127-163 and backend/apps/integrations/notification_api_delivery.py:72-95
            yield store
        return
    if case in batch12.STORAGE:  # 1290 sweep: use local provider I/O for public staging and private retained bytes; backend/apps/shop/views_staff_images.py:55-89 and backend/apps/notifications/notices.py:265-273
        with batch12.storage(case) as store:
            yield store
        return
    if case in batch06_media.COVERS:
        with batch06_media.cover_storage() as store:
            yield store
        return
    if case == batch06_media.STAGE:
        with batch06_media.stage_storage() as content:
            yield content
        return
    # 1290 sweep: use local SDK and HTTP doubles at the same boundaries as the application; backend/apps/makerspaces/website_serving.py:30-47, backend/apps/card_designs/image_adapter/client.py:53-71 and backend/apps/inventory/public_image_promotion.py:56-76
    if case in batch07.events.ASSETS | batch11.series.ASSETS:  # 1290 sweep: share the local website object store with series pages; backend/apps/events/views_website_admin.py:123-141
        with batch07.events.website_storage() as store:
            yield store
        return
    if case == batch07.cards.PHOTO:
        with batch05_cards.storage() as store:
            yield store
        return
    if case == batch07.cards.HEALTH:
        with batch07.cards.health_provider():
            yield
        return
    # 1290 sweep: keep both machine and inventory presigns and promotions on the local public SDK; backend/apps/admin_api/views_machine_image.py:51-128
    if case in batch07.equipment.IMAGES | batch08.equipment.IMAGES | batch09.space.IMAGES:  # 1290 sweep: include makerspace PNG staging and promotion; backend/apps/admin_api/views_makerspace_images.py:67-170
        with batch06_media.cover_storage() as store:
            yield store
        return
    # 1290 sweep: keep credential bytes local through both fixture setup and route dispatch; backend/apps/events/certificate_artwork_storage.py:86-125 and backend/apps/card_designs/storage.py:26-96
    if case in batch05_cards.STORAGE_CASES | batch09.cards.MEDIA:  # 1290 sweep: use the same private SDK for consented member photos; backend/apps/card_designs/photos.py:73-116
        with batch05_cards.storage() as store:
            yield store
        return
    # 1290 sweep: use the local SDK across real private WebP and card artwork writes; backend/apps/makerspaces/website_assets.py:95-115 and backend/apps/card_designs/assets.py:24-63
    if (op.bare_name, op.method) in batch04_bookings.WEBSITE_MEDIA:
        with batch04_bookings.website_storage() as store:
            yield store
        return
    if op.bare_name in batch04_cards.ARTWORK:
        with batch04_cards.artwork_storage() as store:
            yield store
        return
    # 1290 sweep: give retained artifact controls one local bucket through both preparation and read; backend/apps/makerspaces/application_files_serve.py:22-33 and backend/apps/events/certificates/print_storage.py:20-48
    if op.bare_name == batch03.SPONSOR_RESUME:
        # 1290 sweep: serve the matched private locator through the same stream reader; backend/apps/events/judging/provider_runtime.py:62-72
        with batch03.sponsor_storage() as store:
            yield store
    elif op.bare_name in batch03.MEDIA_ROUTES and op.method != "GET":
        # 1290 sweep: stage PNG bytes in the same SDK double the promotion handler reads; backend/apps/bookings/storage.py:192-198
        with batch03.booking_storage() as store:
            yield store
    elif op.bare_name == batch02.APPLICATION_FILE_ROUTE:
        with batch02.application_file_io() as store:
            yield store
    elif op.bare_name in batch02.BADGE_PRINT_ROUTES:
        with batch02.badge_print_io():
            yield
    elif op.bare_name in batch02.RETURN_ROUTES or case in batch07.equipment.LOANS | batch18.loans.STORAGE | {batch19.finance.REPORT}:  # 1290 sweep: stage the issued loan behind the export row; backend/apps/hardware_requests/handover_workflow.py:37-145 and backend/apps/operations/reports_inventory.py:78-90
        # 1290 sweep: carry the staged evidence through issue and the role probes; backend/apps/evidence/finalization.py:22-61
        with batch02.return_evidence_io() as objects:
            yield objects
    elif op.bare_name in EVENT_ASSET_UPLOADS:
        from apps.makerspaces import website_assets

        def put(key, data, content_type):
            objects[key] = data

        def size(key):
            return len(objects[key]) if key in objects else None

        def delete(key):
            objects.pop(key, None)
            return True

        with patch.multiple(website_assets, _put=put, object_size=size, delete_object=delete):
            yield
    # 1290 sweep: share the PDF SDK across private machine documents and service attachments; backend/apps/machines/storage.py:93-107 and service_storage.py:102-184
    elif op.bare_name in MACHINE_DOCUMENT_ROUTES or case in batch08.PRIVATE_STORAGE | batch09.equipment.DOCUMENTS | {batch07.equipment.DOCUMENT}:
        from contextlib import nullcontext
        from io import BytesIO
        from botocore.exceptions import ClientError
        from apps.machines import service_storage, storage
        from apps.maintenance import storage as maintenance_storage

        client = Mock()
        client.meta.endpoint_url = "https://storage.example.test"

        def upload_url(method, *, Params, ExpiresIn):
            key = Params["Key"]
            if method == "put_object":
                assert key.startswith(("staging/machines/", "staging/machine/"))  # 1290 sweep: serve staged service bytes too; backend/apps/machines/service_storage.py:41-46
                objects[key] = MACHINE_PDF
            return f"https://storage.example.test/{key}"

        def upload_post(*, Bucket, Key, Fields, Conditions, ExpiresIn):
            url = upload_url("put_object", Params={"Key": Key}, ExpiresIn=ExpiresIn)
            return {"url": url, "fields": {"key": Key, **Fields}}

        def head(*, Bucket, Key):
            if Key not in objects:
                raise ClientError({"Error": {"Code": "NoSuchKey"}}, "HeadObject")
            return {"ContentLength": len(objects[Key]), "ETag": '"d07-document"'}

        def get(*, Bucket, Key, **kwargs):
            head(Bucket=Bucket, Key=Key)
            return {"Body": BytesIO(objects[Key]), "ContentType": "application/pdf"}

        def put(*, Bucket, Key, Body, **kwargs):
            # 1290 sweep: retain conditional promotion for both private key families; backend/apps/private_uploads.py:102-107
            assert Key.startswith(("machines/", "machine/")) and kwargs.get("IfNoneMatch") == "*"
            objects[Key] = Body.read() if hasattr(Body, "read") else Body

        def delete_versions(_client, *, bucket, key):
            objects.pop(key, None)

        client.generate_presigned_url.side_effect = upload_url
        client.generate_presigned_post.side_effect = upload_post
        client.head_object.side_effect = head
        client.get_object.side_effect = get
        client.put_object.side_effect = put
        # 1290 sweep: reuse the same private PDF SDK for maintenance-log reservation and promotion; backend/apps/maintenance/storage.py:93-107,138-178
        maintenance_io = (patch.multiple(maintenance_storage, _client=lambda: client, _public_client=lambda: client,
                                         delete_all_versions=delete_versions)
                          if case in batch09.equipment.DOCUMENTS else nullcontext())
        with maintenance_io, patch.multiple(storage, _client=lambda: client, _public_client=lambda: client,
                            delete_all_versions=delete_versions), \
                patch.object(service_storage, "delete_all_versions", delete_versions):  # 1290 sweep: remove service file bytes from the same SDK; backend/apps/machines/service_storage.py:130-136
            yield objects if case in batch08.PRIVATE_STORAGE | batch09.equipment.DOCUMENTS | {batch07.equipment.DOCUMENT} else None
    elif case in batch09.analytics.CASES:
        # 1290 sweep: keep privileged provisioning and provider HTTP local; backend/apps/analytics/provisioning.py:73-101 and grafana_live.py:38-76
        with batch09.analytics.provider_io(case):
            yield
    elif case == batch09.space.EMAIL:
        with batch09.smtp_provider():  # 1290 sweep: keep the live SMTP probe on a local backend; backend/apps/integrations/mail_providers/probe_space.py:34-54
            yield
    elif case == batch09.hosting.CHECKOUT:
        # 1290 sweep: exercise hosting checkout up to the SDK without contacting Stripe; backend/apps/managed_hosting/online.py:189-205
        with patch("stripe.checkout.Session.create", side_effect=batch09.hosting.checkout_provider):
            yield
    elif op.bare_name == "admin-makerspace-grafana-render":
        # 1290 sweep: serve the listed dashboard's PNG from the HTTP provider seam; backend/apps/analytics/grafana_live.py:99-110
        from apps.analytics import grafana_client
        from tests.census.adapters.d07_state_builders import png_bytes

        def fetch(base_url, path, **kwargs):
            assert (base_url, path, kwargs["token"], kwargs["accept"]) == (
                "https://grafana.example.com", "/render/d/d07-render", "census-test-grafana-token", "image/png")
            return 200, "image/png", png_bytes()

        with patch.object(grafana_client, "fetch", side_effect=fetch):
            yield
    else:
        yield


def assert_role_matrix(op, world, settings, transport, *, committed=False):
    # 1290 sweep: provide per-case doubles for external bytes at the storage boundary; backend/apps/makerspaces/event_asset_work.py:65-89 and backend/apps/machines/storage.py:194-215
    # 1290 sweep: the attachment fixture writes to the same bucket the handler uses for signing; backend/apps/makerspaces/application_files.py:139-161 and application_files_serve.py:22-33
    from contextlib import ExitStack
    from unittest.mock import patch

    with ExitStack() as stack:
        fixture_storage = stack.enter_context(sweep_io(op))
        if committed and op.bare_name in batch02.BADGE_PRINT_ROUTES:
            from tests.census.adapters.d02_construction_keys import construction_keys

            stack.enter_context(construction_keys(world.home))
        # 1290 sweep: roll back the route-local room, credential and campaign seeds after the complete role roster; backend/apps/bookings/services_spaces.py:130-171 and backend/apps/events/services_broadcasts.py:82-113
        # 1290 sweep: isolate the seeds per operation and transport while leaving durable media outside atomic blocks; backend/apps/bookings/services_website.py:36-74 and backend/apps/card_designs/resolution.py:75-104
        # 1290 sweep: isolate the route-local credentials, station password and drafts; backend/apps/events/views_checkin_station_admin.py:98-107 and programme/broadcast_draft.py:25-28
        case = op.bare_name, op.method
        if case in {batch09.hosting.ONBOARD, batch09.hosting.SUBDOMAIN_CREATE, batch19.admin.EDITOR}:
            # Both managed-host middleware and page revisions validate the request Host.
            settings.INFRA_HOSTS = {*settings.INFRA_HOSTS, "testserver"}
            for pair in world.transports.values():
                stack.enter_context(patch.dict(pair[transport].defaults, {"HTTP_HOST": "testserver"}))
        if not committed and (op.bare_name in batch03.FIXTURE_ROUTES
                              or op.bare_name in MACHINE_PAYMENT_ROUTES | JUDGE_WITHDRAWALS
                              or case in {ROLE_DETAIL, INCLUDED_HOURS} | round10.CASES
                              or case in BATCH04_CASES | batch05_events.CASES | batch05_cards.CASES | BATCH06_CASES
                              or case in batch07.CASES | batch08.CASES | batch09.CASES | batch10.CASES
                              or case in batch13.CASES  # 1290 sweep: isolate form edits, channel state and tenant fixtures across transports; backend/apps/makerspaces/membership_admission_settings.py:102-150 and backend/apps/integrations/notification_configuration.py:20-82
                              or case in batch14.CASES  # 1290 sweep: isolate device histories and queued jobs per case and transport; backend/apps/devices/services_adapter_config.py:38-57 and services_printer_jobs.py:32-47
                              or case in batch15.CASES  # 1290 sweep: isolate application, print and composer seeds per case and transport; backend/apps/events/hackathons/admission_workflow.py:77-145 and programme/broadcast_preview.py:98-124
                              or case in batch16.CASES  # 1290 sweep: isolate programme rows, delegate roles and claims per case and transport; backend/apps/events/contributions/role_workflow.py:77-137 and backend/apps/events/mentoring/help_workflow.py:130-196
                              or case in batch17.CASES  # 1290 sweep: isolate distinct event revisions, grants and ledger fixtures per case and transport; backend/apps/events/judging/results_workflow.py:54-75 and payouts.py:86-110
                              or case in batch18.CASES  # 1290 sweep: isolate loan states and each pending version from the sibling transports; backend/apps/hardware_requests/request_workflow.py:74-99 and backend/apps/events/mentoring/import_workflow.py:12-45
                              or case in batch19.CASES  # 1290 sweep: isolate each fresh charge, purchase and QR subject by route and transport; backend/apps/payments/services.py:39-105 and backend/apps/operations/views_qr_batches.py:103-120
                              or case in batch20.CASES  # 1290 sweep: isolate seeded inventory, event and provider state by route and transport; backend/apps/operations/services_stocktake_workflow.py:54-69 and backend/apps/integrations/notification_slack_oauth.py:108-125
                              or case in batch12.CASES  # 1290 sweep: isolate shop orders, staff targets and schedules per transport; backend/apps/shop/checkout.py:163-202 and backend/apps/accounts/staff_account_lifecycle.py:45-75
                              or case in batch11.CASES):  # 1290 sweep: isolate the opened drawers, lock rows and pairing codes per transport; backend/apps/shop/services_cash.py:34-46 and backend/apps/makerspaces/settings_authority_writes.py:84-102
            from tests.census.assertions_census_D07 import rollback_block

            with rollback_block():
                _assert_role_matrix(op, world, settings, transport, committed=committed, fixture_storage=fixture_storage)
                transaction.set_rollback(True)
            return
        _assert_role_matrix(op, world, settings, transport, committed=committed, fixture_storage=fixture_storage)


def assert_retired_messaging_writer(world, clients, prepared, clauses):
    # 1290 sweep: preserve the role gate and prove the exact compatibility refusal on both sides of reconciliation; backend/apps/integrations/notification_legacy_api.py:7-16
    from django.utils import timezone
    from apps.integrations.models_cutover import NotificationCutover
    from tests.census.adapters.d07_authority import ADMITTED, recorded_authority, verdict, verify_policy
    from tests.census.assertions_census_D07 import rollback_block

    manager = world.actors["space_manager"]
    states = (
        ({"route": "receipt_only", "sending_enabled": False, "reconciled_at": None, "activated_at": None},
         (503, "notification_cutover_closed")),
        ({"route": "canonical", "sending_enabled": False, "reconciled_at": timezone.now(), "activated_at": None},
         (410, "legacy_messaging_retired")),
    )
    for state, refusal in states:
        with rollback_block():
            NotificationCutover.objects.filter(pk=1).update(**state)
            with recorded_authority(manager, world.home.pk) as log:
                assert answer(refused_request(clients["space_manager"], prepared)) == refusal
            verify_policy(clauses, log)
            for role in ROLE_CATALOG:
                if role.slug == "space_manager":
                    continue
                expected = refusal if verdict(clauses, role.slug, held(role.slug)) == ADMITTED else REFUSAL
                assert answer(refused_request(clients[role.slug], prepared)) == expected, (prepared.operation.key, role.slug)
            transaction.set_rollback(True)


def assert_browser_callback(op, world, settings, transport):
    from secrets import token_urlsafe
    from unittest.mock import patch
    from cryptography.fernet import Fernet
    from django.core.cache import cache
    from rest_framework.test import APIClient
    from apps.accounts.models_social import PlatformSocialAuthSettings, SocialIdentity
    from apps.accounts.models_oidc import OidcProvider
    from apps.accounts.models_oidc_browser import OidcBrowserAttempt
    from apps.accounts.oidc_browser_attempts import _digest
    from tests.accounts.oidc_browser_helpers import ORIGIN, REDIRECT_URI, metadata
    from tests.accounts.test_github_auth import REDIRECT, START
    from tests.census.adapters.d07_sweep_login_protocols import github_login, identity_provider, MFA_FIELDS
    from tests.census.assertions_census_D07 import require_success, rollback_block

    settings.CORS_ALLOWED_ORIGINS = [*settings.CORS_ALLOWED_ORIGINS, ORIGIN]
    github = op.bare_name == GITHUB_CALLBACK
    with rollback_block():
        if github:
            settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
            config = PlatformSocialAuthSettings.load()
            config.github_client_id = "d07-browser-client"
            config.set_github_client_secret("d07-provider-secret")
            config.save()
        else:
            sign, jwks = identity_provider("social-oidc", settings, device=False)
            provider = OidcProvider.objects.get(slug="d07-census")
        for role in ROLE_CATALOG:
            actor = world.actors[role.slug]
            browser = APIClient(HTTP_ORIGIN=ORIGIN)
            with rollback_block():
                cache.clear()
                if github:
                    nonce = token_urlsafe(48)
                    started = browser.post(START, {"redirect_uri": REDIRECT, "nonce": nonce}, format="json")
                else:
                    with patch("apps.accounts.oidc_browser_http._json_request", return_value=metadata(provider)):
                        started = browser.post(f"/api/v1/auth/social/oidc/{provider.slug}/authorize",
                                               {"redirect_uri": REDIRECT_URI}, format="json")
                    nonce = started.data.get("nonce")
                assert answer(started) == (200, None), (op.key, role.slug, started.data)
                body = {"code": "d07-browser-code", "state": started.data["state"], "nonce": nonce}
                attempt = OidcBrowserAttempt.objects.get(state_digest=_digest("state", body["state"]))
                if transport == "native":
                    command = SimpleNamespace(operation=op, body=body, bindings={})
                    response = refused_request(world.transports[role.slug]["native"], command)
                    assert (*answer(response), response.data["detail"]) == (
                        *REFUSAL, "Makerspace target could not be resolved.")
                    attempt.refresh_from_db()
                    assert attempt.consumed_at is None and not response.cookies
                if github:
                    with patch("apps.accounts.github_http._json_request") as outbound:
                        refused = send(APIClient(), op, body=body)
                    assert answer(refused) == (401, "social_invalid") and not refused.cookies
                    outbound.assert_not_called()
                    github_login(op, actor, staff=role.slug != "member", device=False)
                else:
                    subject = f"d07-oidc-{actor.pk}"
                    SocialIdentity.objects.create(user=actor, provider=provider.provider_key, provider_sub=subject)
                    document = metadata(provider)

                    def exchange(method, url, *, data=None, **_kwargs):
                        if method == "get":
                            assert url == f"{provider.issuer}/.well-known/openid-configuration"
                            return document
                        assert (method, url) == ("post", document["token_endpoint"])
                        assert (data["code_verifier"], data["redirect_uri"], data["code"]) == (
                            attempt.code_verifier, REDIRECT_URI, body["code"])
                        return {"id_token": sign(subject, actor.email, nonce)}

                    with jwks, patch("apps.accounts.oidc_browser_http._json_request", side_effect=exchange):
                        response = send(browser, op, body=body)
                    if role.slug == "member":
                        from rest_framework_simplejwt.tokens import AccessToken

                        require_success(op, response)
                        assert response.data["user"]["id"] == actor.pk
                        assert AccessToken(response.data["access"])["surface"] == "member"
                        assert response.cookies["refresh_token"]["httponly"]
                    else:
                        from apps.accounts.mfa_challenges import digest
                        from apps.accounts.models_mfa import MFAChallenge

                        require_success(op, response, (200, None, MFA_FIELDS))
                        assert response.data["mfa_required"] is True and not response.cookies
                        assert MFAChallenge.objects.get(
                            token_digest=digest(response.data["challenge"])).user_id == actor.pk
                transaction.set_rollback(True)
        transaction.set_rollback(True)


def assert_native_social_identity(op, world, clients):
    from rest_framework.test import APIClient
    from apps.accounts.services_device_tokens import issue_device_token_pair
    from tests.accounts.account_factories import device_grant
    from tests.census.assertions_census_D07 import rollback_block
    from tests.stage4.helpers import verified_staff

    bindings = {"provider": "github"} if op.method == "DELETE" else {}
    prepared = SimpleNamespace(operation=op, body=None, bindings=bindings)
    for role in ROLE_CATALOG:
        blocked = refused_request(clients[role.slug], prepared)
        assert (*answer(blocked), blocked.data["detail"]) == (*REFUSAL, "Makerspace target could not be resolved.")
        with rollback_block():
            actor = world.actors[role.slug]
            actor = type(actor).objects.get(pk=actor.pk)
            verified_staff(actor)
            access, _, _ = issue_device_token_pair(actor, device_grant(actor))
            member = APIClient(HTTP_AUTHORIZATION=f"Bearer {access}")
            batch20.social.identity_command(op, member, actor)
            transaction.set_rollback(True)


def assert_uncovered_schedule(prepared, response, client, world, transport):
    from dataclasses import replace
    from django.utils import timezone
    from apps.maintenance.models import MaintenanceSchedule
    from tests.census.inventory_census_D07 import MISSING

    machine = world.base.rows[world.base.away.pk]["machines.Machine"]
    schedule = MaintenanceSchedule.objects.create(
        machine=machine, description="D07 foreign schedule", interval_days=7, next_due=timezone.localdate(),
    )
    missing, foreign = [
        refused_request(client, replace(prepared, bindings={**prepared.bindings, "pk": pk}))
        for pk in (MISSING, schedule.pk)
    ]
    expected = REFUSAL if transport == "native" else (404, "not_found")
    assert answer(response) == answer(foreign) == answer(missing) == expected
    assert response.content == foreign.content == missing.content


def _assert_role_matrix(op, world, settings, transport, *, committed=False, fixture_storage=None):  # 1290 sweep: share the role checks across fixtures with different transaction boundaries; backend/apps/payments/event_payouts/transactions.py:19-24,75
    from functools import partial  # 1290 sweep: share the role checks across fixtures with different transaction boundaries; backend/apps/payments/event_payouts/transactions.py:19-24,75
    from tests.census.adapters.d07_authority import ADMITTED, policy_for, recorded_authority, verdict, verify_policy
    from tests.census.adapters.d07_factory import from_objects, prepare
    from tests.census.assertions_census_D07 import local_concealment, require_success, success_contract
    from tests.census.oracles_census_D07 import early_answer

    if op.cls is not None and op.cls.__module__.startswith("apps.managed_hosting."):
        settings.MANAGED_PLANS_ENABLED = True  # A feature 404 is not a role verdict (test_related).
    if (op.bare_name, op.method) in batch09.CASES:
        batch09.configure(op, settings)  # 1290 sweep: configure provider fixtures before the real route gates; backend/apps/hosting_requests/availability.py:22-38 and backend/apps/managed_hosting/availability.py:35-49
    mismatches = {}  # 1290 sweep: use the world supplied for this route; backend/apps/encryption/tenant_preparation.py:64-68
    refresh_reauth(world)
    clients = {slug: pair[transport] for slug, pair in world.transports.items()}
    case = op.bare_name, op.method
    if op.bare_name == OIDC_CALLBACK or (op.bare_name == GITHUB_CALLBACK and transport == "native"):
        assert_browser_callback(op, world, settings, transport)
        return
    if transport == "native" and case in {(batch20.social.LIST, "GET"), (batch20.social.DELETE, "DELETE")}:
        assert_native_social_identity(op, world, clients)
        return
    if case in batch20.social.CASES:
        batch20.social.assert_protocol(op, world, settings, transport, refused_request)  # 1290 sweep: prove protocol transport, signed session and account-owned identities per role; backend/apps/accounts/views_github_native.py:60-81 and views_social_link_browser.py:41-100
        return
    if case == batch20.rows.ATTENDANCE and transport == "native":
        batch20.assert_native_attendance(op, clients, refused_request)  # 1290 sweep: enforce the web-only organizer route refusal for every native role; backend/apps/makerspaces/origin_scope_routes_mobstaff.py:70-73
        return
    # 1290 sweep: exercise the actual account credential or compatibility verdict for every role; backend/apps/accounts/views_claim.py:41-73 and backend/apps/admin_api/views_users.py:45-81
    if batch13_accounts.handles(op):
        batch13_accounts.assert_protocol(op, world, clients, settings, transport, refused_request)
        return
    if batch13_staff.handles(op):
        batch13_staff.assert_legacy_staff(op, world, clients, transport, refused_request)
        return
    # 1290 sweep: credential endpoints bind MFA/session results to the role's person; backend/apps/accounts/views_login.py:52-76, views_social_login.py:97-181 and views_phone.py:137-150
    if is_login_protocol(op, transport):
        assert_login_protocol(op, world, settings, transport)
        return
    # 1290 sweep: use fresh proof per role, including browser refusal before native attestation; backend/apps/accounts/views_device.py:41-46,111-141 and views_password.py:201-216
    if is_account_protocol(op):
        assert_account_protocol(op, world, clients, settings, transport, refused_request)
        return
    # 1290 sweep: the browser-only partner selector fails native tenant resolution for every role; backend/apps/accounts/authentication_device.py:75 and backend/apps/makerspaces/origin_scope.py:141-142
    if transport == "native" and (op.bare_name, op.method) in {("admin-event-partner-makerspaces", "GET"), ("admin-organization-directory", "GET")}:  # decision 1524: the directory is NATIVE_STAFF_WEB_ONLY (_ORG)
        prepared = SimpleNamespace(operation=op, body=None, bindings={})
        for role in ROLE_CATALOG:
            response = refused_request(clients[role.slug], prepared)
            got = (*answer(response), response.data.get("detail"))
            # a native member session is refused earlier still, by surface_policy (same text batch11.assert_native_refusals pins)
            wanted = ("Native member sessions cannot use delegated authority." if role.slug == "member"
                      else "Makerspace target could not be resolved.")
            assert got == (*REFUSAL, wanted), (op.key, role.slug, got)
        return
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
        if case == ("report-export-job-download-aggregate", "POST"):
            round10.assert_aggregate_download_refused(op, world, ROLE_CATALOG, transport)
            return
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
    witness = None  # 1290 sweep: keep a known visible row for projection checks; backend/apps/event_reimbursements/views_admin.py:39-76
    if committed and op.bare_name in COMMITTED_PAYOUT_ROUTES:  # 1290 sweep: only payout fixtures prepare payout keys; backend/apps/encryption/tenant_preparation.py:64-68
        from tests.census.adapters.d02_construction_keys import construction_keys  # 1290 sweep: seed payout rows with real keys before the factory binds the request; backend/apps/encryption/tenant_preparation.py:64-68
        from tests.census.inv_lane_c_02_D07 import payout_family  # 1290 sweep: seed payout rows with real keys before the factory binds the request; backend/apps/encryption/tenant_preparation.py:64-68
        with construction_keys(local.space):  # 1290 sweep: seed payout rows with real keys before the factory binds the request; backend/apps/encryption/tenant_preparation.py:64-68
            # 1290 sweep: bind the actual export rather than a sampled batch with no live checklist; backend/apps/payments/event_payouts/exports.py:66-74,91-92
            if op.bare_name == "finance-event-payout-export-download":
                bindings = ready_payout_export(local)
            elif op.bare_name == "finance-event-payout-detail":
                # 1290 sweep: the retained payee revision belongs to the real approved obligation; backend/apps/payments/event_payouts/views_finance.py:31-42
                from tests.census.adapters.d02b_chain import verified
                row = verified(local)
                bindings = {"obligation_id": row.pk}
            else:
                payout_family(op, local)
                bindings = None
            prepared = prepare(op, local, transport=transport, bindings=bindings)
    else:  # 1290 sweep: seed payout rows with real keys before the factory binds the request; backend/apps/encryption/tenant_preparation.py:64-68
        # 1290 sweep: fixture station PINs and eraser credentials use their real encrypted fields; backend/apps/makerspaces/station_security.py:31-43 and backend/apps/card_designs/image_adapter/provider.py:96-108
        if not settings.API_CLIENT_ENC_KEY and (op.bare_name == batch05_events.STATION
                                                or (op.bare_name, op.method) in batch05_cards.CUTOUT
                                                or (op.bare_name, op.method) in batch12.people.CUTOUTS | batch12.people.INVITATIONS | {batch12.people.RESET}  # 1290 sweep: encrypt the real invitation address and photo eraser secret; backend/apps/accounts/services_staff_invitations.py:81-87 and backend/apps/card_designs/image_adapter/provider.py:96-108
                                                or (op.bare_name, op.method) in {
                                                    batch07.cards.HEALTH, (batch07.community.STATIONS, "GET"),
                                                    (batch07.community.REVEAL, "POST")}):  # 1290 sweep: encrypt fixture PINs and the health provider secret; backend/apps/makerspaces/station_security.py:31-43 and backend/apps/card_designs/image_adapter/provider.py:96-108
            from cryptography.fernet import Fernet

            settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
        prepared, witness = seed_sweep_control(op, local, transport, fixture_storage=fixture_storage,
                                               event_editor=world.actors["event_manager"], role_world=world,
                                               settings=settings)  # 1290 sweep: set the registered Slack HTTPS redirect for both transports; backend/apps/integrations/notification_slack_oauth.py:21-28
    from tests.census.oracles_census_D07 import native_session_only
    session_only = native_session_only(op, transport)
    if session_only is not None:
        # Valid local inputs reach the full-session check for staff. The member
        # grant is refused by surface policy before the view.
        for role in ROLE_CATALOG:
            wanted = REFUSAL if role.slug == "member" else session_only
            got = answer(refused_request(clients[role.slug], prepared))
            assert got == wanted, (op.key, role.slug, got, wanted)
        return
    # 1290 sweep: use the event-card editor as the successful submit control; backend/apps/card_designs/authority.py:36-41 and approval.py:68-74
    case = op.bare_name, op.method
    if transport == "native" and case in batch11.WEB_ONLY:
        batch11.assert_native_refusals(prepared, clients, refused_request)  # 1290 sweep: assert the native rejection for each role on the expressly web-only mounts; backend/apps/makerspaces/origin_scope_routes_mobstaff.py:80-84
        return
    is_card_submit = case == batch04_cards.SUBMIT
    control_slug = "event_manager" if is_card_submit else "space_manager"
    clauses = (batch04_cards.SUBMIT_EDITOR_POLICY if is_card_submit
               else matrix_policy(op, batch20.authority(case, policy_for(op))))
    if is_card_submit:
        assert verdict(clauses, control_slug, held(control_slug)) == ADMITTED
        assert "approve_card_designs" not in held(control_slug)
    # 1290 sweep: no deployment state can write through this compatibility endpoint; backend/apps/integrations/messaging/templates.py:60-62 and notification_legacy_api.py:13-16
    if case == ("messaging-settings", "PATCH"):  # 1290 sweep: verify both reconciliation states for the documented retired settings writer; backend/apps/integrations/messaging/settings_service.py:69-71 and notification_legacy_api.py:13-16
        assert_retired_messaging_writer(world, clients, prepared, clauses)
        return
    if committed and op.bare_name == "finance-event-payout-export-download":  # 1290 sweep: retain the exact admitted response check and use the reviewed CSV witness; backend/apps/payments/event_payouts/views_finance.py:138-146
        from tests.census.inv_lane_c_09_D07 import WITNESSES  # 1290 sweep: retain the exact admitted response check and use the reviewed CSV witness; backend/apps/payments/event_payouts/views_finance.py:138-146
        contract = WITNESSES[op.bare_name]  # 1290 sweep: retain the exact admitted response check and use the reviewed CSV witness; backend/apps/payments/event_payouts/views_finance.py:138-146
    else:  # 1290 sweep: retain the exact admitted response check and use the reviewed CSV witness; backend/apps/payments/event_payouts/views_finance.py:138-146
        contract = success_contract(op)  # 1290 sweep: retain the exact admitted response check and use the reviewed CSV witness; backend/apps/payments/event_payouts/views_finance.py:138-146
    # 1290 sweep: asset upload needs autocommit in setup, but the subsequent read/delete must leave the same row for every role; backend/apps/events/services_website_assets.py:20-26,81-96
    admit_request = partial(admitted_request, committed=committed and op.bare_name not in batch02.BADGE_PRINT_ROUTES
                            and case not in batch07.events.ASSETS | batch11.series.ASSETS | {
                                batch20.rows.READ, batch20.rows.DELETE})
    control_actor = world.actors[control_slug]
    standing_route = op.bare_name if case in batch20.rows.PICKERS else None  # 1290 sweep: observe the real pre-handler standing gate for reviewed pickers; backend/apps/accounts/surface_policy.py:178-212,276-281
    with recorded_authority(control_actor, world.home.pk, standing_route=standing_route) as log:
        # 1290 sweep: roll back staged object consumption with the corresponding database request; backend/apps/card_designs/storage.py:110-118 and backend/apps/events/certificate_artwork_storage.py:120-126
        # 1290 sweep: keep private attachment state consistent between probes; backend/apps/machines/service_storage_attach.py:19-65
        # 1290 sweep: preserve staged shop and sponsor bytes through rollback; backend/apps/shop/views_staff_images.py:75-93 and backend/apps/payments/donations/views_sponsor_logo.py:71-98
        with batch18.restore_storage(case, fixture_storage), batch12.restore_storage(case, fixture_storage), \
                batch05_cards.restore_storage(op, fixture_storage), batch07.restore_storage(op, fixture_storage), \
                batch08.restore_storage(op, fixture_storage), batch09.restore_storage(op, fixture_storage):  # 1290 sweep: preserve staged bytes through HTTP rollback; backend/apps/maintenance/storage.py:138-158 and backend/apps/card_designs/photos.py:95-116
            control = admit_request(clients[control_slug], prepared)
    try:
        require_success(op, control, contract)
    except Exception as refusal:  # ControlRefused only (re-raised untouched otherwise)
        from tests.census.assertions_census_D07 import ControlRefused
        if not isinstance(refusal, ControlRefused):
            raise  # name the control actor's standing, so a 403 for a role that holds the action is visible
        from apps.accounts import rbac
        raise ControlRefused(*refusal.args, {"control_role": control_slug, "held": sorted(held(control_slug)),
                                               "handout_only": rbac.is_handout_only(control_actor, world.home.pk)}) from refusal
    verify_policy(clauses, log)
    # 1290 sweep: confirm exactly which booking, image order, broadcast or private file was returned; backend/apps/bookings/views_arrival.py:50-57, views_gallery.py:116-127 and backend/apps/events/views_broadcasts.py:79-92
    assert_matrix_witness(op, prepared, control, witness)
    if case in round10.CASES:
        round10.assert_control(op, prepared, control, witness)
    # 1290 sweep: bind each existing success witness to the row or private bytes created for the control; backend/apps/bookings/views_arrival.py:44-48,64-73 and backend/apps/card_designs/views_history.py:78-84
    batch04_bookings.assert_control(op, prepared, control, witness)
    batch04_cards.assert_control(op, prepared, control, witness)
    batch04_lists.assert_control(op, control, witness)
    # 1290 sweep: match the returned row or bytes to the specific fixture, in addition to the declared witness; backend/apps/events/views_certificate_templates.py:146-188 and id_cards_views.py:97-114
    batch05_events.assert_control(op, control, witness)
    batch05_cards.assert_control(op, control, witness)
    # 1290 sweep: assert the fixture-specific result in addition to the declared success witness; backend/apps/events/views_series.py:64-70, views_ticketing_staff.py:136-171 and backend/apps/event_reimbursements/claim_commands.py:15-62
    batch06_events.assert_control(op, control, witness)
    batch06_series.assert_control(op, control, witness)
    batch06_reimbursements.assert_control(op, control, witness)
    batch06_media.assert_cover(op, prepared, control, witness, fixture_storage)
    batch06_media.assert_stage_file(op, control, fixture_storage)
    batch07.assert_control(op, prepared, control, witness, control_actor)  # 1290 sweep: check the seeded row and payload in addition to the declared witness; backend/apps/admin_api/views_machine_bookings.py:78-92 and backend/apps/id_programmes/views_cards.py:203-226
    batch08.assert_control(op, prepared, control, witness)  # 1290 sweep: check the exact job, file, stock or session; backend/apps/admin_api/views_machine_jobs.py:167-199 and views_machine_service_files.py:103-169
    batch09.assert_control(op, prepared, control, witness)  # 1290 sweep: prove the actual seeded row or result; backend/apps/managed_hosting/views_space.py:42-84 and backend/apps/card_designs/views_jobs.py:54-76
    batch10.assert_control(op, prepared, control, witness)  # 1290 sweep: check the specific admitted card, import or member result; backend/apps/makerspaces/member_card_admin_views.py:81-91,218-226 and backend/apps/admin_api/views_membership_records.py:48-107
    batch11.assert_control(op, control, witness, control_actor, held(control_slug))  # 1290 sweep: require the exact local result in addition to the declared witness; backend/apps/maintenance/repairs/views_staff.py:54-65 and backend/apps/shop/views_staff_pos.py:152-154
    batch12.assert_control(op, prepared, control, witness, held(control_slug))  # 1290 sweep: prove the prepared subject through the declared result; backend/apps/shop/views_staff_orders.py:96-164 and backend/apps/bookings/views_organization_booking.py:64-104
    batch13.assert_control(case, prepared, control, witness)  # 1290 sweep: identify the local report, channel, export, device or record in the declared response; backend/apps/integrations/notification_api_channels.py:37-60 and backend/apps/data_export/views.py:51-57
    batch14.assert_control(case, prepared, control, witness)  # 1290 sweep: match seeded device, printer or shelf facts in the declared result; backend/apps/devices/views_adapter_admin.py:39-64 and views_shelf.py:52-78
    batch15.assert_control(op, prepared, control, witness, held(control_slug))  # 1290 sweep: assert the specific seeded rows and stock projection; backend/apps/events/hackathons/views_stages.py:99-111 and equipment_window.py:64-82
    batch16.assert_control(op, prepared, control, witness)  # 1290 sweep: check the concrete event, result, assignment or mentored team; backend/apps/events/judging/views_scoring.py:59-78 and backend/apps/events/mentoring/views_operations.py:24-40
    batch17.assert_control(op, control, witness)  # 1290 sweep: prove the addressed event, revision, payout and stage witnesses; backend/apps/events/judging/peoples_choice_payouts.py:29-46 and backend/apps/events/submissions/stage_shortlists.py:157-174
    batch18.assert_control(case, control, witness)  # 1290 sweep: prove the exact local row, file or updated aggregate; backend/apps/payments/event_payouts/dashboard.py:39-45 and backend/apps/hardware_requests/queue_views.py:94-192
    batch19.assert_control(case, control, witness, held(control_slug))  # 1290 sweep: require the seeded output behind the schema witness; backend/apps/payments/views_area_queue.py:103-122 and backend/apps/operations/views_qr_batches.py:103-120
    batch20.assert_control(case, control, witness, fixture_storage)  # 1290 sweep: check the exact populated picker and provider results; backend/apps/events/views_admin_organized_attendance.py:57-77 and backend/apps/integrations/notification_wa_twilio_templates.py:107-146
    # 1290 sweep: tie the schema witness to the seeded artifact or command result; backend/apps/events/certificates/views.py:85-90 and backend/apps/hardware_requests/handover_views.py:104-113
    batch02.assert_control(op, control, local)
    # 1290 sweep: require the home event and its linked booking rather than a draft with a failed room step; backend/apps/events/venue_step.py:124-147
    if op.bare_name == "admin-event-create-with-room":
        room = control.data["room"]
        assert (room["mode"], room["status"], room.get("code")) == ("house", "linked", None)
        assert room["booking_id"] is not None
    # 1290 sweep: prove the seeded event rows were projected in the admitted control; backend/apps/events/views_event_loans_passes.py:80-93,105-115
    if op.bare_name == "admin-event-loans":
        assert control.data["enabled"] is True
        assert local.objects["d07_event_loan_context"].request_id in {
            row["request_id"] for row in control.data["results"]}
    if op.bare_name == "admin-event-guest-passes":
        assert control.data["enabled"] is True
        assert local.objects["d07_event_guest_pass"].pk in {row["id"] for row in control.data["results"]}
    # 1290 sweep: prove the organizer and hardware witnesses before asserting their empty counterparts; backend/apps/events/views_admin_organized.py:52-66 and backend/apps/procurement/views_counts.py:42-50
    if op.bare_name == "admin-organized-event-list":
        assert answer(control) == (200, None)
        assert (control.data["count"], [row["id"] for row in control.data["results"]]) == (1, [witness.pk])
    if op.bare_name == "to-buy-counts":
        assert answer(control) == (200, None)
        assert control.data == counts_payload(1)
    for role in ROLE_CATALOG:
        if role.slug == control_slug:
            continue
        decided = verdict(clauses, role.slug, held(role.slug))
        if op.bare_name == round10.PRINTER_QUEUE and role.slug == "machine_manager":
            assert decided == ADMITTED
            round10.grant_printer_type(world, prepared, clients[role.slug], refused_request)
        # 1290 sweep: the approver can publish directly and must not queue an approval; backend/apps/card_designs/approval.py:68-74 and designs.py:118-125
        if is_card_submit and "approve_card_designs" in held(role.slug):
            assert decided == ADMITTED
            response = refused_request(clients[role.slug], prepared)
            assert answer(response) == (400, "invalid"), (op.key, role.slug, response.data)
            assert response.data["detail"] == "You can publish this design directly."
            continue
        # 1290 sweep: keep exact empty projections under the narrower inventory/activity scopes; backend/apps/inventory/consumables.py:40-48,87-95 and backend/apps/operations/consumable_shortages.py:78-84
        scoped_rows = batch04_lists.filtered_rows(op, held(role.slug)) if decided == ADMITTED else None
        if decided == ADMITTED and case in batch19.CASES:
            scoped_rows = batch19.filtered_rows(case, held(role.slug))  # 1290 sweep: assert exact empty results outside the seeded subject area; backend/apps/payments/area_queue.py:53-77 and backend/apps/procurement/access.py:98-112
        if decided == ADMITTED and case in batch20.rows.PICKERS:
            scoped_rows = batch20.rows.filtered_rows(case, held(role.slug))  # 1290 sweep: require exact empty scoped projections for staff with standing; backend/apps/bookings/booking_authority.py:90-105 and backend/apps/events/directories.py:58-72
        if decided == ADMITTED and case in batch11.operations.CASES:
            scoped_rows = batch11.operations.empty_projection(case, held(role.slug))  # 1290 sweep: require the exact empty result for an unassigned or uncovered role; backend/apps/maintenance/repairs/views_staff.py:54-65,98-114
        if decided == ADMITTED and case == batch12.spaces.SCHEDULES:
            scoped_rows = batch12.empty_projection(case, held(role.slug))  # 1290 sweep: confirm an exact empty list for staff without a managed or covered schedule; backend/apps/maintenance/repairs/maintenance_subjects.py:143-153
        if decided == ADMITTED and case == ("admin-room-outages", "GET") and "manage_bookings" not in held(role.slug):
            scoped_rows = []  # A Technician reads only the rooms on their own list, and covers none here.
        if scoped_rows is not None:
            decided = "filtered"
        # 1290 sweep: an uncovered technician sees exactly the same answer as for a missing schedule; backend/apps/maintenance/repairs/views_maintenance.py:146-174
        uncovered_technician = op.bare_name == "admin-machine-maintenance-run" and role.slug == "technician"
        if uncovered_technician:
            assert "run_maintenance" in held(role.slug) and decided != ADMITTED
            decided = "hidden"
        # 1290 sweep: the Event Manager holds event authority but has no entitlement for this sponsor's track; backend/apps/events/judging/sponsors.py:10-41,65-75
        outside_sponsor_track = (op.bare_name == batch03.SPONSOR_RESUME or case == batch17.SPONSOR) and decided == ADMITTED
        if outside_sponsor_track:
            decided = "hidden"
        # 1290 sweep: tenant staff have no organizer row; a printing-only scope cannot count the hardware witness; backend/apps/events/views_admin_organized.py:52-66 and backend/apps/procurement/views_counts.py:42-50
        if held(role.slug) and (op.bare_name == "admin-organized-event-list" or (
                op.bare_name == "to-buy-counts" and not {"edit_inventory", "manage_makerspace"} & held(role.slug))):
            decided = "filtered"
        expected, rows = expectation(decided, contract)
        if uncovered_technician and transport == "native":
            expected = REFUSAL  # Native object admission uses the same typed refusal for all three IDs.
        if scoped_rows is not None:
            expected, rows = (200, None), scoped_rows  # 1290 sweep: assert the full filtered response and code; backend/apps/inventory/views_consumables.py:84-89 and backend/apps/operations/views_consumable_shortages.py:40-46
        if op.bare_name == "to-buy-counts" and decided == "filtered":  # 1290 sweep: the scoped count is a zero map, not a paginated list; backend/apps/procurement/views_counts.py:42-50
            expected, rows = (200, None), counts_payload(0)
        from tests.census.adapters.d07_kinds_r14c import refusal_override
        expected = refusal_override(clauses, decided, held(role.slug)) or expected  # a typed refusal code (round 14 lane C)
        from tests.census.adapters.d07_kinds_r14a import hidden_override
        expected = hidden_override(clauses, decided) or expected  # a batch route answers 409 for an object it cannot decide (final integration)
        if expected == REFUSAL and role.slug == "member" and decided != ADMITTED and object_level(op) and member_reaches_handler(op) and transport == "browser":
            expected = (404, "not_found")  # decision 733: the object-level 403 needs STAFF standing (every staff-class route refuses a member at the ROUTE, before any lookup, so it stays the uniform 403 unless the path is a member-surface path); a browser member's object probe is the 404 a missing id gets; a native member is refused at the route (surface_policy) before any lookup, so it keeps 403
        # 1290 sweep: enforce the no-write and no-audit guard on the newly admitted screening and counts reads; backend/apps/event_reimbursements/views_admin.py:39-65 and backend/apps/procurement/views_counts.py:42-50
        readonly = (op.bare_name in SCREENING_QUEUES | {"to-buy-counts"}
                    or case in batch20.rows.PICKERS | {batch20.rows.QUEUE})  # 1290 sweep: keep no-write and no-audit guards on admitted discovery and registration reads; backend/apps/events/views_registration_queue.py:66-89 and views_admin_organized_attendance.py:57-77
        sender = admit_request if decided == ADMITTED and not readonly else refused_request
        # 1290 sweep: issue fresh actor-owned leases, drafts and job witnesses only to admitted roles; backend/apps/events/services_checkin_sync.py:36-47, programme/broadcast_draft.py:25-28 and backend/apps/card_designs/jobs.py:152-158
        role_prepared, role_witness = prepared, witness
        if decided == ADMITTED:
            if op.bare_name in JUDGE_WITHDRAWALS:
                from dataclasses import replace
                from tests.census.inventory_census_D07 import MISSING

                peer = refused_request(clients[role.slug], prepared)
                missing = refused_request(clients[role.slug], replace(
                    prepared, bindings={**prepared.bindings, "assignment_id": MISSING}))
                assert answer(peer) == answer(missing) == (404, "not_found"), (op.key, role.slug, peer.data)
                assert peer.content == missing.content
                role_prepared, role_witness = seed_role_control(op, local, transport, judge=world.actors[role.slug])
            batch05_events.assert_actor_binding(op, clients[role.slug], prepared, refused_request)
            role_prepared, role_witness = batch05_events.for_actor(
                op, role_prepared, role_witness, world.actors[role.slug])
            role_witness = batch05_cards.for_actor(op, role_witness, local, world.actors[role.slug])
            # 1290 sweep: supply fresh staged bytes for each admitted cover writer; backend/apps/events/programme/cover_finalize.py:71-79
            role_prepared = batch06_media.for_actor(op, role_prepared, role_witness, fixture_storage)
            role_prepared, role_witness = batch07.for_actor(
                op, role_prepared, role_witness, world.actors[role.slug], local, fixture_storage)
            # 1290 sweep: staged service files can only be finalized by their own uploader; backend/apps/machines/service_storage_attach.py:19-43
            role_prepared = batch08.for_actor(op, role_prepared, role_witness, world.actors[role.slug])
            role_prepared, role_witness = batch09.for_actor(op, role_prepared, role_witness, local,
                                                           world.actors[role.slug], fixture_storage)  # 1290 sweep: keep jobs and staging actor-owned; backend/apps/card_designs/views_jobs.py:54-58 and photos.py:28-44
            if case == batch12.spaces.SET_DEFAULT and "edit_inventory" not in held(role.slug):
                # 1290 sweep: keep the original inventory default guarded before exercising that role's own area; backend/apps/maintenance/repairs/services_contacts.py:165-173
                denied = refused_request(clients[role.slug], prepared)
                assert answer(denied) == (403, "permission_denied"), (op.key, role.slug, denied.data)
            role_prepared = batch12.for_actor(case, role_prepared, held(role.slug))  # 1290 sweep: exercise the live area default for its manager; backend/apps/maintenance/repairs/services_contacts.py:165-182
            role_prepared = batch13.for_actor(case, role_prepared, witness, world.actors[role.slug], local, fixture_storage)  # 1290 sweep: give each admitted actor their own upload or collection transfer; backend/apps/makerspaces/application_files.py:127-163 and backend/apps/payments/views_collection_sheet.py:59-69
            if case in batch15.CASES:
                role_prepared, role_witness = batch15.for_actor(  # 1290 sweep: prove concealment and then prepare caller-owned success inputs; backend/apps/events/hackathons/views_review.py:71-81 and programme/broadcast_draft.py:25-28
                    op, role_prepared, role_witness, local, world.actors[role.slug], transport,
                    clients[role.slug], refused_request)
            if case in batch16.CASES:
                role_prepared, role_witness = batch16.for_actor(  # 1290 sweep: exercise a judge's own work or a mentor's own live shift/lease/visit; backend/apps/events/judging/progress.py:100-141 and backend/apps/events/mentoring/configuration_workflow.py:126-139
                    op, role_prepared, role_witness, local, world.actors[role.slug], transport,
                    clients[role.slug], refused_request)
            if case in batch17.CASES:
                role_prepared, role_witness = batch17.for_actor(  # 1290 sweep: give each admitted judge their own cursor; backend/apps/events/judging/views_pairwise.py:18-36,47-61
                    op, role_prepared, role_witness, local, world.actors[role.slug], transport, clients[role.slug])
            if case == batch18.events.COMMIT:
                role_prepared, role_witness = batch18.for_actor(  # 1290 sweep: require the admitted actor's own preview after testing concealment; backend/apps/events/mentoring/import_workflow.py:27-32
                    op, role_prepared, role_witness, local, world.actors[role.slug], transport, clients[role.slug], refused_request)
        # 1290 sweep: mirror the DB rollback for staged uploads; backend/apps/shop/views_staff_images.py:75-93 and backend/apps/payments/donations/views_sponsor_logo.py:71-98
        with batch18.restore_storage(case, fixture_storage), batch12.restore_storage(case, fixture_storage), \
                batch05_cards.restore_storage(op, fixture_storage), batch07.restore_storage(op, fixture_storage), \
                batch08.restore_storage(op, fixture_storage), batch09.restore_storage(op, fixture_storage):  # 1290 sweep: mirror the DB rollback for private and public files; backend/apps/machines/service_storage.py:161-184 and backend/apps/maintenance/storage.py:138-158
            response = sender(clients[role.slug], role_prepared)
        if (op.bare_name, op.method) == batch04_cards.VERIFY and expected == (404, "not_found"):
            # 1290 sweep: a valid card outside the scanner's scope is indistinguishable from an unused token; backend/apps/card_designs/views_verify_staff.py:58-71
            from dataclasses import replace

            absent = replace(prepared, bindings={**prepared.bindings, "token": "A" * 43})
            missing = refused_request(clients[role.slug], absent)
            assert answer(missing) == (404, "not_found") and response.data == missing.data
        if outside_sponsor_track:
            from dataclasses import replace
            from tests.census.inventory_census_D07 import MISSING

            selector = "sponsor_id" if case == batch17.SPONSOR else "participant_asset_id"  # 1290 sweep: compare an uncovered sponsor with a missing sponsor using the same query; backend/apps/events/judging/sponsors.py:10-41
            missing = refused_request(clients[role.slug], replace(prepared,
                bindings={**prepared.bindings, selector: MISSING}))
            assert answer(missing) == (404, "not_found") and response.data == missing.data
        if uncovered_technician:
            assert_uncovered_schedule(prepared, response, clients[role.slug], world, transport)
        if decided == ADMITTED:
            require_success(op, response, space_payload.contract_for(op, contract, held(role.slug)))
            space_payload.assert_projection(op, response, held(role.slug))
            if case in round10.CASES:
                round10.assert_control(op, role_prepared, response, role_witness)
            if (op.bare_name in JUDGE_WITHDRAWALS | MACHINE_PAYMENT_ROUTES
                    or case in {ROLE_DETAIL, INCLUDED_HOURS}):
                assert_matrix_witness(op, role_prepared, response, role_witness)
            batch05_events.assert_control(op, response, role_witness)
            batch05_cards.assert_control(op, response, role_witness)
            # 1290 sweep: prove each admitted actor performed the same addressed command; backend/apps/events/views_series.py:64-70 and views_ticketing_staff.py:136-171
            batch06_events.assert_control(op, response, role_witness)
            batch06_series.assert_control(op, response, role_witness)
            batch06_reimbursements.assert_control(op, response, role_witness)
            batch06_media.assert_cover(op, role_prepared, response, role_witness, fixture_storage)
            batch06_media.assert_stage_file(op, response, fixture_storage)
            batch07.assert_control(op, role_prepared, response, role_witness, world.actors[role.slug])  # 1290 sweep: require the same specific result for each admitted actor; backend/apps/card_designs/jobs.py:152-158 and backend/apps/events/views_website_admin.py:123-133
            batch08.assert_control(op, role_prepared, response, role_witness)  # 1290 sweep: require the same specific witness of every admitted role; backend/apps/admin_api/views_machine_jobs.py:167-199 and views_machine_sessions.py:154-215
            batch09.assert_control(op, role_prepared, response, role_witness)  # 1290 sweep: require the same fixture witness for every admitted role; backend/apps/managed_hosting/views_space.py:42-84 and backend/apps/card_designs/views_jobs.py:54-76
            batch10.assert_control(op, role_prepared, response, role_witness)  # 1290 sweep: require the same live subject for every admitted role; backend/apps/admin_api/views_member_claim.py:44-67 and backend/apps/events/views_event_history.py:65-81
            batch11.assert_control(op, response, role_witness, world.actors[role.slug], held(role.slug))  # 1290 sweep: prove each admitted role sees or changes the addressed row; backend/apps/shop/views_staff_pos.py:110-116,152-154 and backend/apps/maintenance/repairs/views_maintenance.py:193-210
            batch12.assert_control(op, role_prepared, response, role_witness, held(role.slug))  # 1290 sweep: prove the same local result for each admitted actor; backend/apps/maintenance/repairs/maintenance_subjects.py:143-153 and backend/apps/card_designs/views_staff_card_output.py:82-88
            batch13.assert_control(case, role_prepared, response, role_witness)  # 1290 sweep: prove the same fixture witness for every admitted role; backend/apps/admin_api/views_community_volunteer.py:63-69 and backend/apps/admin_api/views_walk_in_files.py:42-67
            batch14.assert_control(case, role_prepared, response, role_witness)  # 1290 sweep: require the same local result for every admitted role; backend/apps/devices/views_labels.py:43-59 and views_shelf.py:52-78
            batch15.assert_control(op, role_prepared, response, role_witness, held(role.slug))  # 1290 sweep: verify every admitted fixture-specific result; backend/apps/events/contributions/views_crew.py:49-67 and certificates/issue_views.py:106-122
            batch16.assert_control(op, role_prepared, response, role_witness)  # 1290 sweep: verify the exact result for every admitted event role; backend/apps/events/judging/views_l21b.py:23-62 and backend/apps/events/mentoring/views_help.py:148-201
            batch17.assert_control(op, response, role_witness)  # 1290 sweep: verify the same seeded witness for every admitted role; backend/apps/events/judging/views_results.py:14-71 and backend/apps/events/contributions/views_completion.py:25-116
            batch18.assert_control(case, response, role_witness)  # 1290 sweep: require the same concrete success evidence from every admitted actor; backend/apps/events/mentoring/views_operations.py:157-189 and backend/apps/hardware_requests/handover_views.py:41-80
            batch19.assert_control(case, response, role_witness, held(role.slug))  # 1290 sweep: require each admitted role to witness the same local subject; backend/apps/boxes/api_views_qr.py:169-216 and backend/apps/payments/views_pricing_items.py:90-111
            batch20.assert_control(case, response, role_witness, fixture_storage)  # 1290 sweep: require the same local witness for each admitted role; backend/apps/operations/views_stocktake.py:94-148 and backend/apps/events/views_registration_queue.py:85-89
        # 1290 sweep: the Event Manager's draft survives a refused house booking; backend/apps/events/venue_step.py:124-147
        if op.bare_name == "admin-event-create-with-room" and decided == ADMITTED:
            room = response.data["room"]
            if "manage_bookings" in held(role.slug):
                assert (room["status"], room.get("code")) == ("linked", None)
                assert room["booking_id"] is not None
            else:
                assert (room["status"], room.get("code"), room["booking_id"]) == ("failed", "permission_denied", None)
        # 1290 sweep: make the admitted role prove the screening shape and the authorized hardware count; backend/apps/event_reimbursements/views_admin.py:39-65 and backend/apps/procurement/views_counts.py:42-50
        if role.slug == "event_manager" and op.bare_name in SCREENING_QUEUES:
            assert_screening_response(response, witness, route=op.bare_name)
        if op.bare_name == "to-buy-counts" and decided == ADMITTED:
            assert response.data == counts_payload(1)
        data = getattr(response, "data", None)
        bad_page = rows is not None and data != rows
        from tests.census.success_codes_census_D07 import control_answer
        got = control_answer(op, response) if decided == ADMITTED else answer(response)
        if got != expected or bad_page:
            mismatches[role.slug] = (expected, got, data)
    with local_concealment(mismatches):
        assert mismatches == {}, (op.key, sorted(clauses or (), key=repr), mismatches)
    assert_sweep_probes(op, world, clients, transport, prepared, witness)  # 1290 sweep: exercise the changed concealment and gate branches with the same write and audit guard; backend/apps/bookings/views_organization_hours.py:41-62 and backend/apps/event_reimbursements/views_admin.py:70-76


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
