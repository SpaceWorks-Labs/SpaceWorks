# The recovery gate is closed

**You see:** pages do not load, sign-in is refused, and the API answers 503 with a `code` that starts with
`deployment_`. Right after a restore the health address still answers 200, although nobody can use the site.

The gate stops people from writing to a database that is being restored or that cannot be reached.

## First safe check

```bash
curl -s http://localhost/api/v1/
curl -s http://localhost/api/v1/health/readiness/
bash scripts/spaceworks-compose.sh bundled ps
bash scripts/spaceworks-compose.sh bundled logs --tail 100 backend db
```

Use your own address if the server does not answer on `localhost`. The first answer holds the `code`. An answer without
one means the gate is open: go to [My site is broken](../my-site-is-broken.md).

## What to do

| Code | Meaning | Do this |
| --- | --- | --- |
| `deployment_unavailable` | The database cannot be reached, or its recovery record is missing | Start the database. If it runs and the code stays, do not add the record by hand; get help. |
| `deployment_quarantined` | A restore finished and waits for review | Follow [Sign in after a restore](restore.md#sign-in-after-a-restore), summarised below. |
| `deployment_target_import` | The server is being prepared to receive a move | Let the move finish, or cancel it where you started it. |
| Any other `deployment_` code | A restore is running | Wait. If it was interrupted, run the same restore command again. |

### Quarantine: nobody can sign in after a restore

A restore stops every old password, so there is always one command to run first. Do these in order:

1. On the server, make a new password for a superadmin. It prints the password once:

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py recover_superadmin <username> --reset-mfa
   ```
2. Sign in at `/admin` with it, tick the box and press **Lift quarantine**. The control panel (`/control/`) is closed until
   then.
3. Start the background services, which the restore left stopped:

   ```bash
   bash scripts/spaceworks-compose.sh bundled up -d --no-deps worker beat live
   ```

`The deployment is not quarantined.` means step 1 is not what you need: see
[Cannot sign in](../my-site-is-broken.md#you-cannot-sign-in).

### One space answers 423

One space answers 423 while the others work: that space is frozen for a move. If the move was abandoned, reopen it:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py recover_source_migration_gate --makerspace <slug> --actor <superadmin-username>
```

## Confirm it worked

`GET /api/v1/health/readiness/` answers 200, a member can sign in, and a test email arrives.

## Get help when

The gate stays closed after the restore ended, or the database starts and stops. Do not change the recovery record
in the database: the gate is what protects your data.
