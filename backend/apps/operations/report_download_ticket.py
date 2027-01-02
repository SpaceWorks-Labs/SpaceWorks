"""One-use browser form credentials for prepared report attachments."""
from datetime import timedelta

from django.utils.translation import gettext
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.exceptions import TokenError

from apps.accounts.authentication import SpaceWorksJWTAuthentication
from apps.accounts.tokens import SpaceWorksAccessToken


class ReportDownloadToken(SpaceWorksAccessToken):
    token_type = "report_download"
    lifetime = timedelta(seconds=45)

    @classmethod
    def for_path(cls, auth, path):
        if not isinstance(auth, SpaceWorksAccessToken) or not auth.get("sid"):
            raise PermissionDenied({
                "code": "report_export_job_scope",
                "detail": gettext("Sign in again to download this report."),
            })
        token = cls()
        # Carry the original browser session and its MFA proof through the regular
        # JWT admission checks. The ticket can neither extend it nor act as a bearer.
        issued = token.payload.copy()
        token.payload.update(auth.payload)
        token.payload.update(issued)
        token["iat"] = auth["iat"]
        token["exp"] = min(token["exp"], auth["exp"])
        token["report_path"] = path
        return token


def invalid_ticket():
    return AuthenticationFailed(
        gettext("This download link has expired or has already been used."),
        code="report_download_ticket_invalid",
    )


class ReportDownloadAuthentication(SpaceWorksJWTAuthentication):
    """Installed only on POST to the attachment endpoint. Accepts the form ticket alone."""

    def authenticate(self, request):
        raw = request.data.get("ticket")
        if not isinstance(raw, str) or not raw or len(raw) > 4096:
            raise invalid_ticket()
        try:
            self.ticket = ReportDownloadToken(raw)
        except TokenError as exc:
            raise invalid_ticket() from exc
        if self.ticket.get("report_path") != request.path:
            raise invalid_ticket()
        return super().authenticate(request)

    def get_header(self, request):
        # JWTAuthentication uses the verified ticket below; there is no bearer header.
        return b"Bearer report-download-ticket"

    def get_validated_token(self, raw_token):
        return self.ticket
