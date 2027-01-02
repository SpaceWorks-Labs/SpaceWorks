"""FLOW-PLATFORM: role-family and foreign-id proofs for every platform write route (decisions 1094, 1123).

Two families, both table driven from route NAMES (so a renamed or moved route fails loudly):

* PLATFORM_ONLY -- superadmin-only writes. Every built-in staff role (even in its own space) and an anonymous
  caller are refused, and nothing is audited.
* SPACE_SCOPED  -- writes that carry a ``makerspace_id`` (or a member's own space). A Space Manager of space A
  asking about space B must receive exactly what an unknown space id receives, so existence never leaks.
"""
import uuid

import pytest
from django.urls import get_resolver, reverse
from django.urls.converters import IntConverter, UUIDConverter

from apps.audit.models import AuditLog
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account

from .helpers import api, member, space

pytestmark = pytest.mark.django_db
ZERO = uuid.UUID(int=0)

PLATFORM_ONLY = [
    ("admin-backup-archive-rehydrate", "post"), ("admin-backup-destination-probe", "post"),
    ("admin-backup-destination-push", "post"), ("admin-backup-destination-retire", "post"),
    ("admin-backup-destinations", "post"), ("admin-backup-destination", "patch"),
    ("admin-backup-download-url", "post"), ("admin-deployment-backups", "post"),
    ("admin-platform-backup-settings", "patch"), ("admin-platform-restore-drill-settings", "patch"),
    ("admin-platform-restore-drills", "post"), ("admin-restore-decision", "post"),
    ("admin-restore-operations", "post"), ("admin-space-restore-abort", "post"),
    ("admin-space-restore-confirm", "post"), ("backup-recovery-state", "post"),
    ("admin-platform-selfhost-move-approve", "post"), ("admin-platform-selfhost-move-discard", "post"),
    ("admin-platform-selfhost-move-download-url", "post"), ("admin-platform-selfhost-move-export", "post"),
    ("admin-platform-selfhost-move-reject", "post"),
    ("tenant-migration-import-archive-chunk", "patch"), ("tenant-migration-import-archive-complete", "post"),
    ("tenant-migration-import-decisions", "post"), ("tenant-migration-import-run", "post"),
    ("tenant-migration-import-upload-start", "post"), ("tenant-migration-imports", "post"),
    ("tenant-migration-pairings", "post"), ("tenant-migration-target-abort", "post"),
    ("tenant-migration-target-activate", "post"),
    ("admin-platform-space-archive-key", "post"), ("admin-platform-space-key-rotate", "post"),
    ("admin-platform-hosting-billing-settings", "patch"), ("admin-platform-hosting-invoice-payment", "post"),
    ("admin-platform-hosting-invoice-void", "post"), ("admin-platform-hosting-invoice-extra-refund", "post"),
    ("admin-platform-hosting-invoices", "post"),
    ("admin-platform-hosting-plans", "post"), ("admin-platform-hosting-plan", "patch"),
    ("admin-platform-hosting-switch", "put"), ("admin-platform-limit-defaults", "put"),
    ("admin-platform-request-limit", "put"), ("admin-platform-request-limit", "delete"),
    ("admin-platform-space-limits-bulk", "post"), ("admin-platform-space-plan-bulk", "post"),
    ("admin-space-hosting-type", "put"), ("admin-space-limits", "put"),
    ("admin-space-plan", "put"), ("admin-space-plan", "delete"),
    # admin_api platform queues and settings (decision 1150): superadmin-only
    ("admin-platform-api-key-request-approve", "post"), ("admin-platform-api-key-request-reject", "post"),
    ("admin-platform-archive-request-approve", "post"), ("admin-platform-archive-request-decline", "post"),
    ("admin-platform-subdomain-request-approve", "post"), ("admin-platform-subdomain-request-reject", "post"),
    ("admin-platform-email-settings", "patch"), ("admin-platform-payment-settings", "patch"),
    ("admin-platform-social-auth-settings", "patch"), ("admin-space-pack-profiles", "post"),
]

SPACE_SCOPED = [
    ("admin-audit-verifications", "post"), ("admin-makerspace-backups", "post"),
    ("admin-makerspace-restores", "post"), ("data-export-list-create", "post"),
    ("data-export-download-url", "post"), ("admin-makerspace-hosting-invitations", "post"),
    ("admin-makerspace-hosting-invitation-cancel", "post"), ("admin-makerspace-hosting-invoices", "patch"),
    ("admin-makerspace-hosting-invoice-checkout", "post"), ("admin-makerspace-selfhost-move-request", "post"),
    ("tenant-migration-disclosure-approvals", "post"), ("tenant-migration-disclosure-revoke", "post"),
    ("tenant-migration-exports", "post"), ("tenant-migration-export-download-url", "post"),
    ("tenant-migration-source-quiesce", "post"), ("tenant-migration-source-archive", "post"),
    ("tenant-migration-source-recover", "post"),
    ("tenant-migration-source-force-reopen", "post"), ("tenant-migration-source-pause", "post"),
    # admin_api space and financial routes (decision 1150)
    ("admin-makerspace-archive-requests", "post"), ("admin-makerspace-archive-request-withdraw", "post"),
    ("admin-makerspace-domain-settings", "patch"), ("admin-makerspace-payment-settings", "patch"),
    ("admin-makerspace-payment-connect-onboard", "post"), ("admin-makerspace-provision-subdomain", "post"),
    ("admin-makerspace-security-lock", "put"), ("admin-makerspace-security-lock", "delete"),
    ("admin-makerspace-security-settings", "patch"), ("admin-makerspace-subdomain-request", "post"),
    ("makerspace-verify-domain", "post"), ("admin-financial-year", "put"), ("admin-space-pack", "post"),
]

