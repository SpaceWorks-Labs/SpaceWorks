"""GAP-MEMBER3 (decisions 1150, 1169): the second-run (idempotence) cells of the makerspaces operator commands.

Each command is run twice against the same data: the second run changes no row and raises no error (or, for the
uninstall refusal, raises the same typed CommandError), so the "rerun_idempotent" state is a real assertion.
"""
from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace, PublicHandle
from apps.makerspaces.module_install import apply_profile
from apps.makerspaces.module_profiles import MINIMAL

pytestmark = pytest.mark.django_db


def _space(slug):
    space = Makerspace.objects.create(name=slug, slug=slug)
    apply_profile(space, MINIMAL)
    return space


def _run(name, *args, **kwargs):
    out = StringIO()
    call_command(name, *args, stdout=out, **kwargs)
    return out.getvalue()


def test_install_module_twice_changes_nothing_the_second_time():
    space = _space("gmem3-cmd-install")
    _run("install_module", "event_reimbursements", makerspace=space.slug)
    space.refresh_from_db()
    first = sorted(space.enabled_modules)
    audits = AuditLog.objects.count()
    _run("install_module", "event_reimbursements", makerspace=space.slug)
    space.refresh_from_db()
    assert sorted(space.enabled_modules) == first
    assert AuditLog.objects.count() == audits


def test_uninstall_module_twice_leaves_it_removed_and_adds_no_second_change():
    space = _space("gmem3-cmd-uninstall")
    _run("install_module", "event_reimbursements", makerspace=space.slug)
    _run("uninstall_module", "event_reimbursements", makerspace=space.slug)
    space.refresh_from_db()
    removed = sorted(space.enabled_modules)
    assert "event_reimbursements" not in removed
    _run("uninstall_module", "event_reimbursements", makerspace=space.slug)
    space.refresh_from_db()
    assert sorted(space.enabled_modules) == removed


def test_a_core_module_uninstall_is_refused_identically_on_every_run():
    space = _space("gmem3-cmd-core")
    for _ in range(2):
        with pytest.raises(CommandError, match="core module"):
            _run("uninstall_module", "scanner", makerspace=space.slug)
    space.refresh_from_db()
    assert "scanner" in space.enabled_modules


def test_list_modules_and_suggest_tombstones_are_read_only_and_repeatable():
    space = _space("gmem3-cmd-readonly")
    before_audits = AuditLog.objects.count()
    for name in ("list_modules", "suggest_tombstones"):
        kwargs = {"makerspace": space.slug} if name == "list_modules" else {}
        first, second = _run(name, **kwargs), _run(name, **kwargs)
        assert first == second, name
    assert AuditLog.objects.count() == before_audits


def test_claim_default_handles_twice_claims_nothing_new_the_second_time():
    from tests.parity_0120.profile_2.conftest import make_person

    make_person("gmem3_cmd_handle")
    _run("claim_default_handles")
    count = PublicHandle.objects.count()
    second = _run("claim_default_handles")
    assert PublicHandle.objects.count() == count
    assert "Handles claimed: 0;" in second


def test_reconcile_selfhost_domains_twice_is_stable():
    ms = Makerspace.objects.create(name="gmem3-cmd-domain", slug="gmem3-cmd-domain")
    Makerspace.objects.filter(pk=ms.pk).update(
        frontend_domain="gmem3.example.com", frontend_domain_status=Makerspace.DomainStatus.PENDING)
    _run("reconcile_selfhost_domains")
    ms.refresh_from_db()
    status = ms.frontend_domain_status
    _run("reconcile_selfhost_domains")
    ms.refresh_from_db()
    assert ms.frontend_domain_status == status == Makerspace.DomainStatus.VERIFIED
