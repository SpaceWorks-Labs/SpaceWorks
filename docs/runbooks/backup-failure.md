# A backup failed

**You see:** a "Deployment backup failed" email (`backup_failed`), a "Backup of (space) failed" email (`space_backup_failed`), or the Platform dashboard shows the backup check
as a warning or an error. It warns when the last good backup is older than one and a half times the schedule,
and errors after three times.

## First safe check

Read the reason on the failed run, in the staff console under **Backup and restore**. Then look at the worker, which
makes the backup:

```bash
bash scripts/spaceworks-compose.sh bundled ps
bash scripts/spaceworks-compose.sh bundled logs --tail 200 worker beat
df -h
```

## What to do

1. **Disk or bucket full:** follow [Storage is full](storage-full.md) first.
2. **The key is refused or retired:** check which key the server uses.

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py backup_keys status
   ```

   A retired key is refused on purpose. Put the current public key in `BACKUP_AGE_RECIPIENT` and restart. See
   [Rotate encryption and secret keys](../how-to/rotate-keys.md#backup-keys).
3. **The worker or scheduler is down:** follow [Stuck jobs](stuck-jobs.md).
4. **An offsite copy failed:** open the destination, run its probe, and fix the credentials or the bucket. The archive
   on the server is still good.
5. Press **Back up now**.

Do not delete older archives to make room. They are your only way back until a new backup succeeds.

### "Complete, N files missing" is not a failure

The backup is good, but the file storage had already lost N files when the backup was made, so it does not hold them.
You get one "Backup complete, N files missing" email, and another only when a later backup lacks more files. The
Platform dashboard shows the backup check as a warning until a backup is complete again.

1. Check the bucket: did someone delete files, or does a lifecycle rule delete them? If the warning says that all files
   of one bucket are gone, check the bucket name in the storage settings first.
2. An older backup may still hold the files. The newest backup without missing files is kept for at
   most 90 days beyond its normal end, on the server and at an offsite destination. The lists show the day, and one
   email comes 14 days before it. Take the files you need out of it before then.
3. If at least ten files of one bucket are gone, and they are more than half of it, the backup fails instead: the server
   then probably uses the wrong bucket or the wrong credentials.

## Confirm it worked

The new run shows as finished, the backup check on the Platform dashboard is green, and the offsite copy shows
`verified`.

## Get help when

Two runs in a row fail for a reason you do not understand, or the newest good backup is more than three days old.
Do not update or restore anything until a backup succeeds.
