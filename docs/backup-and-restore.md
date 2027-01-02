# Backup and restore

One guide for keeping a Space Works install recoverable: what is backed up, how often, where the copies go,
how to restore each kind of install, how to go back after an upgrade, and how to prove a backup works.
Background and the exact commands for key rotation, drills and self-host moves stay in
[Self-hosting](self-hosting.md#backups); the update-specific procedures stay in
[Database recovery after an update](update-recovery.md).

## What is backed up

| Layer | What it holds | Made by | Restored with |
| --- | --- | --- | --- |
| **Whole-deployment archive** | The entire database (every space, every module, accounts, audit, money, the encrypted fields as stored, the database's own immutability triggers) plus the object files, signed and encrypted to the **platform key** | Every night from 00:05 (tried again every half hour until 04:35 while another backup runs), and on demand (Backup and restore, or `/control/`) | [Disaster restore](#disaster-restore-bundled-database) |
| **One-space archive** | One space's rows and files (guest passes, minors and consents, incidents, volunteer credits, supervised sessions, bookings, loans, events and so on). Accounts, the live audit history, money records and evidence photos are append-only and are never rolled back | Nightly, two spaces per ten minutes between 01:00 and 08:00, and **Back up now** | The app: Backup and restore, choose the space, preview, confirm with your password and the space slug |
| **Pre-update dump** | A SQL dump of the active database, taken before every update | `scripts/update.sh` (and the automatic deploy runner) into `backups/` | The documented offline procedure, [below](#roll-back-an-upgrade) |
| **Offsite copies** | A verified copy of any archive above on an S3-compatible destination you own | Every five minutes while a destination is enabled | [Offsite copies](#offsite-copies) |

Retention: nightly archives keep 7 daily copies and 4 weekly copies; on-demand archives keep the configured
number of days (default set under Backup settings). The newest verified offsite copy of each destination is never
pruned, even past its window.

```mermaid
flowchart LR
  data[("Database and object files")] --> whole["Whole-deployment archive<br/>nightly, sealed to the platform key"]
  data --> space["One-space archive<br/>nightly or Back up now"]
  upd["Every update"] --> pre["Pre-update dump in backups/"]
  whole --> off["Offsite copy in your own S3 bucket<br/>read back and checked"]
  space --> off
```

### What is not in a backup

- **Your `.env` and keys.** The archive carries ciphertext; the keys that open it (`SECRET_KEY`,
  `API_CLIENT_ENC_KEY`, `PII_MASTER_KEY`, `PII_SEARCH_HASH_KEY`, `AUDIT_MAC_MASTER_KEY`, `ACCOUNT_PII_MASTER_KEY`,
  `EVENT_REGISTRATION_CREDENTIAL_*`, `PUSH_TOKEN_HMAC_KEY` and the rest of the continuity set) travel in the
  archive's sealed continuity record, but keep an independent copy of `.env` off the server anyway. Losing them makes
  encrypted fields (minors' guardian details, incident notes, integration and wallet secrets) unreadable.
- **The platform key.** Setup makes it on the server, in a file named `age-identity.txt`. Nothing else opens a
  whole-deployment archive. [Copy it off the server](hosting/backups.md#copy-the-keys-off-the-server) on the first day:
  if the server dies and you have no copy, those backups are lost.
- **Files you mounted yourself:** deployment-wide wallet certificates (`WALLET_*_FILE`), the web-push VAPID key and
  any provider credentials supplied only through the environment.
- **Expired evidence photo bytes.** The photo record, scans, remarks and audit trail stay; the bytes follow the
  evidence-retention window.
- **Platform-level settings are not part of a space move.** Request-rate overrides, the hosting switch, each
  space's hosting type, and wallet signing credentials (platform or per space) are never in a tenant export or a
  one-space archive; they are re-entered on the target.

## How often, and where the copies go

- Whole deployment: nightly. One space: nightly. Pre-update: on every update. Run one any time before risky changes.
- **Whether anybody has to wait depends on the file storage.** Where both buckets keep versions, as the bundled
  storage does, a backup stops nothing and nobody waits. On a bucket without versions (for example R2) an upload
  address that a browser already holds could still change a file during the copy, so the backup first waits until the
  longest one has ended: about 15 minutes with the standard settings.
  - A **one-space backup** then stops only changes in that space. Reading goes on, and so do all other spaces.
    The nightly one-space backups close a few spaces together and wait once for all of them.
  - A **whole-platform backup** stops the whole server for that time, reading included. People are told that a
    backup is running and when to try again.

  The Backup and restore page shows what applies to your server, and it says when a night did not reach every space.
  Versioning on both buckets (`mc version enable`, or your provider's setting) ends the wait.
- Keep at least one copy **off this server**. Add a destination under Backup and restore, **Offsite copies**
  (any S3-compatible bucket: R2, B2, S3, Supabase Storage, MinIO elsewhere). Space Works uploads the encrypted archive,
  reads it back and checks its size and SHA-256 before it counts as a copy; verified copies are re-checked every
  30 days.

## Offsite copies

- **Add and test** a destination, then **probe** it (a read/write check). These need no extra proof.
- **Push now, rotate credentials, retire a destination and rehydrate an archive** (bring a copy back from the
  destination) are destructive or credential-bearing: they ask you to confirm your password again if you have not
  signed in in the last ten minutes (`recent_reauth_required`). Every step is audited.
- A copy is only trusted once its read-back matches. A failed verification stays visible on the destination and is
  retried; it is never silently counted.
- When a space is purged, its offsite copies are no longer kept as the last ones: each ends with its normal
  retention, at the latest 90 days after the purge. Copies at a retired destination, of a space or of the whole server, are out of
  reach for Space Works: they never expire and hold the data until you delete them at the provider. The purge screen counts them.

## Files that are gone from the storage

A backup, of one space or of the whole server, nightly, by hand or before a restore, does not fail because
single files are gone.

- Only a file the storage itself reports as not existing is left out. The backup lists it and is shown as
  "Complete, N files missing". The superadmins get one email about it, and another only when a later backup
  lacks more files.
- The newest backup without missing files is kept longer than usual, on the server and at an offsite destination,
  but for at most 90 days beyond its normal end. Otherwise data that people had erased would stay in it for good.
  The lists show the day. 14 days before, the superadmins get one email: "the last complete backup of ... ends on
  ...; later ones lack N files". If you still need files that only it holds, restore or download it before that day.
  The 14 days always count from that email, or from the first try to send it. After a long pause without backups,
  the last complete one therefore ends 14 days after the warning that follows the next run, even if the 90 days are over.
  Only when no newer backup exists at all does the last one stay until there is one.
- Offsite copies made before 1.0.0 count as complete: until then a backup failed when a file was gone.
- An upload that was started and never finished is not a lost file. It is listed as never uploaded, is not
  counted and causes no warning and no tick. The same holds when a space moves to another server: the record
  moves without a file.
- The backup still fails when the storage cannot be reached, refuses the login, or returns a file that is wrong
  or unreadable.
- It also fails when, in one of the two buckets (private files, public images), more than half of the files are
  gone and at least 10 of them. Below 10 files in a bucket this limit does not apply, as long as the storage
  answers for the bucket.
- When the last backup had files in a bucket and now all of them are gone, the warning says so: check the
  bucket name (`AWS_STORAGE_BUCKET_NAME` or `PUBLIC_IMAGE_BUCKET`) first.
- Restoring from such a backup asks for the same tick as a damaged file (below).
- A restore drill reports the number of missing files.
- A whole-platform restore and a one-space extraction bring back everything the backup holds; the listed files
  stay missing.
- Moving a space to another server stays strict for finished uploads: a missing file fails the move. Only
  people's own pictures that were changed or removed during the copy are left out. Restore the file or remove
  the record first.

## Restore

Pick the row that matches what went wrong.

| Situation | Procedure |
| --- | --- |
| One space was damaged or edited by mistake | **Restore one space** in the app. Preview first: it lists what will be replaced, rows after the restore point that are kept (money, audit, evidence) and anything that blocks it. A safety backup of the space is taken before anything changes |
| The server is lost, or the database is unusable | **Disaster restore** on a new or reset install, below |
| An update went wrong | [Roll back an upgrade](#roll-back-an-upgrade) |
| Moving one space to another server | Tenant export and import ([Self-hosting](self-hosting.md#move-a-space-to-this-server-self-host-move)) |

```mermaid
flowchart TD
  q{"What went wrong?"}
  q -- "One space damaged" --> one["Restore one space in the app<br/>preview first, safety backup taken"]
  q -- "Server or database lost" --> where{"Where is the database?"}
  where -- Bundled --> b["Run the protected recovery launcher"]
  where -- Outside --> o["Run the protected recovery launcher<br/>with the database owner login"]
  b --> quar["Quarantine: recover_superadmin on the server,<br/>sign in, Lift quarantine, start the background services"]
  o --> quar
  q -- "An update went wrong" --> u{"Did it fail midway?"}
  u -- yes --> auto["Images roll back by themselves; database stays migrated"]
  u -- "No, going back on purpose" --> pre["Restore the pre-update dump and deploy that release"]
  q -- "Moving one space" --> mv["Tenant export and import"]
```

### Disaster restore, bundled database

New to this, or in a hurry? [Restore](runbooks/restore.md) has the same steps one by one, with what you should see.

1. Install the **exact release that made the backup** on the new host; an archive is refused by any other release. Then
   copy the old server's `BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY` and `BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY` into `.env` and run
   `bash scripts/apply-settings.sh`. The other keys are in the archive and are put back by the import.
2. Put the platform age identity on the host for this run only: `BACKUP_AGE_IDENTITY_FILE` (default
   `<ops>/work/age-identity.txt`). Remove it afterwards.
3. Run the root-owned launcher installed by the verified installer. Use the full, resolved path to your install
   directory in place of `<install-dir>`.

   - For a downloaded archive, import it and start the restore with:

     ```bash
     sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py import-backup "<install-dir>" <archive.tar.age> <superadmin-username> [expected-sha256]
     ```

   - For a restore already requested in the console, run it with its restore ID:

     ```bash
     sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py restore "<install-dir>" <restore-uuid>
     ```

   The supervisor verifies the archive, drains writers, takes its own pre-restore snapshot, restores the database
   and objects, re-grants the runtime database login and checks readiness. If anything fails it puts the snapshot back.
4. A disaster restore ends in **quarantine**. Old passwords and sessions stop working and `/control/` is closed. Run
   `bash scripts/recover-superadmin.sh <username>` on the host, sign in at `/admin` with the password it prints, and press
   **Lift quarantine**. The exact commands are in
   [Sign in after a restore](runbooks/restore.md#sign-in-after-a-restore).
5. Start the background services, which the restore leaves stopped:

   ```bash
   bash scripts/spaceworks-compose.sh bundled up -d --no-deps worker beat live
   ```

   Then run the [verification](#verify-a-backup) checks.

Restoring recreates every immutability trigger (guest passes, evidence, audit, booking decisions, equipment
snapshots) because the database catalogue is part of the dump and is checked against the release's managed
function catalogue; a restore that would lose one is refused.

### Disaster restore, outside database (Supabase, Neon, RDS and similar)

The same two commands apply when `.env` has `SPACEWORKS_DATABASE=external`. Differences:

- The restore runs from a one-off backend container with the **owner** login (`SPACEWORKS_MAINTENANCE_DATABASE_URL`,
  the direct or session connection, never a transaction pooler and never the narrow runtime login).
- Because the outside database always holds freshly migrated tables, the restore refuses to replace it unless it holds
  no accounts yet or you confirm. Add `--replace` after the restore ID on the `restore` command, pass
  `SPACEWORKS_RESTORE_REPLACE=1` to the launcher through `sudo`, or type the database name when asked.
- A pre-restore dump is written to a root-only directory first and put back if the restore fails or is interrupted.
- The host copies the archive's database dump there too and checks it against the archive's signature before using it.
- The client is chosen by the server's major version (16 or 17); another major is refused.

### A damaged or missing file in a one-space restore point

A damaged file does not block an emergency restore.

- A file the storage still holds intact, or that no restored record needs, is not counted.
- For any other file the preview says how many would be missing and which records lose them (type, number
  and the first few names).
- To go on, tick the box "Restore without these N files" and type the space's slug. Without the tick the restore is
  refused. The activity log records the number. Nothing the storage still holds is overwritten or deleted for it.
- If more files are lost between the preview and the restore, it stops and asks for a new preview.
- The safety backup taken first goes on without files that are already gone; the result and the activity log say
  how many it lacks.
- A restore point whose records (not its files) are damaged cannot be restored. Choose another one.

### Restore one space from a whole-deployment archive

Extract the space on a trusted machine and copy only the decrypted directory to the host
([Restore one space](self-hosting.md#restore-one-space)); it then appears as a restore point for that space.

## Roll back an upgrade

Run `bash scripts/update.sh --rollback` or select installer option **8**. The command verifies the latest
pre-update database and host snapshot and checks for post-update activity. Roll forward with a fixed release
if activity exists. A clean rollback restores the database and host snapshot and starts the pinned previous
release. Restore a matching object-storage backup separately if uploaded files need to be recovered.
Older dumps without database watermarks can be used with the
[manual recovery procedure](update-recovery.md#restore-a-pre-update-sql-dump).

## Verify a backup

A backup you have not restored is a hope. Check on a schedule:

1. **Drills.** The server drills one space every seven days (configurable): it restores that space's latest archive into a
   throwaway database with a throwaway key, checks every row and object, then destroys both. Failures email the
   superadmins; review them under Backup keys, drills and notices.
2. **Offsite copies.** Open the destination: every upload shows `verified` and the read-back time.
3. **After any restore.** `GET /api/v1/health/readiness/` is ready; the superadmin Platform dashboard shows backups,
   offsite copies and the scheduler green; spot-check a guest pass, a minor's consent (the guardian name must read back)
   and an incident in a restored space.
4. **Before a release.** On a development stack run the live round trip, which seeds sample data, backs it up,
   wipes it, restores it and checks counts, an encrypted field and the immutability triggers:

   ```bash
   ./scripts/dev.sh up --build
   ./scripts/dev/backup-roundtrip.sh --clean
   ```
