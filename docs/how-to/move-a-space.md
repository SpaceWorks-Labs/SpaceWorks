---
title: Move a space to another server
group: How-to guides
order: 120
summary: Export one space from the old server and import it on a new one, with identities, secrets and evidence intact.
---

# Move a space to another server

Tenant migration moves **one space** between servers. The most common case is a space leaving a hosted platform to run on its own server.

```mermaid
sequenceDiagram
  participant SM as Space Manager
  participant Old as Source server
  participant New as Destination server
  SM->>Old: Backup and restore > Move to your own server
  Old->>Old: Superadmin approves the request
  Old->>Old: Export with the destination key
  Old-->>New: Copy the encrypted file, check its SHA-256
  New->>New: Import and activate the space
  SM->>New: Everyone signs in again
```

## Before you start

- A running new server on the same release or newer. Setup and updates give it a restore key by themselves. The old server locks the file with the public half of that key, so only the new server can open it.
- **Encryption of personal data switched on, on both servers.** It is off unless somebody turned it on. The old
  server refuses to start a move without it, and the new server refuses the file. Turn it on by following
  [the steps for a server that already runs](../scoped-pii-encryption.md#turn-it-on-for-a-server-that-already-runs).
- Superadmin access on both servers, and a login on the new server itself (SSH).
- **Moving to a hosted platform?** It keeps at most 25 GB of files for one event (project and participant files together). An
  event with more stops the import at its very end, after everything was copied. Check your largest events before the
  export, and move only when each is below that. A server of your own has no such limit.
- A [verified backup](offsite-backups.md) of the old server.

- Nobody added on the new server yet, except its superadmin. **Import the space before you invite people there**: an account with the same email address stops the import.

Commands run on the **new server**, from the install folder (`/opt/spaceworks` unless you chose another).

## Steps

1. **Ask for the move (old server).** The Space Manager opens **Backup & restore > Move to your own server** and presses **Request a move to self-host**.

2. **Get the key of the new server (new server).**

   ```bash
   cd /opt/spaceworks
   bash scripts/move-space.sh key
   ```

   **You should see** one long line that starts with `age1`. It is not secret. Copy it.

3. **Export the space (old server).** Tell your staff first: nobody can change the space while the file is made. The superadmin opens **Platform > Data & recovery > Self-host moves** and, beside the space:

   1. Press **Approve…**, then **Approve move**.
   2. Press **Export…**. If the window asks for it, open personal data access first: the file holds everyone's data.
   3. Paste the `age1` line and press **Start export**.

   **You should see** the status **Exporting**, and later **Exported** with `SHA-256` and 16 characters. Write those 16 characters down. If it says **Failed**, the reason is on the same line.

4. **Download the file (old server).** Press **Download**. It is on your own computer now, usually in the Downloads folder.

5. **Copy the file to the new server (your own computer).** Put the real file name, your login and the server's address in this command:

   ```bash
   scp <downloaded file> you@new-server:move.tar.age
   ```

   **You should see** `100%`.

6. **Import the space (new server).** Put the 16 characters from step 3 in place of the example:

   ```bash
   cd /opt/spaceworks
   bash scripts/move-space.sh import ~/move.tar.age --sha256 0123456789abcdef
   ```

   The script first checks that the file is complete, and stops if it is not. It then gives the file to the app with the right permissions, imports the space and opens it. If the short name of the space is taken there, the app chooses a free one; to choose it yourself, add `--slug <name>`.

   **You should see** `The file is complete.`, an import number, `Imported (name) as /(short name) (active).` and `Done.` Keep the import number until then.

   | The script says | Do this |
   | --- | --- |
   | `The file is not the one the old server made` | Compare the 16 characters. If they are right, copy the file again (step 5). |
   | `Add --admin and one of these usernames` | Run it again with `--admin <username>`: the superadmin of the new server who does the import. |
   | `here has the same address` | An account on the new server already uses the address of somebody from this space. Nothing was imported. Follow [Someone already has an account on the new server](#someone-already-has-an-account-on-the-new-server). |
   | `This space is already on this server` | It was imported before. Open the space it names. A server never holds the same space twice. If you do not want that one, archive it, delete it for good and import again. The accounts of its people stay on the server: [link them](#someone-already-has-an-account-on-the-new-server). |
   | `running or stopped halfway` | An import of this space was started before. Run the command it shows, with `--retry`; do not start a new one. If the file is gone, it fails every time or you do not want it any more, [stop it for good](#stop-an-import-for-good). |

7. **Check.** Open the space on the new server and look at the members, the loans and the photos. Make new kiosk addresses and PINs. Everyone signs in again.

8. **Clean up.** Do this only when the space works on the new server. Remove the file there with `rm ~/move.tar.age`, delete it on your own computer, and press **Delete file…** beside the move on the old server. Then archive the space on the old server.

### If the import stops

The import number is printed first. If storage or the database does not answer for a while, the import stays open
and the new server tries it again by itself for about five hours. To finish it yourself, or after it was marked
failed, wait 15 minutes and run the same command again with the number:

```bash
bash scripts/move-space.sh import ~/move.tar.age --sha256 0123456789abcdef --retry <import number>
```

It checks that the file is the same one, puts its files back, verifies them and opens the space. The people and
records that were already imported are kept, and the old server is never contacted or changed. `--retry` also
finishes an import that was made with `--no-activate` and whose files were cleaned up in the meantime. If the
import stopped before it created the space, the script says so: run it again without `--retry`.

### Stop an import for good

When `--retry` fails every time, or the file is gone, give the import up. This deletes the unfinished space here for good.

**First make sure that this is not the only copy.** The old server must still have the space, open or archived, or you must
have a file of it that you can import. This server cannot check that for you. If neither is true, do not go on. If the old
server says that the space has moved, pair the two servers and stop the import on the **Move a space** screen instead.
That screen asks you to check the old server too.

```bash
bash scripts/move-space.sh stop <import number>
```

**You should see** the name of the unfinished space, and that nothing was deleted yet. Run the command again with
the short name it shows, and say where the other copy is: `old-server` or `file`. Your answer is kept in the audit log.

```bash
bash scripts/move-space.sh stop <import number> --confirm <short name> --other-copy old-server
```

It deletes that space, its files and the people who came only with it. If it says that the space is not deleted yet, run
the same command again. Then import the space again, from the same file or a new export. If this server signed an
abort receipt for the import, the same file is refused: the receipt opens the space on the old server, and you export it
again there. A space that was switched on is never touched.

### Someone already has an account on the new server

You tell the import which account belongs to whom, in a small file. It must have a choice for **every** person of the
space. Commands run on the new server, in `/opt/spaceworks`.

1. **Let the server write the file.** This imports nothing:

   ```bash
   bash scripts/move-space.sh import ~/move.tar.age --sha256 0123456789abcdef --decisions-draft decisions.json
   ```

   **You should see** `Nothing was imported. Fill in every choice in decisions.json`. The file has one entry for each
   person, with a masked email address and no name. It belongs to this one archive and fits no other.

2. **Read the lines above that.** They name each entry whose address an account on this server already uses, with the
   number of that account, such as `Entry 12: account 4 here has the same address (confirmed)`. `never confirmed` means
   that nobody has proved the address belongs to that account. To see the username of account 4:

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py shell -v 0 -c "from apps.accounts.models import User; print(User.objects.get(pk=4).username)"
   ```

3. **Fill in those entries.** Open the file with `nano decisions.json`. Decide for each one whether it is really the same
   person: the import joins the two for good. Leave everybody else as they are, then save.

   | Line | What to write |
   | --- | --- |
   | `source_user_id` | The person's number on the old server. Do not change it. |
   | `masked_email` | Do not change it: the import compares it with the archive. |
   | `identity_resolution` | `link_existing` uses the account that is here. `create_walk_in` makes a new account, and the person keeps their sign-in. |
   | `membership_disposition` | `import_membership`: the person stays a member. `no_membership`: the person does not, and somebody without any other record in the space is not brought along at all. |
   | `target_user_id` | Only with `link_existing`: the number of the account here. |
   | `grant_staff_roles` | Only with `link_existing`. `true` for staff and Space Managers who keep their roles, `false` for everybody else. |
   | `without_address` | `true` only when the account here belongs to **somebody else**. See below. |
   | `other_address` | `true` only when you link an account that has **another address**, or none, and you are sure it is the same person. Without it the import refuses, so a mistyped number joins nobody. |

   **The account here belongs to somebody else?** Never link it: a stranger would get this person's loans and membership.
   Write `create_walk_in` and `"without_address": true`. The person then arrives as a visitor record without the address
   and without a sign-in. Their history is kept, and they can claim it later with the help of your staff. Staff roles are
   not kept: the import names whose role it left out. Give it again when the person has an account.

   **Two entries with the same address?** Step 1 names them, and says which one signs in if only one does. Link at most
   one of them: an account can be linked only once. The other may be a visitor whom staff typed in at the desk; step 4
   fills it in.

4. **Fill in everybody else.** This gives each person who still has an empty choice a new account and keeps them as a
   member:

   ```bash
   sed -i 's/"identity_resolution": ""/"identity_resolution": "create_walk_in"/; s/"membership_disposition": ""/"membership_disposition": "import_membership"/' decisions.json
   ```

   For a space with two people, one of whom already has an account here, the file now looks like this:

   ```json
   {
     "archive": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
     "people": [
       {
         "source_user_id": "12",
         "masked_email": "a***@example.org",
         "identity_resolution": "link_existing",
         "membership_disposition": "import_membership",
         "target_user_id": 4,
         "grant_staff_roles": true,
         "without_address": false,
         "other_address": false
       },
       {
         "source_user_id": "15",
         "masked_email": "m***@example.org",
         "identity_resolution": "create_walk_in",
         "membership_disposition": "import_membership",
         "target_user_id": null,
         "grant_staff_roles": null,
         "without_address": false,
         "other_address": false
       }
     ]
   }
   ```

5. **Import again,** without `--retry`:

   ```bash
   bash scripts/move-space.sh import ~/move.tar.age --sha256 0123456789abcdef --decisions decisions.json
   ```

   If it says `The decisions need these corrections`, nothing was imported. It lists every mistake at once, with the
   number of the entry and what to write. Correct them and run it again. When the import is done, remove the file with
   `rm decisions.json`.

A linked person signs in with the password of the account that is here.

## If the space takes online payments

Stripe or Razorpay keys, and the record of which provider payment belongs to which charge, do not travel. Do this around the steps above.

**Before the export (old server).**

- Let open payment pages and links finish: a charge is paid, or its page expires or is cancelled. Nothing closes them by itself, and the export is refused while one is still open.
- Let refunds that were asked for finish. The export is refused while one is pending.
- At Stripe and Razorpay, note the webhook address of the space and which events it sends.

**After the import (new server).**

1. Enter the payment keys again in the space's payment settings.
2. At Stripe or Razorpay, point the webhook at the new server: keep the path (`/api/v1/webhooks/stripe/<space code>` or `/api/v1/webhooks/razorpay/<space code>`) and change the server name. The space code stays the same unless the new server already had a space with that code.
3. Enter the webhook signing secret of that endpoint in the same payment settings. Stripe shows a secret for each endpoint. Razorpay uses the secret that you type there.

**Old payments after the move.** A refund or a dispute of a payment taken before the move arrives at the address you entered. The new server cannot put it on the old charge. If the event names this app's payment or space, the finance staff get a notice with the amount and the provider's reference; record it by hand. A Stripe dispute or dashboard refund names neither by itself, so the server asks Stripe for the payment's details; a dispute it cannot check is reported anyway. Older payments may name neither at all, and an old space number can be another space's number on the new server, so also watch the provider's dashboard. While the old address is still in use, the old server refuses the event and tells its operator to book it on the new server.

Stripe Connect is a setting of the hosting platform, not of a space: its account link does not move, and its webhook stays with the platform.

## What travels and what does not

- Every person is created. Staff keep their roles; staff and members keep their password, authenticator and recovery codes. Passkeys only travel when the destination answers on the same domain.
- Sessions and devices never travel, so everyone signs in again.
- If an email already exists on the destination, the import refuses until you [link that person](#someone-already-has-an-account-on-the-new-server).
- Cards in Apple Wallet and Google Wallet do not travel. A card that a member already added stays on the phone, but nobody updates it any more. When wallet passes are [set up](wallet-passes.md) on the new server, ask members to remove the old card and add it again there.
- Alert rooms in Slack, Mattermost and Discord, and signed webhooks, do not travel, because their web address is a secret. The import names each one; enter it again on the new server under **Alert rooms**. Telegram rooms arrive switched off.
- Wallet signing credentials, platform request-rate overrides, the hosting switch and each space's hosting type are platform-level and are re-entered on the target.

> **Warning** A frozen space cannot be changed. If a move is interrupted and its gate expires or is orphaned, a superadmin can reopen the source: **Move a space**, last step, **Reopen**, or on the self-host move's page in `/control/`. Without the console, run `bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py recover_source_migration_gate --makerspace <slug> --actor <username>`. From then on people can change the space again, so every archive made before is out of date. Export again; do not import the earlier file.

The activity history moves, but not the names of the people who did each thing. The new server does not write an old account into its history as if that person had acted there, so those entries read **Name not carried over by the move**. Entries that the system wrote itself still read as the system. The archive file still holds the names, so keep it if you may need to look one up. A space moved with an earlier version shows **The system** for both.

## How long the space is paused

The export first pauses changes in the space and waits until every upload address that a browser already holds has ended: about 15 minutes with the standard settings. After that it copies the data. Tell your staff beforehand.

## Between hosted servers

Superadmins can also run and track moves from **Platform > Data & recovery** (the tenant migration pages) and import a space archive under **Import a space**.

Keep the move page open on the source until the switch-over is done: it renews the pause on changes, which otherwise ends after two hours. If the pause ran out or the space was reopened, the page says so and the source refuses to retire: export again and pair again. An archive made before this check existed must be exported again.

### If the move did not work out

- **Archive the source only after the new server shows the import as finished and checked.**
- The import failed, expired or is no longer wanted: on the new server choose **Stop the import of (space name) for good**. It signs an abort receipt. Take the receipt to the old server, **Platform > Data & recovery > Moved spaces**, paste it and recover the space there. This also works when the import never created a space.
- The import is no longer listed on the new server: open **Move a space** there, last step, and choose **Sign the abort receipt**. Take the receipt to the old server in the same way. To see it again later, choose **Show the abort receipt again**.
- Once the abort receipt is signed, that archive can never go live on the new server, by the console or by the import command (`archive_aborted`). To move the space later, export it again. While another space from the same archive exists there, also an archived one, no receipt is signed: archive it and delete it for good first.
- The new server is gone for good: on the old server, in **Moved spaces**, choose **Reopen (space name) without a receipt**. You confirm your identity and type the name of the space. The switch-over receipt is withdrawn. If the lost server comes back, keep it closed to everyone but you. If the copy is not active yet, choose **Stop the import of (space name) for good**. If it is already active, archive it there; no receipt is needed.
- You restored one of the two servers from a backup made before the move: that server has forgotten the move. Do [this step of the restore guide](../runbooks/restore.md#spaces-that-moved-to-or-from-this-server) first.
- The source is only paused, not archived: choose **Reopen**. It works once the pause has run out or its export has finished. Files exported before can no longer be used.

A file handed over by hand (the self-host move above) has no such check, because the two servers never talk. Retire the source only when nobody changed it after the export.

## See also

- [Self-hosting guide: move a space to this server](../self-hosting.md#move-a-space-to-this-server-self-host-move)
- [Backup and restore](../backup-and-restore.md)
