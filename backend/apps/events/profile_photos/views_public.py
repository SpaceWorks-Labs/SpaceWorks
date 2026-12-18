import hashlib
from datetime import timedelta

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .models import EventMemberCard
from .policy import public_profile
from .selection_workflow import source_revision
from .snapshot import prepare_photo
from .views import ERRORS, private


class PublicPhotoThrottle(AnonRateThrottle):
    rate = "60/min"


class PublicCardPhotoView(APIView):
    permission_classes = [AllowAny]
    # No authentication: AnonRateThrottle skips signed-in callers, so a bearer would lift the limit.
    authentication_classes = []
    throttle_classes = [PublicPhotoThrottle]

    def finalize_response(self, request, response, *args, **kwargs):
        return private(super().finalize_response(request, response, *args, **kwargs))

    @extend_schema(tags=["Event presentation"], summary="Get a public event card photo",
                   responses={(200, "image/png"): OpenApiTypes.BINARY, **ERRORS})
    def get(self, request, public_token, card_public_id):
        cards = EventMemberCard.objects.select_related("presentation__event__makerspace").filter(
            public_id=card_public_id, presentation__event__public_token=public_token,
        )
        card = cards.first()
        if card is None:
            raise NotFound()
        from apps.makerspaces.public_profile_access import _request_tenant_ids
        if any(pk != card.presentation.event.makerspace_id for pk in _request_tenant_ids(request)):
            raise NotFound()
        selected = public_profile(card.presentation, card.scope)
        if not selected or not selected[0].avatar_key:
            raise NotFound()
        photo = prepare_photo(selected[0])
        from apps.events.credentials.streaming import private_bytes

        def authorize():
            fresh = cards.first()
            current = public_profile(fresh.presentation, fresh.scope) if fresh else None
            profile = current[0] if current else None
            if (not profile or profile.pk != photo.profile_id or profile.membership_id != photo.membership_id
                    or not profile.avatar_key or source_revision(profile) != photo.source_revision
                    or hashlib.sha256(profile.avatar_key.encode()).hexdigest() != photo.source_key_digest):
                raise NotFound()

        return private_bytes(request, photo.pixels, authorize=authorize,
            expires_at=timezone.now()+timedelta(minutes=2), mime="image/png", locator_key=f"event-card:{card.public_id}")
