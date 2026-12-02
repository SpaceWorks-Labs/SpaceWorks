"""Decision 591(g): test setup that reaches events-owned engines through the REAL admission.

Never a bypass: setup enters a fresh strict scope and runs the complete shared live
admission (``admit_capabilities``: fresh actor, the named command's authority and its
switches) exactly as production does, then calls the engine. Preparation that must
outlive the setup (held before a rollback-only probe transaction) keeps only its
prepared material; the setup's grant ends before the test sends any request, so a
request never borrows it.
"""
from contextlib import ExitStack, contextmanager


def _admission(event, actor, *, command, permission=None, revalidate=None, context=None):
    """Staff setup revalidates ``permission``; owner setup passes its own standing check."""
    from apps.encryption.events_admission import grant_scope, strict_scope
    from apps.events import event_authority
    from apps.events.services_capabilities import admit_capabilities
    from apps.events.services_preflight import fresh_actor

    if revalidate is None:
        def revalidate(fresh):
            event_authority.require(fresh_actor(actor), fresh, permission)
    stack = ExitStack()
    stack.enter_context(strict_scope(fresh=True))
    stack.enter_context(grant_scope())
    try:
        admit_capabilities(event, command, actor=actor, revalidate=revalidate, context=context)
    except BaseException:
        stack.close()
        raise
    return stack


@contextmanager
def admitted(event, actor, *, command, permission=None, revalidate=None, context=None):
    """Run engine calls inside one live admission of ``command`` for ``actor``."""
    with _admission(event, actor, command=command, permission=permission, revalidate=revalidate, context=context):
        yield


@contextmanager
def admitted_preparation(event, actor, *, tenants, command="services_registration_state.approve_registration",
                         permission="manage_registrations"):
    """Hold tenant keys and event credentials prepared under a live admission, then drop the grant.

    The engines are real strict entries, so their own scope cannot stay open around a
    request without leaking strict mode into a non-events (admin_api) view. Only the
    prepared material is carried forward - exactly what the context managers hold -
    and every later use is re-checked against the request's OWN admission.
    """
    from apps.encryption import preparation as tenant_keys
    from apps.events.credentials import preparation as credentials

    with admitted(event, actor, command=command, permission=permission):
        with tenant_keys.prepare_tenants(tenants), credentials.prepare_event_credentials([event.pk]):
            held = tenant_keys._prepared.get(), credentials._held.get()
    keys_token, credentials_token = tenant_keys._prepared.set(held[0]), credentials._held.set(held[1])
    try:
        yield
    finally:
        credentials._held.reset(credentials_token)
        tenant_keys._prepared.reset(keys_token)
