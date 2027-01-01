"""Discover cross-tenant presentation source dependencies before purge row locks."""
from contextlib import ExitStack, contextmanager, nullcontext

from django.apps import apps
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext

from apps.tenant_rls.context import capability_context, current, tenant_context
from apps.transaction_guards import in_domain_transaction


def purge_dependency_scope():
    """Let the platform purge discover foreign references from a tenant-bound request."""
    binding = current()
    if binding is not None and binding.scope:
        return capability_context("platform_console", label="tenant_purge.dependencies")
    return nullcontext()


def _snapshot(tenant_id, profile_owners=None):
    try:
        model = apps.get_model("events", "EventMemberPresentation")
    except LookupError:
        return ()  # Optional Events removal must never strand a core purge.
    profiles = Q(selected_profile__membership__makerspace_id=tenant_id)
    if profile_owners is None:
        scope = profiles | Q(selected_membership__makerspace_id=tenant_id)
    else:
        scope = profiles & Q(selected_profile__membership__user_id__in=profile_owners)
    return tuple(model.objects.filter(scope).order_by("pk")
                 .values_list("pk", "member_id", "event_id", "event__makerspace_id", "event__series_id"))


def _moved_out(tenant_id):
    """The copy a move left behind takes no writes ever again, but a purge may delete it, as it may without
    presentations. Its own row lock in the purge keeps a reopening out."""
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    return SourceMigrationGate.objects.filter(
        makerspace_id=tenant_id, state=SourceMigrationGate.State.MIGRATED_OUT).exists()


def _lock_with_card_homes(tenants, roles, card_homes):
    """One row at a time: a card's new home stays open for new child rows, the purged space and its hosts do not."""
    from apps.core.lock_order import enter_pii_fence, lock_makerspace_rows
    from apps.tenant_rls.context import bind
    enter_pii_fence(tenants)
    for pk in sorted({*tenants, *card_homes}):
        if pk in roles:
            list(lock_makerspace_rows((pk,), role=roles[pk], pii_tenants=()))
        else:
            with bind(None):  # a bound request does not see the new home
                list(lock_makerspace_rows((pk,), role="lock_only", no_key=True, pii_tenants=()))


@contextmanager
def presentation_purge_scope(tenant_id, *, include_hosted=False, profile_owners=None, purge_writers=None, card_homes=()):
    """Lock source/host parents and yield cleanup to run after purge admission. `card_homes`: spaces that get an
    organisation's default card in this purge; their rows are locked in the same PK order as the others."""
    from apps.encryption.account_write_fence import account_fences
    from apps.core.lock_order import lock_domain_parent, lock_makerspace_rows
    from apps.core.makerspace_admission import retain_admission
    from apps.space_controls.write_policy import require_open_space
    from apps.tenant_migration.gate_runtime import boundary_tenant_write, http_boundary_tenant_write

    def snapshot():
        with purge_dependency_scope() if purge_writers is not None else nullcontext():
            return _snapshot(tenant_id, profile_owners)

    prepared = snapshot()

    def clear(actor):
        from apps.events.credentials.errors import ProgrammeConflict
        if snapshot() != prepared:
            raise ProgrammeConflict(gettext("Presentation sources changed. Retry purge."), code="subject_changed")
        if prepared:
            from .source_lifecycle import clear_selections
            model = apps.get_model("events", "EventMemberPresentation")
            clear_selections(model.objects.filter(pk__in=[row[0] for row in prepared]), actor=actor)

    if not prepared and purge_writers is None:
        yield clear
        return
    if prepared and in_domain_transaction():
        raise RuntimeError("Discover presentation purge scope before row transactions.")
    hosts = {row[3] for row in prepared}
    writers = (hosts | purge_writers) - {tenant_id} if purge_writers is not None else set()
    tenants = tuple(sorted({tenant_id} | hosts | writers))
    accounts = tuple(sorted({row[1] for row in prepared}))
    binding = current()
    with ExitStack() as stack:
        if purge_writers is not None and binding is not None and binding.scope:
            stack.enter_context(tenant_context(tenants, label="tenant_purge"))
        def enter_gate(pk):
            if pk in writers:
                with require_open_space():
                    stack.enter_context(http_boundary_tenant_write(pk))
            elif prepared and not (purge_writers is not None and _moved_out(tenant_id)):
                stack.enter_context(boundary_tenant_write(pk))

        for pk in tenants:
            enter_gate(pk)
        stack.enter_context(transaction.atomic())
        if prepared:
            stack.enter_context(account_fences(accounts, tenants, exclusive=True, allow_erased=True))
        if purge_writers is not None:
            roles = {pk: "write" if pk in writers else "lock_only" for pk in tenants}
            with require_open_space():
                if set(card_homes) <= set(tenants):
                    list(lock_makerspace_rows(tenants, role=roles))
                else:
                    _lock_with_card_homes(tenants, roles, card_homes)
            stack.enter_context(retain_admission(writers))
        if not prepared:
            yield clear
            return
        Event = apps.get_model("events", "Event")
        EventSeries = apps.get_model("events", "EventSeries")
        series = Q(pk__in={row[4] for row in prepared if row[4]})
        events = Q(pk__in={row[2] for row in prepared})
        if include_hosted:
            series |= Q(makerspace_id=tenant_id)
            events |= Q(makerspace_id=tenant_id)
        list(lock_domain_parent(tenants, EventSeries.objects.filter(series), role="pii_write", strength="update"))
        list(lock_domain_parent(tenants, Event.objects.filter(events), role="pii_write", strength="update"))
        yield clear
