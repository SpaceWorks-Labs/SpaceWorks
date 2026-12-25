# Changing the e-mail address of an account

A person can change the e-mail address of their own account (decision 2263d). The address is an identity: password resets, sign-in links and security alerts go there. So a change needs three proofs: a recent sign-in, control of the new mailbox, and no objection from the old one.

Code: `apps/accounts/email_change.py` (rules), `email_change_mail.py` (the mail to the new address and the plain notices), `email_change_undo.py` (which undo links still work), `views_email_change.py` (routes), `security_not_me.py` (undo). Screens: `ChangeEmail.tsx` on `/mfa`, `ConfirmEmailPage.tsx` on `/security/email`, `NotMePage.tsx` on `/security/not-me`.

## The change

```mermaid
sequenceDiagram
    actor P as Person (signed in)
    participant W as Web app
    participant A as API
    participant N as New mailbox
    participant O as Old mailbox
    P->>W: types the new address
    W->>A: POST /auth/email-change
    A-->>W: 403 recent_reauth_required, if the last proof is older than 10 minutes
    P->>W: password, passkey or provider sign-in
    W->>A: POST /auth/email-change (again)
    alt the address is free
        A->>N: mail with a signed link (1 hour)
    else another account uses it
        A->>N: same subject, a note, no link
    end
    A-->>W: the same answer in both cases
    P->>W: opens the link and presses "Use this address"
    W->>A: POST /auth/email-change/confirm
    A->>A: checks account, password, old address and credential generation
    A->>A: moves the address, ends every session, writes the audit rows
    A->>O: alert with "This wasn't me" (14 days)
    A-->>W: changed, sign in again
```

## The undo

```mermaid
flowchart TD
    L[Old mailbox: This wasn't me] --> S[End all sessions, forget devices, turn the password off]
    S --> Q{Does another account hold the old address now?}
    Q -- no --> R[Bring the old address back] --> C[Reset code to the old address]
    Q -- yes, but it never confirmed it --> X[It gives the address up: an abandoned sign-up ends, any other account stays active without it] --> R
    Q -- yes, and it confirmed it or has staff authority --> E[Leave this account without an address] --> H[One-time sign-in link to the old address, so the person signs in and sets a new one]
```

The page asks the server before the button whether the address can come back, and says what will be left if it cannot. The one-time link goes to the old address only, never to the one being removed; a second factor is still asked for when it is used.

The reset code or sign-in link is sent only after the address moved back. An address set after the alert never receives it.

This holds for every security alert, not only the one about the address. An alert that is older than the change was sent to the old mailbox too, so using it also brings the old address back, by the first undo link made after it. An alert that is newer than the change went to the new address; it brings nothing back and leaves the undo link alive.

## Which undo links still work

- Each proven address the account leaves gets its own undo link.
- Going back to an earlier address counts as using its link, whether the person presses the link or changes the address back in the normal way. That link and every later alert end. The address left behind gets a plain mail without a link.
- A change made by a superadmin in `/control/` ends every open alert and every session. The old address and the new one get a plain mail without a link, and `auth.email_changed` is audited with `via: control`. Setting an address back that an open undo link would bring back does everything that link does, and the page says what was removed. Any other change leaves the ways in as they are, and the page asks the superadmin to check them.
- An undo tells the address it removes, if that address was proven: a plain mail without a link. It asks to contact the platform administrator at once if the undo was not expected, because the old mailbox may be the one in the wrong hands.
- Every change also alerts the person's other confirmed channels: SMS and chat. No push message goes out, because every phone is signed out first and a signed-out phone gets none. An undo reaches none of these channels, since it also ends linked chats and unlinks the phone number.
- A password reset or an ordinary alert never ends an undo link.
- An old address that was never confirmed gets no undo link, but a plain mail that it no longer belongs to the account.

## What an undo removes

Every phone number and sign-in provider, and the passkeys, authenticator, recovery codes and calendar links added since the first alert the person has not dealt with. Alerts that ended after the address changed count as not dealt with. Open staff invitations the person sent since then end as well. Every browser stops getting notifications, and an account merge in progress is cancelled. `account_access_kinds.py` lists every kind of thing that lets somebody in or acts for a person, with what happens to it here, at a password reset, a two-step reset and "Sign out everywhere"; a test fails for a new kind without a row there.

## What the account can do meanwhile

Nothing whoever holds the account does may weaken an open undo link, or the link of any other security alert that is still open. `account_undo_rules.py` has a row for every action of the sign-in routes, and a test fails for a new one without a row.

```mermaid
flowchart TD
  C[Address changed] --> L[Undo link to the old address]
  L --> D{Meanwhile}
  D -->|Password reset| K1[Ordinary alerts end, the undo link stays]
  D -->|Account deletion| K2[Every open alert stays, the old and the present address are told, the purge waits for the last link]
  D -->|Linking it to another account| K3[Refused until the link has expired]
  K1 --> U[Link used: old address back, reset code]
  K2 --> R[Link used: old address back, mail that restores the account]
```

## Attacks considered

| Attack | What stops it |
|---|---|
| A stolen or unattended session changes the address | Recent re-authentication on the request; the confirmation needs the same signed-in person and the link from the new mailbox, but no second proof. The old address is told and can undo it for 14 days. |
| Finding out who has an account | Taken and free addresses get the same status, text and audit row. The mail has the same subject and is sent through the same call. The confirmation has one refusal for every reason. |
| Attaching a stranger's address, or a mail scanner opening the link | Opening the page changes nothing. The same signed-in person must press the button, so a link opened by its recipient alone is useless. |
| A mail that could not be sent | 503 `email_unavailable`, the same for a free and a taken address, so nobody waits for a mail that never left. |
| Flooding a mailbox | 10 requests an hour per person, 5 an hour per target address, and the platform's mail quota. |
| Putting text into a mail to a stranger | The mail to the new address names nobody and repeats no text the person can choose. |
| Using a link twice, or an old link | The link is bound to the password, the current address and the credential generation. The change itself, a new password and "sign out everywhere" end it. |
| An intruder changes the address, then resets the password to kill the owner's alert | A password reset and other alerts do not end an `email_changed` link. Only that link, or the link of an even earlier address, does. |
| A chain of changes (A to B to C) | Each proven address gets its own link. Using the link of A ends the later ones; using the link of B leaves A's alive. |
| Holding an address without confirming it | An account that never confirmed an address gives it up to the person who does, in a change and in an undo. A confirmed holder and an account with staff authority keep it. |
| Undoing from an address the account never proved | An unproven old address gets a plain mail without a link. |
| A personal access token, a connected app or a guest session | Refused on both routes. The person's own sessions may do it: the browser, and an approved phone app signed in as them. |
| A manager changes somebody's address | There is no such route; only a superadmin can, in `/control/`. Platform, walk-in and anonymous accounts are refused. |

## Accepted trade-offs

- Whoever controls the old mailbox can undo the change for 14 days (`SECURITY_ALERT_LINK_TTL_DAYS`). The undo also removes the phone number, the linked providers and the second factors added since the change. A person whose old mailbox was taken over should secure that mailbox first; both screens say so before the change, with the number of days from the server (`email_undo_days` in `/auth/me`). Without this window, a stolen session could take the account for good.
- If someone else confirmed the old address in the meantime, that person keeps it. The first account then has no address until its owner signs in with the one-time link and sets a new one.
- Changing the address signs the person out everywhere, this browser included. The remembered device stays, so the next sign-in is not treated as unusual.
