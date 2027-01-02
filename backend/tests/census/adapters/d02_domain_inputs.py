"""Writer-specific aggregate facts, still checked by the complete route serializer."""
from datetime import timedelta


def values_for(operation, serializer, world, bindings):
    """Default facts, overlaid by the longest-prefix family ``VALUES`` entry (see d02_family_hooks)."""
    facts = _default_values(operation, serializer, world, bindings)
    from tests.census.adapters.d02_family_hooks import values_override
    fields = getattr(serializer, "fields", {})
    facts.update({key: value for key, value in values_override(operation, serializer, world, bindings).items()
                  if key in fields})
    return facts


def _default_values(operation, serializer, world, bindings):
    from apps.events.staged_forms.serializers import (
        StageResponseCommand, CancelStageAssignmentCommand, StageConfigurationCommand,
        StageDraftCommand, StageActivationCommand, ShortlistCommand,
    )
    fields = getattr(serializer, "fields", {})
    facts = {}
    if operation.bare_name == "events-programme-admin-sponsors-list" and operation.method == "POST":
        # Sponsor creation compares against zero. The event's version is unrelated.
        facts.update(expected_version=0, label="D02 event sponsor", track_ids=[])
    if operation.bare_name == "events-programme-admin-sponsors-detail" and operation.method == "PATCH":
        facts.update(expected_version=world.objects["sponsor"].version, label="D02 updated sponsor", track_ids=[])
    if operation.view_key == "apps.shop.views_staff_pos.ShopPosSaleView":
        # services_pos.py:35-37 requires a drawer for cash. This sale uses UPI.
        facts.update(lines=[{"variant_id": world.objects["shop_variant"].pk, "quantity": 1}],
                     method="upi", reference="D02 POS reference")
    if operation.view_key == "apps.events.views_ticketing_orders.MemberEventOrderCreateView":
        # The shared actor already has a registration and can buy seats for others (orders_attendees.py:40-49).
        facts.update(tickets=[{"ticket_type_id": world.objects["d02_order_ticket"].pk, "quantity": 1}],
                     buyer_attends=False)
    from apps.events.contributions.serializers import RoleInputSerializer, ShiftApplySerializer
    if isinstance(serializer, RoleInputSerializer):
        role = world.objects.get("role")
        facts.update(form={}, answers={}, event_date_revision=world.objects["event"].event_date_revision,
                     expected_version=role.version if role is not None else 0)
    if isinstance(serializer, ShiftApplySerializer):
        facts["role_assignment_id"] = world.objects["role"].pk
    from apps.events.contributions.serializers_management import ShiftWriteSerializer
    if isinstance(serializer, ShiftWriteSerializer):
        event = world.objects["event"]
        facts.update(starts_at=event.starts_at.isoformat(), ends_at=event.ends_at.isoformat(),
                     signup_deadline=(event.starts_at - timedelta(minutes=1)).isoformat())
    if operation.view_key.startswith("apps.events.mentoring."):
        from apps.events.mentoring.serializers import (
            HelpCreateSerializer, AssignmentInputSerializer, LeaseInputSerializer, RoundWriteSerializer, RoundSubmitSerializer,
        )
        from apps.events.mentoring.serializers_configuration import (
            MentorProfileWriteSerializer, RenewHelpSerializer, HelpTypeWriteSerializer,
        )
        if isinstance(serializer, HelpCreateSerializer):
            facts.update(expected_version=0, team_id=world.objects["team"].pk,
                         type_key=world.objects["help_type"].key, summary="D02 new help request")
        if isinstance(serializer, AssignmentInputSerializer):
            facts.update(expected_version=world.objects["event"].version,
                         team_ids=[world.objects["team"].pk], mode="round_robin")
        if isinstance(serializer, MentorProfileWriteSerializer):
            facts["expected_version"] = world.objects["profile"].version
        if isinstance(serializer, RenewHelpSerializer):
            row = world.objects["help"]
            facts.update(expected_version=row.version, claim_uuid=str(row.claim_uuid), claim_generation=row.claim_generation)
        if isinstance(serializer, LeaseInputSerializer):
            lease = world.objects["lease"]
            facts.update(expected_version=lease.version, lease_uuid=str(lease.lease_uuid), generation=lease.generation)
        if isinstance(serializer, RoundSubmitSerializer):
            facts.update(answers={}, notes={}, ratings={})
        if isinstance(serializer, HelpTypeWriteSerializer):
            facts.update(expected_version=world.objects["help_type"].version if "type_id" in bindings else 0,
                         key="d02-replay-type", label="D02 replay help")
        if isinstance(serializer, RoundWriteSerializer):
            event = world.objects["event"]
            facts.update(expected_version=world.objects["round"].version if "round_id" in bindings else 0,
                         index=2 if "round_id" not in bindings else world.objects["round"].index,
                         key="d02-replay-round", label="D02 replay visits", opens_at=event.starts_at.isoformat(),
                         closes_at=event.ends_at.isoformat())
        if "mentor_assignment_id" in fields:
            facts["mentor_assignment_id"] = world.objects["role"].pk
        if "team_id" in fields:
            facts["team_id"] = world.objects["team"].pk
    if operation.view_key.startswith("apps.events.judging."):
        from tests.census.adapters.d02_judging_inputs import values_for as judging_values
        facts.update(judging_values(operation, serializer, world, bindings))
    if operation.view_key.startswith("apps.events.hackathons."):
        from tests.census.adapters.d02_admission_world import values_for as admission_values
        facts.update(admission_values(operation, serializer, world, bindings))
        from tests.census.adapters.d02_team_world import values_for as team_values
        facts.update(team_values(operation, serializer, world, bindings))
    if isinstance(serializer, StageResponseCommand):
        row, response = world.objects["stage_assignment"], world.objects["response"]
        schema = row.pinned_form_revision.schema
        facts.update(expected_version=response.version, expected_assignment_version=row.version,
            form={key: schema[key] for key in ("schema_version", "form_id", "revision")},
            answers={"answer": "D02 response"}, event_date_revision=world.objects["event"].event_date_revision)
    if isinstance(serializer, CancelStageAssignmentCommand):
        row, response, definition = (world.objects[key] for key in ("stage_assignment", "response", "stage_form"))
        facts.update(expected_version=row.version, expected_response_version=response.version,
            expected_stage_form_version=definition.version, confirmed=True, reason_code="recovery",
            reason="D02 reviewed recovery")
        if "due_at" in fields:
            facts["due_at"] = (row.effective_due_at + timedelta(days=1)).isoformat()
        if "replacement_form_revision_id" in fields:
            facts["replacement_form_revision_id"] = definition.current_revision_id
    if isinstance(serializer, StageConfigurationCommand):
        facts.update(settings={"title": "D02 revised form"}, expected_version=(
            world.objects["stage_form"].version if "stage_form_id" in bindings else 0))
        if "stage_form_id" not in bindings:
            facts["settings"].update(slug="d02-new", stage="application", due_after_seconds=86400,
                                     lock_on_next_stage=False, reminder_offsets=[])
    if isinstance(serializer, (StageDraftCommand, StageActivationCommand)):
        row = world.objects["stage_form"]
        facts["expected_version"] = row.version
        if isinstance(serializer, StageActivationCommand):
            facts.update(preview=True, confirmed=False, participant_ids=[world.actor.pk],
                         due_at=(world.objects["stage_assignment"].effective_due_at + timedelta(days=1)).isoformat())
    if isinstance(serializer, ShortlistCommand):
        facts.update(expected_version=world.objects["event"].version, participant_ids=[world.actor.pk],
                     published=True, reason_code="reviewed")
    from tests.census.adapters.d02_broadcast_inputs import broadcast_values
    facts.update(broadcast_values(operation, serializer, world))
    # Only actual declared fields are facts. No hidden extra is sent to DRF.
    return {key: value for key, value in facts.items() if key in fields}
