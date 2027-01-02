# Database recovery after an update

Use `bash scripts/update.sh --rollback` or installer option **8** to restore the verified
pre-update database and host configuration and start the previous release. This requires a verified
record of database activity from the update. The command refuses if the live database has changed.
Keep the current release running and roll forward with a fixed release. If the change is first found
after local writers stop, the updater restarts them and logs the abort.

The command records progress and results in `deployment.log`. To finish an interrupted restore,
run the printed resume command or select option 8 again. The updater keeps the rollback tooling
available while it restores the previous release's host files. Use a matching object backup to recover
uploaded files. See [Rolling back](install-and-update.md#rolling-back).

The updater downloads the selected repository's exact release commit archive over HTTPS,
checks the tag's commit suffix, archive paths, release version and complete runtime manifest,
then runs that bundle's updater against the existing installation. It keeps the configured
repository and requested version. Host files are replaced only after the active-database backup;
changed website/API edges and Caddy are recreated so their bind mounts load the new files.
Older or conflicting release run numbers are refused, including with `--force`; use the explicit
recovery procedure below when restoring an earlier release.

Before Compose can run migrations, the updater stops **backend, worker, beat and live**.
This is done on every release replacement, so pending data migrations run with local writers stopped.
Operators must also fence external clients, schedulers and other writers; the updater cannot stop
processes outside its Compose installation. Explicit rollback requires a verified migration
checkpoint. Use the supervised recovery procedure below if the updater stopped before it could record one.

A refusal names the tables. `rollback_post_update_activity (tables: ...)` means those tables were
written after the checkpoint, or between the backup and the migrations: judge from the names whether
people did something that the old database would lose. `rollback_unclassified_tables` means the
database holds tables no model of the release knows, for example left over by something outside
SpaceWorks; the guard could not be set up and nothing was written to them.

A few technical tables are not watched: `operations_periodictaskrun` (when each scheduled job last ran),
`events_eventprogrammesweepcursor`, `payments_financesweepcursor` and `operations_reportrollupcursor`
(where a scheduled job continues next time), and `spaceworks_cache` (rate limits and temporary values on an
installation without Redis). The rollback keeps the cache entries the backup held; entries that have expired
are ignored. A table is watched again as soon as a release adds a column to it.

**How long a way back is offered.** `--rollback` works only while nothing has been written to the database
since the update finished its migrations. On a site that people use, that is often minutes. Messages that were
already waiting in the queue go out as soon as the new release starts (mail, push, chat, webhooks, reports that
fell due while the site was down). They reached people, so they end the offer; the refusal names the tables and
says how many messages were sent. The one-time "your profile is open" notices wait until no way back is on offer.

After that, the way back is a restore of the backup taken before the update
([Roll back an upgrade](backup-and-restore.md#roll-back-an-upgrade)): it loses everything written since, and it
does not take back a message that was already sent.

Before it stops anything, the updater asks the new release whether a migration would refuse data that is already there
(`manage.py preflight_upgrade`, which only reads). If so it names the entries and what to change, and the old release
keeps running. If the check itself cannot run (the database does not answer, for example), the updater says that instead;
nothing is changed then either.

A failed update never starts the old release on a changed database:

- **The new release could not be downloaded.** Nothing was changed and the old release keeps running.
- **It failed before any migration ran.** The updater puts the old server files back and starts the old release
  by itself. Your settings stay as they are.
- **It failed after a migration ran.** The site stays closed and the updater prints one command: the one-line
  installer with the release and the install folder filled in. It runs the new updater; do not run the
  `scripts/update.sh` of a 0.9.x folder. Correct the cause shown above it and copy that command. To go back instead, [restore the dump](#restore-a-pre-update-sql-dump) first.

When updating an earlier 1.0 source build, forward `migrate` checks the known pre-1.0 profile and
machine-access differences and repairs them in place. `update.sh` prints the `SpaceWorks pre-1.0 repair:`
summary after a repair commits. See [the 1.0.0 repair details](upgrade-to-1.0.0.md#repair-for-earlier-10-source-builds).

For a supported pre-H1 transition, the updater verifies and pulls the target release before
stopping writers. If startup fails after the new topology is prepared, run the exact retry command
printed by the updater. It reuses the recorded target release, database identity and private
backup. Interruptions before topology preparation still require supervised recovery from the
retained backup.

## An update that was interrupted

The power went, or the terminal closed, during an update? Run the installer again and choose
**1) Update to this release**. It is the same command each time, also when the site is down:

```bash
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
```

It finds where the update stopped:

- **While server files were changing.** The old app was not touched. The installer puts the old server files back and
  starts the update again.
- **After the app was stopped.** It finishes the update with the release, the backup and the copy of the old server files
  that were recorded. It does not need the app to run.

Did somebody change a setting or a server file in between? The installer names it and asks before it goes on. Nobody
there to answer? It stops. Undo the change, or keep it with the same command and `SPACEWORKS_ACCEPT_CHANGES=1` right
before `sh`: `curl -fsSL ... | SPACEWORKS_ACCEPT_CHANGES=1 sh`. A changed server file is only kept if the app was already
stopped; otherwise the old file comes back, so copy your change somewhere else before you say yes. Your settings are never put back to an older state. Until the update is complete,
`apply-settings.sh` refuses, so that new settings do not mix with half-changed files. If you started the app by hand
after the migrations began, `--rollback` is not offered later, because the backup does not hold what was written since.

An update that **failed** and went back to the old release by itself needs nothing special: correct the cause and run the
same command. One that **failed** and left the site closed is finished by the command it printed, or by the same installer
command.

With HTTPS by Caddy, a server that restarts while the update changes files can leave Caddy stopped, because the
new Caddy settings are already there. Run the installer again; it finishes the update and Caddy starts.

## A setting that only the app has

The settings file (`.env`) is the only place for the settings that choose a key: `PII_KEY_BROKER`,
`PII_AWS_KMS_KEY_ID`, the same two with `ACCOUNT_` in front, `BACKUP_AGE_RECIPIENT`,
`TENANT_MIGRATION_AGE_RECIPIENT` and the two `BACKUP_ARCHIVE_..._KEY` settings. On a server that uses AWS KMS,
`PII_AWS_KMS_REGION` and `PII_AWS_KMS_ENDPOINT_URL` count too: an alias can name another key in another region. An older release also took them from the
shell or from a service file. Without them the app would go on with another key: it could not read personal data that
AWS KMS protects, or it would make backups that your private key does not open.

So setup, updates, `restore.sh`, `import-backup.sh`, `move-space.sh`, `apply-settings.sh` and `switch-services.sh` stop
before they start anything when the shell has one of them and the file does not, or has another value. A direct
`spaceworks-compose.sh` call stops only when it makes containers (`up`, `run`, `create`); `ps`, `logs` or `stop` go on and
ignore the value. Setup and updates also stop when only the app's container has the value. The message shows names, never
a value.

If this server does not use the value, remove it from the shell (`unset NAME`) and run the command again. If it does, copy
it into the file. This takes it from the container, running or stopped, and does not show it. Do it in the install folder,
as the owner of the file, once for each name:

```bash
name=PII_KEY_BROKER
app=$(docker ps -a -q --filter label=com.docker.compose.service=backend --filter label=com.docker.compose.oneoff=False --filter "label=com.docker.compose.project.working_dir=$PWD" | head -n 1)
line=$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$app" | sed -n "s/^$name=\(..*\)$/$name='\1'/p")
if [ -n "$line" ]; then { [ -e .env.before-copy ] || cp -p .env .env.before-copy; } && sed -i "/^$name=/d" .env && printf '\n%s\n' "$line" >> .env; else echo "The app has no $name."; fi
unset line
```

Then run `bash scripts/apply-settings.sh`, and the command that stopped. `.env.before-copy` is the file as it was before the
first copy; a later copy does not replace it. Delete it when the app works: it holds every key, and an old one would be
kept the next time. The same commands help when a message says that a saved setting contains a `$` that Compose replaces: they
save the value that the app really uses. Only a value with a `'` in it needs your own hand: write each `'` as `\'`.

**A server on release 0.9.x** has no `scripts/apply-settings.sh`. Run these two commands in the install folder instead, with
`sudo` before `bash` and `env` if you installed with it:

```sh
env MAKERSPACE_BACKEND_IMAGE=ghcr.io/spaceworks-labs/spaceworks-backend MAKERSPACE_IMAGE_TAG="$(cat .spaceworks-version)" bash scripts/init-host-orchestration.sh
bash scripts/spaceworks-compose.sh bundled up -d
```

The first one records the changed file, the second one starts the app with it. They are also the way on when you changed
`BACKUP_AGE_RECIPIENT` in the file yourself and the update now stops because the app still has the old one. The second
command is the same for HTTP, automatic HTTPS, a server without the website and outside object storage, because setup saved
that choice. Only if you turned on HTTPS by hand with `SPACEWORKS_COMPOSE_LAYER=tls`, write `env SPACEWORKS_COMPOSE_LAYER=tls`
before it. If a service file starts the app, take the old value out of it first. Releases 0.9.x always use their own database.

A message that this server protects data with AWS KMS, while the file does not say so, means that the database holds keys
that only AWS KMS opens. Put back `PII_KEY_BROKER=aws_kms` and the key id from your own notes or from the AWS console; no
local key can replace it.

## Verify a hosted frontend

The updater checks the running backend's complete revision and private readiness before
reporting success. For a split installation, verify the public frontend from a POSIX deploy
runner using the same full release commit:

```bash
python3 scripts/check-frontend-deployment.py --expected-revision "$RELEASE_SHA" --url "$FRONTEND_URL"
```

`FRONTEND_URL` is the configured HTTPS base URL. The checker gives a rollout time to converge
and succeeds when that endpoint serves the exact release commit in `deployment.json`.

## Rehearse application-image rollback

Use a disposable install of the previous published release. Seed a makerspace and staff
grant with the previous image, and save the previous schema's column inventory from `psql`
as a JSON file:

```sql
SELECT json_agg(json_build_array(table_name, column_name) ORDER BY table_name, column_name)
FROM information_schema.columns
WHERE table_schema = current_schema();
```

Apply the candidate migrations with all old writers stopped. Run
`tests/fork_parity/test_fx_m_rollback_schema.py` on an isolated database migrated by the
candidate, with `SPACEWORKS_ROLLBACK_SCHEMA` pointing to the saved JSON inside the test
runner. Every new required column on an existing table must have a persistent database
default or be generated by PostgreSQL.

Finish active tenant-dump captures on the release that started them before migrating.
The upgrade guard lists captures whose catalog the new release cannot continue.

The updater does not start the previous images on a migrated schema; this rehearsal covers an operator who does so
by hand. On the disposable install, make the candidate backend fail its readiness probe after migrations complete,
confirm the site stays closed, then set the previous image tag and start the application containers with
`up -d --no-deps`. With the previous image, sign up a fresh user, submit a membership request and enqueue an email
and a notification delivery. Confirm those writes persist, then start the candidate again
and confirm it can read and process the rows. An irreversible role or identity conversion
may require rehearsing the backup restore procedure as well.

## Fixed-role upgrade (2026-10-16)

The fixed-role data migration (`makerspaces/0092_fixed_roles_data`) is **irreversible**. It replaces
editable roles with seven built-ins and moves Machine Manager type assignments to each person.
Plan this as a stopped-writer upgrade, before invoking any updater that automatically runs migrations.

On an upgrade from 0.9.x to 1.0.0, the account split carries those reviewed staff roles and
machine-type assignments onto staff memberships on the same accounts. Migration output reports
missing, out-of-scope or incompatible grants by ID. The fixed-role preview remains required.

1. Make your copies first: steps 1 to 5 of [Before updating](upgrade-to-1.0.0.md#before-updating). Going back to the old
   release alone cannot undo this conversion; the copies can.
2. On the server, in the install folder, make sure that everything that writes is stopped. The database keeps running:

   ```bash
   cd /opt/spaceworks
   bash scripts/spaceworks-compose.sh bundled stop backend worker beat live
   ```

   Pause external API clients too.
3. Run the preview from the **new** release against your old database, **before** the update. Put the release you are
   going to in place of the example: it is the newest tag on the
   [releases page](https://github.com/SpaceWorks-Labs/SpaceWorks/releases), without the `v` in front. A fork uses its own
   image name:

   ```bash
   docker pull ghcr.io/spaceworks-labs/spaceworks-backend:1.0.0-main.7.abcdef012345
   MAKERSPACE_BACKEND_IMAGE=ghcr.io/spaceworks-labs/spaceworks-backend \
   MAKERSPACE_IMAGE_TAG=1.0.0-main.7.abcdef012345 \
     bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py preview_fixed_roles
   ```

   It only reads. `--json` and `--makerspace ID` are available for inspection;
   review an unfiltered preview before upgrading the deployment. Check each membership's mapped role
   set, dropped actions, E1/E2 gains, revoked invitations, pruned schedules and machine reach.
4. Resolve every **“must fix before upgrading”** notification rule. A `NotificationRecipient` with
   `kind=role` referencing an obsolete/custom role makes migration refuse and roll back. Repoint it
   to a surviving built-in or named users, or remove it using the old console. If the console is
   needed, start the old release for those edits (`bash scripts/spaceworks-compose.sh bundled up -d`), then stop all writers again,
   take a fresh backup and rerun the preview. There is no automatic role-to-user conversion.
5. The preview is clean and you have read it? Start the old release again. The installer asks the running app which
   release is the newest, so it cannot work while the app is stopped:

   ```bash
   bash scripts/spaceworks-compose.sh bundled up -d
   ```

6. Run the installer **at once**, while nobody uses the site, and choose **1) Update to this release**. It takes its own
   backup, stops the app, runs the migrations and starts the new release. Do not run `migrate` by hand:

   ```bash
   curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
   ```

   **You should see** `Update complete: 1.0.0-main.` and the rest of the release name.

   | You see | Do this |
   | --- | --- |
   | `Could not validate an eligible published main release. Start the app, then retry.` | The app is not running yet. Do step 5, wait a minute, and run the installer again. |
   | `Update failed; rolling application containers back to 0.9.` and then `Rollback complete` | The old release runs again: no migration had run. Correct the cause and run the installer again. |
   | `The check of the existing data did not pass` | The old release keeps running and nothing was migrated. The lines above it name each entry, for example a notification rule, and say what to change. Change them in the app and run the installer again. |
   | `The site stays closed.` | A migration had already run, so the old release is not started. Correct the cause and run the command printed below that line. For anything else see [Inspect a failed deployment](#inspect-a-failed-deployment). |

7. Check the roles, the notifications and each person's machine types under **Staff & roles**. Then tell people that the site is
   open, and turn scheduled jobs of your own and automatic deploys on again.

Mapping normally only narrows raw grants. E1 restores the canonical grants of a narrowed Space Manager;
E2 turns the legacy six handout actions into Handover, adding direct job collection. Preview reports
these exceptions. Machine links are dropped, never widened to whole types. A nonempty machine-only
scope loses Machine Manager to avoid widening notification fallback. Former exempt managers mapped
to Machine Manager receive only the types present at migration time; future types need assignment.
Space Manager remains exempt. Reversing the conversion requires a coordinated database restore and
old image, with the data-loss and object-continuity limits described below.

## Inspect a failed deployment

As the install owner, inspect logs before restarting anything:

```bash
bash scripts/spaceworks-compose.sh bundled ps -a
bash scripts/spaceworks-compose.sh bundled logs orchestration-init migrate orchestration-ready backend
```

Use the installation's recorded layer through the wrapper. Failed run-once containers remain for
inspection. A successful application-image rollback
leaves `.spaceworks-version` at the previous immutable release; no database restoration is needed,
because it only happens when no migration ran.

If an installer upgrade stopped while replacing its host runtime bundle or refreshing Compose trust
records, the error names a `backups/host-config-*` directory. Keep application writers stopped; as the
install owner, restore the saved runtime files to their original relative paths, then run
`bash scripts/init-host-orchestration.sh` with the installed version's backend image tag to recreate
matching configuration proofs. Then recreate the configured proxy edges with the wrapper's
`up -d --no-deps --force-recreate`: `frontend` for a website or `api-edge` for API-only, plus `caddy`
for TLS/SaaS layers. Atomic file replacement requires new bind mounts, even when Compose YAML
has not changed. This is host configuration recovery and does not restore the database.

## Moving off a single-box install

The single-box shape and its all-in-one image are no longer available. Before updating, run these
commands from the install directory using the **CURRENTLY INSTALLED scripts**:

```bash
bash scripts/spaceworks-compose.sh bundled stop app
bash scripts/spaceworks-compose.sh bundled rm -f app
printf 'none\n' > .spaceworks-layer
bash scripts/spaceworks-compose.sh bundled up -d
```

Then re-run the update. Data in the database and storage volumes is unchanged.

An older updater on a single-box host takes the database backup and refreshes host topology records,
then fails pulling the no-longer-published all-in-one image before replacing any container. Nothing
was deployed — follow the switch steps above, then retry.

## Restore a pre-update SQL dump

This is an offline database-owner recovery procedure, separate from verified archive restore.
The archive restore launcher takes a recorded restore UUID. Use the database-owner procedure below
for a `.sql.gz` file.

1. Suspend automatic deploys by setting the GitHub repository variable `SPACEWORKS_DEPLOY=false`,
   then stop the runner service with `sudo ./svc.sh stop` from its installation directory (default
   `/opt/spaceworks-runner`). Confirm no updater, backup or restore is running. Keep the shared
   host operation lock held through recovery, using Linux/WSL2 `flock`; do not clear a live lock.
2. Save the failed database and current `.env`, host pointer/configuration and version marker before
   replacing anything. Keep the object-storage volumes and continuity encryption keys unchanged.
3. Confirm the database name and server from the **active host database pointer**, and confirm that
   identity is the database captured by the selected dump. H1 recovery can change that pointer:
   `POSTGRES_DB` is not proof of the live application's database. A database owner must review this
   identity before any drop, create or restore command. A bundled database restores from `backups/pre-update-<timestamp>.sql.gz`
   with the bundled-container procedure below. An outside database (`SPACEWORKS_DATABASE=external`) has a
   `backups/pre-update-<timestamp>.dump` (custom format, taken with the version-matched `pg_dump`): restore it with
   the same-major `pg_restore --clean --if-exists --no-owner --no-acl` as the owner login on the direct connection,
   or use your provider's own point-in-time restore and then re-run the grants step. See
   [Backup and restore](backup-and-restore.md#roll-back-an-upgrade).
4. Stop the whole application stack, including web front, live streams, workers and
   schedulers. Keep only the database container running. Confirm all writers are disconnected. Check
   the dump's integrity with `gzip -t backups/pre-update-<timestamp>.sql.gz`.
5. As the database owner, recreate the explicitly confirmed target database and stream the decompressed
   SQL into `psql` with `ON_ERROR_STOP=1`. Use the matching client inside the database container. Do not
   import into a database still holding application tables, and do not ignore SQL errors. A partial
   import stays offline until a complete restore succeeds.
6. Reprovision the least-privilege runtime grants for that exact database through the shipped
   orchestration-ready grants-only path (`SPACEWORKS_GRANTS_ONLY=1` and
   `SPACEWORKS_GRANT_DATABASE_NAME=<confirmed database>`). Verify the active pointer still names it.
7. Set the previous immutable release's image tag and `.spaceworks-version`, pull those application
   images, and start through the existing orchestration/migration gates. Check readiness before
   reopening access or restarting the deploy trigger. If grants, host trust, recovery gates or
   readiness refuse startup, keep writers stopped and resolve the refusal.

A SQL-only restore does not reproduce object bytes or rewind object mutations after the dump. For
coordinated database/object recovery use a compatible verified deployment archive and its recovery
workflow. Do not waive the host capability, signature, compatibility or quarantine gates.

## Existing verified archive restore

The backup feature and its independent host supervisor remain. Request/confirm the restore through
its existing backup workflow and obtain the recorded RestoreOperation UUID. For an admitted legacy
in-place restore, run the root-owned launcher on Linux/WSL2 with the configured age identity and the
full, resolved path to the install directory:

```bash
sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py restore "<install-dir>" <restore-uuid>
```

The supervisor verifies the archive and compatibility before destructive changes, drains writers,
takes its own pre-restore snapshot, restores the database and objects, reprovisions grants, and checks
readiness/recovery state. Follow any restore-diff decision in the backup console. A disaster/reset
restore enters quarantine: run the existing superadmin recovery workflow and acknowledge residual risk
before allowing normal writes. Interrupted destructive work uses its durable rollback journal.

Before any control-state change, snapshot, restore or interrupted rollback, `restore.sh` queries
the active application's database name, OID and deployment UUID through the committed wrapper,
and compares them with a direct query of the bootstrap database (the bundled `db` container, or the outside
database through the owner login when `SPACEWORKS_DATABASE=external`) while holding the host
operation lock. The complete identities must match. A pointer that names a different database (a sibling cutover)
is refused **before any restore effect**; use the supported cutover recovery coordinator instead.
Every snapshot, replacement, rollback and grant reprovisioning uses that explicitly proven database
name. Do not reset the pointer to make the check pass.

`restore.sh` is the legacy path and refuses compound envelopes, including envelopes without sovereign
slices. Compound archives require their supported host coordinator;
do not force them through the legacy supervisor or treat a verified offsite copy as a proven restore.
