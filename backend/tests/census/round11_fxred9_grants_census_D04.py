"""Historical grant cutovers preserve tenant and expiry boundaries."""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.scenarios_census_D04 import EDGE, key


def training_world(case):
    from apps.machines.models import MachineType

    world = mk_world(case)
    machine_type = MachineType.objects.create(makerspace=world.space, slug="d04-training", name=f"Training {case.name}")
    return world, world.term.membership, machine_type


def historical_grants(invoke, case, patch):
    from apps.machines.models_certifications import CertificationGrant, CertificationType

    world, membership, machine_type = training_world(case)
    end = case.bounds[1]
    kind = CertificationType.objects.create(makerspace=world.space, machine_type=machine_type, name="Training")
    common = dict(certification_type=kind, membership=membership)
    ending = CertificationGrant.objects.create(granted_at=end - timedelta(hours=1), expires_at=end, **common)
    starting = CertificationGrant.objects.create(granted_at=end, **common)
    CertificationGrant.objects.create(granted_at=end - timedelta(hours=1), revoked_at=end - EDGE, **common)
    for at, expected in ((end - EDGE, {ending.pk}), (end, {starting.pk}), (end + EDGE, {starting.pk})):
        actual = invoke(CertificationGrant.objects.filter(membership=membership), at)
        assert set(actual.values_list("pk", flat=True)) == expected


def repair_grant(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.machines.models_access_grants import MachineAccessGrant
    from apps.makerspaces.migration_support.early_release_access import CONVERSION_NOTE

    world, membership, machine_type = training_world(case)
    end = case.bounds[1]
    start = end - timedelta(days=7)
    row = MachineAccessGrant.objects.create(makerspace=world.space, member=membership.user, machine_type=machine_type,
                                            source="migration", note=CONVERSION_NOTE, granted_at=start, expires_at=end)
    for expires, result in ((end - EDGE, None), (end, None), (end + EDGE, "grant_expiries_corrected")):
        assert invoke(MachineAccessGrant.objects, AuditLog.objects, space_id=world.space.pk,
                      member_id=membership.user_id, type_id=machine_type.pk, corrected=(start, expires),
                      old=(start, end), scoped_index_repaired=False) == result
        row.refresh_from_db()
        assert row.expires_at == (expires if result else end)


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("makerspaces.migration_support.early_release_access", "_historical_grants", historical_grants),
        ("makerspaces.migration_support.early_release_access", "_repair_grant", repair_grant),
    )
}
DATABASE_CASES = set(CASES)
