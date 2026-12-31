"""An EMAIL_USE_SSL that is ignored: say what to set in `manage.py check` (decision 2416).

Only that command: Django runs its checks before every other command too, scheduled ones included, several a minute
without Redis. The web server says it once when it starts (`config/gunicorn_metrics.py`).
"""
import sys

from django.conf import settings
from django.core import checks


@checks.register()
def tls_and_ssl_check(app_configs=None, **_kwargs):
    warning = getattr(settings, "EMAIL_SECURITY_WARNING", "")
    if not warning or sys.argv[1:2] != ["check"]:
        return []
    return [checks.Warning(warning, id="integrations.W2416")]
