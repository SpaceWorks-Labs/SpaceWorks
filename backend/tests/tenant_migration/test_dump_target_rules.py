"""A rule "reset for rows in this state" holds in a dump too, and a rule without a state holds for every row."""
import pytest
from django.apps import apps

from apps.tenant_migration.target_projection import TARGET_FIELD_PROJECTION
from apps.tenant_migration.tenant_dump_catalog import FIELD_POLICIES
from apps.tenant_migration.tenant_dump_model_catalog import FIRST_PARTY_MODEL_RULES
from apps.tenant_migration.tenant_dump_raw import sanitize_record
from apps.tenant_migration.tenant_dump_types import AuthorityField, ModelDisposition
from tests.tenant_migration.dump_row_helpers import mark, raw_row

# A staff membership's own role fields are kept or emptied by the track of the row (`test_dump_promises_are_kept`).
BY_TARGET_RULE = {
    edge for edge, rule in FIELD_POLICIES.items() if isinstance(rule, AuthorityField) and len(rule.dispositions) > 1
    and edge in TARGET_FIELD_PROJECTION and edge[0] != "makerspaces.MakerspaceMembership"
    and FIRST_PARTY_MODEL_RULES[edge[0]].disposition is ModelDisposition.PROJECT}


@pytest.mark.parametrize("label,name", sorted(BY_TARGET_RULE))
def test_a_row_in_the_named_state_is_reset_by_the_dump_too(label, name):
    policy, field = TARGET_FIELD_PROJECTION[(label, name)], apps.get_model(label)._meta.get_field(name)
    given = {}
    if policy.condition is not None:
        column, expected = policy.condition
        given[column] = next(iter(expected)) if isinstance(expected, frozenset) else expected
    values = sanitize_record(field.model, raw_row(label, **{field.attname: mark(field), **given})).values
    assert values[field.column] == policy.resolved_value(label, name)


def test_the_history_of_a_mailed_broadcast_names_no_mail_of_this_server():
    """Mail itself never travels, so a delivery that still named its mail would point at nothing."""
    for app, kind in (("events", "Event"), ("bookings", "Booking")):
        assert {(f"{app}.{kind}Broadcast", "recipient_cursor"), (f"{app}.{kind}Broadcast", "recipients_complete"),
                (f"{app}.{kind}BroadcastDelivery", "outbox")} <= BY_TARGET_RULE
