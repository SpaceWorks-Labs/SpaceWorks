"""The space notice board (decision 980): staff-posted, dated, dismissible notices.

A notice is the SPACE speaking ("the laser is down till Friday"), not a fact about one member, so it lives in
its own table and is served by its own endpoint, labelled "space notice". It is deliberately never merged into
the member dashboard's derived notices feed: that feed is built only from the reader's own rows, and keeping the
two apart is what keeps that rule true.

`SpaceNotice` rows are never deleted by staff; "remove" stamps `removed_at`/`removed_by` so the staff history
list and the audit trail still show what was posted. `SpaceNoticeDismissal` is one member hiding one notice
for themselves (unique per notice and member), so dismissing never changes what anyone else sees.
"""
from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _


class SpaceNotice(models.Model):
    class Audience(models.TextChoices):
        MEMBERS = "members", "Members"
        PUBLIC = "public", _("Everyone (also on the public page)")

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="+")
    #: Decision 2242: null = the whole space; otherwise only this unit's members read it. Set once, at posting.
    #: CASCADE, never SET_NULL: a notice whose unit is purged must not turn into a notice for everyone.
    unit = models.ForeignKey("makerspaces.MemberUnit", null=True, blank=True, on_delete=models.CASCADE,
                             related_name="+")
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=2000, blank=True, default="")
    link_url = models.URLField(max_length=500, blank=True, default="")
    link_label = models.CharField(max_length=60, blank=True, default="")
    pinned = models.BooleanField(default=False)
    #: Optional picture: a page-builder asset (the existing private WebP pipeline), served only through the
    #: notice's own visibility. SET_NULL so a collected asset can never block a purge.
    image_asset = models.ForeignKey("makerspaces.MakerspacePublicPageAsset", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+")
    image_alt = models.CharField(max_length=200, blank=True, default="")
    audience = models.CharField(max_length=8, choices=Audience.choices, default=Audience.MEMBERS)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    removed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    removed_at = models.DateTimeField(null=True, blank=True)
    #: Set once, when the pinned-notice notification was queued (so a later re-pin never announces twice).
    announced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-pinned", "-starts_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__isnull=True) | Q(ends_at__gt=F("starts_at")),
                                   name="space_notice_ends_after_start"),
        ]
        indexes = [models.Index(fields=["makerspace", "removed_at", "starts_at"], name="space_notice_window_idx")]

    def __str__(self):
        return f"space notice {self.pk}"


class SpaceNoticeDismissal(models.Model):
    notice = models.ForeignKey(SpaceNotice, on_delete=models.CASCADE, related_name="dismissals")
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    dismissed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["notice", "user"], name="space_notice_dismissal_once")]
