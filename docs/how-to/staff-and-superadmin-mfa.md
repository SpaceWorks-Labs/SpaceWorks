---
title: Two-step sign-in for staff and superadmins
group: How-to guides
order: 60
summary: Enrol an authenticator or passkey, understand the staff grace period and recover a locked-out account.
---

# Two-step sign-in for staff and superadmins

Two-step sign-in (MFA) uses an authenticator app (TOTP) or a passkey. It is **mandatory** for anyone who holds a staff role, and optional for everyone else.

## The rules

- Every person with a staff role, organization authority or a resource grant must hold a second factor. This does not depend on the platform switch, which only governs member opt-in.
- A person with staff authority but no factor can still sign in and use member features. Staff routes refuse them once their **three-day grace** has ended.
- The platform superadmin is exempt from this staff floor. The server-side control plane (`/control/`) keeps its own TOTP step when the superadmin has enrolled one or platform policy requires it.
- Passkeys are offered, never forced.

## Enrol (any person)

1. Open `/mfa` (the **Account security** page), or the same section in your account.
2. Under **Authenticator app**, scan the code with your authenticator and enter the first code.
3. Save the **recovery codes** shown. Each works once.
4. Optionally add a **Passkey**. Removing the passkey your browser used signs you out.

## See who is not enrolled yet

On the server, from the install folder:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py staff_mfa_readiness
```

It lists elevated accounts with no second factor, per space, and their reset path.

## Reset someone's second factor

A Space Manager or platform admin can start a reset from **Staff & roles**. From the server, a superadmin can run:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py reset_mfa <username> --reason "Lost phone, identity checked in person"
```

The reason (3 to 300 characters) is audited. It works for people, not for the platform administrator account.

## A superadmin is locked out

Run these on the server, from the install folder. They are for the platform administrator account.

1. **Lost authenticator?** Sign in with one of the recovery codes you saved. Each works once. No codes left? Run this
   with your own username:

   ```bash
   bash scripts/recover-superadmin.sh <username>
   ```

   It asks you to type the username again. **You should see** `Recovered superadmin: <username>` and a link. Open the
   link and press **Sign in**. It works once, for 30 minutes. Then set up the authenticator again and save the new codes.

   The command removes the authenticator, any passkey and the old recovery codes, and signs the account out everywhere.
   Your password stays the same. It is written to the audit log, and every superadmin gets an email.
   Until you set up a second step again, the console shows **Only your password protects this account** on every page.
   You can also choose **Go on without it and hide this reminder**.

   Does the command say that the account has no password? Stop there, do step 2 first, and run it again.
2. **Forgot the password?** Set a new one. The command asks for it twice and shows nothing while you type:

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py changepassword <username>
   ```
3. **Too many wrong tries?** Clear the lock:

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py axes_reset_username <username>
   ```

> **Note** Only a platform superadmin can be recovered this way, and only from the server. For staff and members use
> `reset_mfa` above. Right after a disaster restore the same command prints a new password instead of a link. See
> [Sign in after a restore](../runbooks/restore.md#sign-in-after-a-restore).

## Sign-in blocks and IP rules

The same host tooling can list or lift automatic sign-in blocks:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py login_security --list
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py login_security --unblock <ip>
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py login_security --allow <cidr> --note "Office"
```

> **Warning** Do not turn platform MFA off to fix one person's lockout. Reset that person instead; the audit log records who did it and why.

## See also

- [Choose and configure sign-in methods](sign-in-methods.md)
- [Command reference](../reference/commands.md)
