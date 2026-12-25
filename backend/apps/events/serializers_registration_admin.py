from rest_framework import serializers
from apps.core.input_bounds import MaxItemsValidator
from apps.events.models import EventRegistration
from apps.admin_api.serializers_payment_summary import PaymentSummaryMixin
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from apps.operations.cancellation_restore import restore_deadline


def registration_context(actor, event, rows):
    """What the caller may read beside each row: payment summaries, and whether the private answers open for them."""
    from apps.accounts import rbac
    from apps.admin_api.serializers_payment_summary import scoped_payment_context
    from apps.payments.models import Payment
    return {**scoped_payment_context(actor, rbac.Action.MANAGE_EVENTS, Payment.SubjectType.EVENT_REGISTRATION,
                                     [row.pk for row in rows]),
            "reads_private_answers": rbac.can(actor, rbac.Action.VIEW_FINANCE, event.makerspace_id)}


class AttendanceReplySummarySerializer(serializers.Serializer):
    answer = serializers.CharField(allow_null=True)
    note = serializers.CharField()
    replied_at = serializers.DateTimeField(allow_null=True)
    effect = serializers.CharField()


class EventRegistrationAdminSerializer(PaymentSummaryMixin, serializers.ModelSerializer):
    custom_answers = serializers.SerializerMethodField(
        help_text="Decision 2329: a private answer keeps its question and says `withheld`, without its text.")
    private_answers = serializers.SerializerMethodField(
        help_text="`stored`: a sensitive answer exists; `readable`: this caller may read it, one registration at a time.")
    event_id = serializers.IntegerField(read_only=True)
    ticket_type_id = serializers.IntegerField(read_only=True, allow_null=True)
    ticket_type_name = serializers.SerializerMethodField(help_text="Decision 248: the ticket's name, so the list shows it without a second call.")
    member_id = serializers.IntegerField(read_only=True, allow_null=True, help_text="The account behind this place, so staff forms can pick a person by name.")
    no_longer_eligible = serializers.BooleanField(read_only=True, default=False)
    payment = serializers.SerializerMethodField()
    restore_until = serializers.SerializerMethodField()
    quote_outdated = serializers.SerializerMethodField(help_text="Quoted before the space changed currency: quote it again.")
    # Lane L21a: the crew flag and the "still coming?" reply (X43), in the guest list and at the desk.
    is_crew = serializers.BooleanField(read_only=True)
    attendance_reply = serializers.SerializerMethodField()
    came_via = serializers.SerializerMethodField(help_text="The partner space this person registered through, or null for the host's own.")

    class Meta:
        model = EventRegistration
        fields = (
            'no_longer_eligible', 'id', 'event_id', 'member_id', 'name', 'email', 'phone', 'custom_answers',
            'private_answers', 'version',
            'status', 'created_at', 'payment', 'ticket_type_id', 'ticket_type_name', 'quoted_amount', 'discount_amount',
            'quoted_currency', 'quote_outdated',
            'cancelled_at', 'status_before_cancel', 'restore_until', 'is_crew', 'attendance_reply',
            'came_via',
            'pay_by',  # Parity E-B5/E-F3: the end of an open pay window, shown beside the guest.
        )
        read_only_fields = fields

    def _listed(self, obj):
        """One form read for a whole list, and one projection for both fields of a row."""
        from .answer_disclosure import listed_answers
        seen = self.context.setdefault("listed_answers", {}) if self.context is not None else {}
        if seen.get("row") is not obj:
            seen.update(row=obj, listed=listed_answers(obj.event, obj.custom_answers, seen.setdefault("forms", {})))
        return seen["listed"]

    @extend_schema_field(serializers.JSONField(allow_null=True))
    def get_custom_answers(self, obj):
        return self._listed(obj)

    @extend_schema_field(serializers.ChoiceField(choices=("none", "stored", "readable")))
    def get_private_answers(self, obj):
        from .answer_disclosure import private_answers_state
        return private_answers_state(self._listed(obj), can_read=self.context.get("reads_private_answers", False))

    @extend_schema_field(serializers.BooleanField())
    def get_quote_outdated(self, obj):
        from apps.events.quote_currency import quote_outdated, space_currency

        if not obj.quoted_currency or obj.status in ("cancelled", "rejected"):
            return False
        # One settings read per space for a whole list.
        seen = self.context.setdefault("space_currencies", {}) if self.context is not None else {}
        space = obj.event.makerspace
        current = seen.get(space.pk) or seen.setdefault(space.pk, space_currency(space))
        if not quote_outdated(obj, current):
            return False
        return self.get_payment(obj) is None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_came_via(self, obj):
        from apps.events.registration_provenance import came_via
        return came_via(obj)

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_ticket_type_name(self, obj):
        return obj.ticket_type.name if obj.ticket_type_id else None

    @extend_schema_field(AttendanceReplySummarySerializer(allow_null=True))
    def get_attendance_reply(self, obj):
        reply = getattr(obj, "attendance_reply", None) if hasattr(obj, "attendance_reply") else None
        if reply is None:
            return None
        return {"answer": reply.answer or None, "note": reply.note, "replied_at": reply.replied_at,
                "effect": reply.effect}

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_restore_until(self, obj):
        from apps.events.services_registration_tools import has_registration_charge, has_registration_consumption
        deadline = restore_deadline(obj)
        if (obj.status == "cancelled" and obj.status_before_cancel in
                ("registered", "waitlisted", "pending_approval") and deadline
                and timezone.now() < deadline and obj.event.registration_audience != "invite"
                and not has_registration_consumption(obj) and not has_registration_charge(obj)):
            return deadline
        return None


from .serializers_registration_form import RegistrationFormInput


class EventStaffRegistrationSerializer(RegistrationFormInput):
    """Staff registering an identified account under the event's audience rules.

    `member_id` only. Contact details are copied off the account by the registration
    service, so a staffer cannot record an attendee under a name and email that belong
    to nobody — which is what makes the attendee list usable as an accountability record
    rather than free text.
    """

    retain_operation_id = True
    member_id = serializers.IntegerField(min_value=1)
    invite_code = serializers.CharField(max_length=128, required=False, write_only=True)
    ticket_type_id = serializers.IntegerField(min_value=1, required=False)
    promo_code = serializers.CharField(max_length=128, required=False, write_only=True)
    custom_answers = serializers.JSONField(required=False, allow_null=True, validators=[MaxItemsValidator(200)])
    # Used only when the account carries no number of its own. A registration must have
    # a contact number, so without this a member who never entered one could not be
    # registered by anybody — a dead end the person at the desk can simply ask about.
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default='')
    # Same fallback shape, for the same reason: `EventRegistration.email` is non-blank,
    # and a walk-in may have been created with a name and nothing else. Without this,
    # exactly the members this program made registrable could never be registered.
    email = serializers.EmailField(required=False, allow_blank=True, default='', max_length=254)


class EventEligibleMemberSerializer(serializers.Serializer):
    """A picker row. Name and id only — a roster is not a contact export."""

    member_id = serializers.IntegerField(min_value=1)
    display_name = serializers.CharField()
