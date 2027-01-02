"""Stops makerspaces.0178 and audit.0011 after each step on PostgreSQL and runs them again (migration-rerun)."""
from importlib import import_module

import pytest
from django.db import DatabaseError, connection
from django.db.migrations.loader import MigrationLoader

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.models import MembershipRequest
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db(transaction=True)
VOUCH = ("makerspaces", "0178_membership_request_vouch_code")
INDEX = ("audit", "0011_venue_fee_payment_index")
INDEX_NAME = "audit_venue_fee_payment_idx"


def run(node, steps=None):
    app, name = node
    migration = import_module(f"apps.{app}.migrations.{name}").Migration(name, app)
    migration.operations = migration.operations[:steps]
    state = MigrationLoader(connection).project_state(node, at_end=False)
    with connection.schema_editor(atomic=migration.atomic) as editor:
        migration.apply(state, editor)


def vouch_shape():
    with connection.cursor() as cursor:
        cursor.execute("SELECT data_type, is_nullable, column_default, character_maximum_length "
                       "FROM information_schema.columns WHERE table_schema = current_schema() "
                       "AND table_name = 'makerspaces_membershiprequest' AND column_name = 'vouch_code'")
        column = cursor.fetchall()
        cursor.execute("SELECT indexdef FROM pg_indexes WHERE indexname = 'uniq_membership_request_vouch_code'")
        return column, cursor.fetchall()


@pytest.mark.parametrize("done", [0, 1, 2, 3])
def test_0178_finishes_after_a_stop_behind_each_step(done):
    space = make_space(f"stopped-0178-{done}")
    rows = {state: MembershipRequest.objects.create(
        makerspace=space, user=make_member(f"stopped-{done}-{state}", space), kind="request", state=state,
    ).pk for state in ("requested", "held", "rejected")}
    finished = vouch_shape()
    constraint = next(row for row in MembershipRequest._meta.constraints
                      if row.name == "uniq_membership_request_vouch_code")
    try:
        # The table as 0177 left it.
        with connection.schema_editor(atomic=False) as editor:
            editor.remove_constraint(MembershipRequest, constraint)
            editor.remove_field(MembershipRequest, MembershipRequest._meta.get_field("vouch_code"))
        assert vouch_shape() == ([], [])
        run(VOUCH, steps=done)
        stopped = dict(MembershipRequest.objects.values_list("pk", "vouch_code")) if done else {}
    finally:
        run(VOUCH)
    assert vouch_shape() == finished
    codes = dict(MembershipRequest.objects.values_list("pk", "vouch_code"))
    assert codes[rows["rejected"]] == ""
    assert len(codes[rows["requested"]]) == len(codes[rows["held"]]) == 8
    assert {pk: code for pk, code in stopped.items() if code}.items() <= codes.items()


def audit_index():
    with connection.cursor() as cursor:
        cursor.execute("SELECT i.indexrelid, i.indisvalid, pg_get_indexdef(i.indexrelid) FROM pg_index i "
                       "WHERE i.indexrelid = to_regclass(%s)", [INDEX_NAME])
        return cursor.fetchone()


def test_0011_keeps_a_finished_index_and_replaces_a_broken_one():
    space = make_space("stopped-0011")
    for _ in range(2):
        audit.record(None, "membership.renewal_raised", makerspace=space, target=space, meta={})
    assert AuditLog.objects.filter(makerspace=space, action="membership.renewal_raised").count() == 2
    finished = audit_index()
    assert finished[1]
    # Stopped after the index was built, before the migration was recorded.
    run(INDEX)
    assert audit_index() == finished
    try:
        with connection.cursor() as cursor:
            cursor.execute(f"DROP INDEX CONCURRENTLY {INDEX_NAME}")
            # Two equal actions stop a unique build half way, which leaves what a killed server leaves.
            with pytest.raises(DatabaseError):
                cursor.execute(f"CREATE UNIQUE INDEX CONCURRENTLY {INDEX_NAME} ON audit_auditlog (action)")
        assert audit_index()[1] is False
    finally:
        run(INDEX)
    assert audit_index()[1:] == finished[1:]
