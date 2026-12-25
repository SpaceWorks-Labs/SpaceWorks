"""Whether a platform administrator may read the raw details of an activity row in /control/ (backend-B21 r8 F3)."""

_MISSING = object()


def _value(meta, path):
    for part in path.split("."):
        meta = meta.get(part, _MISSING) if isinstance(meta, dict) else _MISSING
    return meta


def people_in(row):
    """Ids of the accounts a row is about: its target, and every account id its action is declared to store."""
    from apps.tenant_migration.audit_references import AUDIT_META_REFERENCES
    found = [row.target_id] if row.target_type == "accounts.user" else []
    for (action, path), reference in AUDIT_META_REFERENCES.items():
        if action == row.action and reference.target_model_label == "accounts.User":
            value = _value(row.meta, path)
            found.extend(value if isinstance(value, list) else [value])
    return {str(value) for value in found if value not in (_MISSING, None, "")}


def details_visible(viewer, row):
    """A space's row needs a window on the space, a row about people one on each of them; the rest stays readable."""
    from apps.accounts.models import User
    from apps.accounts.pii_presentation import person_pii_visible, pii_visible
    if row.makerspace_id is not None:
        return pii_visible(viewer, row.makerspace_id)
    ids = people_in(row)
    if not all(value.isdigit() for value in ids):
        return False
    people = list(User.objects.filter(pk__in=ids)) if ids else []
    return len(people) == len(ids) and all(person_pii_visible(viewer, person) for person in people)
