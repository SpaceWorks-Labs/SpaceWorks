"""Persona-events F14: which partner space a registration came through, as the host's staff see it."""


def came_via(registration, host_space_id=None):
    """The partner space's name, or None when the person registered through the host's own space.

    Read only from host-side staff surfaces (the guest list and its CSV); no partner-facing view adds it.
    """
    via_id = registration.registered_via_makerspace_id
    if via_id is None or via_id == (host_space_id or registration.event.makerspace_id):
        return None
    return registration.registered_via_makerspace.name
