from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.tenant_migration.models_protocol import DisclosureClosureApproval, MigrationPairing
from tests.r2_superadmin_local.helpers import api, space, superadmin
from tests.tenant_migration.protocol_helpers import import_job, target_pairing

pytestmark = pytest.mark.django_db


def test_disclosure_list_limits_after_ordering_within_the_requested_space():
    actor = superadmin("ordered-approvals")
    source = space("ordered-approvals")
    other = space("other-approvals")
    start = timezone.now()
    approvals = DisclosureClosureApproval.objects.bulk_create([
        DisclosureClosureApproval(makerspace=source, approved_by=actor, closure_digest="a" * 64)
        for _ in range(21)
    ])
    for offset, approval in enumerate(approvals):
        approval.approved_at = start + timedelta(seconds=min(offset, 19))
    DisclosureClosureApproval.objects.bulk_update(approvals, ("approved_at",))
    foreign = DisclosureClosureApproval.objects.create(
        makerspace=other, approved_by=actor, closure_digest="a" * 64,
    )
    DisclosureClosureApproval.objects.filter(pk=foreign.pk).update(approved_at=start + timedelta(days=1))
    expected = sorted(approvals, key=lambda row: (row.approved_at, row.pk), reverse=True)[:20]

    response = api(actor).get(reverse("tenant-migration-disclosure-approvals", args=(source.pk,)))

    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [str(row.pk) for row in expected]


def test_pairing_list_limits_after_ordering_newest_first():
    actor = superadmin("ordered-pairings")
    start = timezone.now()
    pairings = MigrationPairing.objects.bulk_create([
        MigrationPairing(
            migration_id=uuid4(), source_tenant_id="41", archive_digest="a" * 64,
            source_deployment_id="source", source_public_key="c" * 44, source_fingerprint="c" * 64,
            target_deployment_id="target", target_public_key="d" * 44, target_fingerprint="d" * 64,
            approved_by=actor,
        )
        for _ in range(21)
    ])
    for offset, pairing in enumerate(pairings):
        pairing.approved_at = start + timedelta(seconds=min(offset, 19))
    MigrationPairing.objects.bulk_update(pairings, ("approved_at",))
    expected = sorted(pairings, key=lambda row: (row.approved_at, row.pk), reverse=True)[:20]

    response = api(actor).get(reverse("tenant-migration-pairings"))

    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [str(row.pk) for row in expected]


@pytest.mark.parametrize("route", [
    "tenant-migration-target-activate",
    "tenant-migration-target-abort",
    "tenant-migration-source-recover",
])
def test_unknown_pairing_returns_the_framework_404(route):
    actor = superadmin("unknown-migration-pairing")
    if route == "tenant-migration-source-recover":
        owner_id = space("unknown-migration-pairing").pk
    else:
        pairing, _, _ = target_pairing(actor)
        owner_id = import_job(pairing).pk
    data = {"receipt": {"payload": {}, "signer_fingerprint": "source", "signature": "signature"}}

    response = api(actor).post(reverse(route, args=(owner_id, uuid4())), data, format="json")

    assert response.status_code == 404
    assert response.json() == {"code": "not_found", "detail": str(NotFound.default_detail)}
