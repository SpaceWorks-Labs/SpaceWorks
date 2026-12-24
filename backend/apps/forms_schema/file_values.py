"""Closed file references. Domain adapters own authorization and attachment."""
import re
from django.utils.translation import gettext, ngettext
from .profile_fields import ProfileValueError
from apps.constants import MAX_SAFE_JSON_INTEGER

PURPOSES = {"stage": "stage_form_file", "claim": "reimbursement_receipt",
            "payee": "reimbursement_payee_document", "application": "application_form_file"}
# Files that must be flagged `sensitive` (owner + finance only). An application upload is a private identity or
# supporting document, so it never reaches organizers/reviewers through the disclosure flags.
FINANCE_PURPOSES = frozenset(PURPOSES.values()) - {"stage_form_file"}
# Closed MIME allow-list a question may narrow to; the domain's upload provider enforces it against the sniffed bytes.
FILE_MIME_TYPES = ("application/pdf", "image/jpeg", "image/png", "image/webp")


def file_schema(raw):
    if (not isinstance(raw, dict) or not {"purpose", "max_files", "max_bytes_each"} <= set(raw)
            or set(raw) - {"purpose", "max_files", "max_bytes_each", "mime_types"}
            or not isinstance(raw["purpose"], str) or raw["purpose"] not in PURPOSES.values()
            or type(raw["max_files"]) is not int or not 1 <= raw["max_files"] <= 5
            or type(raw["max_bytes_each"]) is not int or not 1 <= raw["max_bytes_each"] <= 10_485_760):
        raise ProfileValueError("Configure a supported file purpose, 1–5 files and at most 10 MiB each.")
    mime = raw.get("mime_types")
    if "mime_types" in raw and (not isinstance(mime, list) or not 1 <= len(mime) <= len(FILE_MIME_TYPES)
                                or any(m not in FILE_MIME_TYPES for m in mime) or len(set(mime)) != len(mime)):
        raise ProfileValueError("Choose allowed file types from PDF, JPEG, PNG and WebP.")
    return dict(raw)


def normalize_files(question, value):
    limit = question["file"]["max_files"]
    if not isinstance(value, list) or len(value) > limit:
        raise ProfileValueError(ngettext("Add at most %(count)s file.", "Add at most %(count)s files.", limit) % {"count": limit})
    result, seen = [], set()
    for ref in value:
        if (not isinstance(ref, dict) or set(ref) != {"asset_id", "generation", "sha256"}
                or any(type(ref[key]) is not int or not 1 <= ref[key] <= MAX_SAFE_JSON_INTEGER
                       for key in ("asset_id", "generation"))
                or not isinstance(ref["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", ref["sha256"])
                or ref["asset_id"] in seen):
            raise ProfileValueError(gettext("Add each file once and wait until it is ready."))
        seen.add(ref["asset_id"])
        result.append(dict(ref))
    return result


def resolve_files(question, value, resolver):
    """Resolver must recheck owner/event/question/purpose/readiness/hash/size/MIME.

    It raises ProfileValueError on refusal. This pure preparation step never
    attaches bytes; the domain rechecks and attaches once inside its transaction.
    """
    if resolver is None:
        raise ProfileValueError(gettext("This form cannot take files."))
    for reference in value:
        if resolver(question=question, reference=dict(reference)) is not True:
            raise ProfileValueError(gettext("This file cannot be used here. Upload it again."))
