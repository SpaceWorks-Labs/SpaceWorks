"""Facts missing from input field declarations; never permission/error oracles."""


def input_values(serializer, world):
    from apps.machines.serializers_actions import AssignOperatorSerializer
    from apps.machines.models import MachineOperator

    if isinstance(serializer, AssignOperatorSerializer):
        # The serializer declares access_level as arbitrary CharField; the
        # service accepts only MachineOperator.AccessLevel. A text sampler
        # validates but cannot produce a valid local operator command (r3).
        return {"user_id": world.actor.pk, "access_level": MachineOperator.AccessLevel.OPERATE}
    from rest_framework import serializers
    from apps.admin_api.api_client_serializers_clients import ApiClientSerializer
    from apps.apiclients.scope_registry import PUBLIC_READ
    from apps.evidence.serializers import EvidenceUrlRequestSerializer
    values = {}
    # These are wire grammars shared by the API-client, embedding and CORS
    # serializers. Every field and object validator still runs on this value.
    for name in ("allowed_origins", "origins", "cors_allowed_origins"):
        field = serializer.fields.get(name)
        if isinstance(field, serializers.ListField) and not field.read_only:
            values[name] = ["https://example.com"]
    if isinstance(serializer, ApiClientSerializer):
        values.update(scopes=[PUBLIC_READ], client_type="server")
    if isinstance(serializer, EvidenceUrlRequestSerializer):
        from django.conf import settings
        values.update(content_type=next(iter(sorted(settings.EVIDENCE_ALLOWED_MIME))), size=128)
    from apps.operations.serializers_report_schedules import ReportScheduleSerializer
    if isinstance(serializer, ReportScheduleSerializer):
        values.update(report_key="most-lent", recipient_roles=["inventory_manager"], format="csv", grain="day")
    from apps.presence.serializers import StaffPresenceStartSerializer, StaffPresenceEndSerializer
    if isinstance(serializer, (StaffPresenceStartSerializer, StaffPresenceEndSerializer)):
        from apps.makerspaces.models import MakerspaceMembership
        role = world.space.roles.get(slug="member")
        MakerspaceMembership.objects.get_or_create(makerspace=world.space, user=world.actor,
            defaults={"assigned_role": role, "role": role.legacy_role or "custom", "status": "active"})
        values["account_id"] = world.actor.pk
        if isinstance(serializer, StaffPresenceStartSerializer):
            values.update(duration_minutes=60, status="visiting")
    from apps.admin_api.serializers_space_packs import SpacePackSerializer
    if isinstance(serializer, SpacePackSerializer):
        from apps.makerspaces.space_pack_export import export_pack
        values.update(export_pack(world.actor, world.space))
    from apps.payments.serializers_ledger import LedgerEntryCreateSerializer
    if isinstance(serializer, LedgerEntryCreateSerializer):
        # validate() requires the category to belong to the chosen kind's allowed set.
        from apps.payments.models_ledger_entries import LedgerEntry
        values.update(kind=LedgerEntry.Kind.RECEIPT, category=LedgerEntry.RECEIPT_CATEGORIES[0])
    model = getattr(getattr(serializer, "Meta", None), "model", None)
    if model is not None and model._meta.label == "machines.MachineMaterial":
        values["colours"] = ["Natural"]
    from tests.census.adapters.d07_semantics_r8 import r8_values
    values.update(r8_values(serializer, world))
    password = serializer.fields.get("password")
    if isinstance(password, serializers.CharField) and password.required and not password.read_only:
        from uuid import uuid4
        values["password"] = "Census-42!" + uuid4().hex[:16]
    return values
