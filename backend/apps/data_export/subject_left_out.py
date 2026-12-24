"""The guard over every link to a person, and what the person's file says about itself.

The person columns come from ``accounts.merge_registry``, the build-checked list of every link to an account, so a
new model cannot be missed by the export while erasure and merging know about it. Links through a membership and
stored e-mail, phone and name columns are added, and so is every model that hangs off a row the person gets.
``problems()`` checks them one by one against the written decisions: a path (``SUBJECT_PATHS``, ``OWN_ROWS``), a role
(``PEOPLE``), or a reason (``NOT_FOLLOWED``, ``PRIVATE_COLUMNS``). ``left_out_report()`` is what the person reads.
"""

import re

from django.apps import apps
from django.utils.translation import gettext, gettext_noop

from .subject_people_roles import PEOPLE
from .subject_people_table import NOT_FOLLOWED
from .subject_person_paths import OWN_ROWS, REACHED_THROUGH
from .subject_private_columns import withheld
from .subject_text_columns import READABLE_TEXT

CONTACT_COLUMN = re.compile(
    r"(^|_)(email|phone|phone_e164|first_name|last_name|contact|contact_name)$"
    r"|^(attendee|collector|donor|guest|holder|payee|person|printed|recipient|reporter|requester|speaker|visitor)_name$")
#: The account row and the audit log have their own rules in ``subject_selectors.subject_query``.
SPECIAL = frozenset({"accounts.User", "audit.AuditLog"})
FREE_TEXT = frozenset({"TextField", "CharField", "JSONField"})
OTHERS = gettext_noop("Other people on your records are written as their role, for example staff, guardian or reporter.")


def person_links():
    """``{model label: columns that point at or name a person}`` for every installed model."""
    from apps.accounts.merge_registry import discovered
    relations, id_columns = discovered()
    found = {}
    for label, name in relations | id_columns:
        found.setdefault(label, set()).add(name)
    membership = apps.get_model("makerspaces.MakerspaceMembership")
    for model in apps.get_models():
        for field in model._meta.concrete_fields:
            if field.is_relation:
                named = field.related_model is membership
            else:
                named = field.get_internal_type() != "BooleanField" and CONTACT_COLUMN.search(field.name)
            if named:
                found.setdefault(model._meta.label, set()).add(field.name)
    return found


def _path_heads():
    """``{model label: columns through which its rows reach their owner}`` for every exported model."""
    from .subject_runtime import RUNTIME_FIELDS
    from .subject_selectors import SUBJECT_PATHS
    heads = {label: {path.split("__")[0] for path in paths} for label, paths in SUBJECT_PATHS.items()}
    for label, spec in OWN_ROWS.items():
        heads[label] = {path.split("__")[0] for path in spec.paths}
    for label in {*RUNTIME_FIELDS, *REACHED_THROUGH, *SPECIAL}:
        heads.setdefault(label, set())
    return heads


def _hanging_off(exported):
    """``{model label: columns}`` of models that are not exported but belong to a row that is."""
    found = {}
    for model in apps.get_models(include_auto_created=True):
        if model._meta.label in exported:
            continue
        for field in model._meta.concrete_fields:
            if field.is_relation and field.related_model and field.related_model._meta.label in exported - SPECIAL:
                found.setdefault(model._meta.label, set()).add(field.name)
    return found


def _new_text():
    """Free-text columns of exported rows that nobody has decided about."""
    from .datasets import DATASETS
    from .subject_archive import HOLDER_PRIVATE
    from .subject_selectors import SUBJECT_PATHS
    from .types import Fidelity
    decided = {(label, name) for label, _reason, names in withheld() for name in names}
    decided |= {(label, name) for label, names in HOLDER_PRIVATE.items() for name in names}
    decided |= {(label, name) for label, names in READABLE_TEXT.items() for name in names}
    for dataset in DATASETS.values():
        label = dataset.model
        if dataset.fidelity is not Fidelity.PORTABLE or label not in {*SUBJECT_PATHS, *REACHED_THROUGH, "accounts.User"}:
            continue
        fields = {field.name: field for field in apps.get_model(label)._meta.concrete_fields}
        for name in sorted({column.sources[0] for column in dataset.columns} & set(fields)):
            field = fields[name]
            if field.get_internal_type() in FREE_TEXT and not field.choices and (label, name) not in decided:
                yield f"{label}.{name}: new free text. Say whether it can name others or is a staff note"


def problems():
    """Links and free-text columns without a decision, and decisions about links that no longer exist."""
    heads = _path_heads()
    links = {label: set(columns) for label, columns in person_links().items()}
    for label, columns in _hanging_off(set(heads)).items():
        links.setdefault(label, set()).update(columns)
    decided = {*NOT_FOLLOWED, *PEOPLE, *((label, name) for label, _reason, names in withheld() for name in names)}
    result = []
    for label, columns in sorted(links.items()):
        if label in SPECIAL:
            continue
        undecided = sorted(name for name in columns - heads.get(label, set())
                           if (label, name) not in decided)
        if undecided:
            result.append(f"{label} ({', '.join(undecided)}): give it a path, a role or a reason")
    installed = {model._meta.label for model in apps.get_models(include_auto_created=True)}
    result += [f"{label}.{name}: decided, but no person is in it"
               for label, name in sorted(NOT_FOLLOWED.keys() | PEOPLE.keys())
               if label in installed and name not in links.get(label, ())]
    return result + list(_new_text())


def left_out_report():
    """What the person's file says it does not hold, in their language."""
    kinds, fields = {}, {}
    for (label, _column), reason in NOT_FOLLOWED.items():
        kinds.setdefault(reason, set()).add(label)
    for label, reason, names in withheld():
        fields.setdefault((label, reason), []).extend(names)
    return {
        "people": gettext(OTHERS),
        "records": [{"why": gettext(reason), "kinds": sorted(labels)} for reason, labels in kinds.items()],
        "fields": [{"kind": label, "why": gettext(reason), "fields": names}
                   for (label, reason), names in sorted(fields.items())],
    }
