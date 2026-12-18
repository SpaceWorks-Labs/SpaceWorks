"""A streamed staff export admits every batch of rows itself.

``runtime_responses.http_entry`` pulls each chunk of a streaming response inside a fresh strict
scope that holds no request grant, so rows read lazily (encrypted guest names, emails, phones)
would be refused. Each batch re-runs the same live staff-authority read admission the JSON list
used at request time, bound to this event, then reads its rows; the grant ends with the batch.
"""
BATCH = 100
_END = object()


def admitted_batches(event, actor, permission, chunks):
    """Yield ``chunks`` (bytes) joined per batch, each batch read under a fresh read admission."""
    from apps.accounts.pii_presentation import require_pii_access
    from apps.encryption.events_admission import grant_scope
    from . import event_authority
    from .event_permissions import MANAGE_REGISTRATIONS
    from .judging.feature import SAVED_VIEWS, require_capability
    from .services_capabilities import admit_capabilities
    from .services_preflight import fresh_actor

    def standing(fresh):
        live_actor = fresh_actor(actor)
        event_authority.require(live_actor, fresh, permission)
        require_capability(fresh, SAVED_VIEWS)
        if permission == MANAGE_REGISTRATIONS:
            require_pii_access(live_actor, fresh.makerspace_id)

    source = iter(chunks)
    while True:
        batch = []
        with grant_scope():
            admit_capabilities(event, "services_capabilities.authority_read", actor=actor, revalidate=standing)
            for _ in range(BATCH):
                chunk = next(source, _END)
                if chunk is _END:
                    break
                batch.append(chunk)
            else:
                chunk = None
        if batch:
            yield b"".join(batch)
        if chunk is _END:
            return
