from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from apps.accounts import rbac
from apps.card_designs.models import CardDesign, CardDesignApproval
from apps.event_reimbursements.models import GrantRequest, ReimbursementProgramme
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.machines.models import MachineServiceRequest, MachineType, ServiceQueue
from apps.makerspaces import member_card_templates
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit, StaffUnitScope
from apps.operations.reports_inventory import build_taken_items
from apps.operations.reports_membership_growth import build_membership_growth
from apps.operations.reports_retention import build_member_retention
from apps.operations.requests_hub.listing import build_hub
from apps.operations.requests_hub.sources_events import REIMBURSEMENT_REQUEST
from apps.operations.requests_hub.sources_people import CARD_DESIGN
from apps.operations.requests_hub.sources_work import JOB_COLLECTION, MACHINE_JOB
from tests.events.checkin_helpers import make_event, register
from tests.makerspaces.l4_helpers import features_on, member
from tests.return_helpers import make_issued_request, make_member, make_product, make_space, make_user


pytestmark = pytest.mark.django_db


def test_card_template_update_preserves_branding_written_after_the_initial_read():
    stale = make_space("lead04-branding")
    current = type(stale).objects.get(pk=stale.pk)
    updated_branding = {**current.branding_config, "legal_pages": {"privacy": "New privacy text"}}
    current.branding_config = updated_branding
    current.save(update_fields=["branding_config", "updated_at"])

    template = member_card_templates.save_template(stale, {"page": "letter"})

    current.refresh_from_db()
    assert template["page"] == "letter"
    assert current.branding_config == {**updated_branding, member_card_templates.BRANDING_KEY: template}


def test_taken_items_omits_products_that_were_never_issued():
    space = make_space("lead04-taken-items")
    manager = make_member("lead04-inventory-manager", space)
    taken = make_product(space, name="Issued Clamp")
    not_taken = make_product(space, name="Requested Clamp")
    make_issued_request(space, manager, [(taken, 2)])
    request = HardwareRequest.objects.create(makerspace=space, requester=manager)
    HardwareRequestItem.objects.create(request=request, product=not_taken, requested_quantity=1)

    assert build_taken_items(space.pk) == [["product", "issued_quantity"], ["Issued Clamp", 2]]


@pytest.mark.parametrize(("source", "status"), [(MACHINE_JOB, "pending"), (JOB_COLLECTION, "completed")])
def test_job_filters_follow_the_displayed_requester(source, status):
    space = make_space("lead04-hub-machine")
    manager = make_member("lead04-machine-manager", space)
    filer = make_user("lead04-machine-filer", display_name="Workshop Filer")
    member = make_user("lead04-machine-member")
    kind = MachineType.objects.create(makerspace=space, slug="lead04-laser", name="Laser cutter")
    queue = ServiceQueue.objects.create(makerspace=space, machine_type=kind, name="Laser queue")
    legacy = MachineServiceRequest.objects.create(makerspace=space, queue=queue, requester=filer, title="Job A", status=status)
    MachineServiceRequest.objects.create(makerspace=space, queue=queue, requester=filer, member=member, title="Job B",
                                         status=status)

    for filters in ({"requester": str(filer.pk)}, {"q": "Workshop Filer"}):
        result = build_hub(manager, space, [source], filters)
        assert result["errors"] == []
        assert result["count"] == 1
        assert [(row["id"], row["requester"]["id"]) for row in result["results"]] == [(str(legacy.pk), filer.pk)]


def test_reimbursement_created_filter_matches_the_displayed_submission_date():
    space = make_space("lead04-hub-reimbursement")
    manager = make_member("lead04-reimbursement-manager", space)
    applicant = make_user("lead04-reimbursement-applicant")
    event = make_event(space)
    submitted_at = datetime(2026, 11, 10, 12, tzinfo=timezone.utc)
    programme = ReimbursementProgramme.objects.create(
        event=event, currency="INR", claim_due_at=submitted_at + timedelta(days=10), approved_by=manager,
        initialization_operation_id=uuid4(), initialization_digest="a" * 64,
    )
    request = GrantRequest.objects.create(
        programme=programme, event=event, member=applicant, registration=register(event, applicant),
        request_phase="after_acceptance", mode="rail", currency="INR", state="requested", submitted_at=submitted_at,
    )
    GrantRequest.objects.filter(pk=request.pk).update(created_at=submitted_at - timedelta(days=4))

    result = build_hub(manager, space, [REIMBURSEMENT_REQUEST], {"created_after": "2026-11-10"})

    assert result["errors"] == []
    assert [(row["id"], row["created_at"]) for row in result["results"]] == [(str(request.pk), submitted_at)]


def test_card_design_created_filter_matches_the_displayed_approval_request_date():
    space = make_space("lead04-hub-card")
    space.enabled_modules = sorted({*space.enabled_modules, "membership", "member_accounts"})
    space.save(update_fields=["enabled_modules"])
    manager = make_member("lead04-card-manager", space)
    design = CardDesign.objects.create(
        makerspace=space, domain="member_cards", status="pending_approval", name="Print design", document={},
    )
    ask = CardDesignApproval.objects.create(design=design, revision=design.revision, requested_by=manager)
    requested_at = datetime(2026, 11, 10, 12, tzinfo=timezone.utc)
    CardDesignApproval.objects.filter(pk=ask.pk).update(created_at=requested_at)
    CardDesign.objects.filter(pk=design.pk).update(updated_at=requested_at + timedelta(days=4))

    result = build_hub(manager, space, [CARD_DESIGN], {"created_before": "2026-11-10"})

    assert result["errors"] == []
    assert [(row["id"], row["created_at"]) for row in result["results"]] == [(str(design.pk), requested_at)]


def test_opted_in_membership_history_keeps_scope_for_a_membership_only_manager(settings, monkeypatch):
    space = features_on(make_space("lead04-history"), "insights", "units", "unit_scoped_staff")
    space.enabled_modules = sorted({*space.enabled_modules, "membership", "member_accounts"})
    space.save(update_fields=["enabled_modules"])
    manager = make_member("lead04-history-manager", space)
    staff = MakerspaceMembership.staff_tracks.get(makerspace=space, user=manager)
    own = MemberUnit.objects.create(makerspace=space, name="Own", slug="own", code="OWN", path="/OWN/")
    other = MemberUnit.objects.create(makerspace=space, name="Other", slug="other", code="OTHER", path="/OTHER/")
    MembershipUnit.objects.create(makerspace=space, membership=member("history-own", space), unit=own)
    MembershipUnit.objects.create(makerspace=space, membership=member("history-other", space), unit=other)
    StaffUnitScope.objects.create(makerspace=space, membership=staff, unit=own)
    member("history-foreign", make_space("lead04-history-foreign"))
    actual_scope = rbac.scope_by_action

    def membership_only(actor, action, queryset, *args, **kwargs):
        if actor == manager and action == rbac.Action.VIEW_AUDIT:
            return queryset.none()
        return actual_scope(actor, action, queryset, *args, **kwargs)

    monkeypatch.setattr(rbac, "scope_by_action", membership_only)
    assert build_membership_growth(space.pk, actor=manager).records == []
    assert build_member_retention(space.pk, actor=manager, months=3).records == []

    settings.MEMBERSHIP_HISTORY_REPORTS_USE_MANAGE_MEMBERS = True

    growth = build_membership_growth(space.pk, actor=manager)
    retention = build_member_retention(space.pk, actor=manager, months=3)
    assert sum(row["new_members"] for row in growth.records) == 1
    assert [row["cohort_members"] for row in retention.records] == [1]
