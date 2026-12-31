"""Both EMAIL_USE_TLS and EMAIL_USE_SSL on: say what to set, at start and in `manage.py check` (decision 2416)."""
import logging

from django.conf import settings
from django.core import checks

from config.mail_security import BOTH

logger = logging.getLogger(__name__)


@checks.register()
def tls_and_ssl_check(app_configs=None, **_kwargs):
    if not getattr(settings, "EMAIL_TLS_AND_SSL", False):
        return []
    return [checks.Warning(BOTH, id="integrations.W2416")]


def warn_at_start():
    """The web and worker processes never run system checks, so the log says it too."""
    if getattr(settings, "EMAIL_TLS_AND_SSL", False):
        logger.warning(BOTH)
