"""Decision 989: application-form file events. The question key and a reason only: never a file, a hash or a name."""

from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("membership.application_file_uploaded", gettext_noop("A file for an application was uploaded"),
      ("question", "by_staff")),
    P("membership.application_file_attached", gettext_noop("A file was attached to an application"),
      ("question", "by_staff")),
    P("membership.application_file_removed", gettext_noop("An application file was removed"), ("question", "reason")),
    P("membership.application_file_viewed", gettext_noop("Reviewer opened an application file"), ("question",)),
    P("membership.private_answers_viewed", gettext_noop("Private application answers viewed"), ("count",)),
)
