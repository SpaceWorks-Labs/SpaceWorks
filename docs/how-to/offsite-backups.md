---
title: Set up offsite backups and restore
group: How-to guides
order: 110
summary: Add an S3-compatible offsite destination, check that copies are verified, and pick the right restore.
---

# Set up offsite backups and restore

SpaceWorks makes encrypted archives on a schedule. An **offsite copy** puts a verified duplicate in a bucket you own, so losing the server does not lose its backups.

## What exists

| Layer | When | Restore with |
| --- | --- | --- |
| Whole-deployment archive | Every night from 00:05, or on demand | [Disaster restore](../backup-and-restore.md#disaster-restore-bundled-database) |
| One-space archive | Nightly, or **Back up now** | In the app: preview, confirm with your password and the space slug |
| Pre-update dump | Before every update | The documented offline procedure |
| Offsite copy | Every five minutes while a destination is enabled | Fetch it back, then restore as above |

Nightly archives keep 7 daily and 4 weekly copies. The newest verified offsite copy of each destination is never pruned. If it lacks files that the storage had lost, the newest one that holds every file stays too, for at most 90 days beyond its normal end. The copies of a purged space all end, at the latest 90 days after the purge.

## Add an offsite destination (superadmin)

1. Create a private bucket at any S3-compatible provider (R2, B2, S3, Supabase Storage, MinIO elsewhere) and an access key that can read, write and delete in it.
2. Open **Platform > Data & recovery > Offsite copies** and expand **New destination**.
3. Enter a **Name** (lowercase letters, digits and hyphens, such as `r2-offsite`), the **Bucket**, the **Endpoint URL** (blank for AWS), optional region, folder prefix and addressing style, **Keep copies for (days)** (1 to 3650), the **Access key ID** and **Secret access key**.
4. Tick **Push new backups here** and save.
5. Press **Test**: it writes, reads back and deletes a probe object. Then press **Push now** to send the newest backup immediately.
6. Open **Copies** to confirm each upload shows as verified.

SpaceWorks reads each upload back and checks its size and SHA-256 before it counts as a copy, and re-checks verified copies every 30 days. A failed check stays visible and is retried; it is never silently counted. If the destination refuses access (a changed key or policy), nothing is lost: fix the access and the next check passes.

> **Note** Pushing now, rotating credentials, retiring a destination and bringing a copy back are destructive or credential-bearing. If you have not signed in within ten minutes they ask for your password again (`recent_reauth_required`). Retiring wipes stored keys but leaves copies already in the bucket.

## Keep your keys safe

An offsite copy is worth nothing without its key. Setup makes the platform key on the server, in a file named `age-identity.txt`. **Copy it off the server**, with `.env` and the restore key: if the server dies and that file with it, nobody can open your copies. The steps take five minutes: [Copy the keys off the server](../hosting/backups.md#copy-the-keys-off-the-server).

## Pick a restore

| Situation | Do this |
| --- | --- |
| One space was damaged | **Backup & restore**, choose the space, preview, restore. A safety backup is taken first. People listed under **Payments that lose what they were for** are not told automatically: contact or refund them. Station devices (kiosk, check-in) of the space must be set up again afterwards |
| The server or database is lost | Follow [Restore](../runbooks/restore.md) step by step. You need the exact release that made the backup, the platform key and your copy of `.env` |
| An update went wrong | Failed updates roll the images back by themselves; going back on purpose means restoring the pre-update dump |
| Moving a space | [Move a space](move-a-space.md) |

A disaster restore ends in **quarantine**: nobody can sign in until you run `recover_superadmin` on the server, sign in, press **Lift quarantine** and start the background services (`up -d --no-deps worker beat live`). See [Sign in after a restore](../runbooks/restore.md#sign-in-after-a-restore).

## Bring a copy back to a new server

First install SpaceWorks on the new server, with **the exact release that made the backup**: step 1 of [Restore](../runbooks/restore.md#prepare-a-new-server). A newer release refuses the backup.

A new server does not know your bucket yet, so you give it the bucket's address and key in a file. Run everything on the new server, from the install folder.

1. Make the file. Fill in your own values. Leave `endpoint_url` as `""` for Amazon S3, and `prefix` as `""` if you did not set a folder:

   ```bash
   cd /opt/spaceworks
   install -m 600 /dev/null ~/offsite.json
   cat > ~/offsite.json <<'JSON'
   {
     "endpoint_url": "https://<account>.r2.cloudflarestorage.com",
     "bucket": "<bucket>",
     "region": "auto",
     "prefix": "",
     "access_key_id": "<key id>",
     "secret_access_key": "<secret>"
   }
   JSON
   sudo install -m 600 -o 10001 -g 10001 ~/offsite.json /var/lib/spaceworks/ops/work/offsite.json
   rm ~/offsite.json
   ```

2. See which backups are in the bucket:

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py fetch_offsite_archive --credentials-file /var/lib/spaceworks/ops/work/offsite.json --list
   ```

   **You should see** one line for each backup: its date, size and path. Whole-server backups have `deployment` in the path. The archive ID is the long code in the last part.

3. Fetch the one you want:

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py fetch_offsite_archive --credentials-file /var/lib/spaceworks/ops/work/offsite.json --archive-id <uuid> --output /var/lib/spaceworks/ops/work/offsite.tar.age
   ```

   **You should see** a line with a 64-character code and `Verified.` Nothing was restored yet.

4. Move it to your home folder and remove the file with the bucket key:

   ```bash
   sudo install -m 600 -o "$(id -un)" /var/lib/spaceworks/ops/work/offsite.tar.age ~/archive.tar.age
   sudo rm /var/lib/spaceworks/ops/work/offsite.tar.age /var/lib/spaceworks/ops/work/offsite.tar.age.index.json /var/lib/spaceworks/ops/work/offsite.json
   ```

5. Restore it: go on with [step 3 of Restore](../runbooks/restore.md#prepare-a-new-server). Its `import-backup` command takes `~/archive.tar.age`.

If your server keeps its working files in another folder (`SPACEWORKS_OPS_HOST_DIR` in `.env`), use that folder in the `sudo` lines. The paths after `manage.py` stay as they are.

## Prove it works

- The server drills one space weekly (restores into a throwaway database, checks every row, then destroys it). Failures email the superadmins; see **Platform > Data & recovery > Restore drills**.
- After any restore, `GET /api/v1/health/readiness/` must report ready.

## See also

- [Backup and restore](../backup-and-restore.md) for every command and the outside-database variant.
- [Database recovery after an update](../update-recovery.md)
