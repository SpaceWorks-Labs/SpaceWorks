"""Real domain storage callers, including the three distinct cleanup branches."""
import pytest

from apps.audit.models import AuditLog
from apps.bookings.models import BookableSpace
from apps.makerspaces.models import Makerspace
from tests.census.adapters.d06_runtime import real_evidence_storage
from tests.census.adapters.serializer_factory_D06 import World
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_domain_storage_D06 import prepare
from tests.census.completion_faults_D06 import CompletionContractFailure, StorageFault, exact_error, invoke_failure
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events,
              pytest.mark.area_bookings, pytest.mark.area_machines, pytest.mark.area_inventory]


def parameters():
    for site in sites_for("domain_storage_completion"):
        for fault in FAULTS:
            marks = ()
            if fault == "malformed" and site.path.startswith("apps/events/"):
                marks = pytest.mark.xfail(strict=True, raises=CompletionContractFailure, reason=
                    "CENSUS-D06-28: domain image storage boundary omits ResponseParserError from its failure adapter")
            paths = ("existing", "invalid", "promoted") if site.owner == "_discard_staging" else ("existing",)
            for path in paths:
                suffix = f"-{path}" if site.owner == "_discard_staging" else ""
                yield pytest.param(site, fault, path, id=f"{site.key}-{fault}{suffix}", marks=marks)


@pytest.mark.parametrize("site,fault,cleanup_path", list(parameters()))
def test_domain_storage_failure_has_no_false_attachment(
        site, fault, cleanup_path, monkeypatch, settings, caplog, real_evidence_storage):
    world = World.seed()
    injected = StorageFault(site, fault)
    call, expected, value, check = prepare(site, injected, world, monkeypatch, settings, cleanup_path=cleanup_path)
    before_space = Makerspace.objects.filter(pk=world.space.pk).values().get()
    before_audits = list(AuditLog.objects.order_by("pk").values())
    before_rooms = list(BookableSpace.objects.order_by("pk").values())
    result, error = invoke_failure(call, injected)
    if expected is not None:
        exact_error(error, expected)
        assert result is None
    else:
        if error is not None:
            raise CompletionContractFailure(f"Cleanup leaked {type(error).__name__}")
        if value is None:
            assert result is None
        else:
            assert (result.status, result.size) == value
    check()
    if site.owner == "_discard_staging":
        logs = [row.error_code for row in caplog.records
                if row.name == "apps.inventory.public_image_storage" and row.msg == "public_image_delete_failed"]
        assert logs == ["storage_unavailable"]
    # Showcase intentionally records a durable presign/upload intent before PUT.
    if site.owner != "upload_evidence":
        assert Makerspace.objects.filter(pk=world.space.pk).values().get() == before_space
        assert list(AuditLog.objects.order_by("pk").values()) == before_audits
        assert list(BookableSpace.objects.order_by("pk").values()) == before_rooms
    assert all(body.closed for body in injected.bodies)


class DomainAvailabilityDiagnosticFailure(AssertionError):
    pass


def test_bookings_cleanup_keeps_referenced_image_and_quota(monkeypatch, settings, caplog, real_evidence_storage):
    world = World.seed()
    site = next(site for site in sites_for("domain_storage_completion")
                if site.owner == "cleanup_unattached_space_image" and site.ordinal == 2)
    injected = StorageFault(site, "timeout")
    call, expected, value, check = prepare(site, injected, world, monkeypatch, settings)
    before = {model._meta.label: list(model.objects.order_by("pk").values())
              for model in (BookableSpace, Makerspace, AuditLog)}
    result, error = invoke_failure(call, injected)
    assert (result, error) == (None, None)
    assert {model._meta.label: list(model.objects.order_by("pk").values())
            for model in (BookableSpace, Makerspace, AuditLog)} == before
    logs = [r for r in caplog.records if r.name == "apps.bookings.storage"
            and r.__dict__.get("error_code") == "storage_unavailable"]
    if len(logs) != 1:
        raise DomainAvailabilityDiagnosticFailure("Expected one sanitized booking storage failure diagnostic")
