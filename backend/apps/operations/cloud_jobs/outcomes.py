"""Domain sweeps may report isolated failures instead of raising on the first row."""


from django.core.checks import Error, register
from django.utils.module_loading import import_string


@register()
def check_reconcile_hooks(app_configs, **kwargs):
    from .catalog import all_declarations

    errors = []
    for task in all_declarations():
        if task.idempotent:
            continue
        try:
            hook = import_string(task.reconcile_hook)
        except ImportError:
            hook = None
        if not callable(hook):
            errors.append(Error(f"{task.key} must declare a reconciliation hook.", id="operations.E006"))
    return errors


class TaskReportedFailure(Exception):
    pass


def require_success(result):
    if isinstance(result, dict) and type(result.get("failed")) is int and result["failed"] > 0:
        raise TaskReportedFailure()
    return result
