"""No new client, silent exemption, empty adapter, or uncovered site may pass.

Unbound sites are deliberately ordinary failures, not xfails: a missing test is
not evidence of a product defect. Only real behavioral regressions use xfail.
"""
import ast
from pathlib import Path

import pytest

from tests.census.cases_census_D06 import NEW_SITE_PROOFS, PROOFS, RUNNERS, runner_for
from tests.census.exemptions_census_D06 import EXEMPTIONS, FAULT_EXEMPTIONS
from tests.census.faults_census_D06 import FAULTS
from tests.census.observed_sites_census_D06 import OBSERVED_SITES
from tests.census.outbound_inventory_census_D06 import inventory, scan_source
from tests.census.storage_cases_census_D06 import STORAGE_CASES
from tests.census.completion_bindings_D06 import COMPLETION_BINDINGS

pytestmark = pytest.mark.area_api_contract
ROOT = Path(__file__).resolve().parent

# Stronger, database-backed proofs are independent from client-exception checks.
FLOW_PROOFS = {
    "legacy_telegram": "test_room_flow_census_D06.py::test_room_worker_retains_domain_and_retry_intent",
    "room_webhook": "test_room_flow_census_D06.py::test_room_worker_retains_domain_and_retry_intent",
    "smtp_worker": "test_mail_census_D06.py::test_smtp_worker_preserves_domain_and_failure_intent",
    "smtp_probe": "test_mail_census_D06.py::test_smtp_probe_does_not_verify_failed_account",
    "sendgrid": "test_mail_census_D06.py::test_sendgrid_failure_crosses_real_worker",
    "stripe_native": "test_stripe_flow_census_D06.py::test_native_intent_failure_is_503_and_rolls_back",
    "stripe_checkout": "test_completion_payment_flow_D06.py::test_checkout_worker_preserves_unclaimed_debt_and_audit",
    "razorpay": "test_completion_payment_flow_D06.py::test_checkout_worker_preserves_unclaimed_debt_and_audit",
    "otp_sms": "test_completion_account_flow_D06.py::test_otp_worker_records_failed_send_without_person_or_audit_change",
    "kms": "test_completion_account_flow_D06.py::test_kms_owner_read_is_503_without_key_or_vault_writes",
    "github_profile": "test_completion_account_flow_D06.py::test_github_profile_refresh_keeps_last_known_count",
    "oidc": "test_identity_flow_census_D06.py::test_oidc_discovery_preserves_identity_and_logs_failure",
    "oidc_pinned": "test_identity_flow_census_D06.py::test_oidc_discovery_preserves_identity_and_logs_failure",
    "event_storage_completion": "test_completion_stage_flow_D06.py::test_stage_worker_keeps_retry_lease_and_never_attaches_on_storage_failure",
    "requests_completion": "test_completion_misc_flow_D06.py::test_apple_credential_exchange_preserves_existing_identity",
    "httpx_completion": "test_completion_misc_flow_D06.py::test_font_worker_retains_unavailable_state_without_artifact_or_audit",
    "artifact_storage_completion": "test_completion_resume_flow_D06.py::test_resume_worker_preserves_retry_and_saved_details",
    "qualification_completion": "test_completion_probe_flow_D06.py::test_qualification_failure_invalidates_only_selected_proof",
    "stripe_refund": "test_completion_money_flow_D06.py::test_refund_approval_keeps_unknown_outcome_reserved",
    "stripe_close": "test_completion_money_flow_D06.py::test_waiver_survives_unconfirmed_native_close_with_retained_handle",
    "stripe_poll": "test_completion_money_flow_D06.py::test_gateway_poll_keeps_unknown_checkout_and_ledger_unchanged",
    "evidence": "test_completion_storage_http_D06.py::test_storage_http_failure_keeps_all_domain_rows",
    "storage_client": "test_completion_storage_http_D06.py::test_storage_http_failure_keeps_all_domain_rows",
    "github_oauth": "test_completion_social_flow_D06.py::test_social_outage_refuses_identity_creation_and_records_failure",
    "social_jwks": "test_completion_social_flow_D06.py::test_social_outage_refuses_identity_creation_and_records_failure",
    "telegram": "test_completion_chat_flow_D06.py::test_chat_worker_retains_retry_and_domain",
    "chat_api": "test_completion_chat_flow_D06.py::test_chat_worker_retains_retry_and_domain",
    "wa_twilio": "test_completion_twilio_flow_D06.py::test_twilio_worker_holds_unknown_acceptance_without_domain_change",
    "wa_meta": "test_completion_meta_flow_D06.py::test_meta_worker_holds_unknown_acceptance_without_domain_change",
    "messaging": "test_completion_messaging_flow_D06.py::test_addressed_sms_worker_holds_timeout_without_domain_change",
    "pinned_completion": "test_completion_push_flow_D06.py::test_adapter_push_retains_command_and_retry_state",
    "urllib_completion": "test_completion_push_flow_D06.py::test_browser_alert_failure_preserves_inbox_and_subscription",
    "platform_stripe_completion": "test_completion_platform_stripe_D06.py::test_platform_stripe_refuses_failed_exchange",
    "redis_live_completion": "test_completion_redis_D06.py::test_live_redis_failure_preserves_committed_category_and_audit",
    "backup_io_completion": "test_completion_backup_flow_D06.py::test_offsite_worker_preserves_source_and_retry_intent",
    "capability_io_completion": "test_completion_capability_io_D06.py::test_storage_sampler_preserves_known_usage_and_cursor",
    "domain_storage_completion": "test_completion_domain_storage_D06.py::test_bookings_cleanup_keeps_referenced_image_and_quota",
    "audit_storage_completion": "test_completion_audit_storage_D06.py::test_audit_scheduler_never_activates_unpublished_keys",
    "maintenance_storage_completion": "test_completion_maintenance_storage_D06.py::test_settled_cleanup_retains_retry_receipt_and_reports_failure",
    "certificate_storage_completion": "test_completion_certificate_storage_D06.py::test_certificate_render_failure_keeps_owner_and_immutable_pdf",
    "bucket_migration_completion": "test_completion_bucket_migration_D06.py::test_failed_migration_retains_binding_and_operator_pause",
}
FLOW_PROOFS.update(NEW_SITE_PROOFS)


