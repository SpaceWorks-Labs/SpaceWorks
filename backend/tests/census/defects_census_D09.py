"""Only product exceptions actually reached in census-r2/r3-01.log.

The 18 NUL failures were in text_contract's own precondition query, not in the
product validator. They are fixed as fixture failures, not invented xfails.
"""
import pytest
from django.core.exceptions import ValidationError as DjangoValidationError


class SlugLengthDefect(AssertionError):
    """Only SQLSTATE 22001 from the oversized category slug probe."""


ROOT_500 = {
    ("apps.admin_api.views_makerspaces.MakerspaceDetailView", "PATCH"),
    ("apps.admin_api.views_makerspaces.MakerspaceListCreateView", "POST"),
}
RELATION_500 = {
    ("apps.backup.views_space_restore.SpaceRestoreListCreateView", "POST"),
    ("apps.backup.views_restore.RestoreOperationListCreateView", "POST"),
}
CERTIFICATE_500 = {
    ("apps.events.views_certificate_templates.EventCertificateTemplateView", "POST"),
    ("apps.events.views_certificate_templates.EventCertificateTemplateView", "PUT"),
    ("apps.events.views_certificate_templates.EventCertificatePreviewView", "POST"),
}
TIMEZONE_500 = ROOT_500 | {
    ("apps.admin_api.views_makerspace_profile.MakerspaceProfileView", "PATCH"),
}


def decoder_case(operation, family):
    marks = []
    identity = operation.view_key, operation.method
    if family == "root" and identity in ROOT_500:
        marks.append(pytest.mark.xfail(strict=True, raises=TypeError,
            reason="CENSUS-D09-5: makerspace module guard iterates a nonobject JSON root"))
    if family in {"types", "text"} and identity in RELATION_500:
        marks.append(pytest.mark.xfail(strict=True, raises=DjangoValidationError,
            reason="CENSUS-D09-6: restore UUID relation leaks Django ValidationError"))
    if family in {"types", "text"} and identity in CERTIFICATE_500:
        marks.append(pytest.mark.xfail(strict=True, raises=ValueError,
            reason="CENSUS-D09-7: nested PrintInputSerializer scalar errors crash ReturnDict"))
    if family == "text" and identity in TIMEZONE_500:
        marks.append(pytest.mark.xfail(strict=True, raises=OSError,
            reason="CENSUS-D09-8: timezone validator leaks oversized filesystem key OSError"))
    return pytest.param(operation, id=operation.key, marks=marks)
