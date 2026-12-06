"""Durable answers a member gave their space, by question key (decision 7), and the reminder bookkeeping (decision 10).

* `MemberAnswer.value` is scoped-PII encrypted JSON text (registered in `apps/encryption/registry_member_answers.py`);
  everything else on the row is the question's identity, never personal data. One row per (membership, question key).
  Rows are never rewritten by a form change: a changed question simply has no answer until the member gives one.
* `MemberDetailsReminder` -- how often and when a member was last nudged to complete their details (no personal data).

Both rows carry a denormalised `makerspace` so tenant scoping is one predicate; the person is the data subject through
`MakerspaceMembership`. Neither holds an `accounts.User` foreign key.
"""
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.encryption.mappers import ScopedPiiModelMixin


class MemberAnswer(ScopedPiiModelMixin, models.Model):
    class Source(models.TextChoices):
        REQUEST = "request", _("Join request")
        RENEWAL = "renewal", _("Renewal re-ask")
        MEMBER = "member", "Member"
        STAFF = "staff", "Staff"

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="+")
    membership = models.ForeignKey("makerspaces.MakerspaceMembership", on_delete=models.CASCADE,
                                   related_name="durable_answers")
    question_key = models.CharField(max_length=64)
    question_type = models.CharField(max_length=32)
    label = models.CharField(max_length=300, blank=True, default="")
    # Envelope text is longer than the plaintext JSON, so a TextField (the bound lives in the encryption registry).
    value = models.TextField(blank=True, default="")
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.REQUEST)
    source_request = models.ForeignKey("makerspaces.MembershipRequest", null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name="+")
    answered_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["membership_id", "question_key"]
        constraints = [models.UniqueConstraint(fields=["membership", "question_key"], name="uniq_member_answer_key")]
        indexes = [models.Index(fields=["makerspace", "membership"], name="member_answer_space_member")]


class MemberDetailsReminder(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="+")
    membership = models.OneToOneField("makerspaces.MakerspaceMembership", on_delete=models.CASCADE,
                                      related_name="details_reminder")
    sent_count = models.PositiveSmallIntegerField(default=0)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
