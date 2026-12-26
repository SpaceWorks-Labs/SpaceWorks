from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.concealed_fields import ConcealedPrimaryKeyRelatedField
from apps.accounts.rbac import Action
from apps.inventory import public_image_storage
from apps.core.input_bounds import MaxItemsValidator
from apps.machines import unit_access, usage_totals
from apps.makerspaces.colleague_names import staff_name
from apps.machines.public_detail_validation import validate_public_fields
from apps.machines.models import (
    Machine,
    MachineDocument,
    MachineErrorLog,
    MachineOperator,
    MachineType,
    MachineUsageEntry,
)
from apps.machines.printer_capabilities import validate_machine_payload
from apps.machines.service_errors import MachineRetired
from apps.warranty.models import Warranty
from apps.warranty.status import STATUS_UNKNOWN, warranty_status
from apps.machines.serializers_machine_types import MachineTypeSerializer
from apps.machines.service_queue_eta_serializers import MachineQueueSummarySerializer


class MachineOperatorSerializer(serializers.ModelSerializer):
    user = serializers.IntegerField(source='user_id', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    assigned_by_username = serializers.SerializerMethodField()

    class Meta:
        model = MachineOperator
        fields = ['id', 'user', 'username', 'access_level', 'assigned_by_username', 'assigned_at']
        read_only_fields = fields

    def get_assigned_by_username(self, row) -> str | None:
        return staff_name(self.context, row.machine.makerspace_id, (Action.MANAGE_MACHINES,), row.assigned_by,
                          getattr(row.assigned_by, 'username', '')) or None


class MachineUsageEntrySerializer(serializers.ModelSerializer):
    logged_by_username = serializers.CharField(
        source='logged_by.username',
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = MachineUsageEntry
        fields = [
            'id',
            'hours',
            'member',
            'started_at',
            'source',
            'note',
            'logged_by_username',
            'created_at',
        ]
        read_only_fields = fields


class MachineDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = MachineDocument
        fields = [
            'id',
            'doc_type',
            'original_filename',
            'content_type',
            'size_bytes',
            'created_at',
        ]
        read_only_fields = fields


class MachineErrorLogSerializer(serializers.ModelSerializer):
    logged_by_username = serializers.CharField(
        source='logged_by.username',
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = MachineErrorLog
        fields = [
            'id',
            'severity',
            'message',
            'logged_by_username',
            'created_at',
        ]
        read_only_fields = fields


class MachineSerializer(serializers.ModelSerializer):
    machine_type = MachineTypeSerializer(read_only=True)
    # A missing id answers the same 404 as a foreign one (decision 733/1085), not a field-keyed 400.
    machine_type_id = ConcealedPrimaryKeyRelatedField(
        queryset=MachineType.objects.none(),  # scoped per request in __init__ (fail closed)
        source='machine_type',
        write_only=True,
    )
    usage_hours = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()
    warranty_status = serializers.SerializerMethodField()
    can_operate = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()
    can_delegate = serializers.SerializerMethodField()
    can_retire = serializers.SerializerMethodField()
    can_unretire = serializers.SerializerMethodField()
    # Retained through Phase 0A because the current frontend still reads it.
    can_manage = serializers.SerializerMethodField()
    access_whole_space_only = serializers.SerializerMethodField()
    service_queue_summary = serializers.SerializerMethodField()

    class Meta:
        model = Machine
        fields = [
            'id',
            'makerspace',
            'machine_type',
            'machine_type_id',
            'name',
            'location',
            'notes',
            'status',
            'firmware_version',
            'camera_feed_url',
            'status_since',
            'public_fields',
            'type_payload',
            'image_url',
            'warranty_status',
            'is_public',
            'is_active',
            'open_to_all_members',
            'usage_hours',
            'can_operate',
            'can_edit',
            'can_delegate',
            'can_retire',
            'can_unretire',
            'can_manage',
            'access_whole_space_only',
            'service_queue_summary',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'makerspace',
            'status_since',
            'status',
            'is_public',
            'is_active',
            'open_to_all_members',
            'created_at',
            'updated_at',
        ]
        extra_kwargs = {
            'notes': {'max_length': 10000},
            'public_fields': {'validators': [MaxItemsValidator(2), validate_public_fields]},
            'type_payload': {'validators': [MaxItemsValidator(200)]},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The view hands in the types selectable in the addressed makerspace; without it, the machine's own
        # makerspace (an update); with neither nothing is selectable. Missing and foreign ids both answer 404.
        queryset = self.context.get("machine_types")
        if queryset is None:
            view = self.context.get("view")
            space_id = (getattr(self.context.get("makerspace"), "pk", None) or self.context.get("makerspace_id")
                        or getattr(view, "kwargs", {}).get("makerspace_id")
                        or getattr(self.instance, "makerspace_id", None))
            queryset = MachineType.objects.none() if space_id is None else MachineType.objects.filter(
                Q(makerspace_id=space_id) | Q(makerspace__isnull=True))
        self.fields["machine_type_id"].queryset = queryset

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Decision 2283: the camera address may carry a password, so no personal or app token receives it.
        if getattr(self.context.get("request"), "person_credential", False):
            data.pop("camera_feed_url", None)
        return data

    def get_usage_hours(self, obj) -> Decimal:
        if hasattr(obj, 'usage_total'):
            return obj.usage_total
        return usage_totals.machine_usage_total(obj)

    def validate(self, attrs):
        # The type cannot change after creation, so an update must be validated
        # against the persisted type rather than a discarded request value.
        machine_type = self.instance.machine_type if self.instance is not None else attrs.get("machine_type")
        supplied = "type_payload" in self.initial_data
        if self.instance is None and not supplied:
            # Preserve the existing machine-create API while giving a newly
            # created printer an explicit, honest model placeholder.
            type_payload = {"model": "Unspecified"}
            attrs["type_payload"] = type_payload
        else:
            type_payload = attrs.get("type_payload", getattr(self.instance, "type_payload", {}))
        if self.instance is not None and not supplied and not type_payload:
            return attrs
        validate_machine_payload(machine_type, type_payload)
        return attrs

    def get_image_url(self, obj) -> str | None:
        return public_image_storage.public_url(obj.image_key) or None

    @transaction.atomic
    def update(self, instance, validated_data):
        machine = Machine.objects.select_for_update(no_key=True).get(
            pk=instance.pk, makerspace_id=instance.makerspace_id,
        )
        if not machine.is_active:
            raise MachineRetired()
        validated_data.pop("machine_type", None)
        if validated_data:
            for field, value in validated_data.items():
                setattr(machine, field, value)
            machine.save(update_fields=[*validated_data, "updated_at"])
        return machine

    def get_warranty_status(self, obj) -> str:
        from apps.makerspaces.capability_eligibility import configuration_feature_enabled
        # The machines parent's own warranty switch (#97): off shows nothing about warranties.
        if not configuration_feature_enabled(obj.makerspace, "machines.warranty"):
            return STATUS_UNKNOWN
        try:
            warranty = obj.warranty
        except Warranty.DoesNotExist:
            return STATUS_UNKNOWN
        from apps.makerspaces.local_time import to_local
        return warranty_status(warranty, to_local(obj.makerspace, timezone.now()).date())  # the space's own day

    def _capabilities(self, obj):
        from apps.machines import access

        # A list view bulk-computes capabilities once (O(1) queries) and passes them
        # via context; fall back to a per-object computation for the detail view.
        cap_map = self.context.get('machine_capabilities')
        if cap_map is not None and obj.pk in cap_map:
            return cap_map[obj.pk]
        cache = getattr(self, '_capability_cache', {})
        if obj.pk in cache:
            return cache[obj.pk]
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        capabilities = (
            access.machine_capabilities(user, obj)
            if user is not None
            else {key: False for key in access._CAPABILITY_KEYS}
        )
        cache[obj.pk] = capabilities
        self._capability_cache = cache
        return capabilities

    def get_can_operate(self, obj) -> bool:
        return self._capabilities(obj)['can_operate']

    def get_can_edit(self, obj) -> bool:
        return self._capabilities(obj)['can_edit']

    def get_can_delegate(self, obj) -> bool:
        return self._capabilities(obj)['can_delegate']

    def get_can_retire(self, obj) -> bool:
        return self._capabilities(obj)['can_retire']

    def get_can_unretire(self, obj) -> bool:
        return self._capabilities(obj)['can_unretire']

    def get_can_manage(self, obj) -> bool:
        return self._capabilities(obj)['can_edit']

    def get_access_whole_space_only(self, obj) -> bool:
        """Open access and the required test of this machine are closed to the caller, whose role covers one unit."""
        user = getattr(self.context.get('request'), 'user', None)
        if not hasattr(self, '_unit_people'):  # once per page
            self._unit_people = unit_access.people_to_show(user, obj.makerspace_id) if user is not None else None
        return unit_access.of_other_units(self._unit_people, obj)

    @extend_schema_field(MachineQueueSummarySerializer(allow_null=True))
    def get_service_queue_summary(self, obj):
        # Context-only and permission-filtered by the view; absent means not authorized.
        return (self.context.get('service_queue_summaries') or {}).get(obj.pk)
