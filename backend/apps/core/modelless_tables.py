"""Tables our migrations create that no Django model stands behind, in one place.

Schema bookkeeping, and the DatabaseCache table (operations 0007) that installations without Redis
use for rate limits and other temporary values. Anything that asks "do I know every table?" reads
this list. It must stay importable without Django.
"""

MIGRATIONS_TABLE = "django_migrations"
CACHE_TABLE = "spaceworks_cache"
MODELLESS_TABLES = (MIGRATIONS_TABLE, CACHE_TABLE)
