---
title: Platform settings, sign-in providers and hosting requests
summary: Set up platform email, social sign-in and Stripe Connect, and handle requests from spaces wanting hosting.
order: 100
keywords: platform settings, email, smtp, google, apple, github, sign-in providers, stripe connect, hosting requests, login methods
---
## Where platform work lives

The platform pages open without choosing a space. Use **Open the platform console** on the space picker, or the sidebar:

- **Platform dashboard**, **Spaces** and **Platform analytics**: health, every space's lifecycle (create, suspend, archive), onboarding, Space Managers' requests and announcements.
- **People & access**: look up any **Account** (disable, re-enable, reset two-step sign-in), and each space's **Staff & Space Managers**. Only you grant the Space Manager role.
- **Platform security**: **IP access** rules and automatic blocks, each space's **security locks**, and the cross-space **Audit log**.
- **Data & recovery**: **Backup & restore** for the whole platform or one space, **Offsite copies** to S3-compatible buckets, **Restore drills** and **Self-host moves**.
- **Platform settings**: the configuration below.

## Platform settings

Open **Platform settings**:

- **Email**: the instance-wide mail used for sign-in, password resets and spaces that don't set their own.
- **Sign-in providers**: Google, Apple and GitHub sign-in for members (these sign in members only, never staff or the superadmin). **Single sign-on**: your own identity providers, including **Clerk**.
- **Messaging & apps**: deployment-wide messaging providers and app configuration.
- **Mobile apps**: registered app identities and readiness checks. Read each failed check's hint before changing its provider or app identity.
- **Chat templates**: platform message templates.
- **Stripe Connect** (hosted platforms): your platform keys and fee.
- **Version & deployment**: read-only facts about this installation.

Saved secrets stay hidden; leave a field blank to keep it. Clearing a payment credential can stop connected payments.

![Screenshot: Platform settings with the Email section](screenshot:sa-platform-settings)

Under **Sign-in providers**, add the GitHub client ID and client secret (the secret is saved hidden; **Clear saved GitHub secret** removes it), then use **Sign-in methods** to switch Password, Google/Apple/GitHub, Phone, self-registration and Passkeys on or off. A change that would leave someone with no way in is refused. Deployment settings and configured providers still determine whether each method can be used.

To offer **Clerk**: in the Clerk dashboard create an OAuth application (scopes `openid`, `email`, `profile`), register your website's address as its redirect URI (for example `https://members.example.org/`; Clerk matches it exactly), and copy the client ID and secret. Then add it under **Single sign-on → New provider → Clerk** with your Clerk Frontend API URL (for example `https://clerk.example.com`), the client ID and the secret (saved encrypted, never shown again). Clerk is off until it is chosen at install or turned on with `set_login_methods --providers clerk`. A new Clerk provider starts with **email auto-link off**: someone whose Clerk email matches an existing account is asked to sign in and link explicitly. Turn auto-link on only if email verification is mandatory in your Clerk instance; then a member with a verified Clerk email is joined to a matching verified account. Staff never sign in this way. **Clear secret** on the provider list removes the stored secret, and changing the Frontend API URL clears it too, so enter the secret again with the new URL.

The member two-step sign-in choice and which built-in providers are offered are picked at install time. They show read-only in `/control/`, and the host operator changes them with the `set_login_methods` command; see [Choose areas and sign-in options](help:host-operator/areas-and-sign-in-choices). Staff two-step sign-in is always on and is not a switch.

## Hosting requests

On a hosted platform, spaces ask to be hosted:

1. Open **Spaces → Onboarding** in the platform console, or use **Hosting requests** in the server control plane.
2. Accept, reject (the reason is emailed) or ask for changes.
3. On an accepted request, press **Create makerspace**, confirm your identity and complete the pre-filled form.

Nothing is created automatically.

> **Who can do this:** the platform superadmin.
