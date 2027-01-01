---
title: Rotate encryption and secret keys
group: How-to guides
order: 190
summary: Which keys can be rotated, how, and which ones you must never change casually.
---

# Rotate encryption and secret keys

Different keys have different rotation stories. Rotating the wrong one casually can make data unreadable, so read the row for the key you mean.

## Quick guide

| Key | Rotate? | How |
| --- | --- | --- |
| A space's data key (per-space DEK) | Yes, routine or after an incident | Staff console, **Keys** of the space; re-encrypts in the background |
| A space's public site key (`public_api_key`) | Yes | Old key keeps working for a grace window (72 hours by default) |
| API client secret | Yes | New secret now, old secret works for 24 hours |
| Platform or server backup key | Yes | `backup_keys` |
| Audit signing key | Yes | `rotate_audit_signing_key` |
| `PII_MASTER_KEY` (key-encryption key) | Yes, with the previous value kept | `rewrap_pii_keys` |
| `SECRET_KEY` | Only with a reason | [Steps below](#secret_key); a leak and a planned change have different steps |
| `API_CLIENT_ENC_KEY` | Do not rotate casually | Encrypts integration secrets; changing it strands saved tokens and passwords |
| `PII_SEARCH_HASH_KEY` | Only with a full reindex | Fenced maintenance, no mixed-key traffic |

> **Warning** Losing or changing `SECRET_KEY`, `API_CLIENT_ENC_KEY`, `AUDIT_MAC_MASTER_KEY`, `PII_MASTER_KEY`, `PII_SEARCH_HASH_KEY`, `ACCOUNT_PII_MASTER_KEY`, `EVENT_REGISTRATION_CREDENTIAL_*` or `PUSH_TOKEN_HMAC_KEY` makes the data they protect unreadable. Keep `.env` backed up off the server, in separate custody from your database backups. Updates never regenerate an existing key.

## A space's data key (superadmin)

1. In the staff console, open **Platform > Spaces**. On the space's card, open **Manage** and choose **Keys**.
2. Under **Rotate**, choose **Rotate the data key** (a new key version becomes the write key at once and a background job re-encrypts the space's data to it) or **Emergency re-key** (the same, plus a notice to the space's managers).
3. Type the space's web address name, as the window shows it, and confirm your sign-in if it asks for it.
4. **You should see** the new job under **Key jobs**. Wait until it is finished.

Old versions are disabled one by one once no stored value or history needs them. Immutable history is never rewritten; the version that wrote it stays usable and is listed on the job. Archives stay readable. Progress and failures show on the job, and a space's managers can see the history under **Security > Encryption key history**. If the console does not open, the control panel has the same actions; it is off until you [open it](../self-hosting.md#reaching-the-control-plane).

## API client and public site keys

- **API client secret.** In **API access**, open the client's menu and choose **Rotate secret**. The old secret works for 24 hours; rotating twice inside the window invalidates the oldest immediately.
- **Public site key.** Rotating issues a new key at once; the previous one is accepted for `PUBLISHABLE_KEY_ROTATION_GRACE_HOURS` (72) and then refused. Rotating once more does not shorten that time for a key that was already replaced.

### End a leaked site key at once

The site key is in every page of the public site, so seeing it is normal. Do this when somebody misuses it.

1. On the server, in the install folder, set `PUBLISHABLE_KEY_ROTATION_GRACE_HOURS=0` in `.env` and run `bash scripts/apply-settings.sh`. Do this **before** you replace the key: the time is fixed at the moment of the replacement.
2. In the staff console, open **Platform > Spaces**, then **Manage** and **Keys** on the space's card. Under **Rotate**, choose **Rotate the browser key**. The old key is refused from that moment.
3. Put the new key into every website of your own that uses it. Until then those pages cannot load the space's data.
4. Set `PUBLISHABLE_KEY_ROTATION_GRACE_HOURS=72` again and run `bash scripts/apply-settings.sh`.

The grace time setting covers the whole server: until you set it back, every other space that replaces its key loses the old one at once as well.

## SECRET_KEY

There are two ways to change it. If somebody else may have seen the key, take the first one.

### After a leak

The old key stops working at once. Do not put it in `SECRET_KEY_FALLBACKS`.

1. On the server, in the install folder, make a new value: `openssl rand -hex 32`.
2. Open `.env` with `nano .env` and change three lines. With more than one value, put a comma between them, inside one pair of quotes.
   - `MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS`: put the present value of `SECRET_KEY` at the front. If `SECRET_KEY_FALLBACKS` holds values, move them here too.
   - `SECRET_KEY_FALLBACKS`: leave it empty.
   - `SECRET_KEY`: put the new value.
3. Run `bash scripts/apply-settings.sh`.
4. **You should see** that you must sign in to the staff console again. Then store a new copy of `.env` [off the server](../hosting/backups.md#copy-the-keys-off-the-server).
5. If the whole `.env` was seen, change its other keys and passwords too. Start with the [quick guide](#quick-guide).

If you changed the key after a leak before, and the old value is still in `SECRET_KEY_FALLBACKS`, move it now (steps 2 and 3, without a new key).

### A planned change

Nobody has seen the key. The old one stays valid for two weeks, so links in mails and running kiosks go on working.

1. Make a new value: `openssl rand -hex 32`.
2. In `.env`, put the present value of `SECRET_KEY` at the front of `SECRET_KEY_FALLBACKS` **and** of `MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS`. Put the new value in `SECRET_KEY`.
3. Run `bash scripts/apply-settings.sh`, sign in again, and store a new copy of `.env` off the server.
4. After 14 days, empty `SECRET_KEY_FALLBACKS` and run `bash scripts/apply-settings.sh` again.

Leave the values in `MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS` for good. They only find phone numbers that opted out of messages. Without them those numbers would get messages again.

### What people must do again

After both kinds of change:

- Everybody signs in again.
- Send unused invitations, claim links and confirmation links again.
- Guest passes in a phone's wallet are refused at the desk: send them again. Member wallet passes no longer update: people add them again.
- Store the NFC tags and PINs for door and machine readers again.
- Connect printer bridges and webhooks again.
- E-mail addresses that were blocked after a bounce or a complaint are forgotten. They get mail again until the next bounce.
- If you use ID programmes, run this once. Without it, the same e-mail address can be added to a programme twice:

  ```bash
  bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py rebuild_programme_email_digests
  ```

After a leak also (after a planned change: only when you empty `SECRET_KEY_FALLBACKS`):

- Every kiosk and check-in station stops, and work it did offline and has not sent yet is refused. If you can, let it send first. Then open each one again with its link and PIN.
- Links in mails that were already sent stop working, for example to an order, a receipt or an unsubscribe page.

A backup holds the key of its day. If you restore one from before the change, do the steps again.

## Backup keys

Generate a new age key pair on a trusted machine (`age-keygen -o spaceworks-age-identity.txt` prints the public key). On the server, go to the install folder, put the **public** key in `BACKUP_AGE_RECIPIENT` in `.env` and run `bash scripts/apply-settings.sh`. Then record the rotation. How to find your superadmin number is [below](#the-key-encryption-key-pii_master_key):

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py backup_keys rotate --kind platform --actor-id <superadmin id>
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py backup_keys status
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py backup_keys reencrypt --actor-id <superadmin id>
```

Then store the new private key off the server, and keep the old one until its last archive has expired. See
[Copy the keys off the server](../hosting/backups.md#copy-the-keys-off-the-server).

Recording retires the older key: backups refuse a retired key from then on. Whole-deployment archives are sealed to the platform key alone, so the server cannot seal them again. Keep them, and the old key, until they expire, or purge one with the `purge` action: `backup_keys purge --archive <id> --actor-id <superadmin id>`. A server that setup installed still has the old private key in `/var/lib/spaceworks/ops/work/age-identity.txt`; remove it once your copy is stored.

## The key-encryption key (`PII_MASTER_KEY`)

This key wraps every space's data keys. Rotating it re-wraps those keys; the data itself is not rewritten. While both values are set the server reads with either, so spaces keep working throughout.

Do the steps in this order. Run every command on the server, from the install folder (`/opt/spaceworks` unless you chose another). You need the number of your superadmin account. This lists the superadmins with their numbers:

```bash
bash scripts/spaceworks-compose.sh bundled exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select id, username from accounts_user where is_superuser"'
```

With an outside database there is no `db` service. Use this instead:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py shell -c "from apps.accounts.models import User; print(*User.objects.filter(is_superuser=True).values_list('id', 'username'), sep='\n')"
```

### 1. Back up first

1. Make a whole-deployment backup now. It can take several minutes:

   ```bash
   bash scripts/backup-now.sh
   ```

   **You should see** `Backup (a long id) is ready`. If it says that no new backup was made, stop here and fix that first. Then open **Backup & restore** in the staff console, choose **Whole platform** under **Scope**, press **Download** beside the newest backup, and keep the file on another machine.

2. Copy `.env` and the platform key off the server, as in [Copy the keys off the server](../hosting/backups.md#copy-the-keys-off-the-server). Store the current value of `PII_MASTER_KEY` in your vault with today's date. Do not go on without this copy.

### 2. Set the new key beside the old one

1. Make a new key. Copy the line it prints, and store it in your vault too:

   ```bash
   openssl rand -base64 32 | tr '+/' '-_'
   ```

2. Open `.env`. Move the value of `PII_MASTER_KEY` to `PII_MASTER_KEY_PREVIOUS`, then put the new key in `PII_MASTER_KEY`. Both lines must have a value.
3. Restart every process with both keys:

   ```bash
   bash scripts/apply-settings.sh
   ```

### 3. Re-wrap the space keys

1. See what has to move. This changes nothing:

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py rewrap_pii_keys --actor-id <superadmin id> --dry-run
   ```

   **You should see** `current=0 left=(a number) unreadable=0`. `current` keys are done, `left` keys still need the old key, `unreadable` keys open with neither. If `unreadable` is not 0, go to [If a key is unreadable](#if-a-key-is-unreadable).

2. Move the keys:

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py rewrap_pii_keys --actor-id <superadmin id>
   ```

   Each key is moved on its own and opened with the new key alone before it is saved. If the command stops or reports keys left, run it again; finished keys are skipped.

### 4. Check

1. Run the `--dry-run` command again. **You should see** `left=0 unreadable=0` and `PII_MASTER_KEY_PREVIOUS can be removed`.
2. Open a member's record in the console and check that you can read the phone number.

### 5. Only then remove the old key

1. In `.env`, empty the value: `PII_MASTER_KEY_PREVIOUS=`. Run `bash scripts/apply-settings.sh` again.
2. Run the `--dry-run` command once more. It must still say `left=0 unreadable=0`.
3. Check that `GET /api/v1/health/readiness/` answers 200, and open the member's record again.
4. Make a new backup with `bash scripts/backup-now.sh`, and copy the new `.env` off the server.

Keep the old key in your vault until every backup made before the rotation has expired. No key material is printed or written to the audit log.

### If a key is unreadable

Do not remove anything. The master key that wrapped the listed space keys is missing. Put that earlier master key in `PII_MASTER_KEY_PREVIOUS`, run `bash scripts/apply-settings.sh`, and start again at step 3. If you had already emptied the setting, put the old key back the same way.

If the command says that only **retired** keys are unreadable, the spaces work normally, but a kept backup of a space may still need them. Do the same with the master key that wrapped them. Without that master key, nothing else can open them.

### Restoring a backup made before the rotation

- **One space.** Restore it in the app as usual. The rotation moved the retired keys too, so the old master key is normally not needed. If the preview says that this server cannot open a key version (`archive_key_unavailable`), take the master key from the date of the backup out of your vault, set it as `PII_MASTER_KEY_PREVIOUS`, leave `PII_MASTER_KEY` as it is, and run `bash scripts/apply-settings.sh`. Do step 3, restore the space, then do steps 4 and 5.
- **One space, and the preview says that this server does not have the key the backup was written with** (`archive_key_mismatch`). Do not change any master key: it cannot help. The space's own key was lost or replaced, for example because an older whole-deployment backup was restored after this backup was made. Nothing was changed. Choose a backup of the space that was made after that restore, or one from before it whose preview opens. If you must have the data of this backup, restore the whole-deployment backup of the same day on a separate new server, following [Restore](../runbooks/restore.md); it brings its own keys.
- **One space, and the preview says that encryption is switched off** (`archive_encryption_off`). The backup holds encrypted personal data, and this server does not encrypt now. Set `PII_ENCRYPTION_ENABLED=True`, run `bash scripts/apply-settings.sh`, and restore again. Nothing was changed. A backup from before encryption needs no such step: the restore encrypts it on the way in.
- **The whole deployment.** Follow [Restore](../runbooks/restore.md). The backup carries the master key of its own day, and the restore writes it into `.env`. The server is then back on the old key, and that is correct: do not put the newer key back by hand. When the restore is finished, do the whole rotation again from step 1.

AWS KMS and the search key are covered in the [scoped PII runbook](../scoped-pii-encryption.md#key-rotation-backup-and-incident-recovery).

## Audit signing key

Look first with `--dry-run`, then run it with `--execute`:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py rotate_audit_signing_key --global --actor-user-id <id> --dry-run
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py rotate_audit_signing_key --global --actor-user-id <id> --execute
```

Use `--makerspace-id <id>` instead of `--global` for one space. No key material is passed in.

## See also

- [Back up and restore](offsite-backups.md)
- [Environment reference](../environment-reference.md)
