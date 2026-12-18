"""D14 guards preserve revocation and the existing whole-tenant purge in both DB modes."""
from datetime import timedelta

import pytest
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.inventory.availability_shop import restock
from apps.makerspaces import minors
from apps.makerspaces.lifecycle import purge
from apps.makerspaces.models import GuardianConsent, GuardianConsentTerms, Makerspace, MinorProfile
from apps.operations.models import InventoryAdjustment, StocktakeLedgerEntry, StocktakeLine, StocktakeSession
from apps.shop.models import ShopProduct, ShopStockMovement, ShopVariant
from tests.makerspaces.test_minors_consent import _record, _setup, _sign
from tests.r2_superadmin_local.helpers import superadmin
from tests.return_helpers import make_product, make_space, make_user

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_stocktake,
              pytest.mark.area_inventory, pytest.mark.area_shop]
LEDGERS = (InventoryAdjustment, StocktakeLedgerEntry, GuardianConsent, ShopStockMovement)


def _world(slug):
    space = make_space(slug)
    actor = make_user(slug + "-person")
    profile = MinorProfile.objects.create(makerspace=space, user=actor, declared_under_age=True)
    terms = GuardianConsentTerms.objects.create(makerspace=space, body="Guardian terms", version="v1")
    now = timezone.now()
    GuardianConsent.objects.create(
        makerspace=space, profile=profile, terms=terms, terms_version="v1", method="staff_recorded",
        signed_name="Guardian", recorded_by=actor, signed_at=now, valid_until=now + timedelta(days=30),
    )
    product = make_product(space)
    session = StocktakeSession.objects.create(makerspace=space, started_by=actor)
    line = StocktakeLine.objects.create(stocktake=session, product=product)
    InventoryAdjustment.objects.create(makerspace=space, stocktake=session, product=product,
                                       delta_available=1, reason="Count", created_by=actor)
    StocktakeLedgerEntry.objects.create(makerspace=space, stocktake=session, line=line, product=product,
                                        bucket="available", delta=1, reason="Count", created_by=actor)
    shop_product = ShopProduct.objects.create(makerspace=space, name="Supply", slug="supply")
    variant = ShopVariant.objects.create(makerspace=space, product=shop_product, name="Standard", price=0)
    restock(variant, 2, actor=actor, reason="Received")
    return space


def _rows(space_id):
    return {model._meta.label: list(model.objects.filter(makerspace_id=space_id).order_by("pk").values())
            for model in LEDGERS}


@pytest.mark.parametrize("managed", [True, False], ids=["managed-guc", "self-host-replica"])
def test_existing_tenant_purge_removes_all_four_immutable_ledgers_and_keeps_the_other_tenant(settings, managed):
    settings.MANAGED_POSTGRES = managed
    doomed, kept = _world("defects-f-doomed"), _world("defects-f-kept")
    doomed_id = doomed.pk
    kept_before = _rows(kept.pk)
    assert all(len(rows) == 1 for rows in kept_before.values())
    root = superadmin("defects-f-purge-root")
    doomed.archived_at = timezone.now()
    doomed.save(update_fields=["archived_at"])
    before = AuditLog.objects.filter(makerspace__isnull=True).count()
    purge(doomed, root)
    assert not Makerspace.objects.filter(pk=doomed_id).exists()
    assert _rows(doomed_id) == {model._meta.label: [] for model in LEDGERS}
    assert _rows(kept.pk) == kept_before
    actions = list(AuditLog.objects.filter(makerspace__isnull=True).order_by("pk")
                   .values_list("action", flat=True)[before:])
    assert actions == ["makerspace.purge_started", "makerspace.purged"]


def test_purge_delete_scope_never_authorizes_rewriting_the_four_ledgers():
    space = _world("defects-f-update")
    before = _rows(space.pk)
    for model in LEDGERS:
        pk = model.objects.get(makerspace=space).pk
        field = "terms_version" if model is GuardianConsent else "reason"
        table = connection.ops.quote_name(model._meta.db_table)
        with pytest.raises(DatabaseError) as failure, transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SET LOCAL app.allow_immutable_delete = 'on'")
            cursor.execute(f"UPDATE {table} SET {field} = %s WHERE id = %s", ["rewritten", pk])
        assert failure.value.__cause__.pgcode == "P0001"
    assert _rows(space.pk) == before


def test_consent_revocation_is_one_way_audited_once_and_leaves_the_signature_frozen():
    space, staff, child = _setup("defects-f-revocation")
    consent = _sign(_record(space, staff, child), staff)
    before = GuardianConsent.objects.filter(pk=consent.pk).values().get()
    audits = AuditLog.objects.count()
    revoked = minors.revoke_consent(staff, consent)
    after = GuardianConsent.objects.filter(pk=consent.pk).values().get()
    assert after["revoked_at"] is not None
    assert after["revoked_by_id"] == staff.pk
    assert {key: value for key, value in after.items() if key not in {"revoked_at", "revoked_by_id"}} == {
        key: value for key, value in before.items() if key not in {"revoked_at", "revoked_by_id"}}
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [
        "membership.guardian_consent_revoked"]
    audits = AuditLog.objects.count()
    minors.revoke_consent(staff, revoked)
    assert AuditLog.objects.count() == audits
    with pytest.raises(DatabaseError) as failure, transaction.atomic():
        GuardianConsent.objects.filter(pk=consent.pk).update(revoked_at=None, revoked_by=None)
    assert failure.value.__cause__.pgcode == "P0001"
    assert GuardianConsent.objects.filter(pk=consent.pk).values().get() == after


@pytest.mark.parametrize("forged_fence", [False, True])
def test_raw_signature_rewrite_is_refused_even_with_an_unmatched_maintenance_operation(forged_fence):
    space, staff, child = _setup("defects-f-signature")
    consent = _sign(_record(space, staff, child), staff)
    before = GuardianConsent.objects.filter(pk=consent.pk).values().get()
    with pytest.raises(DatabaseError) as failure, transaction.atomic(), connection.cursor() as cursor:
        if forged_fence:
            cursor.execute("SET LOCAL app.pii_fence_operation = '00000000-0000-0000-0000-000000000001'")
        cursor.execute("UPDATE makerspaces_guardianconsent SET signed_name = %s WHERE id = %s", ["Forged", consent.pk])
    assert failure.value.__cause__.pgcode == "P0001"
    assert GuardianConsent.objects.filter(pk=consent.pk).values().get() == before
