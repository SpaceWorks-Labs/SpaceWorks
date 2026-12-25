"""Which adapter commands only stop, and what a stop cancels.

A stop is ``pause``, ``cancel``, power off or ``clear``. It ends every earlier start of the same target that the
adapter has not confirmed: without that, a power-on whose lease ran out goes back to the queue and reaches the
machine after the power-off.
"""


def is_stop(capability, command, params):
    if capability == "control":
        return command in ("pause", "cancel") or (command == "power" and params.get("on") is False)
    return capability == "locate.indicate" and command == "indicate" and params.get("mode") == "clear"


def is_cancelled_by(stop, start):
    """Whether ``stop`` (a stop command) ends the earlier command ``start`` of the same binding."""
    if stop.capability == "control":
        return start.capability == "control" and (
            start.command == "resume" or (start.command == "power" and start.params.get("on") is not False))
    return start.capability == "locate.calibrate" or (
        start.capability == "locate.indicate" and start.params.get("mode") != "clear")
