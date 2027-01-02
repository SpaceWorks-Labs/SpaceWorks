"""All-in-one supervisor clears its shared metrics directory once before both masters."""
from config.gunicorn_metrics import access_log_format, child_exit, post_worker_init  # noqa: F401
