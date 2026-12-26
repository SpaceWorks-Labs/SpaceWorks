import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.evidence import storage
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.makerspaces import lost_found_views, member_card_storage, member_dashboard_service, member_unit_assign
from apps.makerspaces import member_usage_service
from apps.makerspaces.admin_security import _error_message
from apps.makerspaces import membership_answer_audit, membership_auto_approval, membership_consent, membership_join_fields
from apps.makerspaces import membership_freeze_services, membership_join_hold, membership_join_order
from apps.makerspaces.join_contract import JoinOrder
from apps.makerspaces.models import MakerspaceMembership, MembershipErasureRequest, MembershipPlan, MembershipRequest
from apps.makerspaces.models_lost_found import LostFoundItem
from apps.makerspaces.models_member_units import StaffUnitScope
from apps.makerspaces.models_membership_freeze import MembershipFreeze
from apps.makerspaces.membership_plan_services import create_term
from tests.accounts.ua1_helpers import merged_shell, person
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.card_designs.flow_cd_world import pair
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_member_card_photo_lifecycle import photo_card
from tests.parity_0120.o_b1.helpers import community_member, tree, units_space
from tests.return_helpers import authenticated_client


@pytest.mark.parametrize("condition", [{"type": []}, {"type": "age_range", "min": 2.5},
                                       {"type": "age_range", "min": float("inf")}])
def test_malformed_auto_approval_conditions_are_validation_errors(condition):
    with pytest.raises(ValidationError) as refusal:
        membership_auto_approval.clean_conditions(None, [condition])
    assert (refusal.value.status_code, refusal.value.get_codes()) == (400, {"auto_approval_conditions": "invalid"})


def test_invalid_saved_direct_rule_fails_closed(monkeypatch):
    monkeypatch.setattr(membership_auto_approval, "enabled", lambda *_: True)
    row = SimpleNamespace(makerspace=None, form_completed_at=timezone.now())
    policy = SimpleNamespace(auto_approval_conditions=[None, {"type": []}])
    rules = membership_join_order._conditions_for(row, policy, JoinOrder.DIRECT, membership_join_order.STAGE_APPROVE)
    assert membership_auto_approval.evaluate(row, policy, rules) == (False, ["form_complete"], ["invalid", "invalid"])


@pytest.mark.parametrize("purpose", [{"key": 123, "label": "Newsletter"}, {"key": "letter", "label": None}])
def test_consent_requires_text_keys_and_labels(purpose):
    with pytest.raises(ValidationError) as refusal:
        membership_consent.validate_purposes([purpose])
    assert (refusal.value.status_code, refusal.value.get_codes()) == (400, {"consent_purposes": "invalid"})


def test_malformed_answers_do_not_block_auditing_valid_fields():
    previous = json.dumps({"answers": 1, "join_fields": {"state_code": "29"}})
    assert membership_answer_audit.changed_keys(previous, None) == ["join_fields.state_code"]


def test_platform_security_form_renders_field_errors():
    refusal = ValidationError({"reason": ["Enter a longer reason."]})
    assert (refusal.status_code, refusal.get_codes()) == (400, {"reason": ["invalid"]})
    assert _error_message(refusal) == "Enter a longer reason."


def test_resume_date_checks_use_the_supplied_local_instant():
    now = timezone.now()
    space = SimpleNamespace(timezone="UTC")
    with pytest.raises(ValidationError) as refusal:
        membership_freeze_services._resume_instant(space, now, now)
    assert (refusal.value.status_code, refusal.value.get_codes()) == (400, {"resume_on": "invalid"})


