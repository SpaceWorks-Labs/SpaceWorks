"""Membership pause (freeze), decision 980: a member's current term is put on hold until a resume date.

While a freeze is ACTIVE: no renewal, term-start or dues charge is raised, the renewal sweep leaves the term
alone (it neither expires nor renews), borrowing is refused, and no online rail is offered for the held renewal.
On resume (the member or staff resuming early, or the sweep on the resume date) the term and every later active
term of the membership move later by the span actually paused, and that move is written to the append-only term
history. A freeze row is never deleted: it is the record of when, why and by whom the membership was paused.
"""
from django.conf import settings
from django.db import models
from django.db.models import F, Q


class MembershipFreeze(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Paused"
        RESUMED = "resumed", "Resumed"

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="+")
    membership = models.ForeignKey("makerspaces.MakerspaceMembership", on_delete=models.CASCADE,
                                   related_name="freezes")
    #: The term that was current when the pause began; the one whose end moves on resume.
    term = models.ForeignKey("makerspaces.MembershipTerm", null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="freezes")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    starts_at = models.DateTimeField()
    #: When the sweep resumes it (the start of the chosen resume day in the space's own calendar).
    resume_at = models.DateTimeField()
    resumed_at = models.DateTimeField(null=True, blank=True)
    #: Seconds the term(s) moved on resume; set once with `resumed_at`.
    shifted_seconds = models.PositiveBigIntegerField(null=True, blank=True)
    reason = models.CharField(max_length=200, blank=True, default="")
    requested_by_member = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    resumed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-starts_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["membership"], condition=Q(status="active"),
                                    name="membership_freeze_one_active"),
            models.CheckConstraint(condition=Q(resume_at__gt=F("starts_at")), name="membership_freeze_resume_after"),
            models.CheckConstraint(
                condition=Q(status="active", resumed_at__isnull=True) | Q(status="resumed", resumed_at__isnull=False),
                name="membership_freeze_resumed_consistent"),
        ]
        indexes = [models.Index(fields=["makerspace", "status", "resume_at"], name="membership_freeze_due_idx")]

    def __str__(self):
        return f"pause {self.pk} of membership {self.membership_id}"
