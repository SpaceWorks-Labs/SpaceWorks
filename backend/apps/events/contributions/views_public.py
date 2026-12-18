from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from apps.events.models import Event
from apps.makerspaces.guards import require_feature
from .api_common import ProgrammeView, paginated, page_schema
from .models_roles import EventRolePosting
from .projections import posting
from .serializers import PostingSerializer, ERRORS


class VolunteerPostingPublicView(ProgrammeView):
    permission_classes = [AllowAny]

    @extend_schema(summary="List public volunteer postings",
                   auth=[], responses={200: page_schema("PublicVolunteerPostingPage", PostingSerializer), **ERRORS})
    def get(self, request, public_token):
        from apps.events.website_visibility import public_q
        from apps.makerspaces.editions import require_public_surface
        from apps.makerspaces.servability import servable_queryset

        require_public_surface("events")
        now = timezone.now()
        events = servable_queryset(Event.objects.select_related("makerspace"), relation="makerspace")
        event = get_object_or_404(events.filter(public_q(), status="published", ends_at__gte=now),
                                  public_token=public_token)
        require_feature(event.makerspace, "events.volunteering")
        rows = EventRolePosting.objects.filter(event=event, role="volunteer", visibility="public",
            state="open", opens_at__lte=now, closes_at__gt=now).order_by("pk")
        return paginated(request, rows, lambda row: posting(row, public=True))
