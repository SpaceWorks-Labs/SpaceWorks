---
title: Notification times, quiet hours and notices
summary: Set quiet hours, the daily digest and money-notice reminders, and know which notices always get through.
order: 72
keywords: quiet hours, digest, daily digest, delivery times, reminders, reimbursement reminders, money notices, security notices, hosting invoice, failure alerts, quota warning, notice customisation
modules: notifications
---
Members and staff choose their own channels (see [Notifications, chat rooms and email](help:space-manager/notifications-and-channels)). You set the space's defaults for **when** optional notices are delivered.

## Set delivery times

1. Open **Settings**, then **Notifications**, then **Notification delivery times**.
2. Set **Quiet from** and **Quiet until**. The times use your space's timezone.
3. Set **Daily digest at**, and tick **Daily digests on by default** if members should start with bundled optional email. Each member can override this in their own preferences.
4. Tick the channels these timing rules cover.
5. Optionally enter an **Inbound bounce signing secret** (at least 32 characters) so your email provider can report bounces. Leave it blank to keep the current one.
6. Save from the bar that appears once you change something (or discard).

![Screenshot: Notification delivery times](screenshot:sm-notification-timing)

Quiet hours and digests are switched on under **Settings**, **Features** (**Quiet hours** and **Daily notification digests**). Quiet hours delay optional push, SMS and WhatsApp; the inbox still records everything immediately. Safety alerts and required security notices are never delayed.

## Reimbursement reminders and review queues

In the same panel, **Reimbursement reminders and review queues** lets you choose up to four reminder times, from one hour to thirty days, for the award deadline, the claim deadline (both before the deadline) and payee details (after a payout is created). An empty choice turns that reminder off. You can also bundle the staff review queues (claims submitted, appeals, payee details awaiting review) into a digest; this needs the digest feature and an email-only channel choice, otherwise staff get immediate notices.

## What people can customise

Each person can, in their own settings: pick channels per category, ask for email if nothing else could deliver, set quiet hours for one category, and tick or untick individual notices under **Choose events in this category**. Notices that are required are shown with **Required** and cannot be switched off. See [Inbox and notifications](help:member/inbox-and-notifications).

## Notices that always get through

- **Required security notices** go to every channel the person has verified, and ignore quiet hours and optional choices: a sign-in from a new device or passkey, a password, two-step or recovery change, losing a staff, admin or money role, and an account being restricted or restored. They still respect an address that has hard-bounced or unsubscribed by law, and withdrawn consent. Gaining a role is an ordinary notice that is on by default.
- **Money notices** reach the person owed or owing: charges, refunds, settlements, reimbursement awards and decisions, and payout updates. They are on by default; members can choose the channel.

## Notices sent to Space Managers

- **Integration failures**: the first failure sends an inbox notice and an email to Space Managers at once, then at most one per integration and kind each cooldown period. A failure that lasts 24 hours is also escalated to the platform operator. The cooldown and escalation times are set by the platform operator, not per space.
- **Quota warnings** are emailed to Space Managers when a notification quota is near its limit.
- **Hosting invoices** (hosted spaces): Space Managers and any billing contacts get notices when an invoice is issued, due soon, overdue or paid, and when one is voided.

## Membership and payment reminders

Under **Settings**, **Notification settings**, the reminder panel sets how reminders are sent. Each reminder goes out once per member: on the channel they prefer, then your **Fallback order** (WhatsApp, SMS, Telegram, Slack, Mattermost, Discord), and email last. The next channel is tried only when the first failed or was refused; quiet hours delay a reminder, never drop it, and a member who replies STOP is skipped on that channel.

- Reminder kinds: renewal due, grace started, grace ending, lapsed, payment pending and application waiting. Grace ending is on by default; payment pending starts after 48 hours and application waiting after 3 days (set 0 to turn either off).
- **Wording**: write your own text for a reminder with the placeholders `{first_name}`, `{space_name}`, `{plan}`, `{due_date}`, `{amount}` and `{link}`. The preview shows the email and the text message with its character and SMS-segment count. **Use default wording** removes your text. WhatsApp keeps its approved templates.
> **Who can do this:** the Space Manager. Staff see only their own notice settings.
