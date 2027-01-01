# Notification channels, rooms and recipients

How a space decides where its alerts go: which channels it runs, which room hears about which machine
or category, who is notified about what, and the wording they receive. Channel credentials and the
personal delivery contract are covered in [Notifications v2](notification-contract.md),
[SMS and WhatsApp](messaging-channels.md) and [Personal notifications](notification-inbox.md).

## Notification channels are modules

`email`, `telegram`, `slack`, `mattermost`, `discord` and `webhook` are each a module, so a space that
lives in Discord ships no Slack surface at all. Turning a channel's module on never makes it start
sending on its own — you still add the webhook or token, and you still enable the events you want in
the per-feature × per-channel matrix. Turning it off stops delivery but **keeps the stored credential**,
so re-enabling needs no re-entry.

Chat channels are configured **per makerspace** (the space owns the channel and pays for it). Sign-in
providers are the opposite — they resolve before a makerspace is chosen, so they are configured once
for the whole deployment.

## A few e-mails that are on by default

The e-mail boxes for payments, members and events start unticked. So that nobody hears nothing about their own money,
claim or ID card, these messages are e-mailed anyway while the space has made no choice:

| Matrix row | Message | To |
|---|---|---|
| Payments | A refund was recorded, approved, declined or is being reviewed; a price drop was settled | the payer |
| Payments | A refund was paid out twice | finance staff |
| Members | A lost property claim was closed or declined; a guardian consent ended | the claimant, the member or guardian |
| Members | An ID card from an ID programme was approved, rejected, revoked, reinstated, renewed or removed | the holder (a holder who has left the space is not told about a rejection or revocation) |
| Events | A travel support step was given up | the claimant and the reviewers |

A choice is a saved box for that row and e-mail, on or off, or an e-mail channel saved as disabled. Saving an enabled
channel, with your own sender for example, changes nothing here, and so does ticking or unticking any other box. **Settings → Notification channels** lists what is sent by default under the matrix, with a
**Stop these e-mails** button for each row. The `email` module, the recipient selection, a person's own preference and
a confirmed address still apply. Somebody who has left the space, or never joined it, has no inbox there and gets these
by e-mail; a member also gets them in the inbox where the space switched the member inbox on.

Changing what a member may do (refer or verify others) is not on this list and stays off until the space ticks it.

## Rooms: sending different alerts to different places

A chat channel can have more than one **room** — a Slack channel, a Discord channel, a Telegram group.
Add them under **Settings → Notification channels → Rooms**. A room with nothing selected receives
everything; narrow one to a machine, a machine type or an inventory category and it receives only
those alerts. "All the 3D printers, plus the laser" needs no extra concept — the selections are a
union.

Two things worth knowing before you set this up:

- **Webhook URLs are write-only.** They are stored encrypted and never shown again, so an edit that
  only renames a room can leave the field blank.
- **Signed webhooks get a generated secret, shown once.** Create a `webhook` room without a secret and the server makes one and returns it in that response only; it can never be read again. 
  **Rotate** it with `POST .../notification-destinations/{id}/rotate-secret` (optional `grace_hours`, default 24, 0 to retire the old one at once). During the grace window each delivery carries one `v1=` signature per live secret, newest first, so the receiver can switch over without dropping events.
- **Telegram rooms share the makerspace's bot** — add the same bot to each group and paste each
  group's chat ID. Rooms use the **Chat alerts** bot token when configured, then the legacy
  tenant/platform fallback. Decisions remain in the staff console or `/control/`; every decision
  callback is ignored and no alert carries a keyboard. The webhook accepts verified private `/start`
  account-link proofs only; setWebhook must include `message` in allowed_updates.

A makerspace that has added no rooms keeps using the single webhook under **Chat webhooks**, exactly
as before. Nothing changes until you add your first room.

## Choosing who hears about what

By default every alert goes to everyone whose role covers it — a booking alert reaches whoever can
manage bookings. Under **Settings → Notification channels → Who gets notified** you can override that
per event, for events, bookings, maintenance and members. A recipient can be:

| Recipient | Means |
|---|---|
| A role | Everyone currently holding that role |
| A named member | One person, who must be a member of this makerspace |
| All members | The whole membership |
| The person it is about | The requester, booker or registrant |

**Leaving an event empty is the default, not silence** — remove every recipient and it goes back to
notifying by role. A member who has switched their own notifications off is never mailed, even when
somebody selects them.

Recipients can be narrowed by machine or category the same way rooms are, and the narrowing can only
ever *reduce* who is notified: a person is never alerted about a machine their role cannot see.

## Editing the wording

**Settings → Email templates** covers hardware, printing, events, bookings, maintenance and
membership, for both the member-facing and staff-facing message. Each template lists the variables it
can use and previews against sample data, and a saved template can be reset to the built-in wording at
any time. Chat messages have one editable body per event, shared by all four chat channels — so you
edit the wording once rather than four times.

Chat rooms only ever receive the **staff** wording. Member-facing text ("your booking is confirmed")
goes to email and to the member's phone, never into a shared room where everyone with channel access
would see that member's name.
