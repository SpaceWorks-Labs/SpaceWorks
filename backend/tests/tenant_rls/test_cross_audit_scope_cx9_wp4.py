"""Auth scoping and the actual PostgreSQL write backstop are independent checks."""
import pytest
from django.db import DatabaseError, transaction

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.boxes.models import Box
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.tenant_rls.context import tenant_context
from tests.accounts.account_factories import make_staff

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy]


@pytest.mark.parametrize("role", [row.slug for row in ROLE_CATALOG if row.slug != "member"])
def test_staff_query_scope_and_bound_rls_both_exclude_foreign_box(probe, boxes, role):
    home, away = boxes
    actor = make_staff(home.makerspace, username="wp4-scope-" + role, role_slug=role, access_status="active")
    # Auth must still scope when the database connection is unbound.
    assert list(rbac.scope_by_makerspace(actor, Box.objects.all()).values_list("pk", flat=True)) == [home.pk]
    # RLS must still scope if a consumer forgets the Auth filter entirely.
    with tenant_context(home.makerspace_id):
        assert list(Box.objects.values_list("pk", flat=True)) == [home.pk]
        assert Box.objects.filter(pk=away.pk).update(label="Forbidden") == 0
    assert Box.objects.get(pk=away.pk).label == "B box"


def test_foreign_insert_refuses_with_exact_rls_sqlstate_and_no_row_or_audit(probe, boxes):
    home, away = boxes
    before, audits = list(Box.objects.order_by("pk").values()), AuditLog.objects.count()
    with tenant_context(home.makerspace_id):
        with pytest.raises(DatabaseError) as failure, transaction.atomic():
            Box.objects.create(makerspace_id=away.makerspace_id, label="Foreign injected row")
        error = failure.value.__cause__
        assert (getattr(error, "sqlstate", None) or getattr(error, "pgcode", None)) == "42501"
        assert list(Box.objects.values_list("pk", flat=True)) == [home.pk]
    assert list(Box.objects.order_by("pk").values()) == before
    assert AuditLog.objects.count() == audits