def test_outbound_inventory_has_no_unreviewed_drift():
    current = {site.key: site.kind for site in inventory()}
    assert current == OBSERVED_SITES, {
        "added": sorted(current.keys() - OBSERVED_SITES.keys()),
        "removed": sorted(OBSERVED_SITES.keys() - current.keys()),
    }
    assert len(current) == len(inventory()), "Call-site IDs must be unique"


def test_every_exemption_is_specific_live_and_explained():
    sites = {site.key: site for site in inventory()}
    assert EXEMPTIONS.keys() <= sites.keys()
    for key, reason in EXEMPTIONS.items():
        assert len(reason.strip()) > 30 and "\n" not in reason
        # 1290 sweep: keep the refusal lookup exempt only at its exact identity; backend/apps/tenant_migration/locked_request.py:63
        if key in {"apps/tenant_migration/locked_request.py:_check_target_authority:view.get_object#1",
                   "apps/payments/admin.py:_release_closed_pages:model_admin.get_object#1"}:
            assert sites[key].kind == "internal_read"
        else:
            assert sites[key].kind == "local_sdk"
        assert runner_for(sites[key]) is None
    for (key, fault), reason in FAULT_EXEMPTIONS.items():
        assert key in sites and fault in FAULTS
        assert len(reason.strip()) > 30 and "\n" not in reason
        assert fault == "malformed"


def test_every_outbound_call_has_an_exercised_failure_adapter():
    missing = [f"{site.path}:{site.line} {site.owner} ({site.kind})" for site in inventory()
               if site.key not in EXEMPTIONS and runner_for(site) is None]
    assert missing == [], "D06 coverage gaps (not product xfails):\n" + "\n".join(missing)


def test_every_bound_client_has_a_flow_rollback_and_diagnostic_proof():
    families = {runner_for(site) for site in inventory() if runner_for(site)}
    assert sorted(families - FLOW_PROOFS.keys()) == [], (
        "Client-only tests do not prove caller transactions, audit/outbox consistency, or structured logs")


def _assert_proof(citation):
    filename, name = citation.split("::")
    tree = ast.parse((ROOT / filename).read_text(encoding="utf-8-sig"))
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    contracts = {node.name for node in tree.body if isinstance(node, ast.ClassDef)
                 and any(isinstance(base, ast.Name) and base.id == "AssertionError" for base in node.bases)}
    pending, visited, assertions = [name], set(), []
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        function = functions[current]
        assertions.extend(node for node in ast.walk(function) if isinstance(node, ast.Assert))
        assertions.extend(node for node in ast.walk(function) if isinstance(node, ast.Raise)
                          and isinstance(node.exc, ast.Call) and isinstance(node.exc.func, ast.Name)
                          and node.exc.func.id in contracts)
        pending.extend(node.func.id for node in ast.walk(function) if isinstance(node, ast.Call)
                       and isinstance(node.func, ast.Name) and node.func.id in functions)
    assert assertions, citation


