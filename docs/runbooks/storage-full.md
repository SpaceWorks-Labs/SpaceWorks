# Storage is full

**You see:** uploads fail, the storage check on the Platform dashboard warns (from 90 per cent) or errors, or the
database stops accepting changes.

## First safe check

Find out which of the three is full:

```bash
df -h
docker system df
bash scripts/spaceworks-compose.sh bundled exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select datname, pg_size_pretty(pg_database_size(datname)) from pg_database"'
```

## What to do

**The server's disk.** Remove unused image layers, which is always safe, then copy old files from `backups/` to
another machine before you delete them here:

```bash
docker image prune
```

Never run `docker volume prune` or `docker compose down -v`. Volumes hold the database and the uploaded files. Keep
the previous release's images too: a rollback needs them.

**The file storage (bucket).** Extend it at your provider or grow the disk. Shorten how long evidence photo files are
kept only if your rules allow it: the records stay, but the photos are gone for good.

**A space's allowance, on a managed platform.** The space is over its own limit, not the server's. Raise the limit or
ask the space to remove files. If the counted size looks wrong, count it again:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py recompute_storage <space-slug> --actor <superadmin-username>
```

**The database.** Grow the disk first. Never delete rows by hand: history is protected on purpose.

## Confirm it worked

`df -h` shows free space, an upload works, and **Back up now** succeeds.

## Get help when

The database reports that it cannot write and the disk has free space, or it does not start after you made room.
