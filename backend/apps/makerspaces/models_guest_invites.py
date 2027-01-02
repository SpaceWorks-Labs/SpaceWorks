"""An address someone typed to give a guest pass, kept only while the day it is for lasts (decisions 2290, 2292b).

The row holds the typed address so the person who typed it can find it again and take it back. It never says
whether the address has an account: that answer stays on the server until the guest acts. The audit log keeps a
keyed fingerprint only, so nothing readable is left when `guest_pass_sweeps` deletes the row.
"""
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_noop

from apps.encryption.mappers import ScopedPiiModelMixin


class GuestPassInvite(ScopedPiiModelMixin, models.Model):
    class Origin(models.TextChoices):
        MEMBER = "member", gettext_noop("Invited by a member")
        STAFF = "staff", gettext_noop("Invited by staff")

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="guest_pass_invites")
    invited_by = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="guest_pass_invites")
    origin = models.CharField(max_length=8, choices=Origin.choices)
    #: Scoped personal data (`apps/encryption/registry.py`), exactly as typed.
    email = models.TextField(blank=True, default="")
    invite_key = models.CharField(max_length=64)
    day = models.DateField()
    valid_until = models.DateTimeField()
    sponsor = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    product = models.ForeignKey(
        "makerspaces.DayPassProduct", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    guest_pass = models.ForeignKey("makerspaces.GuestPass", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    #: Null while the worker still has something to do for this row.
    settled_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["makerspace", "invited_by", "origin", "invite_key", "day"],
                condition=Q(withdrawn_at__isnull=True, guest_pass__isnull=True), name="guest_invite_one_open_per_day"),
        ]
        indexes = [
            models.Index(fields=["makerspace", "origin", "invite_key"], name="guest_invite_key_idx"),
            models.Index(fields=["valid_until"], name="guest_invite_ended_idx"),
        ]

    def __str__(self):
        return f"GuestPassInvite({self.origin}, {self.makerspace_id}, {self.pk})"
