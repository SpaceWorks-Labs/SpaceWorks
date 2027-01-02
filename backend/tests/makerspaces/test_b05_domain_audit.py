"""Reconciling a self-host custom domain leaves an audit entry (backend-B05 F5)."""
from io import StringIO

import pytest
from django.core.management import call_command
from django.test import override_settings

from apps.audit.models import AuditLog
from tests.makerspaces.test_membership_j1 import space

pytestmark = pytest.mark.django_db(transaction=True)


@override_settings(PLATFORM_DOMAIN_SUFFIX="")
def test_reconciling_a_custom_domain_is_audited_once():
    makerspace = space("b05-domain")
    type(makerspace).objects.filter(pk=makerspace.pk).update(
        frontend_domain="b05.example.test", frontend_domain_status=type(makerspace).DomainStatus.PENDING)
    call_command("reconcile_selfhost_domains", stdout=StringIO())
    call_command("reconcile_selfhost_domains", stdout=StringIO())
    assert AuditLog.objects.filter(makerspace=makerspace, action="makerspace.domain_reconciled").count() == 1
