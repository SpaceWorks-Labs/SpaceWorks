---
title: Backups and restore
group: Hosting
order: 90
summary: What is backed up and how often, offsite copies, the restore procedures, verifying a backup and moving a space.
---

# Backups and restore

A backup you have not restored is a hope. This page is the short version; the full guide with every command is
[Backup and restore](../backup-and-restore.md).

## What is backed up

| Layer | What it holds | Made by |
| --- | --- | --- |
| Whole-deployment archive | The entire database and the object files, sealed to the platform key | Every night from 00:05, and on demand |
| One-space archive | One space's rows and files. Accounts, audit history, money records and evidence photos are append-only and never rolled back | Nightly, and **Back up now** |
| Pre-update dump | A SQL dump of the active database | Every update, into `backups/` |
| Offsite copy | A verified copy of any archive on an S3-compatible destination you own | Every five minutes while a destination is enabled |

Nightly archives keep 7 daily and 4 weekly copies. The newest good backup of the platform and of each space is kept past its expiry until a newer one exists, and you are emailed when a nightly backup fails. If no backup has succeeded for 36 hours, or no scheduled job has run for 2 hours, every superadmin sees a warning on every console page and gets one e-mail a day. After a start or a restore the server first waits 2 hours, so a missed backup can catch up; a server that is switched off every night is still told. The web server checks this, so a stopped scheduler is still noticed; it also writes to the address you gave the installer before that address is verified. The console warning works without mail; the e-mail needs outgoing mail to be set up, and is tried again every hour until it could be handed over. To stop the e-mail, open **Notifications**, then **My notification channels**, and untick **Deployment backup failed** under **Account and hosting notices** (this also stops the e-mail about a failed nightly backup). A server that is down altogether cannot warn you: watch it from outside too. The newest verified offsite copy is never pruned.

If automatic backups are off, the superadmins get an e-mail after six hours, and again every 30 days. If you back this server up another way, put the line `BACKUPS_TAKEN_ELSEWHERE=true` in `.env` and run `bash scripts/apply-settings.sh`. The e-mails then stop. There is no switch for this on the screens.

```mermaid
flowchart LR
  data[("Database and object files")] --> whole["Whole-deployment archive, nightly"]
  data --> space["One-space archive, nightly or Back up now"]
  upd["Every update"] --> pre["Pre-update dump in backups/"]
  whole --> off["Offsite copy in your own bucket, read back and checked"]
  space --> off
```

### What is not in a backup

- Your **`.env` and keys.** The archive holds ciphertext. Keep an independent copy of `.env` off the server:
  without `API_CLIENT_ENC_KEY`, `PII_MASTER_KEY` and the other keys, encrypted fields cannot be read.
