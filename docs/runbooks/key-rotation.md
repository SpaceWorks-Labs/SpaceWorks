# Rotate a key

**You see:** a key may have leaked, someone with access to the keys left, or a planned rotation is due.

## First safe check

Find out **which** key it is, in the table at the top of
[Rotate encryption and secret keys](../how-to/rotate-keys.md). Some keys cannot simply be replaced: the data they
protect becomes unreadable. Copy `.env` to a safe place off the server before you change anything.

## What to do

1. If an API client or an integration secret leaked, revoke it in the console now.
2. If a space's data key may be exposed, open **Platform > Spaces** in the staff console, then **Manage** >
   **Keys** on the space's card, and choose **Emergency re-key**.
3. If the server's `.env` leaked, treat every key in it as exposed. Close access to the server first, then rotate one
   key at a time.
4. Follow the section for that key in [Rotate encryption and secret keys](../how-to/rotate-keys.md). For the backup
   key, check the result with:

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py backup_keys status
   ```

Keep the previous key until its page says you can remove it.

## Confirm it worked

The new key is active on the page you changed, and `GET /api/v1/health/readiness/` answers 200. Open a record that
key protects, such as a member's phone number or an integration's test message. Take a new backup.

## Get help when

A field shows as unreadable after the change. Put the previous key back at once and stop.
