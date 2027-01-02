# A failed upgrade

**You see:** `scripts/update.sh` or the installer stopped with an error, or the site misbehaves after an update.

## First safe check

```bash
bash scripts/spaceworks-compose.sh bundled ps -a
bash scripts/spaceworks-compose.sh bundled logs orchestration-init migrate orchestration-ready backend
```

Read the last lines the updater printed. If it gave you a retry or resume command, use exactly that command.

## What to do

1. **The updater put the previous version back.** The site runs. The database keeps the newer structure, which the
   previous version supports. Fix the reported cause and update again when it suits you.
2. **The site is down and nobody has used the new version:** go back to the version and database from before the
   update.

   ```bash
   bash scripts/update.sh --rollback
   ```

   Installer option **8** does the same.
3. **The rollback refuses because people already used the new version:** stay on it and move forward to a fixed
   release. Going back would delete their work.

   ```bash
   bash scripts/update.sh --force
   ```
4. **Uploaded files are missing:** the update's own backup covers the database only. Restore the matching file backup.

Never edit the database to get past a failed migration.

## Confirm it worked

`GET /api/v1/health/readiness/` answers 200, `.spaceworks-version` names the release you expect, and the backup,
offsite and scheduler checks are green.

## Get help when

Both the update and the rollback fail. Keep the containers, `deployment.log` and the `backups/` folder as they are, and
follow [Database recovery after an update](../update-recovery.md).
