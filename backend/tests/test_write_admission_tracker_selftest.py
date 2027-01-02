"""Exercise the observer through real PostgreSQL DML in a DRF dispatch."""

import pytest
from django.db import connection, transaction
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from apps.bookings.models import BookableSpace, BookingResourcePage, BookingResourcePageAsset
from apps.boxes.models import Box
from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.makerspaces.models import Makerspace
from tests.return_helpers import make_space
from tests.write_admission_tracker import WriteAdmissionTracker

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.allow_unadmitted_write(reason="Deliberately exercise violations using a local observer."),
]


class _CommandView(APIView):
    authentication_classes = permission_classes = throttle_classes = ()

    def post(self, request, command):
        with transaction.atomic():
            command()
        return Response(status=204)


def _dispatch(command):
    response = _CommandView.as_view()(APIRequestFactory().post("/"), command=command)
    assert (response.status_code, response.data) == (204, None)


def _finding(space, operation, model=Box):
    return {"database": "default", "operation": operation, "table": model._meta.db_table,
            "tenant": space.pk, "error": "missing_write_admission", "site": []}


@pytest.fixture
def observed_space():
    space = make_space("write-admission-test")
    with WriteAdmissionTracker().observe(enforce=False) as tracker:
        yield space, tracker


def test_missing_write_admission_reports_without_blocking_the_write(observed_space):
    space, tracker = observed_space
    _dispatch(lambda: Box.objects.create(makerspace=space, label="unadmitted"))
    assert Box.objects.get(makerspace=space).label == "unadmitted"
    assert tracker.findings == [_finding(space, "INSERT")]


def test_enforcement_rejects_findings_independent_of_report_flags():
    space = make_space("write-admission-enforce")
    with pytest.raises(AssertionError) as failure, WriteAdmissionTracker().observe(enforce=True):
        _dispatch(lambda: Box.objects.create(makerspace=space, label="unadmitted"))
    assert failure.value.args == ([_finding(space, "INSERT")],)


@pytest.mark.parametrize("role", ["write", "pii_write", "lock_only"])
def test_canonical_roles_distinguish_admission_from_locking(observed_space, role):
    space, tracker = observed_space

    def command():
        lock_makerspaces((space.pk,), role=role)
        Box.objects.create(makerspace=space, label=role)

    _dispatch(command)
    assert tracker.findings == ([] if role == "write" else [_finding(space, "INSERT")])


@pytest.mark.parametrize("admitted", [False, True])
def test_data_modifying_cte_is_checked_even_with_zero_outer_rows(observed_space, admitted):
    space, tracker = observed_space
    box = Box.objects.create(makerspace=space, label="before")

    def command():
        if admitted:
            lock_makerspace(space.pk, role="write", no_key=True)
        with connection.cursor() as cursor:
            cursor.execute("WITH modified AS (UPDATE boxes_box SET label = %s WHERE id = %s) "
                           "SELECT 1 WHERE FALSE", ["after", box.pk])
            assert cursor.rowcount == 0

    _dispatch(command)
    box.refresh_from_db()
    assert box.label == "after"
    assert tracker.findings == ([] if admitted else [_finding(space, "UPDATE")])


def test_fixture_writes_outside_request_or_task_are_exempt(observed_space):
    space, tracker = observed_space
    box = Box.objects.create(makerspace=space, label="seed")
    Box.objects.filter(pk=box.pk).update(label="setup")
    assert tracker.findings == []


def test_rollback_to_savepoint_discards_its_admission(observed_space):
    space, tracker = observed_space

    def command():
        with pytest.raises(ValueError, match="abort"), transaction.atomic():
            lock_makerspace(space.pk, role="write", no_key=True)
            raise ValueError("abort")
        Box.objects.create(makerspace=space, label="after savepoint rollback")

    _dispatch(command)
    assert tracker.findings == [_finding(space, "INSERT")]


