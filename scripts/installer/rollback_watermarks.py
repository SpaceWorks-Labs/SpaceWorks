"""PostgreSQL watermarks and a durable first-write record for release rollback."""

from psycopg2 import sql


SCHEMA = "spaceworks_rollback"
AUDIT = ("public", "audit_auditlog")
ROW_TRIGGER = "spaceworks_rollback_row"
TRUNCATE_TRIGGER = "spaceworks_rollback_truncate"


# The most table names one database keeps for the refusal message.
NAME_LIMIT = 50
# Technical tables that take neither triggers nor watermarks, each with its exact columns: a schema
# change here needs a review before the new columns are eligible. Never a table that holds people,
# money, audit or files.
EXCLUSIONS = {
    # Idle scheduler ticks record their own diagnostics.
    ("public", "operations_periodictaskrun"): ("scheduler_bookkeeping", {"id", "name", "last_run_at", "last_error"}),
    # The cache of an installation without Redis: rate limits, short-lived "already used" marks and other
    # temporary values. The rollback keeps what the backup held; expired rows are ignored by the cache.
    ("public", "spaceworks_cache"): ("temporary_cache", {"cache_key", "value", "expires"}),
    # Where a sweep continues next tick. It moves with nothing to do; whatever a sweep does to a
    # record is written to that record's own table, which stays guarded.
    ("public", "events_eventprogrammesweepcursor"): ("sweep_cursor", {"id", "namespace", "last_id"}),
    ("public", "payments_financesweepcursor"): ("sweep_cursor", {"key", "last_id"}),
    # How far the daily report roll-up has looked; the figures themselves are in their own table.
    ("public", "operations_reportrollupcursor"): ("rollup_cursor", {
        "id", "makerspace_id", "source_module", "rolled_through", "last_success_at", "last_error_code",
        "bucket_zones", "updated_at",
    }),
}


class PostUpdateActivity(Exception):
    """Something was written; `tables` names where (table names only, never content)."""

    def __init__(self, tables=()):
        super().__init__(*sorted(tables))
        self.tables = list(self.args)


class UnclassifiedTables(PostUpdateActivity):
    """Tables this release does not know, so it cannot guard them. Nobody wrote anything."""


def display(table):
    return table[1] if table[0] == "public" else ".".join(table)


def registered_tables(registry):
    tables = set()
    for model in registry.get_models(include_auto_created=True):
        options = model._meta
        if options.managed and not options.proxy and not options.swapped:
            tables.add(("public", options.db_table))
    # Imported here: only arming asks, and it runs in the new image. Rotation runs in the old one.
    from apps.core.modelless_tables import MODELLESS_TABLES

    return tables | {("public", name) for name in MODELLESS_TABLES}


def inventory(cursor):
    cursor.execute("""
        SELECT n.nspname, c.relname, a.attname,
               a.atttypid IN ('timestamp'::regtype, 'timestamptz'::regtype)
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
        WHERE c.relkind IN ('r', 'p', 'f', 'm')
          AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
          AND (n.nspname, c.relname) <> (%s, 'activity')
        ORDER BY n.nspname, c.relname, a.attname
    """, [SCHEMA])
    tables = {}
    for schema, table, column, timestamp in cursor.fetchall():
        tables.setdefault((schema, table), {})[column] = timestamp
    return tables


def exclusion(table, columns):
    reason, expected = EXCLUSIONS.get(table, (None, None))
    return reason if columns.keys() == expected else None


def table_marks(cursor, table, columns):
    if reason := exclusion(table, columns):
        return {reason: True}
    if table == AUDIT:
        cursor.execute("SELECT count(*), max(id) FROM public.audit_auditlog")
        count, max_id = cursor.fetchone()
        return {"count": count, "max_id": max_id}
    timestamps = [name for name, timestamp in columns.items() if timestamp]
    relation = sql.Identifier(*table)
    # ORDER BY also supports UUID primary keys, which lack a max() aggregate
    # on the supported PostgreSQL releases.
    max_id = sql.SQL("(SELECT id::text FROM {} WHERE id IS NOT NULL ORDER BY id DESC LIMIT 1)").format(relation)
    aggregates = [
        sql.SQL("count(*)"),
        max_id if "id" in columns else sql.SQL("NULL"),
        # A non-maximal row can be edited without any timestamp moving. Even an
        # UPDATE that sets the same values creates a different tuple version.
        sql.SQL("bit_xor(('x' || md5(ROW(tableoid, ctid, xmin::text)::text))::bit(128))::text"),
    ]
    aggregates.extend(sql.SQL("max({})::text").format(sql.Identifier(name)) for name in timestamps)
    cursor.execute(sql.SQL("SELECT {} FROM {}").format(
        sql.SQL(", ").join(aggregates), relation,
    ))
    count, max_id, version, *latest = cursor.fetchone()
    return {"count": count, "max_id": max_id, "tuple_versions": version,
            "timestamps": dict(zip(timestamps, latest))}


