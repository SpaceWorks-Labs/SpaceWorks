# Restore

**You see:** records were deleted or changed by mistake, the database will not start, or the server is gone.

## First safe check

Decide how much is damaged. Restoring more than you need loses the work done since the backup.

| Damage | Use |
| --- | --- |
| One space | **Restore one space** in the staff console. It shows a preview and takes a safety backup first. |
| An update went wrong | [A failed upgrade](failed-upgrade.md) |
| The whole server or database | The disaster restore below |

Before a disaster restore, make sure you have the archive, its platform age identity and the same `.env` keys. Without
the keys, encrypted fields stay unreadable.

## What to do

1. Install the same release, or a newer one, with the same `.env` keys.
2. Put the platform age identity on the server for this run only (`BACKUP_AGE_IDENTITY_FILE`).
3. Start the restore. Use the full path of the install directory.

   ```bash
   sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py import-backup "<install-dir>" <archive.tar.age> <superadmin-username>
   ```

   For a restore already requested in the console, use its ID:

   ```bash
   sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py restore "<install-dir>" <restore-uuid>
   ```
4. The server opens in quarantine. A superadmin reviews the restore and accepts it before normal work resumes. See
   [The recovery gate is closed](recovery-gate.md).
5. Remove the age identity from the server.

The restore takes its own snapshot first and puts it back if a step fails. If it is interrupted, run the same command
again. The full procedure, including an outside database, is in [Backup and restore](../backup-and-restore.md#restore).

### A moved space failed to import

For a `tenant_import_failed` alert, read the failure code on the import. Nothing is live yet, and the old server still
has the space. Fix the cause and start the import again. See
[Move a space to this server](../self-hosting.md#move-a-space-to-this-server-self-host-move).

## Confirm it worked

`GET /api/v1/health/readiness/` answers 200. Sign in, open a loan, an event and a payment receipt, and check that an
uploaded file opens.

## Get help when

The restore refuses the archive's signature, version or database identity. Do not work around a refusal: it
protects the data you still have. Keep the archive, the restore ID and the output.
