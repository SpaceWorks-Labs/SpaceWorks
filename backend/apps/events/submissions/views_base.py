"""One HTTP privacy, nested-tenant and command-header boundary for B routes."""
from uuid import UUID
from collections.abc import Mapping
from rest_framework.views import APIView
from .errors import SubmissionError
from apps.constants import PRIVATE_NO_STORE


class PrivateSubmissionView(APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        tenant_id, event_id = kwargs.get("makerspace_id"), kwargs.get("pk")
        if event_id is not None:
            from apps.events.models import Event
            from apps.makerspaces.platform import feature_enabled
            if tenant_id is None:
                from apps.events import event_authority
                # Staff standing precedes every switch, including the base module.
                from apps.makerspaces.guards import SurfaceOff
                try:
                    event = event_authority.get_event(request.user, event_id, "view")
                except SurfaceOff:
                    # Keep this submission surface's concealed switch vocabulary.
                    raise SubmissionError("not_found", 404) from None
            else:
                event = Event.objects.select_related("makerspace").filter(pk=event_id).first()
            if tenant_id is not None and (event is None or event.makerspace_id != tenant_id):
                raise SubmissionError("not_found", 404)
            if tenant_id is not None:  # no standing on this event: the 404 an absent id gets, before the body (1204)
                from apps.events.member_standing import has_event_standing
                if not has_event_standing(request.user, event):
                    raise SubmissionError("not_found", 404)
            # Submissions belong to hackathons alone: off = 404 everywhere (decision 218).
            if event is not None and not feature_enabled(event.makerspace, "events.hackathons"):
                raise SubmissionError("not_found", 404)
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and isinstance(request.data, Mapping) and "operation_id" in request.data:
            try:
                if UUID(str(request.data["operation_id"])) != UUID(request.headers.get("Idempotency-Key", "")):
                    raise ValueError
            except (ValueError, TypeError, AttributeError):
                raise SubmissionError("idempotency_key_mismatch")

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = PRIVATE_NO_STORE
        response["Vary"] = "Cookie, Authorization"
        response["X-Content-Type-Options"] = "nosniff"
        return response
