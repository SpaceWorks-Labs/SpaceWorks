# The recovery gate is closed

**You see:** every page and `GET /api/v1/health/` answer 503. The answer has a `code` that starts with `deployment_`.

The gate stops people from writing to a database that is being restored or that cannot be reached.

## First safe check

```bash
curl -s http://localhost/api/v1/health/
bash scripts/spaceworks-compose.sh bundled ps
bash scripts/spaceworks-compose.sh bundled logs --tail 100 backend db
```

Use your own address if the server does not answer on `localhost`.

## What to do

| Code | Meaning | Do this |
| --- | --- | --- |
| `deployment_unavailable` | The database cannot be reached, or its recovery record is missing | Start the database. If it runs and the code stays, do not add the record by hand; get help. |
| `deployment_quarantined` | A restore finished and waits for review | A superadmin signs in, reviews the restore and accepts it. |
| `deployment_target_import` | The server is being prepared to receive a move | Let the move finish, or cancel it where you started it. |
| Any other `deployment_` code | A restore is running | Wait. If it was interrupted, run the same restore command again. |

No superadmin can sign in after a restore? Reset one from the server:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py recover_superadmin <username>
```

Add `--reset-mfa` if the authenticator is lost too.

One space answers 423 while the others work? That space is frozen for a move. If the move was abandoned, reopen it:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py recover_source_migration_gate --makerspace <slug> --actor <superadmin-username>
```

## Confirm it worked

`GET /api/v1/health/` and `GET /api/v1/health/readiness/` both answer 200, and a member can sign in.

## Get help when

The gate stays closed after the restore ended, or the database starts and stops. Do not change the recovery record
in the database: the gate is what protects your data.
