"""The stored type of a file that an archive brings. An archive may name any type, and a browser runs some of them
when a link serves the file with it. A file keeps the named type only when the upload of its own kind allows that
type; otherwise it is stored as unknown, which only downloads. The bytes stay as they are."""
from django.apps import apps
from django.conf import settings

from apps.backup.capture_managers import every_row

OBJECT_KEY, PHOTO_KEY, LOGO_KEY = "object_key", "photo_object_key", "branding_logo_key"


def _photos(_row):
    return settings.EVIDENCE_ALLOWED_MIME


def _public_pictures(_row):
    return settings.PUBLIC_IMAGE_ALLOWED_MIME


def _machine_documents(_row):
    return settings.MACHINE_DOC_ALLOWED_MIME


def _evidence(row):
    from apps.evidence.image_validation import RECEIPT_EXTRA_MIME

    receipt = row.evidence_type == "receipt"
    return (*settings.EVIDENCE_ALLOWED_MIME, *(RECEIPT_EXTRA_MIME if receipt else ()))


def _issue_photos(_row):
    from apps.maintenance.repairs.storage import EXTENSIONS

    return EXTENSIONS


def _service_files(_row):
    from apps.maker_formats.registry import REGISTRY

    return (*settings.MACHINE_DOC_ALLOWED_MIME, *settings.PRINT_ALLOWED_MODEL_MIME,
            *settings.PRINT_ALLOWED_SCREENSHOT_MIME, *(spec.canonical_mime for spec in REGISTRY.values()))


def _submissions(row):
    """What ``resolve_spec`` accepts for this extension."""
    from apps.maker_formats.registry import REGISTRY

    specs = [spec for (extension, _), spec in REGISTRY.items() if extension == row.extension]
    return {"application/octet-stream", *(mime for spec in specs for mime in (spec.canonical_mime, *spec.mime_aliases))}


def _application_files(_row):
    from apps.makerspaces.models_application_files import READY_MIMES

    return READY_MIMES


def _stage_files(_row):
    from apps.events.staged_forms.file_validation import MIMES

    return MIMES


def _finance_files(_row):
    from apps.payments.event_payouts.attachment_policy import MIME_EXTENSIONS

    return MIME_EXTENSIONS


def _certificates(_row):
    from apps.evidence.image_validation import PDF_MIME

    return (PDF_MIME,)


def _artwork(_row):
    return ("image/png",)  # every artwork is converted to PNG before it is stored


# Every kind of row that names a private file of a moved space: (model, field) -> what its upload allows.
PRIVATE_KINDS = {
    ("evidence.EvidencePhoto", OBJECT_KEY): _evidence,
    ("maintenance.IssuePhoto", OBJECT_KEY): _issue_photos,
    ("makerspaces.MemberCard", PHOTO_KEY): _photos,
    ("id_programmes.IdProgrammeCard", PHOTO_KEY): _photos,
    ("events.EventIdCard", PHOTO_KEY): _photos,
    ("card_designs.CardDesignAsset", OBJECT_KEY): _artwork,
    ("warranty.WarrantyDocument", OBJECT_KEY): lambda _row: settings.WARRANTY_DOC_ALLOWED_MIME,
    ("procurement.ToBuyReceipt", OBJECT_KEY): lambda _row: settings.PROCUREMENT_RECEIPT_ALLOWED_MIME,
    ("maintenance.MaintenanceLogDocument", OBJECT_KEY): _machine_documents,
    ("machines.MachineDocument", OBJECT_KEY): _machine_documents,
    ("machines.MachineTypeDocument", OBJECT_KEY): _machine_documents,
    ("machines.ServiceRequestFile", OBJECT_KEY): _service_files,
    ("events.SubmissionAsset", OBJECT_KEY): _submissions,
    ("events.HackathonParticipantAsset", OBJECT_KEY): _submissions,
    ("events.StageFormAsset", OBJECT_KEY): _stage_files,
    ("payments.FinanceAttachment", OBJECT_KEY): _finance_files,
    ("makerspaces.MembershipApplicationFile", OBJECT_KEY): _application_files,
    ("events.EventAttendanceCertificate", OBJECT_KEY): _certificates,
    ("events.EventCertificateArtwork", OBJECT_KEY): _artwork,
    ("events.EventCertificateLibraryArtwork", OBJECT_KEY): _artwork,
    ("events.EventPageAsset", OBJECT_KEY): _public_pictures,
    ("bookings.BookingResourcePageAsset", OBJECT_KEY): _public_pictures,
    ("bookings.BookableSpacePhoto", OBJECT_KEY): _public_pictures,
    ("makerspaces.MakerspacePublicPageAsset", OBJECT_KEY): _public_pictures,
    ("payments.PaymentDocument", LOGO_KEY): _public_pictures,
}


def stored_type(bucket_kind, key, claimed):
    """``claimed`` without its parameters when allowed, else "" (the copy then stays of unknown type)."""
    named = str(claimed or "").split(";", 1)[0].strip().lower()
    if not named:
        return ""
    if bucket_kind == "public_image":
        return named if named in settings.PUBLIC_IMAGE_ALLOWED_MIME else ""
    allowed = [set(rule(row)) for row, rule in _rows_naming(key)]
    if not allowed:  # a file no row names is served by nothing: the usual documents and pictures only
        allowed = [set(settings.WARRANTY_DOC_ALLOWED_MIME)]
    return named if all(named in kind for kind in allowed) else ""


def _rows_naming(key):
    for (label, field), rule in PRIVATE_KINDS.items():
        try:
            model = apps.get_model(label)
        except LookupError:  # a removed module has no rows
            continue
        for row in every_row(model).filter(**{field: key}):
            yield row, rule