MEMBER_SCOPED = [("member-subject-export-list", "post"), ("member-subject-export-download", "post")]


# Routes that answer 404 to EVERY caller because their module (managed hosting plans and billing) is switched off in
# this fixture: `_Platform.initial` calls `require_plans_enabled()` before any permission check.
MODULE_HIDDEN = {
    "admin-platform-hosting-plans": "plans switch off: the module hides itself before auth",
    "admin-platform-hosting-plan": "plans switch off: the module hides itself before auth",
    "admin-space-plan": "plans switch off: the module hides itself before auth",
    "admin-platform-space-plan-bulk": "plans switch off: the module hides itself before auth",
    "admin-platform-hosting-invoices": "plans switch off: the module hides itself before auth",
    "admin-platform-hosting-invoice-payment": "plans switch off: the module hides itself before auth",
    "admin-platform-hosting-invoice-void": "plans switch off: the module hides itself before auth",
    "admin-platform-hosting-invoice-extra-refund": "plans switch off: the module hides itself before auth",
    "admin-platform-hosting-billing-settings": "plans switch off: the module hides itself before auth",
}


def _anonymous_status(name):
    """The exact auth refusal DRF gives this route: 401 when its first authenticator can challenge, else 403."""
    from django.urls import resolve
    from rest_framework.test import APIRequestFactory

    view = resolve(_url(name)).func.cls()
    request = view.initialize_request(APIRequestFactory().get("/"))
    return 401 if view.get_authenticate_header(request) else 403


def _audited():
    return AuditLog.objects.exclude(action="rls.capability_used").count()


def _url(name, space_id=1):
    """Reverse ``name`` with a dummy value for every captured parameter, chosen from its converter."""
    for possibility, _pattern, _defaults, converters in get_resolver().reverse_dict.getlist(name):
        for _template, params in possibility:
            kwargs = {}
            for param in params:
                kind = converters.get(param)
                if param == "makerspace_id":
                    kwargs[param] = space_id
                elif isinstance(kind, UUIDConverter):
                    kwargs[param] = ZERO
                elif isinstance(kind, IntConverter):
                    kwargs[param] = 1
                else:
                    kwargs[param] = "x"
            return reverse(name, kwargs=kwargs)
    raise AssertionError(f"route {name!r} does not exist")


def _send(client, verb, name, space_id=1):
    return getattr(client, verb)(_url(name, space_id), {}, format="json")


@pytest.mark.parametrize("slug", [role.slug for role in ROLE_CATALOG])
def test_no_built_in_role_reaches_a_platform_only_write(slug):
    lab = space(f"fp-{slug}".replace("_", "-"))
    client = api(staff_account(lab, f"fp-actor-{slug}", slug))
    before = _audited()
    for name, verb in PLATFORM_ONLY:
        expected = 404 if name in MODULE_HIDDEN else 403
        assert _send(client, verb, name, lab.pk).status_code == expected, (slug, name, verb)
    assert _audited() == before


def test_anonymous_is_refused_on_every_platform_only_write():
    before = _audited()
    for name, verb in PLATFORM_ONLY:
        expected = 404 if name in MODULE_HIDDEN else _anonymous_status(name)
        assert _send(api(), verb, name).status_code == expected, (name, verb)
    assert _audited() == before


def test_a_member_is_refused_on_every_platform_only_write():
    lab = space("fp-member")
    client = api(member(lab, "fp-plain-member"))
    for name, verb in PLATFORM_ONLY:
        expected = 404 if name in MODULE_HIDDEN else 403
        assert _send(client, verb, name, lab.pk).status_code == expected, (name, verb)


@pytest.mark.parametrize("name,verb", SPACE_SCOPED, ids=[n for n, _ in SPACE_SCOPED])
def test_a_foreign_space_id_answers_exactly_like_an_unknown_one(name, verb):
    mine, theirs = space("fp-mine"), space("fp-theirs")
    client = api(staff_account(mine, "fp-mine-manager", "space_manager"))
    before = _audited()
    foreign = _send(client, verb, name, theirs.pk)
    unknown = _send(client, verb, name, theirs.pk + 9999)
    assert foreign.status_code == 404, name  # no standing in that space (733/1204); foreign equals missing below
    assert (foreign.status_code, foreign.json()) == (unknown.status_code, unknown.json()), name
    assert _audited() == before


@pytest.mark.parametrize("name,verb", MEMBER_SCOPED, ids=[n for n, _ in MEMBER_SCOPED])
def test_a_member_of_one_space_gets_the_unknown_answer_for_another_space(name, verb):
    mine, theirs = space("fp-m-mine"), space("fp-m-theirs")
    client = api(member(mine, "fp-m-actor"))
    foreign = _send(client, verb, name, theirs.pk)
    unknown = _send(client, verb, name, theirs.pk + 9999)
    assert foreign.status_code == 404, name  # a member has no standing in another space (733/1204)
    assert (foreign.status_code, foreign.json()) == (unknown.status_code, unknown.json()), name
