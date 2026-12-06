"""Decision 960 (item 7): extra public-page sections. Imported only from `public_page_sections`.

Every payload is as strict as the original v1 sections: unknown keys are refused, text is bounded,
URLs are public HTTPS, and image slots are page-owned asset ids (the existing private-asset pipeline).
Derived facts (live counts, video embed URL) never enter the stored payload.
"""

import re
from urllib.parse import parse_qs, urlsplit
from django.utils.translation import gettext
from rest_framework import serializers as s
from .public_page_markdown import validate_markdown
from .public_page_sections import StrictSerializer, Titled, URL


class Hero(Titled):
    """An editable hero: headline, sub-line and one call-to-action button."""
    headline = s.CharField(max_length=200, allow_blank=True)
    subheadline = s.CharField(max_length=500, allow_blank=True)
    cta_label = s.CharField(max_length=80, allow_blank=True)
    cta_url = URL()

    def validate(self, data):
        if bool(data["cta_label"].strip()) != bool(data["cta_url"]):
            raise s.ValidationError(gettext("A call-to-action needs both a label and a link."))
        return data


class LiveCounts(Titled):
    """Opt-in aggregate counters. Each switch is explicit consent for exactly that number."""
    show_members = s.BooleanField()
    show_items_available = s.BooleanField()
    show_events_this_month = s.BooleanField()


class ShowcaseItem(StrictSerializer):
    asset_id = s.IntegerField(min_value=1)
    name = s.CharField(max_length=80, allow_blank=True)
    caption = s.CharField(max_length=300, allow_blank=True)


class CardShowcase(Titled):
    """Sample card designs: images the space exported from the designer's watermarked preview."""
    items = ShowcaseItem(many=True, max_length=12)


class TimelineEntry(StrictSerializer):
    id = s.UUIDField()
    when = s.CharField(max_length=60, allow_blank=True)
    heading = s.CharField(max_length=120)
    body = s.CharField(max_length=600, allow_blank=True)

    class Meta:
        ref_name = "PublicPageTimelineEntry"  # OpenAPI component names are global; the member timeline owns "TimelineEntry"


class Timeline(Titled):
    entries = TimelineEntry(many=True, max_length=30)

    class Meta:
        ref_name = "PublicPageTimeline"  # the account profile owns "Timeline"


class ImageText(Titled):
    asset_id = s.IntegerField(min_value=1, allow_null=True)
    image_side = s.ChoiceField(choices=("left", "right"))
    markdown = s.CharField(max_length=3000, allow_blank=True, trim_whitespace=False)

    def validate_markdown(self, value):
        return validate_markdown(value)


class DownloadEntry(StrictSerializer):
    id = s.UUIDField()
    label = s.CharField(max_length=120)
    kind = s.ChoiceField(choices=("asset", "link"))
    asset_id = s.IntegerField(min_value=1, required=False)
    url = URL(required=False)
    # Only a file the space marked public is ever projected or served.
    public = s.BooleanField()

    def validate(self, data):
        if data["kind"] == "asset":
            if "asset_id" not in data or data.get("url"):
                raise s.ValidationError(gettext("Image downloads need an image and no link."))
        elif not data.get("url") or "asset_id" in data:
            raise s.ValidationError(gettext("Link downloads need an HTTPS link and no image."))
        return data


class Downloads(Titled):
    entries = DownloadEntry(many=True, max_length=20)


YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
                 "youtube-nocookie.com", "www.youtube-nocookie.com"}
VIMEO_HOSTS = {"vimeo.com", "www.vimeo.com", "player.vimeo.com"}
YOUTUBE_ID = re.compile(r"\A[A-Za-z0-9_-]{11}\Z")
VIMEO_ID = re.compile(r"\A[0-9]{1,12}\Z")


def parse_video(url):
    """(provider, id) for an accepted YouTube/Vimeo URL, else None. Hosts are an allow-list."""
    parts = urlsplit(url)
    host, segments = (parts.hostname or "").lower(), [p for p in parts.path.split("/") if p]
    if host in YOUTUBE_HOSTS:
        if host == "youtu.be":
            video = segments[0] if len(segments) == 1 else ""
        elif segments[:1] in (["embed"], ["shorts"], ["live"]) and len(segments) == 2:
            video = segments[1]
        elif segments == ["watch"]:
            video = (parse_qs(parts.query).get("v") or [""])[0]
        else:
            video = ""
        return ("youtube", video) if YOUTUBE_ID.match(video) else None
    if host in VIMEO_HOSTS:
        video = segments[-1] if segments and (len(segments) == 1 or segments[:-1] == ["video"]) else ""
        return ("vimeo", video) if VIMEO_ID.match(video) else None
    return None


def embed_url(url):
    """The privacy-preserving embed URL (youtube-nocookie, Vimeo dnt=1) or None."""
    found = parse_video(url or "")
    if found is None:
        return None
    provider, video = found
    if provider == "youtube":
        return f"https://www.youtube-nocookie.com/embed/{video}"
    return f"https://player.vimeo.com/video/{video}?dnt=1"


class Video(Titled):
    url = URL()

    def validate_url(self, value):
        if value and embed_url(value) is None:
            raise s.ValidationError(gettext("Use a YouTube or Vimeo video link."))
        return value


EXTRA_PAYLOADS = {"hero": Hero, "live_counts": LiveCounts, "card_showcase": CardShowcase,
                  "timeline": Timeline, "image_text": ImageText, "downloads": Downloads, "video": Video}