def snapshot(cursor, backup, tables=None):
    tables = inventory(cursor) if tables is None else tables
    if AUDIT not in tables:
        raise ValueError("Missing append-only audit table")
    return {"schema": 2, "backup": backup, "tables": [
        {"relation": list(table), "marks": table_marks(cursor, table, columns)}
        for table, columns in tables.items()
    ]}


def compare(cursor, baseline, backup, *, guarded=False):
    if (baseline["schema"], baseline["backup"]) != (2, backup):
        raise ValueError("Rollback watermarks do not match the backup")
    tables = inventory(cursor)
    marks = {tuple(item["relation"]): item["marks"] for item in baseline["tables"]}
    if tables.keys() != marks.keys():
        raise PostUpdateActivity(map(display, tables.keys() ^ marks.keys()))
    if guarded:
        prove_quiet(cursor, tables)
    changed = [display(table) for table, columns in tables.items()
               if table_marks(cursor, table, columns) != marks[table]]
    if changed:
        raise PostUpdateActivity(changed)


def require_classified(tables, registry):
    if unknown := tables.keys() - registered_tables(registry):
        raise UnclassifiedTables(".".join(table) for table in unknown)


def arm(cursor, backup, registry):
    tables = inventory(cursor)
    require_classified(tables, registry)
    cursor.execute("DROP SCHEMA IF EXISTS spaceworks_rollback CASCADE")
    cursor.execute("""
        CREATE SCHEMA spaceworks_rollback;
        REVOKE ALL ON SCHEMA spaceworks_rollback FROM PUBLIC;
        CREATE TABLE spaceworks_rollback.activity (relation text NOT NULL);
        CREATE FUNCTION spaceworks_rollback.mark_activity() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
        DECLARE
            written text := CASE WHEN TG_TABLE_SCHEMA = 'public' THEN TG_TABLE_NAME
                                 ELSE TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME END;
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM spaceworks_rollback.activity WHERE relation = written)
               AND (SELECT count(*) FROM spaceworks_rollback.activity) < %s THEN
                INSERT INTO spaceworks_rollback.activity VALUES (written);
            END IF;
            RETURN NULL;
        END;
        $$;
        -- The app reads whether a way back is still on offer (table names only), to hold notices until not.
        GRANT USAGE ON SCHEMA spaceworks_rollback TO PUBLIC;
        GRANT SELECT ON spaceworks_rollback.activity TO PUBLIC;
    """ % NAME_LIMIT)
    for table, columns in tables.items():
        if exclusion(table, columns):
            continue
        # Row triggers ignore zero-row statements and record changes even when
        # subsequent statements undo them or delete the inserted row.
        relation = sql.Identifier(*table)
        for trigger, event, level in (
            (ROW_TRIGGER, "INSERT OR UPDATE OR DELETE", "ROW"),
            (TRUNCATE_TRIGGER, "TRUNCATE", "STATEMENT"),
        ):
            cursor.execute(sql.SQL(
                "CREATE TRIGGER {} AFTER {} ON {} FOR EACH {} "
                "EXECUTE FUNCTION spaceworks_rollback.mark_activity()"
            ).format(sql.Identifier(trigger), sql.SQL(event), relation, sql.SQL(level)))
            cursor.execute(sql.SQL("ALTER TABLE {} ENABLE ALWAYS TRIGGER {}").format(
                relation, sql.Identifier(trigger),
            ))
    return snapshot(cursor, backup, tables)


def prove_quiet(cursor, tables):
    cursor.execute("SELECT DISTINCT relation FROM spaceworks_rollback.activity")
    if written := [row[0] for row in cursor.fetchall()]:
        raise PostUpdateActivity(written)
    cursor.execute("""
        SELECT n.nspname, c.relname, t.tgname, t.tgtype
        FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE t.tgfoid = 'spaceworks_rollback.mark_activity()'::regprocedure AND t.tgenabled = 'A'
    """)
    # pg_trigger encodes ROW | INSERT | DELETE | UPDATE as 29 and TRUNCATE as 32.
    expected = {
        (*table, trigger, event_type)
        for table, columns in tables.items() if not exclusion(table, columns)
        for trigger, event_type in ((ROW_TRIGGER, 29), (TRUNCATE_TRIGGER, 32))
    }
    if unguarded := set(cursor.fetchall()) ^ expected:
        raise PostUpdateActivity({display(row[:2]) for row in unguarded})
