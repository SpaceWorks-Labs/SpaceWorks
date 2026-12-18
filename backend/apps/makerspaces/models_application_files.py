"""Decision 989: the private upload store behind application-form FILE questions.

One row per uploaded file. The applicant's presign lands bytes on the STAGING key only and creates no row; `complete`
validates and promotes them once and creates the row (state `ready`: the server wrote the final key from bytes it decoded
and hashed), so EVERY row has a final object (backups and tenant dumps rely on it). The row is bound to the
`MembershipRequest` exactly once when the answers are saved (state `attached`). `deleting` marks bytes that must go (replaced, erased, retention) and survives a storage outage
so the hourly sweep can finish the job.

No original filename is stored: a filename is personal data, the reviewer needs the question label and the type,
and the served download carries a generic name.
"""
from django.conf import settings
from django.db import models
from django.db.models import F, Q

MAX_BYTES = 10_485_760
PURPOSE = "application_form_file"
READY_MIMES = ("application/pdf", "image/jpeg", "image/png", "image/webp")


class MembershipApplicationFile(models.Model):
    class State(models.TextChoices):
        READY = "ready", "Ready"
        ATTACHED = "attached", "Attached"
        DELETING = "deleting", "Deleting"

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="application_files")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="application_files")
    request = models.ForeignKey("makerspaces.MembershipRequest", null=True, blank=True, on_delete=models.CASCADE,
                                related_name="files")
    question_id = models.CharField(max_length=64)
    purpose = models.CharField(max_length=32, default=PURPOSE, choices=[(PURPOSE, PURPOSE)])
    state = models.CharField(max_length=12, choices=State.choices, default=State.READY)
    generation = models.PositiveBigIntegerField(default=1)
    expected_bytes = models.PositiveBigIntegerField()
    actual_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    declared_mime = models.CharField(max_length=100)
    canonical_mime = models.CharField(max_length=100, blank=True, default="")
    sha256 = models.CharField(max_length=64, blank=True, default="")
    #: The FINAL key (`application-files/<space>/<uuid>`). The browser only ever receives a presign for
    #: `staging/<object_key>`; this key is written by the server alone, once.
    object_key = models.CharField(max_length=500, unique=True)
    scan_status = models.CharField(max_length=8, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    attached_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["makerspace", "owner", "state"], name="appfile_owner_state_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(purpose=PURPOSE), name="appfile_purpose"),
            models.CheckConstraint(condition=Q(expected_bytes__gt=0, expected_bytes__lte=MAX_BYTES),
                                   name="appfile_size"),
            models.CheckConstraint(condition=Q(generation__gte=1), name="appfile_generation"),
            models.CheckConstraint(condition=~Q(state__in=("ready", "attached")) | Q(
                actual_bytes=F("expected_bytes"), actual_bytes__isnull=False, scan_status__in=("clean", "skipped"),
                canonical_mime__in=READY_MIMES, sha256__regex=r"^[a-f0-9]{64}$"), name="appfile_ready_integrity"),
            models.CheckConstraint(condition=Q(state="ready") | Q(request__isnull=False)
                                   | Q(state="deleting"), name="appfile_attached_has_request"),
        ]

    def __str__(self):
        return f"application file {self.pk} ({self.state})"
