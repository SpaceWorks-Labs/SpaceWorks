"""Gunicorn worker recycling for prometheus-client's shared worker directory."""
import os

# Gunicorn's default access line without the query string or referrer (both carry addresses and grants), plus the response's X-Request-ID, so an access line can be joined to the
# application's log lines for the same request.
access_log_format = (
    '%(h)s %(l)s %(u)s %(t)s "%(m)s %(U)s %(H)s" %(s)s %(b)s "%(a)s" request_id=%({x-request-id}o)s'
)


def when_ready(server):
    # Once per server start, in the master: recycled workers do not repeat it (decision 2416).
    from config.mail_security import UNSET, smtp_security

    warning = smtp_security(os.environ.get("EMAIL_USE_TLS", UNSET), os.environ.get("EMAIL_USE_SSL", ""),
                            os.environ.get("EMAIL_PORT") or "587")[2]
    if warning:
        server.log.warning(warning)


def child_exit(server, worker):
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        from prometheus_client import multiprocess
        multiprocess.mark_process_dead(worker.pid)


def on_starting(server):
    # Called once by a fresh master before importing the WSGI app. Never use --preload.
    # emptyDir survives a container restart, so old process files must be retired.
    directory = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    if directory:
        import re
        from pathlib import Path
        path = Path(directory)
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.is_symlink():
            raise RuntimeError("Metrics directory must not be a symlink.")
        for child in path.iterdir():
            if re.fullmatch(r"(?:counter|histogram|summary|gauge_[a-z]+)_[0-9]+\.db", child.name):
                child.unlink()


def post_worker_init(worker):
    # Gunicorn's error log has its own handlers ("Error handling request <address>" with a traceback).
    import logging

    from config.log_setup import RedactingFormatter

    for handler in logging.getLogger("gunicorn.error").handlers:
        current = handler.formatter
        handler.setFormatter(RedactingFormatter(current._fmt if current else None, current.datefmt if current else None))
