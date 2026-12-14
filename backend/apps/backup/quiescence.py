"""Pause queued writers when object storage cannot supply immutable versions."""

from celery import current_app
from django.conf import settings


BACKUP_TASKS = frozenset({
    "apps.backup.tasks.run_backup_archive_task",
    "apps.backup.tasks.scheduled_deployment_backup_task",
})


class QuiescenceError(RuntimeError):
    pass


def pause_worker_consumers():
    if settings.CELERY_TASK_ALWAYS_EAGER:
        return False
    replies = current_app.control.cancel_consumer(
        current_app.conf.task_default_queue or "celery",
        reply=True,
        timeout=5,
    )
    if not replies:
        raise QuiescenceError("No Celery worker acknowledged the backup write pause.")
    return True


def assert_workers_drained():
    if settings.CELERY_TASK_ALWAYS_EAGER:
        return
    active = current_app.control.inspect(timeout=5).active()
    if active is None:
        raise QuiescenceError("Celery worker activity could not be inspected.")
    writers = [
        task.get("name", "")
        for tasks in active.values()
        for task in tasks
        if task.get("name") not in BACKUP_TASKS
    ]
    if writers:
        raise QuiescenceError(
            "Background writers did not drain before the backup snapshot: "
            + ", ".join(sorted(set(writers)))
        )


def resume_worker_consumers(paused):
    if not paused:
        return
    current_app.control.add_consumer(
        current_app.conf.task_default_queue or "celery",
        reply=True,
        timeout=5,
    )


def purge_restore_broker():
    """Discard ready and reserved messages with restore writers stopped."""
    if settings.CELERY_TASK_ALWAYS_EAGER:
        return
    from kombu.utils.json import loads

    try:
        with current_app.connection_for_write() as connection:
            if connection.transport.driver_type != "redis":
                raise QuiescenceError("This restore cannot safely purge its broker transport.")
            channel = connection.default_channel
            queues = current_app.amqp.queues
            bindings = {(queue.exchange.name, queue.routing_key) for queue in queues.values()}
            bindings.update(("", name) for name in queues)
            with channel.conn_or_acquire() as client:
                for tag, raw in client.hscan_iter(channel.unacked_key):
                    _, exchange, routing_key = loads(raw)
                    if (exchange, routing_key) in bindings:
                        with client.pipeline() as pipe:
                            pipe.hdel(channel.unacked_key, tag)
                            pipe.zrem(channel.unacked_index_key, tag)
                            pipe.execute()
                for name in queues:
                    channel.queue_purge(queue=name)
    except Exception:
        raise QuiescenceError("The restore could not purge its pending broker tasks.") from None
