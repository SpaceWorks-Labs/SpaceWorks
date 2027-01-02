# Restore

**You see:** records were deleted or changed by mistake, the database will not start, or the server is gone.

## First safe check

Decide how much is damaged. Restoring more than you need loses the work done since the backup.

| Damage | Use |
| --- | --- |
| One space | **Restore one space** in the staff console. It shows a preview and takes a safety backup first. |
| An update went wrong | [A failed upgrade](failed-upgrade.md) |
| The whole server or database | The disaster restore below |

Do not delete anything on the damaged server yet. If it still starts, leave it as it is.

## What to do

These are the steps for a **disaster restore**: the whole server, or its whole database. Take them one at a time. Each
one says what you should see. If you see something else, stop there and read
[Get help when](#get-help-when).

### What you need

| You need | Where it is |
| --- | --- |
| The backup file, ending in `.tar.age` | Downloaded earlier, or in your offsite bucket. To fetch it, see [Bring a copy back](../how-to/offsite-backups.md#bring-a-copy-back-to-a-new-server). |
| `spaceworks-age-identity.txt` | Your own copy of the platform key. See [Copy the keys off the server](../hosting/backups.md#copy-the-keys-off-the-server). |
| `spaceworks-env.txt` | Your own copy of the old server's `.env`. |
| `spaceworks-restore-key.txt` | Your own copy of the restore key. Without it the whole server still comes back, but older backups of a single space cannot be opened. |
| The release the backup was made with | Your own copy of `.spaceworks-version`, such as `1.0.0-main.7.abcdef012345`. |

Without the platform key the backup cannot be opened, by you or by anyone else.

**Still on the same server, and it runs?** Put `spaceworks-age-identity.txt` and the backup file in your home folder,
then start at step 4.

### Prepare a new server

1. **Install the exact release the backup was made with**, on an empty Linux server. A newer one is refused. Put your
   release in place of the example:

   ```bash
   curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh -s -- --version 1.0.0-main.7.abcdef012345
   ```

   Was the old server installed from a fork? Add `--repo owner/name` at the end, with the fork's own name.

   You do not know the release? A backup downloaded from 1.0.0 or later has it in its file name. Otherwise install the
   newest one and do steps 2 to 4. The refusal in step 4 names the release and changes nothing. Then start again on an
   empty server. Is the backup from 0.9.x? Read [A backup from 0.9.x](#a-backup-from-09x) first.

   Give the same web address as before, and point your domain at this server first. The makerspace name and the areas
   do not matter: the restore replaces them.

   **You should see** `SpaceWorks <release> is installed and running.` Write down the admin username it shows.

2. **Copy your four files to the new server.** A backup you downloaded has a long name, such as
   `spaceworks-deployment-(long code).tar.age`. Rename it to `archive.tar.age` first. Then run this on your own computer:

   ```bash
   scp spaceworks-age-identity.txt spaceworks-restore-key.txt spaceworks-env.txt archive.tar.age you@your-server:
   ```

3. **Give the new server the old server's signing pair and restore key.** Run this on the new server:

   ```bash
   cd /opt/spaceworks
   cp -p .env .env.before-restore
   sed -i '/^BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY=/d; /^BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY=/d; /^TENANT_MIGRATION_AGE_RECIPIENT=/d' .env
   { echo; grep -E '^(BACKUP_ARCHIVE_(SIGNING_PRIVATE|VERIFY_PUBLIC)_KEY|TENANT_MIGRATION_AGE_RECIPIENT)=' ~/spaceworks-env.txt; } >> .env
   sudo install -m 440 -o root -g 10001 ~/spaceworks-restore-key.txt /var/lib/spaceworks/ops/restore-key/identity.txt
   grep -cE '^(BACKUP_ARCHIVE_|TENANT_MIGRATION_AGE_RECIPIENT=)' .env
   bash scripts/apply-settings.sh
   ```

   **You should see** `3`, and at the end a line that starts with `[Space Works settings] Control plane:`. You do not
   copy the other keys: they are inside the backup and the next step puts them back.

### Restore

4. **Start the restore.** Use the full path of the install folder. The username is the admin of **this** server, from
   step 1:

   ```bash
   sudo env BACKUP_AGE_IDENTITY_FILE="$HOME/spaceworks-age-identity.txt" python3 -I /usr/local/lib/spaceworks/recovery/run.py import-backup /opt/spaceworks "$HOME/archive.tar.age" admin
   ```

   It can take from a few minutes to more than an hour. Do not close the window.

   **You should see**, near the end, `Restore completed in quarantine` and then `Restore supervisor completed.` The
   website now lets nobody in. That is expected; go on with the next part.

   If you started a restore in the console instead, run it with its ID:

   ```bash
   sudo env BACKUP_AGE_IDENTITY_FILE="$HOME/spaceworks-age-identity.txt" python3 -I /usr/local/lib/spaceworks/recovery/run.py restore /opt/spaceworks <restore-uuid>
   ```

   | If it stops with | Do this |
   | --- | --- |
   | `archive and target source builds differ` | This server has another release than the backup. The message names the release the backup needs and the command that installs it. An older release needs a new, empty server. |
   | `Restore-blocking setting preflight failed:` and some names | Copy the lines with those names from `spaceworks-env.txt` into `.env`, run `bash scripts/apply-settings.sh`, and start step 4 again. |
   | `The age identity is missing or not canonical.` | The path to `spaceworks-age-identity.txt` is wrong. |
   | `Another backup, restore, verification, or update is running.` | Wait for it to end, then start step 4 again. |
   | `Recover the interrupted environment first` | Run step 4 with `import-backup /opt/spaceworks --recover-environment` in place of the file and username, then run step 4 again. |

### Sign in after a restore

After a disaster restore every old password, session, API client and device key has stopped working, on purpose. Nobody
can sign in until you do this:

5. **Make a new password for the superadmin.** The username is the one from the **old** server now:

   ```bash
   cd /opt/spaceworks
   bash scripts/recover-superadmin.sh <username>
   ```

   **You should see** `Recovered superadmin: <username>` and `One-time displayed password:` with a password. Copy it
   now; it is not shown again. The command also removes the old authenticator, because a second step cannot be checked
   until the quarantine is lifted.

   Forgot the username? This lists the superadmins:

   ```bash
   bash scripts/spaceworks-compose.sh bundled exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select username from accounts_user where is_superuser"'
   ```

6. **Sign in** at `https://<your-address>/admin` with that username and password.

   **You should see** a page headed **Recovery quarantine**, with the title **Staff access is paused**. The control panel
   (`/control/`) stays closed until the next step is done.

7. Read the risk text, tick **I reviewed the restore report where one exists and accept this exact residual risk.** and
   press **Lift quarantine**.

   **You should see** the normal console.

### Spaces that moved to or from this server

8. **Did a space move to or from this server after this backup was made?** The restored server has forgotten that move,
   so the space could be open twice. No such move? Go on with step 9.

   - **It moved away.** Archive the space here at once. It lives on the other server.
   - **A move to this server was stopped.** Choose **Stop the import of (space name) for good** again. If the import is
     not listed, do not use the old file: ask for a new export.

   **You should see** no open copy here of a space that lives on another server.

### Start the services again

9. **Start the background services.** The restore leaves them stopped, so no email, reminder or backup goes out yet:

   ```bash
   bash scripts/spaceworks-compose.sh bundled up -d --no-deps worker beat live
   bash scripts/spaceworks-compose.sh bundled ps
   ```

   **You should see** `worker`, `beat` and `live` as `Up`. If you chose to run without Redis, leave out `worker`. The end
   of step 4 names the services your server has, after `before starting:`.

### Finish

10. Set up two-step sign-in again for this account, and choose a password of your own.
11. Tell everyone to press **Forgot password?** once. Their old passwords do not work. Their second step after that:

    | They use | It works again when |
    | --- | --- |
    | An authenticator app | The old encryption keys are back. The restore puts them back, also under a new web address. |
    | A passkey | The web address is the same as before. Under a new address they use the authenticator or a recovery code. |

    Is another superadmin shut out? Run `bash scripts/recover-superadmin.sh <username>` again for that account. It
    now prints a one-time sign-in link. If it says the account has no password, answer nothing, set one with the
    `changepassword` command it shows, and run it again. For staff and members, see
    [Reset someone's second factor](../how-to/staff-and-superadmin-mfa.md#reset-someones-second-factor).
12. Connect again what holds its own key: API clients, displays, devices and kiosk stations.
13. **Only on a new server,** let it make backups again, then copy its keys off the server, because it has a new platform
    key:

    ```bash
    MAKERSPACE_IMAGE_TAG="$(cat .spaceworks-version)" bash scripts/init-host-orchestration.sh
    ```

    Then open **Platform > Data & recovery > Backup & restore**, choose **Whole platform** and press
    **Create full deployment archive**. After that, follow [Copy the keys off the server](../hosting/backups.md#copy-the-keys-off-the-server).
14. Remove the files you no longer need from this server:

    ```bash
    rm ~/spaceworks-age-identity.txt ~/spaceworks-restore-key.txt ~/spaceworks-env.txt ~/archive.tar.age
    ```

The restore takes its own snapshot first and puts it back if a step fails. An outside database needs the
[owner login and a confirmation](../backup-and-restore.md#disaster-restore-outside-database-supabase-neon-rds-and-similar)
as well.

### A backup from 0.9.x

A whole-server backup made on 0.9.x **cannot be restored on 1.0.0 or newer**. The restore refuses it, because it takes
only the exact release that made the backup, and a 0.9.x backup does not name its release. The 1.0.0 installer cannot
install 0.9.x either. Make a new backup right after you update to 1.0.0.

- **You updated and want to go back to before the update.** Do not use the whole-server backup. Use the folder
  `spaceworks-before-1.0.0` from the [upgrade guide](../upgrade-to-1.0.0.md#before-updating), or the copy the installer
  saved in `/opt/spaceworks/backups`. See [A failed upgrade](failed-upgrade.md).
- **The 0.9.x server is gone and this backup is all you have.** Two 0.9.x releases still have their images:
  `0.9.3-main.29.c1f9518a5eed` and `0.9.2-main.27.913df57c490a`. A backup made on exactly one of them can come back this
  way. Your copy of `.spaceworks-version` names the release. **We have not tried these steps**, so work on an empty spare
  server, keep the backup file safe, and ask for help if a step looks different:

  1. Get that release and set it up. The example is for 0.9.3: for the other one, put its name in both places:

     ```bash
     git clone --branch v0.9.3-main.29.c1f9518a5eed https://github.com/SpaceWorks-Labs/SpaceWorks.git spaceworks-old
     cd spaceworks-old
     MAKERSPACE_IMAGE_TAG=0.9.3-main.29.c1f9518a5eed bash setup.sh
     ```

  2. Give it the old signing pair from your copy of the old `.env`, as in step 3 above, then restore with its own script:

     ```bash
     sudo env BACKUP_AGE_IDENTITY_FILE="$HOME/spaceworks-age-identity.txt" bash scripts/import-backup.sh "$HOME/archive.tar.age" admin
     ```

  3. When your data is back, [update to 1.0.0](../upgrade-to-1.0.0.md) and make a new backup.

  A backup from another 0.9.x release is refused there too. [Get help](#get-help-when) before you try anything else.

### A moved space failed to import

For a `tenant_import_failed` alert, read the failure code on the import. Nothing is live yet, and the old server still
has the space. Fix the cause and start the import again. See
[Move a space to this server](../self-hosting.md#move-a-space-to-this-server-self-host-move).

## Confirm it worked

`GET /api/v1/health/readiness/` answers 200. Sign in, open a loan, an event and a payment receipt, and check that an
uploaded file opens. Send yourself a **Forgot password?** email: when it arrives, the background services work too.

## Get help when

The restore refuses the archive's signature, version or database identity. Do not work around a refusal: it
protects the data you still have. Keep the archive, the restore ID and the output.
