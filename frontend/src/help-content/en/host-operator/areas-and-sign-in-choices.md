---
title: Choose areas and sign-in options
summary: The installer's area questions, the member two-step and provider choices, and how to change them later.
order: 12
keywords: installer, areas, setup areas, inventory, machines, events, bookings, membership, online payments, reports, chat alerts, mfa, github, google, apple, set_login_methods, quiet hours, timezone
---
The installer asks about **areas** instead of individual modules. An area switches on every module and supported feature in it, so you answer in the words your members use.

## The areas

1. **Enable every area?** answers all of them at once. Otherwise you are asked about each one in turn: **Inventory**, **Machines**, **Events**, **Bookings**, **Membership**, **Online payments**, **Reports** and **Chat alerts**.
2. For each area you turn on, the installer asks its few follow-ups, for example loan limits and late fees for Inventory, certification gating for Machines, the default registration audience for Events, how people join (and an optional first plan) for Membership, and the default currency.
3. Choose whether to label the space an **organization** instead of a makerspace. Only the wording changes.
4. Answer the questions that always apply: the **timezone**, **quiet hours** (default 22:00 to 08:00), and whether **daily digests** are on by default.

![Screenshot: the installer's area questions](screenshot:op-installer-areas)

Some things are always on, whatever you choose: personal accounts (sign-up and the member area), notifications and email, money tracking, receipt documents, payment reminders and staff invitations. **Online payments** adds only the online checkout; owing and recording money does not need it. See [Money owed, online payments and offline receipts](help:finance/charge-tracking-and-online-payments). The suggested answers follow the kind of space: a makerspace starts with Inventory, Machines and Reports ticked.

## Sign-in options

Before the areas the installer asks:

1. **Let members turn on two-step sign-in too?** Staff always need two-step sign-in (an authenticator app or a passkey); this answer is for members and the platform superadmin.
2. **Which sign-in options besides email + password?** A comma list of Google, Apple and GitHub, or `none`. Google is the default.

The installer never asks for provider keys. After installing, add them under **Platform settings**, **Sign-in providers**; see [Platform settings, sign-in providers and hosting requests](help:superadmin/platform-settings).

## Change them later

- **Areas**: open **Settings**, **Modules** and **Features** as a Space Manager (see [Choose modules and features](help:space-manager/modules-and-features)), or use the installer's change menu.
- **Two-step and providers**: they are read-only in `/control/`. On the server, run `manage.py set_login_methods --mfa on` (or `off`) and `--providers google,apple,github,clerk` (empty or `none` for no providers). A change that would strand an account with no way in is refused. Reruns of the installer keep your later choices.

## Supabase and Firebase sign-in

A Supabase or Firebase project can be added as a member sign-in provider, in the `/control/` console or with `manage.py add_identity_provider`. The server checks the project's signed token (and refuses weak or stale ones) before it signs the person in; staff still finish their usual second-factor step.
> **Who can do this:** the host operator, with administrator access to the server.
