from collections.abc import Mapping

from drf_spectacular.utils import OpenApiResponse
from rest_framework.permissions import BasePermission, SAFE_METHODS

from apps.accounts.reauthentication import require_recent_reauth


AUTH_ERRORS = {
    401: OpenApiResponse(description="Authentication is required."),
    403: OpenApiResponse(description="The authenticated actor is not authorized."),
}

VALIDATION_ERROR = OpenApiResponse(description="The request is invalid for the current lifecycle state.")
NOT_FOUND = OpenApiResponse(description="The requested resource does not exist in the actor's scope.")
REAUTH_ERRORS = {**AUTH_ERRORS, 403: OpenApiResponse(
    description="Not authorized, or recent re-authentication is required (recent_reauth_required).",
)}


class RecentRecoveryReauthentication(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        if getattr(view, "allow_abort_without_reauth", False):
            body = request.data
            if isinstance(body, Mapping) and body.get("decision") == "abort":
                return True
        require_recent_reauth(request)
        return True

