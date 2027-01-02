"""Forward model metadata for the decision-583 fence: owning event and owning member.

No private field census: Django relations name the event and member that own a row.
"""
from functools import cache

from django.conf import settings


@cache
def event_path(model):
    """Forward model metadata closes direct and indirect event relationships."""
    pending, seen = [(model, ())], {model}
    for current, path in pending:
        for relation in current._meta.fields:
            target = relation.related_model if relation.is_relation else None
            if target is None or target in seen or target._meta.app_label != "events":
                continue
            candidate = (*path, relation.name)
            if target._meta.label_lower == "events.event":
                return candidate
            seen.add(target)
            pending.append((target, candidate))
    return ()


def owner_paths(model):
    return _owner_paths(model, settings.AUTH_USER_MODEL)


@cache
def _owner_paths(model, user_model):
    """Every forward path, at the shallowest depth, to a row's owner account.

    A subject row may hang off one of several nullable parents (registration,
    application or role assignment), so all paths of that depth are candidates.
    """
    level, seen = [(model, ())], {model}
    while level:
        found, following = [], []
        for current, path in level:
            for relation in current._meta.fields:
                target = relation.related_model if relation.is_relation else None
                if target is None:
                    continue
                if (relation.name in {"member", "owner_member", "recipient_member", "buyer"}
                        and target._meta.label == user_model):
                    found.append((*path, relation.name))
                elif target not in seen and target._meta.app_label == "events":
                    seen.add(target)
                    following.append((target, (*path, relation.name)))
        if found:
            return tuple(found)
        level = following
    return ()
