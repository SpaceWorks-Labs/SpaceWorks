"""An EMAIL_USE_SSL that is ignored: say what to set, at start and in `manage.py check` (decision 2416)."""
import logging

from django.conf import settings
from django.core import checks

logger = logging.getLogger(__name__)


@checks.register()
def tls_and_ssl_check(app_configs=None, **_kwargs):
    warning = getattr(settings, "EMAIL_SECURITY_WARNING", "")
    return [checks.Warning(warning, id="integrations.W2416")] if warning else []


def warn_at_start():
    """The web and worker processes never run system checks, so the log says it too."""
    if warning := getattr(settings, "EMAIL_SECURITY_WARNING", ""):
        logger.warning(warning)