- The **platform key**, a file named `age-identity.txt` that setup makes on the server. Nothing else opens a
  whole-deployment archive, offsite copies included. If the server dies and you have no copy of this file, those
  backups are lost. [Copy it off the server](#copy-the-keys-off-the-server) on the first day.
- Files you mounted yourself, such as wallet certificates and the web-push key.
- Expired evidence photo bytes. The record, scans, remarks and audit trail stay.

## Copy the keys off the server

Do this once, right after setup, and again after you change a key. It takes five minutes. You need three files:

| File on the server | What it is for |
| --- | --- |
| `/var/lib/spaceworks/ops/work/age-identity.txt` | The platform key. It opens your whole-deployment backups. |
| `/var/lib/spaceworks/ops/restore-key/identity.txt` | The restore key. It opens the backups of a single space, and a space that is moved to this server. |
| `.env` in the install folder (`/opt/spaceworks` unless you chose another) | Your settings and every other key. |

Also write down the release you run. A backup can only be restored on the exact release that made it, so do this again
after every update:

```bash
cat /opt/spaceworks/.spaceworks-version
```

1. On the server, go to the install folder:

   ```bash
   cd /opt/spaceworks
   ```

2. Check whether your server keeps its working files somewhere else:

   ```bash
   grep '^SPACEWORKS_OPS_HOST_DIR=' .env
   ```

   **You should see** nothing, or `/var/lib/spaceworks/ops`. If it shows another folder, use that folder in place of
   `/var/lib/spaceworks/ops` in step 3 and step 7.

3. Put a readable copy of all three files in your home folder. The first command asks for your password:

   ```bash
   sudo install -m 600 -o "$(id -un)" /var/lib/spaceworks/ops/work/age-identity.txt ~/spaceworks-age-identity.txt
   sudo install -m 600 -o "$(id -un)" /var/lib/spaceworks/ops/restore-key/identity.txt ~/spaceworks-restore-key.txt
   sudo install -m 600 -o "$(id -un)" .env ~/spaceworks-env.txt
   sha256sum ~/spaceworks-*.txt
   ```

   **You should see** three lines, each with a long code and a file name. Keep this window open.

4. On **your own computer**, open a new terminal and fetch them. Use the name and address you sign in to the server with:

   ```bash
   scp 'you@your-server:spaceworks-*.txt' .
   sha256sum spaceworks-*.txt
   ```

   **You should see** the same three codes as in step 3. On a Mac the second command is `shasum -a 256`; in Windows
   PowerShell it is `Get-FileHash spaceworks-*.txt`, which prints the same codes in capital letters: that makes no
   difference. If a code differs in anything else, copy again.

5. Open `spaceworks-age-identity.txt`. It has a line that starts with `# public key: age1` and a line that starts with
   `AGE-SECRET-KEY-`. The public key must be the same as `BACKUP_AGE_RECIPIENT` in `spaceworks-env.txt`.

6. Store all three files where you keep other important secrets, such as a password manager, **and** in a second place. Do
   not send them by email or chat. Anyone who has them and one of your backups can read everything.

7. Remove the three copies from your home folder on the server:

   ```bash
   rm ~/spaceworks-age-identity.txt ~/spaceworks-restore-key.txt ~/spaceworks-env.txt
   ```

8. In the staff console, open **Platform overview**, tick **I copied every file to a safe place away from this server and checked each copy.** and press **Confirm the copy**. Until you do, a reminder stays there.

**What about the original on the server?** Backups only need the public half, which is in `.env`, so they keep working
without the file. Once two checked copies are stored, you can remove it, so that someone who breaks into the server
cannot open your offsite backups:

```bash
sudo rm /var/lib/spaceworks/ops/work/age-identity.txt
```

You then bring it back only for a [disaster restore](../runbooks/restore.md). Not sure your copies are good? Leave the
original where it is. Never remove `.env` or the restore key: the server needs both.

## Offsite copies

Add a destination under **Backup and restore, Offsite copies** (any S3-compatible bucket: R2, B2, S3, Supabase
Storage, MinIO elsewhere). Space Works uploads the encrypted archive, reads it back and checks its size and
SHA-256 before it counts as a copy, and re-checks verified copies every 30 days. Pushing now, rotating
credentials, retiring a destination and rehydrating an archive ask you to confirm your password again if you
have not signed in within ten minutes. Keep at least one copy off the server.

## Restore

| Situation | Procedure |
| --- | --- |
| One space damaged or edited by mistake | **Restore one space** in the app: preview, confirm with your password and the space slug. A safety backup is taken first. |
| Server lost or database unusable | Disaster restore on a new install using the protected recovery launcher below. |
| An update went wrong | Roll back as described in [Upgrades](upgrades.md#rollback). |
| Moving one space to another server | Tenant export and import (below). |

```mermaid
flowchart TD
  q{"What went wrong?"}
  q -- "One space damaged" --> one["Restore one space in the app"]
  q -- "Server or database lost" --> where{"Where is the database?"}
  where -- Bundled --> b["Run the protected recovery launcher"]
  where -- Outside --> o["Run the protected recovery launcher with the database owner login"]
  b --> quar["Quarantine: nobody can sign in"]
  o --> quar
  quar --> rec["recover_superadmin on the server, sign in, Lift quarantine"]
  rec --> work["Start the background services"]
  q -- "An update went wrong" --> u["Images roll back by themselves, or restore the pre-update dump"]
  q -- "Moving one space" --> mv["Tenant export and import"]
```

**Server lost, or the database is unusable?** Follow [Restore](../runbooks/restore.md). It has every step in order, with
the command and what you should see: the new server, your saved keys, the restore, and the first sign-in.

The supervisor verifies the archive, drains writers, takes its own pre-restore snapshot, restores the database
and objects, re-grants the runtime login and checks readiness. If anything fails it puts the snapshot back.

A disaster restore ends in **quarantine**. Every old password and session stops working, and nobody can sign in yet.
[Sign in after a restore](../runbooks/restore.md#sign-in-after-a-restore) has the steps: run `recover_superadmin` on the
server, sign in at `/admin`, press **Lift quarantine**, then start the background services
(`up -d --no-deps worker beat live`). Until then no email, reminder or backup goes out.

For an outside database use the owner login. If the database already has accounts, confirm
replacement by adding `--replace` to the `restore` command or typing the database name when asked.

## Verify a backup

1. **Drills.** A drill does not check the live database's own insert rules, so still rehearse a real restore. The server restores one space's latest backup into a throwaway database every seven days
   (configurable), checks every row and object, then destroys both. Failures email the superadmins.
2. **Offsite copies.** Open the destination: each upload should show `verified` and a read-back time.
3. **After any restore.** `GET /api/v1/health/readiness/` is ready, and the superadmin Platform dashboard shows
   backups, offsite copies and the scheduler green.
4. **Round trip.** On a development stack, `./scripts/dev/backup-roundtrip.sh --clean` seeds data, backs it up,
   wipes it, restores it and checks counts, an encrypted field and the immutability triggers.

## Moving a space between servers

A Space Manager asks the platform operator to move their space. The source superadmin approves and exports it
to the target server's key; the target imports it with `manage.py import_portable_tenant_dump`. Every person is
created; staff and members keep their password and authenticator, sessions and devices do not travel, and
platform-level records (plans, invoices, rate overrides) stay behind. See
[Move a space to this server](../self-hosting.md#move-a-space-to-this-server-self-host-move).
