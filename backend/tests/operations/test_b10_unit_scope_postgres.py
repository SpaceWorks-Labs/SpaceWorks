"""backend-B10 (decision 2204): reports and the Requests hub show a unit-limited lead only their unit (PostgreSQL)."""
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.makerspaces.models import InvitationRequest, MembershipErasureRequest
from apps.operations import reports
from apps.operations.report_registry import REPORT_DEFINITIONS
from apps.operations.report_unit_scope import NARROWED_KINDS
from apps.payments.models import Payment
from tests.admin_api.test_member_scope_b15 import World
from tests.operations.test_anonymous_requester_isolation import _issued_request, _product
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)

FAR_AMOUNT = "7777.77"


def _open_everything(space):
    """Every module and feature a report asks for, so no narrowed report is skipped as switched off."""
    modules, features = set(space.enabled_modules or []), set(space.enabled_features or [])
    for definition in REPORT_DEFINITIONS:
        modules.update(name.split("|")[0] for name in definition.required_modules)
        if definition.required_feature:
            features.add(definition.required_feature)
            modules.add(definition.required_feature.split(".")[0])
    space.enabled_modules, space.enabled_features = sorted(modules), sorted(features)
    space.save(update_fields=["enabled_modules", "enabled_features"])


def _world(slug):
    world = World(slug)
    _open_everything(world.space)
    product = _product(world.space)
    for membership, amount in ((world.near, "1111.11"), (world.far, FAR_AMOUNT)):
        _issued_request(world.space, product, membership.user)
        Payment.objects.create(
            makerspace=world.space, member=membership.user, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
            subject_id=membership.pk, amount=Decimal(amount), currency="inr", status=Payment.Status.PENDING,
            created_by=world.boss)
    return world


def _text(world, definition, actor):
    grain = definition.grains[0] if definition.grains else "day"
    return str(reports.report_rows(definition.key, world.space.pk, actor=actor, grain=grain))


def test_every_narrowed_report_leaves_the_other_unit_out():
    world = _world("b10-walk")
    markers = (world.far.user.username, world.far.user.email, FAR_AMOUNT)
    seen_by_boss = set()
    for definition in REPORT_DEFINITIONS:
        # Subject reports need an event or booking space; their rows are narrowed by the same helpers.
        if definition.scope_kind not in NARROWED_KINDS or definition.subject_kind or not definition.exportable:
            continue
        narrowed = _text(world, definition, world.lead)
        assert not any(marker in narrowed for marker in markers), definition.key
        if any(marker in _text(world, definition, world.boss) for marker in markers):
            seen_by_boss.add(definition.key)
    assert {"active-loans", "top-borrowers", "payments-ledger", "roster-export"} <= seen_by_boss


def test_the_ledger_page_and_its_export_hold_only_the_leads_borrowers():
    world = _world("b10-ledger")
    for name, kwargs in (("ledger", {}), ("ledger-export", {})):
        url = reverse(name, kwargs={"makerspace_id": world.space.pk, **kwargs})
        for actor, sees_far in ((world.lead, False), (world.boss, True)):
            response = authenticated_client(actor).get(url)
            assert response.status_code == 200
            body = b"".join(response.streaming_content) if response.streaming else response.content
            assert world.near.user.username.encode() in body
            assert (world.far.user.username.encode() in body) is sees_far, (name, actor.username)


def test_a_report_that_cannot_be_narrowed_is_refused():
    world = _world("b10-refused")
    with pytest.raises(PermissionDenied) as refused:
        reports.report_rows("staff-roster-export", world.space.pk, actor=world.lead)
    assert refused.value.detail["code"] == "unit_scope_forbids"
    assert reports.report_rows("staff-roster-export", world.space.pk, actor=world.boss)


def test_the_requests_hub_shows_what_the_owning_pages_show():
    world = World("b10-hub")
    for membership in (world.near, world.far):
        MembershipErasureRequest.objects.create(makerspace=world.space, membership=membership, status="requested")
    InvitationRequest.objects.create(makerspace=world.space, name="Lead Person", email="lead@b10.test",
                                     status="pending")
    url = reverse("operations-requests-hub", kwargs={"makerspace_id": world.space.pk})

    narrowed = authenticated_client(world.lead).get(url).json()
    everything = authenticated_client(world.boss).get(url).json()

    def of(body, kind):
        return [row for row in body["results"] if row["type"] == kind]

    assert len(of(narrowed, "erasure_request")) == 1 and len(of(everything, "erasure_request")) == 2
    assert of(narrowed, "invitation_request") == [] and len(of(everything, "invitation_request")) == 1


def test_a_machine_job_still_running_from_before_the_window_is_on_the_schedule():
    from datetime import timedelta

    from apps.machines.models import MachineServiceRequest, MachineType, ServiceQueue
    from apps.operations.schedule import _machine_jobs

    world = World("b10-sched")
    now = timezone.now()
    kind = MachineType.objects.create(makerspace=world.space, slug="b10-sched-kind", name="Printer")
    queue = ServiceQueue.objects.create(makerspace=world.space, machine_type=kind, name="Prints")
    job = MachineServiceRequest.objects.create(
        makerspace=world.space, requester=world.boss, title="Long print", status="in_progress", queue=queue,
        started_at=now - timedelta(days=1))
    rows = _machine_jobs(world.boss, world.space, now - timedelta(hours=1), now + timedelta(hours=1))
    assert [row["id"] for row in rows] == [job.pk]


def test_a_revoked_code_is_not_added_to_a_print_batch():
    from django.core.exceptions import ValidationError as DjangoValidationError
    from rest_framework.exceptions import ValidationError

    from apps.boxes.models import QrCode
    from apps.operations import services_qr_assets
    from apps.operations.models import QrPrintBatch

    world = World("b10-qr")
    product = _product(world.space)
    code = QrCode.objects.create(makerspace=world.space, target_type="product", target_id=product.pk,
                                 payload="b10-revoked", status="revoked", revoked_at=timezone.now())
    batch = QrPrintBatch.objects.create(makerspace=world.space, title="B10", created_by=world.boss)
    with pytest.raises((ValidationError, DjangoValidationError)):
        services_qr_assets.add_qr_to_batch(batch, code)
    assert not batch.items.exists()
