"""Share/sitemap adapters for the always-on card (549), with live minor safeguards."""

from django.conf import settings
from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from .public_profile_card import public_card, resolve_card_handle
from .models_account_profile import AccountProfile
from .models_profiles import PublicHandle
from .public_profile_access import _request_tenant_ids
from .public_profile_cache import remember_share_card
from .public_profile_views import PublicProfileBase, ERRORS
from .website_serving import PublicCard, share_response


def profile_url(handle):
    origin = (settings.PUBLIC_APP_BASE_URL or "http://localhost:5000").rstrip("/")
    return f"{origin}/@{handle}"


class PublicProfileShareView(PublicProfileBase):
    @extend_schema(tags=["Public profiles"], auth=[], responses={
        (200, "text/html"): OpenApiResponse(str, description="Live-gated OG/Twitter share metadata."),
        302: OpenApiResponse(description="Redirect to the current public handle."), **ERRORS,
    })
    def get(self, request, handle):
        self.cache_headers()
        current, redirected = resolve_card_handle(handle, request)
        profile = AccountProfile.objects.filter(user_id=current.user_id).first()
        from .account_profile_minors import is_minor_account
        if is_minor_account(current.user):
            # Keep the separate H4 crawler/index safeguard; the JSON card is still available.
            raise NotFound()
        if redirected:
            return Response(status=302, headers={"Location": f"/share/profiles/{current.handle}/"})
        payload = public_card(current)
        card = PublicCard(
            title=payload["display_name"], description=payload.get("bio", ""),
            url=profile_url(current.handle), image_url=payload["avatar_url"],
            date="", location="", availability="", audience_label="Public maker profile",
            revision=f"{profile.updated_at.isoformat() if profile else ''}:{current.changed_at.isoformat()}",
        )
        response = share_response(card)
        remember_share_card(f"acct:{current.user_id}", card)
        return response


def sitemap_profile_urls(request, *, spaces=None):
    """Bulk and live: a fixed number of queries however many members the spaces have, and nothing cached,
    so a hidden, restricted or underage person is gone from the very next sitemap."""
    from .account_profile_minors import minor_account_ids
    from .account_profile_read import account_is_listable
    from .account_profile_spaces import listed_person_ids, _public_space
    from .models import Makerspace

    try:
        scopes = set(_request_tenant_ids(request))
    except NotFound:
        # An unscoped host or origin publishes no profiles; it must not 404 the shared sitemap.
        return
    if len(scopes) > 1:
        return
    allowed = Makerspace.objects.filter(pk__in=scopes) if scopes else spaces
    if allowed is None:
        allowed = Makerspace.objects.all()
    # The card's live public membership rules, on tenant Hosts AND Origins.
    people = listed_person_ids([space.pk for space in allowed if _public_space(space)])
    minors = minor_account_ids(people)  # H4: minors are never indexed
    for claim in PublicHandle.objects.filter(user_id__in=people, user__account_profile__isnull=False).select_related(
            "user").order_by("user_id").iterator(chunk_size=2000):
        if claim.user_id not in minors and account_is_listable(claim.user):
            yield profile_url(claim.handle)
