"""PostgreSQL schema corrections for the unpublished 1.0 source builds."""

import re


PROFILE_TABLES = ("AccountProfile", "AccountProject", "AccountTimelineEntry", "ProfileAchievement")
HANDLE_CHECKS = {
    "PublicHandle": "public_handle_typed_owner",
    "PublicHandleRedirect": "redirect_handle_typed_owner",
}
GRANT_INDEXES = {
    "machaccess_one_live_machine": ("makerspace_id", "member_id", "machine_id"),
    "machaccess_one_live_type": ("makerspace_id", "member_id", "machine_type_id"),
}


def _constraint(model, name):
    return next(constraint for constraint in model._meta.constraints if constraint.name == name)


def _columns(editor, table):
    introspection = editor.connection.introspection
    with editor.connection.cursor() as cursor:
        return {column.name: column for column in introspection.get_table_description(cursor, table)}


def _constraints(editor, table):
    with editor.connection.cursor() as cursor:
        return editor.connection.introspection.get_constraints(cursor, table)


def _grant_index_conditions(editor, table):
    with editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT i.relname, pg_get_expr(idx.indpred, idx.indrelid), idx.indisvalid AND idx.indisready "
            "FROM pg_index idx JOIN pg_class i ON i.oid = idx.indexrelid "
            "WHERE idx.indrelid = to_regclass(%s) AND i.relname::text = ANY(%s)",
            [table, list(GRANT_INDEXES)],
        )
        return {name: (predicate, valid) for name, predicate, valid in cursor.fetchall()}


def _add_missing_fields(editor, model, changes):
    table = model._meta.db_table
    columns = _columns(editor, table)
    for field in model._meta.local_fields:
        if field.column in columns:
            continue
        # Adding a column with no historical value is safe only with NULL or a migration default.
        if field.primary_key or not (field.null or field.has_default() or field.has_db_default()):
            raise RuntimeError(f"Unexpected missing column during 1.0 upgrade: {table}.{field.column}")
        editor.add_field(model, field)
        changes.append(f"{table}.{field.column}")


def _ensure_named_objects(editor, model, constraints, indexes, changes):
    table = model._meta.db_table
    existing = _constraints(editor, table)
    for name in constraints:
        if name not in existing:
            editor.add_constraint(model, _constraint(model, name))
            changes.append(f"{table}.{name}")
    for index in indexes:
        if index.name not in existing:
            editor.add_index(model, index)
            changes.append(f"{table}.{index.name}")


def _predicate_terms(expression):
    # The known predicates use only AND/OR of IS [NOT] NULL on bare columns.
    normalized = re.sub(r'[()"]', "", expression).lower()
    return {frozenset(branch.split(" and ")) for branch in normalized.split(" or ")}


def _handle_schema(editor, model, name, changes):
    table = model._meta.db_table
    quote = editor.quote_name
    with editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_get_expr(conbin, conrelid), convalidated FROM pg_constraint "
            "WHERE conrelid = to_regclass(%s) AND conname = %s AND contype = 'c'",
            [table, name],
        )
        check = cursor.fetchone()
    constraint = _constraint(model, name)
    replacement = check is None
    if check is not None:
        expected = _predicate_terms(constraint.constraint_sql(model, editor).split(" CHECK ", 1)[1])
        member = next(branch for branch in expected if "user_id is not null" in branch)
        earlier = (expected - {member}) | {member | {"profile_id is not null"}}
        actual = _predicate_terms(check[0])
        if actual not in (expected, earlier):
            raise RuntimeError(f"Unexpected handle owner check during 1.0 upgrade: {name}")
        replacement = actual == earlier
    if not _columns(editor, table)["profile_id"].null_ok:
        editor.execute(f"ALTER TABLE {quote(table)} ALTER COLUMN {quote('profile_id')} DROP NOT NULL")
        changes.append(f"{table}.profile_id")
    # The earlier typed-owner check required a historical profile for a user-owned handle.
    if replacement:
        if check is not None:
            editor.remove_constraint(model, constraint)
        editor.add_constraint(model, constraint)
        changes.append(f"{table}.{name}")
    elif not check[1]:
        editor.execute(f"ALTER TABLE {quote(table)} VALIDATE CONSTRAINT {quote(name)}")
        changes.append(f"{table}.{name}")


def repair_profiles(editor, apps, tables, changes):
    for name in PROFILE_TABLES:
        model = apps.get_model("makerspaces", name)
        table = model._meta.db_table
        if table not in tables:
            editor.create_model(model)
            changes.append(table)
            continue
        _add_missing_fields(editor, model, changes)
        _ensure_named_objects(editor, model, (item.name for item in model._meta.constraints),
                              model._meta.indexes, changes)
    for model, name in HANDLE_CHECKS.items():
        _handle_schema(editor, apps.get_model("makerspaces", model), name, changes)


def repair_grants(editor, apps, tables, changes):
    machine = apps.get_model("machines", "Machine")
    field = machine._meta.get_field("open_to_all_members")
    if field.column not in _columns(editor, machine._meta.db_table):
        editor.add_field(machine, field)
        changes.append(f"{machine._meta.db_table}.{field.column}")

    model = apps.get_model("machines", "MachineAccessGrant")
    table = model._meta.db_table
    if table not in tables:
        editor.create_model(model)
        changes.append(table)
        return
    _add_missing_fields(editor, model, changes)
    _ensure_named_objects(editor, model, ("machaccess_machine_xor_type",), model._meta.indexes, changes)
    existing = _constraints(editor, table)
    conditions = _grant_index_conditions(editor, table)
    for name, columns in GRANT_INDEXES.items():
        constraint = _constraint(model, name)
        index = existing.get(name)
        if index is not None:
            actual_columns = tuple(index["columns"])
            if not index["index"] or not index["unique"] or actual_columns not in (columns, columns[1:]):
                raise RuntimeError(f"Unexpected machine grant index during 1.0 upgrade: {name}")
            predicate, valid = conditions[name]
            actual_terms = _predicate_terms(predicate or "")
            required_terms = {"revoked_at is null", f"{columns[-1]} is not null"}
            if columns[-1] == "machine_type_id":
                required_terms.add("machine_id is null")
            if actual_columns == columns and valid and actual_terms == {frozenset(required_terms)}:
                continue
            editor.remove_constraint(model, constraint)
        editor.add_constraint(model, constraint)
        changes.append(f"{table}.{name}")
