"""Request bodies for the repairs routes (validated at the boundary, typed in OpenAPI)."""

from django.utils.translation import gettext
from rest_framework import serializers

from apps.core.ascii_int import MAX_BIGINT
from apps.evidence.serializers import NormalisedMimeChoiceField
from apps.machines.serializers_actions import EXPECTED_BACK_HELP, validate_expected_back_at
from apps.payments.money_fields import MoneyField

from apps.payments.models_ledger_entries import LedgerEntry

from .models_issues import PRIORITY_CHOICES, SUBJECT_CHOICES

PHOTOS = serializers.ListField(child=serializers.CharField(max_length=2000), required=False, max_length=6,
                               default=list)


class IssuePhotoUploadSerializer(serializers.Serializer):
    """Declare size in bytes; PUT-only storage requires it (400 upload_size_required)."""
    size = serializers.IntegerField(required=False, min_value=1)
    content_type = NormalisedMimeChoiceField(choices=["image/jpeg", "image/png", "image/webp"])


class IssuePhotoUploadResponseSerializer(serializers.Serializer):
    photo_token = serializers.CharField()
    upload = serializers.DictField()
    max_bytes = serializers.IntegerField()


class IssueReportCreateSerializer(serializers.Serializer):
    makerspace_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False)
    makerspace_slug = serializers.SlugField(required=False, max_length=50)
    loan_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False)
    booking_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False)
    booking_token = serializers.UUIDField(required=False)
    machine_job_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False)
    machine_session_id = serializers.IntegerField(
        min_value=1, max_value=MAX_BIGINT, required=False, help_text="One of my machine sessions (needs machines.sessions on).")
    machine_id = serializers.IntegerField(
        min_value=1, max_value=MAX_BIGINT, required=False,
        help_text="Any machine of this space; an active member may report it unused (decision 2139).")
    product_id = serializers.IntegerField(
        min_value=1, max_value=MAX_BIGINT, required=False,
        help_text="With loan_id: which item of it. Alone: my newest loan of this item (decision 2267).")
    asset_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False)
    title = serializers.CharField(max_length=200)
    # persona-fx-machines F12: "What's wrong" is enough; details are optional.
    description = serializers.CharField(max_length=4000, required=False, allow_blank=True, default="")
    photos = PHOTOS

    def validate(self, attrs):
        sources = [name for name in ("loan_id", "booking_id", "booking_token", "machine_job_id", "machine_session_id",
                                     "machine_id") if attrs.get(name)]
        if len(sources) != 1 and (sources or not attrs.get("product_id") or attrs.get("asset_id")):
            raise serializers.ValidationError({"source": gettext("Report from one loan, booking, machine job, machine session or machine.")})
        return attrs


class PublicIssueReportCreateSerializer(IssueReportCreateSerializer):
    contact_name = serializers.CharField(max_length=200)
    contact_email = serializers.EmailField(max_length=254)
    email_code = serializers.CharField(max_length=12)
    machine_job_id = None
    machine_session_id = None
    machine_id = serializers.IntegerField(
        min_value=1, max_value=MAX_BIGINT, required=False,
        help_text="My newest booking of this machine, matched by the proven email (decision 2267).")

    def validate(self, attrs):
        sources = [name for name in ("loan_id", "booking_id", "booking_token", "machine_id") if attrs.get(name)]
        if len(sources) != 1 and (sources or not attrs.get("product_id") or attrs.get("asset_id")):
            raise serializers.ValidationError({"source": gettext("Report from one loan or booking.")})
        return attrs


class IssueOpenSerializer(serializers.Serializer):
    subject_type = serializers.ChoiceField(choices=SUBJECT_CHOICES)
    subject_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(required=False, allow_blank=True, max_length=4000, default="")
    priority = serializers.ChoiceField(choices=PRIORITY_CHOICES, default="normal")


class IssueTriageSerializer(serializers.Serializer):
    priority = serializers.ChoiceField(choices=PRIORITY_CHOICES, required=False)
    note = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")


class IssueReportRejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=2000)


class IssueNoteSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")


class IssueAssignSerializer(serializers.Serializer):
    contact_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False, allow_null=True, default=None)
    myself = serializers.BooleanField(default=False)


class IssueUnassignSerializer(serializers.Serializer):
    assignment_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)


class IssueDispatchRequestSerializer(serializers.Serializer):
    contact_ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=MAX_BIGINT),
                                        min_length=1, max_length=10)
    channels = serializers.ListField(child=serializers.ChoiceField(choices=["email", "telegram", "whatsapp", "sms"]),
                                     required=False, allow_null=True, default=None, max_length=4)
    note = serializers.CharField(required=False, allow_blank=True, max_length=500, default="")
    send_again = serializers.BooleanField(
        required=False, default=False,
        help_text="Send even though an earlier message to the same technician is waiting or not confirmed. "
                  "Without it that send is refused with 409 `send_may_repeat`.")


class RepairWorkLogSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["visit", "remark"])
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000, default="")
    occurred_on = serializers.DateField(required=False, allow_null=True, default=None)
    contact_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False, allow_null=True, default=None)
    photos = PHOTOS


class RepairPartWriteSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["used", "needed"])
    product_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False, allow_null=True, default=None)
    name = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")
    quantity = serializers.IntegerField(min_value=1, max_value=100000)


class RepairQuoteSerializer(serializers.Serializer):
    amount = MoneyField(max_digits=13, decimal_places=3, min_value=0)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", min_length=3, max_length=3)
    contact_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False, allow_null=True, default=None)
    note = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")


class RepairQuoteDecisionSerializer(serializers.Serializer):
    approve = serializers.BooleanField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")


class RepairPayoutSerializer(serializers.Serializer):
    amount = MoneyField(max_digits=13, decimal_places=3, min_value=0)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False, allow_blank=True, max_length=3, default="")
    method = serializers.ChoiceField(choices=[LedgerEntry.Method.CASH, LedgerEntry.Method.UPI,
                                              LedgerEntry.Method.BANK_TRANSFER, LedgerEntry.Method.CHEQUE,
                                              LedgerEntry.Method.OTHER])
    reference = serializers.CharField(required=False, allow_blank=True, max_length=64, default="")
    receipt_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT, required=False, allow_null=True, default=None)
    entry_date = serializers.DateField(required=False, allow_null=True, default=None)


class RepairFixSerializer(serializers.Serializer):
    resolution = serializers.CharField(max_length=4000)
    photos = PHOTOS


class ServiceStateChangeSerializer(serializers.Serializer):
    subject_type = serializers.ChoiceField(choices=SUBJECT_CHOICES)
    subject_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)
    in_service = serializers.BooleanField()
    reason = serializers.CharField(required=False, allow_blank=True, max_length=300, default="")
    expected_back_at = serializers.DateTimeField(
        required=False, allow_null=True, default=None, help_text=EXPECTED_BACK_HELP)
    quantity = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=2**31 - 1, default=None)
    mode = serializers.ChoiceField(choices=["block", "warn"], default="block")
    issue_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=MAX_BIGINT, default=None)

    class Meta:
        validators = [validate_expected_back_at]
