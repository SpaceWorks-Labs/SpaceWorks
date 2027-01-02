"""Validate real ORM defaults without treating fixture rows as submitted forms."""
import json

from django.db import models

DEFAULT_DISPOSITIONS = {
    "declared_empty_json_default": "A model's unchanged list/dict default is an ORM construction fact, not missing submitted form input; JSON/custom validators, model.clean, all uniqueness/CheckConstraints and database triggers still run.",
    "workflow_nullable_slot": "A real writer's absent nullable union/lifecycle slot is legal ORM state; only the ModelForm blank check is omitted, with model.clean and every unique/check constraint still enforced.",
    "workflow_no_reminders": "EventStageForm.reminder_offsets=[] is an explicit no-reminder schedule admitted by stage_workflow.validate_definition and deadlines.reminder_times; every JSON validator still runs.",
}


def validate_fixture(row, deferred=(), *, workflow_output=False):
    """Keep only the form-required blank check out of declared empty defaults.

    Django's JSONField(default=list/dict, blank=False) intentionally permits ORM
    creation with []/{} but rejects an empty submitted ModelForm field. The D07
    factory constructs rows, never a ModelForm. Inventing consent/profile/snapshot
    entries just to satisfy that form check corrupts the fixture's domain facts.
    """
    defaults = []
    nulls = []
    for field in row._meta.concrete_fields:
        current = getattr(row, field.attname)
        if workflow_output and field.null and current is None:
            field.run_validators(current)
            nulls.append(field.name)
            continue
        no_reminders = (workflow_output and row._meta.label == "events.EventStageForm"
                        and field.name == "reminder_offsets" and current == [])
        if (type(field) is not models.JSONField or field.blank or field.choices or current not in ([], {})
                or not (no_reminders or field.has_default() and current == field.get_default())):
            continue
        json.dumps(current, cls=field.encoder)
        # Field.run_validators returns early on empties. Run every declared
        # validator explicitly here so this disposition cannot hide one.
        for validator in field.validators:
            validator(current)
        defaults.append(field.name)
    # `deferred`: a nullable FK closing a construction cycle, filled right after
    # the row it points to exists (d07_companions.close_cycles), then re-validated.
    row.full_clean(exclude=[*defaults, *deferred, *nulls])
    # full_clean's exclude would also omit constraints referencing those fields.
    # Re-run ALL unique/check constraints, with no exclusions, before saving.
    row.validate_unique()
    row.validate_constraints()
    return tuple(defaults)