@pytest.mark.django_db
def test_lost_item_claim_rechecks_membership_at_write_boundary(monkeypatch):
    space, _ = units_space("line-spaces-lost")
    features_on(space, "lost_found")
    member = community_member(space, "line-spaces-lost-member")
    item = LostFoundItem.objects.create(makerspace=space, description="Glove", found_on=timezone.localdate())
    MakerspaceMembership.objects.filter(pk=member.pk).update(status="revoked")
    monkeypatch.setattr(lost_found_views, "_member_space", lambda *_: space)
    response = authenticated_client(member.user).post(
        reverse("member-lost-found-claim", args=[space.pk, item.pk]), {"note": "My glove"}, format="json")
    assert pair(response) == (404, "not_found")
    item.refresh_from_db()
    assert item.claim_requested_by_id is None


@pytest.mark.django_db
def test_merged_loan_history_includes_only_the_selected_space():
    space, _ = units_space("line-spaces-borrowing")
    other, _ = units_space("line-spaces-borrowing-foreign")
    member = community_member(space, "line-spaces-borrower").user
    old_identity = merged_shell(person("line-spaces-borrower-shell"), member)
    now = timezone.now()
    owned = HardwareRequest.objects.create(makerspace=space, requester=old_identity, requester_username="Previous",
                                           status="returned", issued_at=now)
    HardwareRequest.objects.create(makerspace=other, requester=old_identity, requester_username="Previous",
                                   status="returned", issued_at=now)
    PublicToolLoan.objects.create(makerspace=space, request=owned, requester=old_identity, target_type="product",
                                  target_id=1, target_label="Soldering iron", status="returned", returned_at=now)

    assert [row["id"] for row in member_dashboard_service.request_history(space.pk, member)] == [owned.pk]
    assert [row["label"] for row in member_dashboard_service.loan_history(space.pk, member)] == ["Soldering iron"]
    usage = member_usage_service.loans(space, member)
    assert (usage["count"], usage["returned_count"], usage["currently_out"]) == (1, 1, 0)


@pytest.mark.django_db
def test_staff_pause_list_counts_only_in_scope_members():
    space, manager = units_space("line-spaces-pause-units")
    features_on(space, "freeze")
    south, kochi, north = tree(manager, space)
    inside = community_member(space, "line-spaces-pause-inside")
    outside = community_member(space, "line-spaces-pause-outside")
    member_unit_assign.assign_member_unit(manager, inside, kochi.pk)
    member_unit_assign.assign_member_unit(manager, outside, north.pk)
    plan = MembershipPlan.objects.create(makerspace=space, name="Monthly", interval="monthly")
    now = timezone.now()
    for membership in (inside, outside):
        term = create_term(manager, membership, plan, starts_at=now - timedelta(days=1))
        MembershipFreeze.objects.create(makerspace=space, membership=membership, term=term,
                                        starts_at=now, resume_at=now + timedelta(days=1))
    StaffUnitScope.objects.create(makerspace=space, unit=south, membership=MakerspaceMembership.staff_tracks.get(
        makerspace=space, user=manager))
    client = authenticated_client(manager)
    url = reverse("admin-membership-pauses", args=[space.pk])
    result = client.get(url)
    assert pair(result) == (200, None)
    assert result.data["count"] == 1
    assert [row["membership"] for row in result.data["results"]] == [inside.pk]
    result = client.get(url, {"membership": outside.pk})
    assert pair(result) == (200, None)
    assert result.data["count"] == 0
    detail = client.delete(reverse("admin-membership-pause", args=[space.pk, outside.pk]))
    assert pair(detail) == (404, "not_found")
    with pytest.raises(Http404):
        membership_freeze_services._authorise(manager, outside, own_feature="membership.freeze")


@pytest.mark.django_db
def test_bulk_reject_preserves_an_already_activated_membership():
    space, manager = units_space("line-spaces-bulk-terminal")
    features_on(space, "admission_tools")
    holder = community_member(space, "line-spaces-bulk-active")
    row = MembershipRequest.objects.create(makerspace=space, user=holder.user, state="active", admission_managed=True)
    client = authenticated_client(manager)
    force_recent_authenticate(client, manager)
    response = client.post(reverse("admin-membership-join-requests-bulk-decide", args=[space.pk]),
                           {"request_ids": [row.pk], "decision": "reject", "reason": "Reviewed"}, format="json")
    assert pair(response) == (200, None)
    assert response.data == [{"id": row.pk, "ok": False, "code": "membership_request_terminal",
                              "detail": "This application is no longer open."}]
    holder.refresh_from_db()
    row.refresh_from_db()
    assert (holder.status, row.state) == ("active", "active")


