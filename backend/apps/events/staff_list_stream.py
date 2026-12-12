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
    from apps.encryption.events_admission import grant_scope, strict_active
    from . import event_authority
    from .services_capabilities import admit_capabilities
    from .services_preflight import fresh_actor
    if not strict_active():
        yield from chunks
        return

    def standing(fresh):
        event_authority.require(fresh_actor(actor), fresh, permission)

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
