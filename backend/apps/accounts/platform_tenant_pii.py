"""Presentation masking for the superadmin inside a makerspace's staff routes.

Owner decisions #111 Q12 and #114: the superadmin reads a space's PII only while a PII
window on that space is open. #115 opens every Space-Manager route to the superadmin, so
this is the net under those routes: after the view has built its response and before it
renders, person-identifying values are replaced for a superadmin without a window. It is
presentation only -- workflows, mail and audit keep the real values -- and it never runs
for anyone but an admitted platform superadmin (`platform_tenant_surface.admits`).

Keys are matched by name. DIRECT keys always identify a person. GENERIC keys (`name`,
`note`, `subject`, ...) are masked only inside a dict that also carries a non-empty
DIRECT key, i.e. a person record such as a booking or a registration. A masked value
must never come back as data, so a JSON write carrying the mask is refused.
"""

from django.utils.translation import gettext
from django.http.request import RawPostDataException
from rest_framework.exceptions import ValidationError

from apps.accounts import pii_seam
from apps.accounts.pii_seam import MASK

DIRECT_KEYS = frozenset("""
email phone phone_e164 first_name last_name display_name
requester_username requester_name requester_email requester_phone
requester_contact_email requester_contact_phone contact_name contact_email contact_phone
to_email printed_name recipient_name member_name member_display_name member_email
user_email user_display_name booker_name inviter_name invite_email applicant_email
applicant_phone client_email payout_email anonymous_contact_email candidate_destination
answers_snapshot profile_snapshot application_answers custom_answers form_answers person_display
user_name requester_display borrower_display holder_name holder_email guest_name guest_email payer_name
reporter_name reporter_email involved_name involved_note donor_name donor_email donor_note buyer_name buyer_email
attendee_name attendee_email collected_by_name collector_name claimed_by_name claim_requested_by_name claim_note
guardian_name guardian_email guardian_phone guardian_account_name guardian_account_email dependent_name signed_name current_consent_signer
emergency_contact_name emergency_contact_phone voter_name invitee_email sent_to_email member_note
""".split())
# `sponsor_name` is a company on an event and a member next to a guest's name, so it is only a person in company.
GENERIC_KEYS = frozenset("name note notes subject text_body html_body body remark sponsor_name".split())
_SPACES_ATTR = "_platform_tenant_spaces"
_JSON = "application/json"
# The mask arrives either as raw UTF-8 or as JSON \u escapes.
_MASK_BYTES = (MASK.encode(), MASK.encode("unicode_escape"))


def _django_request(request):
    return getattr(request, "_request", request)


def remember_spaces(request, targets, viewer):
    """Mark the request as a superadmin tenant request over these makerspaces.

    The admitted viewer is kept with it: masking decides on the account that passed the
    surface rule, never on whatever `request.user` holds by the time the response renders.
    """
    setattr(_django_request(request), _SPACES_ATTR, (frozenset(targets or ()), viewer))


def admitted_spaces(request):
    admitted = getattr(_django_request(request), _SPACES_ATTR, None)
    return None if admitted is None else admitted[0]


def refuse_masked_write(request):
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    raw = _django_request(request)
    if not (raw.content_type or "").startswith(_JSON):
        return
    try:
        body = raw.body
    except RawPostDataException:  # already streamed by an earlier reader; nothing to inspect
        return
    if any(marker in body for marker in _MASK_BYTES):
        raise ValidationError({"detail": gettext("Open personal data access for this space before you save personal data."),
                               "code": "pii_access_required"})


def _filled(value):
    return value not in (None, "", [], {})


def _blank(value):
    if isinstance(value, dict):
        return {}
    if isinstance(value, (list, tuple)):
        return []
    return MASK if isinstance(value, str) else value


class _Masker:
    def __init__(self, viewer, targets):
        self.viewer = viewer
        self.targets = targets
        self.default = next(iter(targets)) if len(targets) == 1 else None
        self.cache = {}
        self.masked = False

    def visible(self, space):
        if space not in self.targets:
            return False
        if space not in self.cache:
            # Through the module, so the merge seam (and a test window) is the one answer.
            self.cache[space] = pii_seam.pii_visible(self.viewer, space)
        return self.cache[space]

    def walk(self, data, space):
        if isinstance(data, list):
            for item in data:
                self.walk(item, space)
        elif isinstance(data, dict):
            explicit = data.get("makerspace_id", data.get("makerspace"))
            if type(explicit) is int:
                space = explicit
            self.mask_row(data, space)
            for value in data.values():
                if isinstance(value, (dict, list)):
                    self.walk(value, space)

    def mask_row(self, row, space):
        direct = [key for key in row if key in DIRECT_KEYS and _filled(row[key])]
        if "username" in row and _filled(row.get("display")):  # `{id, username, display}`: a person by another key
            direct.append("display")
        if not direct or self.visible(space):
            return
        for key in (*direct, *(key for key in row if key in GENERIC_KEYS and _filled(row[key]))):
            row[key] = _blank(row[key])
        self.masked = True


def mask_response(request, response):
    admitted = getattr(_django_request(request), _SPACES_ATTR, None)
    data = getattr(response, "data", None)
    if admitted is None or not isinstance(data, (dict, list)):
        return response
    masker = _Masker(admitted[1], admitted[0])
    masker.walk(data, masker.default)
    if masker.masked:
        response["X-PII-Masked"] = "1"
    return response


class PlatformTenantPiiMiddleware:
    """Runs `mask_response` on DRF responses before they render."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_template_response(self, request, response):
        return mask_response(request, response)