@pytest.mark.django_db
@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_staff_cannot_decide_erasure_outside_their_unit(decision):
    space, actor = units_space("line-spaces-erasure-units")
    features_on(space, "erasure")
    south, _, north = tree(actor, space)
    holder = community_member(space, "line-spaces-erasure-outside")
    member_unit_assign.assign_member_unit(actor, holder, north.pk)
    row = MembershipErasureRequest.objects.create(makerspace=space, membership=holder)
    StaffUnitScope.objects.create(makerspace=space, unit=south, membership=MakerspaceMembership.staff_tracks.get(
        makerspace=space, user=actor))
    response = authenticated_client(actor).post(reverse(f"admin-membership-erasure-{decision}", args=[row.pk]),
                                                {"note": "Reviewed"}, format="json")
    assert pair(response) == (404, "not_found")
    row.refresh_from_db()
    assert row.status == "requested"


def test_join_photo_rejects_a_staged_file_beyond_card_limit(monkeypatch):
    space = SimpleNamespace(pk=1)
    monkeypatch.setattr(storage, "object_size", lambda _: member_card_storage.photo_max_bytes() + 1)
    with pytest.raises(ValidationError) as refusal:
        photo = {"object_key": "member-cards/1/upload", "content_type": "image/jpeg", "consent": True}
        membership_join_fields._photo(space, photo, membership_join_fields.photo_size(1, {"photo": photo}))
    assert (refusal.value.status_code, refusal.value.get_codes()) == (400, ["invalid"])


@pytest.mark.django_db
def test_form_reminder_skips_a_deadline_moved_after_discovery(monkeypatch):
    space, _ = units_space("line-spaces-reminder")
    member = community_member(space, "line-spaces-reminder-member")
    now = timezone.now()
    row = MembershipRequest.objects.create(
        makerspace=space, user=member.user, state="accepted_awaiting_form", admission_managed=True,
        form_due_at=now + timedelta(hours=20),
    )
    lock = membership_join_hold._locked
    reached = []

    def after_deadline_edit(request_id, makerspace_id):
        reached.append(request_id)
        MembershipRequest.objects.filter(pk=request_id).update(form_due_at=now + timedelta(days=3))
        return lock(request_id, makerspace_id)

    monkeypatch.setattr(membership_join_hold, "_locked", after_deadline_edit)
    assert membership_join_hold.sweep_join_order(now=now).get("reminded", 0) == 0
    assert reached == [row.pk]
    row.refresh_from_db()
    assert row.form_reminded_at is None


@pytest.mark.django_db
def test_join_photo_does_not_replace_a_photo_attached_since_card_read(photo_card, monkeypatch):
    _, stale_card = photo_card
    key = f"member-cards/{stale_card.makerspace_id}/join"
    row = MembershipRequest.objects.create(
        makerspace=stale_card.makerspace, user=stale_card.membership.user, state="active", admission_managed=True,
        application_answers=json.dumps({"answers": [], "join_fields": {"photo": {"object_key": key, "content_type": "image/jpeg"}}}),
    )
    type(stale_card).objects.filter(pk=stale_card.pk).update(
        photo_object_key="current-photo", photo_size_bytes=1, photo_content_type="image/png",
        photo_consent_at=timezone.now(), photo_consent_version="current")
    finalise = Mock()
    monkeypatch.setattr(member_card_storage, "finalize_photo", finalise)
    monkeypatch.setattr(storage, "delete_object", Mock(return_value=True))
    assert membership_join_fields.apply_join_photo(stale_card) is True
    finalise.assert_not_called()
    row.refresh_from_db()
    assert membership_join_fields.stored(row)["photo"]["applied"] is True
