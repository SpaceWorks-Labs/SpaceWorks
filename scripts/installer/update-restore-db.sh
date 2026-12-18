#!/bin/sh
# Executed by the deployment's PostgreSQL container, with its matching client binaries.
set -eu
umask 077
mode=$1 backup=$2 name=$3 oid=$4 uuid=$5
work=$(mktemp -d /tmp/spaceworks-rollback.XXXXXXXX)
scratch="spaceworks_rollback_${work##*.}"
created=no
cleanup() {
    if [ "$created" = yes ]; then dropdb -U "$POSTGRES_USER" --if-exists "$scratch"; fi
    rm -rf -- "$work"
}
trap cleanup EXIT
case "$backup" in
    *.sql.gz) gzip -dc "/backups/$backup" > "$work/restore.sql" ;;
    *.dump) pg_restore --exit-on-error --file="$work/restore.sql" "/backups/$backup" ;;
    *) exit 1 ;;
esac
test -s "$work/restore.sql"
printf '%s\n' "$7" > "$work/check.sql"

if [ "$mode" = verify ]; then
    createdb -U "$POSTGRES_USER" --template=template0 "$scratch"
    created=yes
    psql -X -v ON_ERROR_STOP=1 -v "scratch=$scratch" -U "$POSTGRES_USER" -d postgres \
        >/dev/null <<'SQL'
REVOKE CONNECT ON DATABASE :"scratch" FROM PUBLIC;
SQL
    printf '%s\n' "SELECT pg_catalog.set_config('spaceworks.rollback_uuid', :'uuid', true);" > "$work/expected.sql"
    psql -X -1 -v ON_ERROR_STOP=1 -v "uuid=$uuid" -U "$POSTGRES_USER" -d "$scratch" \
        -f "$work/expected.sql" -f "$work/restore.sql" -f "$work/check.sql" >/dev/null
    exit
fi
[ "$mode" = restore ]

# Keep the database OID and database-level grants that the host authority binds.
# The dump includes object owners, grants and policies. Drop release-owned schemas
# within the same transaction to remove objects introduced by the forward update.
printf '%s\n' "$6" > "$work/reset.sql"
psql -X -1 -v ON_ERROR_STOP=1 -v "name=$name" -v "oid=$oid" -v "uuid=$uuid" \
    -U "$POSTGRES_USER" -d "$name" -f "$work/reset.sql" -f "$work/restore.sql" -f "$work/check.sql" >/dev/null
