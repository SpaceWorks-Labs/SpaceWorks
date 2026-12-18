"""Row and raw-envelope binding for the decision-583 fence (split from events_admission).

A row opens only under a grant naming its tenant AND its owning event (forward
Django metadata, not the tenant lookup path) and, for an owner-subject grant,
its owning member (R26 finding 2).
"""
from functools import cache

from django.apps import apps

from .events_admission import EventsAdmissionRequired, effective_grant, require_grant, strict_active
from .events_admission_paths import event_path as _event_path, owner_paths as _owner_paths


def require_instance(instance, field):
    """Check before legacy/plaintext/cache branches as well as actual decryption."""
    if not strict_active():
        return
    require_grant()  # Missing admission must fail before relationship queries.
    from .registry import makerspace_id_for
    require_grant(tenant_id=makerspace_id_for(instance, field))
    path = _event_path(type(instance))
    if path:
        current = instance
        for component in path[:-1]:
            current = getattr(current, component)
            if current is None:
                raise EventsAdmissionRequired()
        require_grant(event_id=getattr(current, path[-1] + "_id"))
    _require_member(type(instance), lambda path: _follow(instance, path))
    _require_subject(type(instance), lambda path: _follow(instance, path), instance.pk)


def _follow(instance, path):
    current = instance
    for component in path[:-1]:
        current = getattr(current, component)
        if current is None:
            return None
    return getattr(current, path[-1] + "_id")


def _require_member(model, owner_of):
    """A typed-subject grant opens only its owner's member-owned rows, never a peer's."""
    grant = effective_grant()
    if grant is None or grant.members is None:
        return
    paths = _owner_paths(model)
    if paths:
        owner = next((value for value in map(owner_of, paths) if value is not None), None)
        if owner not in grant.members:
            raise EventsAdmissionRequired()


def _require_subject(model, identity_of, pk):
    """Shared text belongs to the addressed resource, regardless of its author."""
    subject = effective_grant().subject
    resources = {"team_comments": "events.hackathonteam", "help_request": "events.eventhelprequest",
                 "published_snapshot": "events.submissionsnapshot"}
    target = resources.get(subject[0]) if subject else None
    if target is None:
        return  # Explicit event-wide staff/system and member-owned admissions.
    pending, seen = [(model, ())], {model}
    for current, path in pending:
        if current._meta.label_lower == target:
            identity = identity_of(path) if path else pk
            if identity != subject[1]:
                raise EventsAdmissionRequired()
            return
        for relation in current._meta.fields:
            related = relation.related_model if relation.is_relation else None
            if related is not None and related not in seen and related._meta.app_label == "events":
                seen.add(related)
                pending.append((related, (*path, relation.name)))
    raise EventsAdmissionRequired()


def instance_event_id(instance, field):
    """Model writes may authenticate prepared ciphertext before its INSERT."""
    if not strict_active():
        return None
    require_instance(instance, field)
    path = _event_path(type(instance))
    if not path:
        return None
    current = instance
    for component in path[:-1]:
        current = getattr(current, component)
    return getattr(current, path[-1] + "_id")


@cache
def _models_by_table():
    models = {}
    for model in apps.get_models():
        models.setdefault(model._meta.db_table, model)
    return models


def require_envelope(*, tenant_id, table, pk, event_id=None, field=None, instance=None):
    """Explicit crypto calls also prove their event, without opening any PII.

    Descriptors cannot be the only proof: a caller can hold ciphertext from
    values() and invoke decrypt directly. Resolve the row's event via metadata.
    """
    require_grant(tenant_id=tenant_id)
    if not strict_active():
        return
    if event_id is not None:
        require_grant(event_id=event_id)
    from .registry import fields_for, makerspace_id_for

    model = _models_by_table().get(table)
    if model is None:
        if table.startswith("events_"):
            raise EventsAdmissionRequired()
        return
    path = _event_path(model)
    if path:
        mapped = next((item for item in fields_for(model) if field is None or item.field_name == field), None)
        if mapped is None or not mapped.makerspace_path:
            raise EventsAdmissionRequired()
        rows = model._base_manager.filter(pk=pk)
        actual = rows.values_list(mapped.makerspace_path.replace(".", "__"),
                                  "__".join(path) + "_id").first()
        if actual is None:
            # A scalar hint is never proof for a row that has not been inserted.
            if (not isinstance(instance, model) or not instance._state.adding or instance.pk != pk
                    or makerspace_id_for(instance, mapped) != tenant_id):
                raise EventsAdmissionRequired()
            actual_event = instance_event_id(instance, mapped)
        else:
            actual_tenant, actual_event = actual
            if actual_tenant != tenant_id:
                raise EventsAdmissionRequired()
        if event_id is not None and event_id != actual_event:
            raise EventsAdmissionRequired()
        require_grant(event_id=actual_event)
        if actual is None:
            return  # require_instance verified both owner and shared-resource identity.
        _require_member(model, lambda owner: rows.values_list("__".join(owner) + "_id", flat=True).first())
        _require_subject(model, lambda resource: rows.values_list("__".join(resource) + "_id", flat=True).first(), pk)
