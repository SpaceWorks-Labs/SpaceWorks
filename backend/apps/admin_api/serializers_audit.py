"""Staff audit-list serializers: projected output and validated filters.

``AuditLogSerializer`` keeps every field the shipped list returned (``meta`` stays an
object for compatibility) but builds ``meta`` from the shared presentation projector, so
the raw stored metadata can no longer leave through this endpoint. The four added fields
are additive.
"""

from django.utils.translation import gettext
from datetime import timedelta

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.audit.areas import AREAS
from apps.audit.guarded_entries import EntrySession, hidden_actor
from apps.audit.imported import actor_not_carried
from apps.audit.member_scope import known_actors
from apps.audit.presentation import project

MAX_AUDIT_RANGE = timedelta(days=366)


class AuditTargetLinkSerializer(serializers.Serializer):
    label = serializers.CharField()
    path = serializers.CharField()


class AuditLogSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    actor = serializers.IntegerField(
        source="actor_id", allow_null=True, read_only=True,
        help_text="Null for the system, and for a colleague the reader may not know: `actor_display` then says "
                  "\"A colleague\" (decision 2375).")
    action = serializers.CharField(read_only=True)
    makerspace = serializers.IntegerField(
        source="makerspace_id", allow_null=True, read_only=True
    )
    target_type = serializers.CharField(read_only=True)
    target_id = serializers.CharField(read_only=True)
    meta = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)
    action_label = serializers.SerializerMethodField()
    actor_display = serializers.SerializerMethodField()
    meta_redacted = serializers.SerializerMethodField()
    actor_not_carried = serializers.SerializerMethodField(
        help_text="True when the entry came with a space move: a person acted, and their name was not carried over.")
    target_link = serializers.SerializerMethodField()
    browser_only = serializers.SerializerMethodField(
        help_text="True when only a full browser session reads what this entry is about: who did it, the target and the "
                  "details are then left out (decision 2474).")

    def get_browser_only(self, row) -> bool:
        if "_entry_session" not in self.context:
            self.context["_entry_session"] = EntrySession(self.context.get("request"))
        return self.context["_entry_session"].hides(row)

    def _projection(self, row):
        cache = self.context.setdefault("_audit_projections", {})
        if row.pk not in cache:
            cache[row.pk] = project(row)
        return cache[row.pk]

    @extend_schema_field(serializers.DictField())
    def get_meta(self, row):
        return self._projection(row).meta

    def get_action_label(self, row) -> str:
        return self._projection(row).action_label

    def get_actor_display(self, row) -> str | None:
        actor = row.actor
        if actor is None:
            return None
        if not self._names_actor(row):
            return gettext("A colleague")
        return actor.get_full_name() or actor.get_username()

    def get_actor_not_carried(self, row) -> bool:
        return actor_not_carried(row)

    def _names_actor(self, row):
        """A row of no space is the platform's own, which only the superadmin reads."""
        return row.makerspace_id is None or known_actors(self.context, row.makerspace_id).knows_staff(row.actor_id)

    def to_representation(self, row):
        data = super().to_representation(row)
        if data["browser_only"]:
            return {**data, **self.hidden_fields()}
        if not self._names_actor(row):
            data["actor"] = None
        return data

    def hidden_fields(self):
        """What stands in an entry that this session may not open."""
        return {"actor": None, "actor_display": hidden_actor(), "actor_not_carried": False, "target_id": "",
                "target_link": None, "meta": {}, "meta_redacted": True}

    def get_meta_redacted(self, row) -> bool:
        return self._projection(row).meta_redacted

    @extend_schema_field(AuditTargetLinkSerializer(allow_null=True))
    def get_target_link(self, row):
        return self._projection(row).target_link


class AuditLogFilterSerializer(serializers.Serializer):
    """The audit-list filters. ``start`` is inclusive, ``end`` exclusive."""

    makerspace = serializers.IntegerField(required=False, min_value=1)
    action = serializers.CharField(required=False, max_length=128)
    target_type = serializers.CharField(required=False, max_length=200)
    target_id = serializers.CharField(required=False, max_length=100)
    actor = serializers.IntegerField(required=False, min_value=1)
    start = serializers.DateTimeField(required=False)
    end = serializers.DateTimeField(required=False)

    def validate(self, attrs):
        start, end = attrs.get("start"), attrs.get("end")
        if start is not None and end is not None:
            if end <= start:
                raise serializers.ValidationError({"end": gettext("end must be after start.")})
            if end - start > MAX_AUDIT_RANGE:
                raise serializers.ValidationError(
                    {"end": gettext("The date range is limited to 366 days.")}
                )
        return attrs


class AuditLogListFilterSerializer(AuditLogFilterSerializer):
    """The list's filters plus ``area`` (#219e). Not inherited by verification requests."""

    area = serializers.ChoiceField(choices=AREAS, required=False)


class AuditLogNameFilterSerializer(AuditLogListFilterSerializer):
    """The audit list also takes a person's name (2263f); the activity feed finds people with its own search."""

    person = serializers.CharField(
        required=False, allow_blank=True, max_length=100,
        help_text="Words of a name or username: rows this person did and, where you manage members, rows about them.")


def apply_audit_filters(queryset, filters, known):
    """Apply already-validated filters; never pass a raw query string to the ORM.

    `known()` (`member_scope.known_actor_q`) joins the filter by actor, so an id tells no more than the rows do.
    """
    lookups = {
        "makerspace": "makerspace_id",
        "action": "action",
        "target_type": "target_type",
        "target_id": "target_id",
        "actor": "actor_id",
        "start": "created_at__gte",
        "end": "created_at__lt",
    }
    applied = {
        lookups[name]: value
        for name, value in filters.items()
        if name in lookups and value not in (None, "")
    }
    if "actor_id" in applied:
        queryset = queryset.filter(known())
    return queryset.filter(**applied) if applied else queryset
