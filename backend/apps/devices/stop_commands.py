"""Which adapter commands only stop, and what a stop cancels.

A stop is ``pause``, ``cancel``, ``cancel_job``, power off or ``clear``. It ends every earlier start of the same target that the
adapter has not confirmed: without that, a power-on whose lease ran out goes back to the queue and reaches the
machine after the power-off.
"""

#: The result code of everything a later stop ended.
SUPERSEDED = "superseded"


def is_stop(capability, command, params):
    if capability == "control":
        return command in ("pause", "cancel") or (command == "power" and params.get("on") is False)
    if capability == "job.dispatch":
        return command == "cancel_job"
    if capability == "locate.calibrate":
        return command == "clear"
    return capability == "locate.indicate" and command == "indicate" and params.get("mode") == "clear"


def is_cancelled_by(stop, start):
    """Whether ``stop`` (a stop command) ends the earlier command ``start`` of the same target."""
    if stop.capability == "job.dispatch":
        return False  # it calls back one job (``stop_jobs``), not a command
    if stop.capability == "control":
        return start.capability == "control" and (
            start.command == "resume" or (start.command == "power" and start.params.get("on") is not False))
    return start.capability in ("locate.calibrate", "locate.indicate") and not is_stop(
        start.capability, start.command, start.params)
