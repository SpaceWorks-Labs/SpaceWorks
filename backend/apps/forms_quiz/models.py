"""Tests built on the form engine (JOIN-B).

* `FormVersion` -- an IMMUTABLE snapshot of one form schema at one revision, keyed by `form_key` ("quiz:12"), so a
  version history and a diff can be shown and so an attempt is always graded against the schema the member saw.
  Never updated or deleted by a service; a purge removes them with the space.
* `Quiz` -- one test of a makerspace: its current v2 schema (answer key inside).
* `QuizAttempt` -- one try by one membership. `answers` is scoped-PII encrypted JSON text (registered in
  `apps/encryption/registry_forms_quiz.py`); `result` is the PII-free verdict (points, status, feedback ids).

Every table carries a denormalised `makerspace`; the person is the data subject through `MakerspaceMembership`.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.encryption.mappers import ScopedPiiModelMixin


class FormVersion(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="+")
    form_key = models.CharField(max_length=80)
    revision = models.PositiveIntegerField()
    schema = models.JSONField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["form_key", "revision"]
        constraints = [models.UniqueConstraint(fields=["makerspace", "form_key", "revision"],
                                               name="uniq_form_version_revision")]


class Quiz(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="quizzes")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    schema = models.JSONField()
    revision = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title", "pk"]
        indexes = [models.Index(fields=["makerspace", "archived_at"], name="quiz_space_archived_idx")]

    @property
    def form_key(self):
        return f"quiz:{self.pk}"


class QuizAttempt(ScopedPiiModelMixin, models.Model):
    class Status(models.TextChoices):
        PENDING_REVIEW = "pending_review", _("Awaiting staff grading")
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="+")
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="attempts")
    membership = models.ForeignKey("makerspaces.MakerspaceMembership", on_delete=models.CASCADE,
                                   related_name="quiz_attempts")
    number = models.PositiveSmallIntegerField()
    quiz_revision = models.PositiveIntegerField()
    operation_id = models.UUIDField(null=True, editable=False)
    operation_digest = models.CharField(max_length=64, blank=True, default="", editable=False)
    # Encrypted JSON text of the validated snapshot's answers (the envelope is longer than the plaintext).
    answers = models.TextField(blank=True, default="")
    result = models.JSONField(default=dict)
    status = models.CharField(max_length=16, choices=Status.choices)
    submitted_at = models.DateTimeField(auto_now_add=True)
    graded_at = models.DateTimeField(null=True, blank=True)
    graded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")

    class Meta:
        ordering = ["quiz_id", "membership_id", "number"]
        constraints = [
            models.UniqueConstraint(fields=["quiz", "membership", "number"], name="uniq_quiz_attempt_number"),
            models.UniqueConstraint(fields=["quiz", "membership", "operation_id"], name="uniq_quiz_attempt_operation"),
            models.CheckConstraint(condition=Q(status__in=["pending_review", "passed", "failed"]),
                                   name="quiz_attempt_status_known"),
        ]
        indexes = [models.Index(fields=["makerspace", "status"], name="quiz_attempt_space_status_idx")]
