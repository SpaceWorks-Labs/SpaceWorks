"""Privacy and terms content: shipped defaults, a platform override, an optional per-space override (parity E-B8).

Order for a reader: the space's own text -> the platform operator's text for the reader's language -> the
operator's language-neutral text -> the shipped, translated default. Everything is Markdown; the UI must render it
without raw HTML. One exception: where several spaces share an installation, the imprint of a space without its own
text names the space first and the operator below it. Writes are audited by the callers (`platform.legal_page_updated`, `makerspace.legal_page_updated`).
"""

from django.db import transaction
from django.utils import timezone, translation
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext
from rest_framework.exceptions import APIException

from apps.core.lock_order import lock_makerspace
from .legal_defaults import DEFAULTS

SLUGS = tuple(DEFAULTS)
MAX_LENGTH = 50_000
BRANDING_KEY = "legal_pages"


def clean_markdown(value) -> str:
    return str(value or "").replace("\x00", "").replace("\r\n", "\n").strip()


def _platform_row(slug, language):
    from apps.integrations.models_legal import PlatformLegalPage
    rows = {row.language: row for row in PlatformLegalPage.objects.filter(slug=slug, language__in=[language, ""])}
    return rows.get(language) or rows.get("")


def space_pages_enabled(makerspace) -> bool:
    from apps.makerspaces.platform import feature_enabled
    return feature_enabled(makerspace, "legal.space_pages")


def _space_page(makerspace, slug):
    return ((makerspace.branding_config or {}).get(BRANDING_KEY) or {}).get(slug)


def _stamp(page):
    """When a space's own text was saved; `None` for no text, or one stored before texts carried a date."""
    stamp = page.get("updated_at") if isinstance(page, dict) else None
    try:
        return parse_datetime(stamp) if isinstance(stamp, str) else None
    except ValueError:
        return None


def space_override(makerspace, slug) -> str:
    if not space_pages_enabled(makerspace):
        return ""
    page = _space_page(makerspace, slug)
    return clean_markdown(page.get("markdown") if isinstance(page, dict) else page)


def _shares_installation(makerspace) -> bool:
    from apps.makerspaces.servability import servable_queryset
    return servable_queryset().exclude(pk=makerspace.pk).exists()


def _with_space(makerspace, operator) -> str:
    """The operator's imprint on a page run by a space: what the space entered comes first (persona-fx-setup-r3 F7)."""
    own = DEFAULTS["imprint"](makerspace)
    if not own or not _shares_installation(makerspace):
        return operator
    # The page has one title already, so the operator's own title goes below the new heading.
    below = f"##{operator}" if operator.startswith("# ") else operator
    return "\n\n".join([own, "## " + gettext("Operator of this installation"), below])


def resolve(slug, *, makerspace=None, language=None) -> dict:
    language = (language or translation.get_language() or "en").split("-")[0].lower()
    if makerspace is not None:
        text = space_override(makerspace, slug)
        if text:
            return {"slug": slug, "markdown": text, "source": "space", "language": "",
                    "updated_at": _stamp(_space_page(makerspace, slug))}
    row = _platform_row(slug, language)
    if row is not None:
        text = _with_space(makerspace, row.markdown) if slug == "imprint" and makerspace is not None else row.markdown
        return {"slug": slug, "markdown": text, "source": "platform", "language": row.language,
                "updated_at": row.updated_at}
    return {"slug": slug, "markdown": DEFAULTS[slug](makerspace), "source": "default", "language": language, "updated_at": None}


def imprint_shown(makerspace) -> bool:
    """Whether the imprint has anything to say: the space's address, contact or own text, or the operator's text."""
    return bool(resolve("imprint", makerspace=makerspace)["markdown"])


NOT_CHECKED = object()


class LegalPageStale(APIException):
    """Someone saved the page after the sender read it (screens-04-r4 F5)."""

    status_code = 409
    default_code = "stale_version"

    def __init__(self):
        super().__init__({"code": "stale_version", "detail": gettext(
            "Someone changed this page while you were editing. Check the latest text, then save again.")}, "stale_version")


def _refuse_stale(read_at, now_at):
    """`read_at`: the `updated_at` the editor was given, `None` when there was no own text yet."""
    if read_at is not NOT_CHECKED and read_at != now_at:
        raise LegalPageStale()


@transaction.atomic
def set_platform_page(slug, language, markdown, read_at=NOT_CHECKED):
    """Create or replace the operator's text. Returns the row."""
    from apps.integrations.models_legal import PlatformLegalPage
    if read_at is not NOT_CHECKED:
        list(PlatformLegalPage.objects.select_for_update().filter(slug=slug))
        shown = resolve(slug, language=language or None)["updated_at"]  # the page the editor was given
        _refuse_stale(read_at, shown)
    row, created = PlatformLegalPage.objects.update_or_create(
        slug=slug, language=language, defaults={"markdown": clean_markdown(markdown)})
    if not created and read_at is None:  # written between the check and this save
        raise LegalPageStale()
    return row


@transaction.atomic
def reset_platform_page(slug, language, read_at=NOT_CHECKED) -> bool:
    """Remove the operator's text. The history keeps no copy, so a text saved since `read_at` is not removed."""
    from apps.integrations.models_legal import PlatformLegalPage
    if read_at is not NOT_CHECKED:
        row = next((row for row in PlatformLegalPage.objects.select_for_update().filter(slug=slug)
                    if row.language == language), None)
        _refuse_stale(read_at, row and row.updated_at)
    return bool(PlatformLegalPage.objects.filter(slug=slug, language=language).delete()[0])


@transaction.atomic
def set_space_override(makerspace, slug, markdown, read_at=NOT_CHECKED) -> str:
    """Store (or, when blank, remove) a space's own text in `branding_config`; the caller wraps the audit."""
    text = clean_markdown(markdown)
    # NO KEY UPDATE, admitted first: a plain FOR UPDATE also blocks every insert that references the space.
    locked = lock_makerspace(makerspace.pk, role="write", no_key=True)
    branding = dict(locked.branding_config or {})
    pages = dict(branding.get(BRANDING_KEY) or {})
    _refuse_stale(read_at, _stamp(pages.get(slug)))
    if text:
        current = pages.get(slug)
        if not isinstance(current, dict) or current.get("markdown") != text:
            pages[slug] = {"markdown": text, "updated_at": timezone.now().isoformat()}
    else:
        pages.pop(slug, None)
    if pages:
        branding[BRANDING_KEY] = pages
    else:
        branding.pop(BRANDING_KEY, None)
    makerspace.branding_config = branding
    makerspace.save(update_fields=["branding_config", "updated_at"])
    return text
