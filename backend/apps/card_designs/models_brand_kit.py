"""The space's Card Studio brand kit: the heading/body fonts and saved colours its designs offer first.

One row per space (`OneToOne`), created on the first save. No user FK: the author is in the audit row
(`card_brand_kit.updated`), exactly like `CardTemplate`. `revision` is the optimistic-concurrency counter the PUT
compares (409 on mismatch). Colours drawn from the logo are computed on read and never stored here.
"""
from django.db import models


class CardBrandKit(models.Model):
    makerspace = models.OneToOneField("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="card_brand_kit")
    heading_font = models.CharField(max_length=64, blank=True, default="")
    body_font = models.CharField(max_length=64, blank=True, default="")
    # At most 12 "#RRGGBB" strings, validated by `brand_kit.update` (a document never holds anything else).
    saved_colours = models.JSONField(default=list, blank=True)
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
