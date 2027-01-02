"""Tables the readable main carries that no Django model owns."""

from apps.core.modelless_tables import CACHE_TABLE, MIGRATIONS_TABLE


# Physical tables with no Django model behind them. Declared explicitly, with the
# reason, so that a new unmanaged table is a build failure instead of a silent
# passenger in the operator-readable main.
#   carry_rows=True  -> rows survive into the readable main
#   carry_rows=False -> the table is kept but emptied during projection
NON_MODEL_TABLES = {
    # Schema bookkeeping. Carries no tenant data and the restored deployment
    # needs it to know which migrations have run.
    MIGRATIONS_TABLE: True,
    # Django's DatabaseCache table, used when no CACHE_URL is configured. It
    # holds throttle counters keyed by caller identity, so its rows are
    # tenant-derived even though no model owns them. Cache state is ephemeral
    # and rebuilds itself, so it is emptied rather than reasoned about
    # row-by-row -- carrying it would put sovereign identities back into the
    # readable main this projection exists to clear.
    CACHE_TABLE: False,
}
DJANGO_RUNTIME_TABLES = frozenset(NON_MODEL_TABLES)
EMPTIED_NON_MODEL_TABLES = frozenset(
    table for table, carry_rows in NON_MODEL_TABLES.items() if not carry_rows
)
