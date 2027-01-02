from django.utils.translation import gettext, gettext_noop
from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from apps.makerspaces.vouch_codes import new_vouch_code

from apps.makerspaces.models_makerspace import Makerspace
from apps.makerspaces.models_memberships import MakerspaceMembership
from apps.encryption.mappers import ScopedPiiModelMixin
from apps.makerspaces.role_catalog import BUILTIN_ROLE_SLUGS
from apps.payments.money_model import MoneyDecimalField


class MakerspaceRole(models.Model):
    makerspace = models.ForeignKey(
        Makerspace,
        on_delete=models.CASCADE,
        related_name="roles",
    )
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=80)
    granted_actions = models.JSONField(default=list, blank=True)
    legacy_role = models.CharField(
        max_length=32,
        choices=tuple(
            choice
            for choice in MakerspaceMembership.Role.choices
            if choice[0] != MakerspaceMembership.Role.CUSTOM
        ),
        null=True,
        blank=True,
    )
    is_default = models.BooleanField(default=False)
    is_protected = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(is_default=True, is_protected=True, slug__in=BUILTIN_ROLE_SLUGS),
                name="makerspacerole_fixed_catalogue",
            ),
            models.UniqueConstraint(
                Lower("name"), "makerspace", name="makerspacerole_ci_name_uniq"
            ),
            models.UniqueConstraint(
                Lower("slug"), "makerspace", name="makerspacerole_ci_slug_uniq"
            ),
            models.UniqueConstraint(
                fields=["makerspace", "legacy_role"],
                condition=Q(legacy_role__isnull=False),
                name="makerspacerole_legacy_uniq",
            ),
            models.CheckConstraint(
                condition=Q(is_default=False) | Q(legacy_role__isnull=False) | Q(is_protected=True),
                name="makerspacerole_default_has_legacy",
            ),
        ]
        indexes = [
            GinIndex(fields=["granted_actions"], name="makerspacerole_actions_gin"),
        ]

    def save(self, *args, **kwargs):
        self.name = (self.name or "").strip()
        if not self.name:
            raise ValidationError(gettext("Role name cannot be blank."))
        super().save(*args, **kwargs)


class MakerspaceWaiver(models.Model):
    makerspace = models.ForeignKey(Makerspace, on_delete=models.CASCADE, related_name="waivers")
    body = models.TextField()
    version = models.CharField(max_length=64)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="created_makerspace_waivers",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["makerspace", "version"], name="uniq_waiver_version_per_makerspace"),
            models.UniqueConstraint(fields=["makerspace"], condition=Q(is_active=True), name="uniq_active_waiver_per_makerspace"),
        ]
        ordering = ["-created_at", "-id"]


OPEN_REQUEST_STATES = ["requested", "invited", "awaiting_vouches", "awaiting_payment", "changes_requested",
                       "accepted_awaiting_form", "held"]


class MembershipRequest(ScopedPiiModelMixin, models.Model):
    class Kind(models.TextChoices):
        REQUEST = "request", "Request"
        INVITE = "invite", "Invite"

    class State(models.TextChoices):
        REQUESTED = "requested", "Requested"
        INVITED = "invited", "Invited"
        AWAITING_VOUCHES = "awaiting_vouches", gettext_noop("Awaiting vouches")
        AWAITING_PAYMENT = "awaiting_payment", gettext_noop("Awaiting payment")
        CHANGES_REQUESTED = "changes_requested", gettext_noop("Changes requested")
        # Decision 975: request-first accepted the person, the form is still owed; and a staff hold.
        ACCEPTED_AWAITING_FORM = "accepted_awaiting_form", gettext_noop("Accepted, form due")
        HELD = "held", gettext_noop("On hold")
        EXPIRED = "expired", "Expired"
        CANCELED = "canceled", "Canceled"
        ACTIVE = "active", "Active"
        REVOKED = "revoked", "Revoked"

    makerspace = models.ForeignKey(Makerspace, on_delete=models.CASCADE, related_name="membership_requests")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="membership_requests")
    invite_email = models.CharField(max_length=254, blank=True)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    state = models.CharField(max_length=24, choices=State.choices)
    vouch_code = models.CharField(max_length=8, blank=True, default="", db_default="", editable=False)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="requested_memberships")
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="invited_memberships")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="decided_membership_requests")
    assigned_role = models.ForeignKey("makerspaces.MakerspaceRole", null=True, blank=True, on_delete=models.PROTECT, related_name="membership_requests")
    auto_activate_on_claim = models.BooleanField(default=False)
    decision_note = models.TextField(blank=True)
    # Parity O-B2: the one "please change this" round -- why, when, and that it was used.
    changes_note = models.TextField(blank=True, db_default="", default="")
    changes_requested_at = models.DateTimeField(null=True, blank=True)
    changes_rounds = models.PositiveSmallIntegerField(db_default=0, default=0)
    # Decision 975: request-first (accepted, form still owed) and the staff Hold state.
    form_due_at = models.DateTimeField(null=True, blank=True)
    form_completed_at = models.DateTimeField(null=True, blank=True)
    form_reminded_at = models.DateTimeField(null=True, blank=True)
    hold_note = models.TextField(blank=True, default="", db_default="")
    hold_until = models.DateTimeField(null=True, blank=True)
    held_at = models.DateTimeField(null=True, blank=True)
    held_from_state = models.CharField(max_length=24, blank=True, default="", db_default="")
    via_invite = models.BooleanField(default=False, db_default=False)  # opened through an invite link / invitation (auto-approval predicate)
    admission_managed = models.BooleanField(default=False)
    application_schema = models.JSONField(null=True, blank=True, default=None)
    application_answers = models.TextField(null=True, blank=True, default=None)
    selected_plan = models.ForeignKey("makerspaces.MembershipPlan", null=True, blank=True, on_delete=models.PROTECT)
    admission_payment = models.ForeignKey("payments.Payment", null=True, blank=True, on_delete=models.SET_NULL)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_admissions")
    expires_at = models.DateTimeField(null=True, blank=True)
    rejoining = models.BooleanField(default=False)
    joining_fee = MoneyDecimalField(max_digits=13, decimal_places=3, default=0)
    first_term_amount = MoneyDecimalField(max_digits=13, decimal_places=3, default=0)
    charge_currency = models.CharField(max_length=3, default="usd")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["makerspace", "user"], condition=Q(state__in=OPEN_REQUEST_STATES, user__isnull=False), name="uniq_open_membership_request_user"),
            models.UniqueConstraint(fields=["makerspace", "invite_email"], condition=Q(state__in=OPEN_REQUEST_STATES) & ~Q(invite_email=""), name="uniq_open_membership_request_email"),
            models.UniqueConstraint(fields=["makerspace", "vouch_code"], condition=~Q(vouch_code=""), name="uniq_membership_request_vouch_code"),
        ]
        ordering = ["-created_at", "-id"]

    def save(self, *args, **kwargs):
        self.invite_email = (self.invite_email or "").strip().lower()
        if self._state.adding and not self.vouch_code:
            self.vouch_code = new_vouch_code()
        super().save(*args, **kwargs)


class SubdomainRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    makerspace = models.ForeignKey(
        Makerspace,
        on_delete=models.CASCADE,
        related_name="subdomain_requests",
    )
    requested_label = models.CharField(max_length=63)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="subdomain_requests",
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="decided_subdomain_requests",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["makerspace"],
                condition=Q(status="pending"),
                name="uniq_pending_subdomain_request",
            ),
        ]
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        self.requested_label = (self.requested_label or "").strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.requested_label} ({self.status})"