def test_update_checks_both_owners_and_application_transactions_start_fresh(observed_space):
    space, tracker = observed_space
    other = make_space("write-admission-other")
    box = Box.objects.create(makerspace=space, label="move")

    def transfer():
        lock_makerspace(space.pk, role="write", no_key=True)
        assert Box.objects.filter(pk=box.pk).update(makerspace=other) == 1

    _dispatch(transfer)
    _dispatch(lambda: Box.objects.filter(pk=box.pk).delete())
    _dispatch(lambda: Box.objects.create(makerspace=space, label="new transaction"))
    assert tracker.findings == [
        _finding(other, "UPDATE"), _finding(other, "DELETE"), _finding(space, "INSERT"),
    ]


def test_bulk_insert_resolves_indirect_tenants_and_checks_each_role(observed_space):
    space, tracker = observed_space
    other = make_space("write-admission-indirect")
    pages = [BookingResourcePage.objects.create(space=BookableSpace.objects.create(makerspace=owner, name="room"))
             for owner in (space, other)]

    def command():
        lock_makerspaces((space.pk, other.pk), role={space.pk: "write", other.pk: "lock_only"})
        BookingResourcePageAsset.objects.bulk_create([
            BookingResourcePageAsset(page=page, object_key=f"asset-{page.pk}", size_bytes=1) for page in pages
        ])

    _dispatch(command)
    assert tracker.findings == [_finding(other, "INSERT", BookingResourcePageAsset)]


def test_conflict_ignoring_insert_checks_the_attempted_owners(observed_space):
    space, tracker = observed_space
    Box.objects.create(makerspace=space, label="existing")

    def command():
        lock_makerspaces((space.pk,), role="write")
        Box.objects.bulk_create([
            Box(makerspace=space, label="existing"), Box(makerspace=space, label="new"),
        ], ignore_conflicts=True)

    _dispatch(command)
    _dispatch(lambda: Box.objects.bulk_create([Box(makerspace=space, label="unadmitted")], ignore_conflicts=True))
    assert tracker.findings == [_finding(space, "INSERT")]


def test_new_tenant_bootstrap_does_not_admit_an_existing_tenant(observed_space):
    space, tracker = observed_space

    def command():
        new = Makerspace.objects.create(name="New tenant", slug="new-tenant-bootstrap")
        Box.objects.create(makerspace=new, label="bootstrap")
        Box.objects.create(makerspace=space, label="unadmitted")

    _dispatch(command)
    assert tracker.findings == [_finding(space, "INSERT")]


def test_purge_setting_alone_does_not_admit_a_write(observed_space):
    space, tracker = observed_space
    box = Box.objects.create(makerspace=space, label="ordinary-write")

    def command():
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('app.tenant_purge_makerspace_id', %s, true)", [str(space.pk)])
        Box.objects.filter(pk=box.pk).update(label="unadmitted")

    _dispatch(command)
    assert tracker.findings == [_finding(space, "UPDATE")]


def test_captured_request_callback_still_runs_under_the_tracker(
    observed_space, django_capture_on_commit_callbacks,
):
    space, tracker = observed_space

    def command():
        lock_makerspace(space.pk, role="write", no_key=True)
        transaction.on_commit(lambda: Box.objects.create(makerspace=space, label="after commit"))

    with django_capture_on_commit_callbacks(execute=True):
        _dispatch(command)
    assert tracker.findings == [_finding(space, "INSERT")]


@pytest.mark.parametrize("held", [False, True])
def test_a_table_that_reaches_its_space_through_a_parent_is_watched(observed_space, held):
    from django.utils import timezone

    from apps.card_designs.models import CardPhotoBatch, CardPhotoBatchItem

    space, tracker = observed_space
    batch = CardPhotoBatch.objects.create(makerspace=space, kind="member_card", expires_at=timezone.now())
    item = CardPhotoBatchItem.objects.create(batch=batch, position=0, filename="a.png", file_key="tmp/a")

    def command():
        if held:
            lock_makerspaces((space.pk,), role="write")
        CardPhotoBatchItem.objects.create(batch=batch, position=1, filename="b.png")
        CardPhotoBatchItem.objects.filter(pk=item.pk).update(file_key="")
        item.delete()

    _dispatch(command)
    assert tracker.findings == ([] if held else [
        _finding(space, operation, CardPhotoBatchItem) for operation in ("INSERT", "UPDATE", "DELETE")])
