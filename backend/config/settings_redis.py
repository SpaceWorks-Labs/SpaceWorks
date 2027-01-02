"""Celery's Redis transport and prefork limits, applied after profile selection.

Applied in ``config/settings.py`` after the cloud task profile has had its say, so the URLs here are
the ones the worker actually uses. See ``docs/architecture/redis.md``.
"""

import ssl
from urllib.parse import parse_qs, urlsplit

# With ``acks_late`` on the Redis transport, a message not acknowledged
# within this window is handed to another worker WHILE THE FIRST STILL RUNS IT. Celery's default
# is one hour, and a nightly backup of a large space can run longer than that. Every task is
# idempotent (docs/architecture/background-jobs.md), so this is about not doing the work twice,
# not about correctness; the cost is that a job lost with a crashed worker returns after this long
# instead of one hour, and the sweeps re-drive their own rows long before that.
VISIBILITY_TIMEOUT_SECONDS = 6 * 60 * 60

_SOCKET = {"socket_connect_timeout": 5, "socket_timeout": 30, "socket_keepalive": True}


def _tls_options(url):
    """``rediss://`` with no ``ssl_cert_reqs`` in the URL: verify the server certificate.

    Celery refuses a ``rediss://`` result backend without that parameter, and the broker's TLS
    defaults depend on the kombu version; naming it here makes both verify by default. A URL that
    states ``ssl_cert_reqs`` itself keeps exactly what it says.
    """
    parts = urlsplit(url or "")
    if parts.scheme != "rediss" or "ssl_cert_reqs" in parse_qs(parts.query):
        return None
    return {"ssl_cert_reqs": ssl.CERT_REQUIRED}


def celery_transport_settings(broker_url, result_backend, *, eager):
    if eager or not str(broker_url or "").startswith(("redis://", "rediss://")):
        return {}
    from config.settings_recovery import DATA_EXPORT_DEADLINE_SECONDS
    from config.settings_runtime import ImproperlyConfigured, env

    max_tasks = env.int("CELERY_WORKER_MAX_TASKS_PER_CHILD", default=100)
    max_memory = env.int("CELERY_WORKER_MAX_MEMORY_PER_CHILD", default=256 * 1024)
    export_grace = env.int("CELERY_DATA_EXPORT_GRACE_SECONDS", default=300)
    if min(max_tasks, max_memory, export_grace, DATA_EXPORT_DEADLINE_SECONDS) <= 0:
        raise ImproperlyConfigured("Celery child limits, export deadline and export grace must be positive integers.")

    # The export runner already enforces its own snapshot deadline. Allow time for
    # packaging, upload and rollback before the worker interrupts a stalled export.
    export_soft_limit = DATA_EXPORT_DEADLINE_SECONDS + export_grace
    export_hard_limit = export_soft_limit + 60
    minimum_visibility = max(VISIBILITY_TIMEOUT_SECONDS, export_hard_limit + 60)
    visibility_timeout = env.int("CELERY_REDIS_VISIBILITY_TIMEOUT_SECONDS", default=minimum_visibility)
    if visibility_timeout < minimum_visibility:
        raise ImproperlyConfigured(
            f"CELERY_REDIS_VISIBILITY_TIMEOUT_SECONDS must be at least {minimum_visibility} seconds."
        )
    values = {
        "CELERY_BROKER_TRANSPORT_OPTIONS": {"visibility_timeout": visibility_timeout, **_SOCKET},
        "CELERY_RESULT_BACKEND_TRANSPORT_OPTIONS": {"visibility_timeout": visibility_timeout},
        "CELERY_VISIBILITY_TIMEOUT": visibility_timeout,
        "CELERY_WORKER_MAX_TASKS_PER_CHILD": max_tasks,
        "CELERY_WORKER_MAX_MEMORY_PER_CHILD": max_memory,
        # With late acknowledgement, reserve one task per execution slot so long
        # jobs spend their visibility window running instead of waiting locally.
        "CELERY_WORKER_PREFETCH_MULTIPLIER": 1,
        "CELERY_TASK_ANNOTATIONS": {
            "apps.data_export.tasks.run_data_export_task": {
                "soft_time_limit": export_soft_limit, "time_limit": export_hard_limit,
            },
            "apps.data_export.subject_tasks.run_subject_export_task": {
                "soft_time_limit": export_soft_limit, "time_limit": export_hard_limit,
            },
        },
    }
    broker_tls = _tls_options(broker_url)
    if broker_tls:
        values["CELERY_BROKER_USE_SSL"] = broker_tls
    result_tls = _tls_options(result_backend)
    if result_tls:
        values["CELERY_REDIS_BACKEND_USE_SSL"] = result_tls
    return values