def test_no_adapter_or_proof_is_dead_or_empty():
    bound = {runner_for(site) for site in inventory() if runner_for(site)}
    assert bound == set(PROOFS)
    for citation in [*PROOFS.values(), *FLOW_PROOFS.values()]:
        _assert_proof(citation)
    actual = {(site.path, site.owner, site.callee.rsplit(".", 1)[-1]) for site in inventory()}
    assert RUNNERS.keys() <= actual
    assert STORAGE_CASES.keys() <= {(site.path, site.owner) for site in inventory()}


def test_completion_bindings_are_exact_live_nonexempt_sites():
    sites = {site.key: site for site in inventory()}
    assert COMPLETION_BINDINGS.keys() <= sites.keys()
    assert COMPLETION_BINDINGS.keys().isdisjoint(EXEMPTIONS)
    assert set(COMPLETION_BINDINGS.values()) <= PROOFS.keys()
    for key, family in COMPLETION_BINDINGS.items():
        assert runner_for(sites[key]) == family
        assert sites[key].kind != "local_sdk"


@pytest.mark.parametrize("source,expected", [
    ("import requests as r\nr.post('https://provider.invalid')", ("http",)),
    ("from requests import get as fetch\nfetch('https://provider.invalid')", ("http",)),
    ("import httpx\nwith httpx.Client() as c:\n c.get('https://provider.invalid')", ("http",)),
    ("from urllib.request import urlopen as open_remote\nopen_remote('https://provider.invalid')", ("urllib",)),
    ("client.head_object(Bucket='private', Key='key')", ("storage",)),
    ("client.get_paginator('list_objects').paginate(Bucket='private')", ("storage", "local_sdk")),
    ("client.v1.refunds.create(params={})", ("stripe",)),
    ("refunds = client().v1.refunds\nrefunds.list(params={})", ("stripe",)),
    ("from django.core.mail import EmailMessage\nfrom django.core.mail.backends.console import EmailBackend\n"
     "EmailMessage(connection=EmailBackend(stream=stream)).send()", ()),
    ("message.send()", ("mail",)),
    ("self.get_object()", ()),
    ("(self.browser or client(public=True)).generate_presigned_post()", ("local_sdk",)),
    ("def go():\n create = build_client().v1.checkout.sessions.create\n create(params={})\n create(params={})",
     ("stripe", "stripe")),
    # A client that the call site does not name: a parameter, a factory result, partial.
    ("import httpx\ndef send(client):\n client.post('u')\n"
     "def go():\n with httpx.Client() as c:\n  send(c)", ("http",)),
    ("import httpx\nfrom contextlib import nullcontext\ndef make():\n return httpx.Client()\n"
     "def send(client=None):\n with (make() if client is None else nullcontext(client)) as client:\n"
     "  client.post('u')", ("http",)),
    ("import requests\nfrom functools import partial\ndef go():\n"
     " request = partial(requests.request, 'POST', 'u', timeout=1)", ("http",)),
    ("import stripe\ndef api():\n return stripe.StripeClient('k').v1\n"
     "def go():\n api().refunds.list()", ("stripe",)),
    ("def go(rows):\n requests = {row: 1 for row in rows}\n requests.get(1)", ()),
    ("import requests\ndef send(method):\n method('u', timeout=1)\n"
     "def go():\n send(requests.post)\n send(requests.get)", ("http", "http")),
])
def test_detector_recognizes_aliases_sessions_sdk_and_local_lookup(source, expected):
    assert tuple(site.kind for site in scan_source("fixture.py", source)) == expected


# 1290 sweep: keep other object reads subject to outbound review; backend/apps/tenant_migration/locked_request.py:63
def test_only_the_reviewed_locked_lookup_is_an_internal_read():
    source = """\
def _check_target_authority(view):
    view.get_object()
    view.get_object()

def other(view):
    view.get_object()
"""
    path = "apps/tenant_migration/locked_request.py"
    assert tuple(site.kind for site in scan_source(path, source)) == ("internal_read", "storage", "storage")
    assert tuple(site.kind for site in scan_source("fixture.py", source)) == ("storage", "storage", "storage")


def test_conditional_client_id_is_independent_of_ast_dump_python_version():
    source = "(self.browser or client(public=True)).generate_presigned_post()"
    assert scan_source("fixture.py", source)[0].callee == (
        "bool_or(self.browser,client()).generate_presigned_post")
