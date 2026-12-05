"""Round 13 shard 06 (decisions 760, 898): Beat references of thin tasks whose task function is not itself a census row.

The family mechanism (``d04_family.derive_family``) credits a Beat entry only through its task FUNCTION, so a task that is not a census operation can never lend that
credit even when its single service call is already proven. Each entry here is the same two reviewed adapters the family would have run, applied to the Beat key itself:
the task is a thin wrapper (``d04_delegation.thin_wrapper``: ONE service call, forwarding only constants / its own parameters, adding no clock of its own), the Beat name
resolves to exactly that task, and the wrapper's TARGET carries a real persisted boundary proof (asserted against the registry when the case runs, so a target that loses
its proof fails this row too).
"""

_TASKS = {
    "apps.devices.tasks.adapter_media_sweep_task": "apps/devices/tasks.py::adapter_media_sweep_task",
    "apps.devices.tasks.adapter_safety_sweep_task": "apps/devices/tasks.py::adapter_safety_sweep_task",
    "apps.devices.tasks.scan_offline_devices_task": "apps/devices/tasks.py::scan_offline_devices_task",
    "apps.devices.tasks.purge_adapter_recordings_task": "apps/devices/tasks.py::purge_adapter_recordings_task",
    "apps.integrations.tasks_messaging.sweep_messaging_task": "apps/integrations/tasks_messaging.py::sweep_messaging_task",
    "apps.presence.tasks.expire_presence_sessions_task": "apps/presence/tasks.py::expire_presence_sessions_task",
}


def _beat_of_thin_task(task, function_key):
    def run(scenario, patch):
        import tests.census.registry_census_D04 as registry
        from tests.census.adapters import d04_delegation as delegation
        from tests.census.adapters.d04_family import beat_adapter, delegation_adapter
        found = delegation.thin_wrapper(function_key)
        assert found is not None, function_key
        assert delegation.beat_function(task) == function_key, task
        assert found.target in registry.CASES, (task, found.target)
        delegation_adapter(found)(scenario, patch)
        beat_adapter(task, function_key)(scenario, patch)
    return run


CASES = {"beat::" + task: _beat_of_thin_task(task, function_key) for task, function_key in _TASKS.items()}
