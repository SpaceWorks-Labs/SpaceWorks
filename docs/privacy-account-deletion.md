# Account deletion privacy note

## When a closed space blocks a deletion

For the operator of the platform (decision 2350). The deletion screen sends the person to you when neither they nor the
staff can end what blocks them. All steps are in the web console under **Platform**, **Spaces**, **Health**, in the
**Manage** menu of the space, unless they say otherwise. Deleting an account needs nothing open in any space.

**The space is archived.** Its staff cannot record anything while it is closed.

1. Note a planned purge date, if there is one: **Unarchive** cancels it.
2. Choose **Unarchive**. The space is open again for its staff and members, but its public inventory stays off.
3. Let its staff finish what is open, or open the console of the space and do it yourself. For equipment, record the return, or use
   **Declare it lost** on the loan. A return needs a photo and a remark; a declared loss needs a reason and a remark.
4. Choose **Archive now**, and **Schedule purge** again if there was a date.
5. Ask the person to press **Refresh deletion check**.

If saving is refused because the space is paused for a move, end the pause first: **Move a space**, last step, **Reopen**.
Charges need none of this: the person can still pay them at `/member/archived`.

A space you handed over as a file (self-host move) and archived here counts as archived too. When the new server has it, you can
**Purge** the copy here instead; that is refused while the copy still has unsettled money.

**The space is paused or read-only.** A person with nothing open there can delete their account all the same. With something
open they need the staff, who cannot record anything in either state.

1. Choose **Unblock** (paused) or **Lift read-only**.
2. Let the staff finish what is open, as in step 3 above.
3. Choose **Suspend** or **Make read-only** again if it is still needed.
4. Ask the person to press **Refresh deletion check**.

**A person asks for a copy of their data from a paused space.** Open the person under **Members** in the console of the space,
choose **Prepare this person's data export**, and send them the link that appears there when the file is ready. They sign in and
download that one file; the space itself stays closed to them, and you cannot open the file.

**The space is "temporarily unavailable" for longer than a day.** A move that was given up left it paused. End the pause:
**Move a space**, last step, **Reopen**.

**The space moved to another server.** The copy here stays closed for good, so nothing can be recorded in it, and
**Unarchive** is refused. What is open is settled on the new server.

1. Check on the new server that the space works there.
2. On this server choose **Purge** and type the exact slug. It deletes the copy and with it the block. Unsettled money in the
   copy does not stop this purge, because it moved with the space. It cannot be undone.
3. Ask the person to press **Refresh deletion check**. Their account on the new server is a separate one: they delete it there.

Only when the new server is gone for good, open the space here again instead: **Data & recovery**, **Moved spaces**, **Reopen
(space name) without a receipt**. Then go on as for an archived space, from step 3. See
[If the move did not work out](how-to/move-a-space.md#if-the-move-did-not-work-out).

**The move to this server was cancelled.** Choose **Purge** on the copy that is left here. It is refused as long as the old
server could still switch over; stop the import for good first.

## What is deleted by age while a space is paused

Decision 2455. A paused (suspended) space keeps its records, but some data is still deleted when its time is up:

- temporary photos of a bulk card photo upload, and finished card files: 7 days
- old sign-ins at a shared station: 7 days after they ended, unless the operator set another time
  (`KIOSK_OPERATOR_LEASE_RETENTION_SECONDS`)
- photos of issues and returns, abandoned photo uploads and expired data exports, by their own settings

An account deletion also goes on in a paused space.

Other clean-up by age waits while the space is paused and catches up after **Unblock**. This data can therefore stay longer
than its usual time, for as long as the pause lasts. Among it:

- notifications and the records of messages that were sent
- recordings and data of device adapters
- files of scheduled reports and report exports
- stored answers of kiosk commands

In a read-only space everything named here runs as usual. In a space that is being moved to another server, all of it
waits until the move has ended; only expired export files are still removed.

## Sign-in memory (devices, networks, alerts)

To notice unusual sign-ins, Space Works remembers which devices and networks you signed in from. A device
is a random value in a cookie (or your app's storage); the server keeps only a keyed fingerprint of it and a
coarse label such as "Firefox on Windows". A network is your address's /24 (IPv6: /64) block, stored only as
a keyed fingerprint. Networks are forgotten 90 days after you last used them, devices 180 days after their
last sign-in; you can forget a device yourself in your account. A security alert keeps the network and
device label only until the email is sent; its "this wasn't me" link works for 14 days and the alert row is
deleted 30 days after that. Your data export lists your devices, passkeys and networks (labels and dates
only); deleting your account deletes all of it.


Self-service deletion/archive/restore/purge and Apple revocation apply only to member accounts.
Staff/platform accounts use administrator lifecycle services; separate accounts sharing email/phone
are never deleted or restored together.

Deleting a member account applies across every makerspace on this deployment. It requires a
fresh identity check and typing `DELETE`. All outstanding obligations must be settled
first; the account page lists blockers and links to the relevant screens. Accounts with
no usable verification method must contact their makerspace.

What repeats in your name ends at the same moment: gift pledges are cancelled, membership renewals stop, and
report schedules you made are switched off and your address is taken off the others (decision 2264, code:
`apps/accounts/repeating_ends.py`). Gifts and payments already made stay. For accounts deleted before this rule,
the daily purge job does the same after the update. A pledge given without signing in ends too when it carries the
account's confirmed address; any other one is ended from its own link. When one space erases your records, your pledges in that space are cancelled too; leaving the space
does not cancel them.

The account becomes inactive immediately. All sessions end, memberships are revoked,
open membership applications are closed, and sign-in credentials are disabled. Mutable
identity copies are archived for 90 days by default, then removed by the daily purge.
An operator may configure a different retention window. Frozen tenant migrations,
unavailable storage and pending Apple revocation can delay completion.

Before the purge deadline and before any identity removal starts, eligible accounts can
come back through password recovery (a one-use restore link valid for 24 hours) or,
for phone-only accounts, a restore code from phone sign-in. Both require a new password.
Accounts with neither email nor phone need a fresh sign-in from an already-linked
provider that proves when authentication happened; providers unable to prove freshness
cannot restore the account. The deletion confirmation tells you whether a usable
recovery path is available. Restoration does not reinstate memberships, grants, sessions
or push destinations. Once removal starts, it cannot be undone even if cleanup is delayed.

Purge clears account contact details, names and verified identity stamps, replaces the
username and display name with anonymous placeholders, removes social identities,
authentication challenges, password-reset envelopes, push destinations, push delivery attempts, the daily device-activity
records of its sign-in grants, and personal inbox rows, and deletes maker profiles/projects and their images. It scrubs contact
snapshots on hardware requests, bookings, event registrations and owned machine-service
requests; booking notes and custom answers; registration custom answers; membership
application answers and invitation addresses; and email-log recipients/content addressed
to the account or its address recorded when deletion was requested. Membership cards
are already revoked and redacted during immediate account closure. Canonical envelope bodies,
routing/context and account-bound proof receipts/mapping snapshots must be scrubbed by account
ID; optional-inbox push children require their envelope ownership path. Shared sender/STOP,
provider-reference and other accounts' protections survive. See the reconciliation rollout
checkpoints for the privacy-hook verification required before activation.

The purge also blanks what you wrote or what identifies you on these records; the rows stay, without it (code:
`apps/accounts/erasure_catalog.py`, checked by `tests/accounts/test_erasure_catalog.py`):

- `ApiKeyRequest`, `CertificationGrant`, `Donation`, `DonationPledge`, `EventAttendanceReply`, `EventCrewMember`,
  `EventHelpRequest`, `EventOrderSeat`, `EventRoleAssignment`, `EventSpeaker`, `EventTicketTransfer`,
  `GuestCertificationGrant`, `GuestPass`, `GuestPassInvite`, `HackathonApplication`, `HackathonFinderProfile`, `HardwareRequest`, `Incident`,
  `IssueReport`, `LostFoundItem`, `MachineAccessGrant`, `MachineServiceRequest`, `MembershipErasureRequest`,
  `MembershipFreeze`, `MentorProfile`, `PendingImportedMembership`, `QuizAttempt`, `ShopOrder`,
  `ShowcaseHide`, `StageFormResponse`, `SupervisedUse`, `TechnicianContact`, `VolunteerHourEntry`.
- The space's own record of you (`MembershipRecord`: state code, GSTIN, staff notes), your titles, rows of an
  old member list that were matched to you (`ImportedMember`), and invitation requests sent from your address
  (`InvitationRequest`).
- For a minor (`MinorProfile`): the birth date and the guardian's email and phone. The account stays marked as
  a minor. The guardian's name stays only next to a consent they signed. If you are a guardian with an account,
  your own name, email and phone go from the child's record by the same rule; the child's record itself stays.
- The name of the person who collected a machine job goes when the owner of the job deletes their account.
- ID cards of every kind, their photos, files and wallet passes. Uploaded files of events and machine jobs
  follow their own file retention.

**Records made without signing in (decisions 2287 and 2334).** Donations, pledges, shop orders, issue reports, event
registrations and their ID cards, ticket places nobody claimed, room bookings, machine jobs and hardware requests that
name no account are cleared by the same rules when their address is one the account has confirmed. The rows stay without
the person: what was lent, booked or paid is still known, not by whom. A loan that is still out blocks deletion like one
taken with the account, under its own code (`active_loans_without_account`), because the person's loans page does not list
it. It blocks only when the address was proven with a mail code: a loan from the retired form without a code
(`requester_contact_verified=False`) holds nobody up. A loan taken after the request keeps its contact until the equipment is back; the daily purge job
then clears it (`apps/accounts/late_returns.py`), also when a restored backup brought the loan back as still out. A usage entry staff wrote down with a typed
contact (`MachineUsageEntry`) cannot be changed; it is in the data export only. So are invitation requests cleared,
and the address leaves report schedules. This also holds in a space the person has no other tie to. An address that was
never confirmed changes nothing, because it may belong to somebody else: not as the account's own address, and not as
one staff typed on a walk-in, which keeps no record of the confirmed owner either. An **earlier** confirmed address
counts for what was made until the account left it; what a later holder of the mailbox made is theirs. The same rule
decides about mails logged without an account. It reads the audit log's keyed fingerprints of given-up addresses
(`apps/accounts/address_ownership.py`), so it does not reach back over a change of `SECRET_KEY` or into another
deployment. When an account is erased, the audit log
keeps the same kind of fingerprint of its confirmed address (`account.purged`), no more than it keeps for an address given
up, so a later holder of the mailbox never gets the erased person's records, and rows that a restore of a space brings
back are cleared again. Amounts, payments and a donor's name on a tax receipt stay; the e-mail address does not. The deletion screen shows how many such records there are over all spaces. The person's own data export is made per
space and only for its active members, so it holds the rows of that space alone; for a space they are no member of, they
ask the space itself. Code: `apps/accounts/address_records.py`; the one list of every kind of row that holds an address, with what
happens to it, is `apps/accounts/address_table.py`, and `tests/accounts/test_address_table.py` fails when a new kind has
no line there.

These stay, with the reason:

- Money, tax and payout records, and the evidence a claim or refund was decided on. `BookingOrganizationLink`,
  `ClaimAppeal`, `ClaimAttendanceAttestation`, `ClaimDecision`, `ClaimLine`, `ClaimLineDecision`,
  `ClaimScreeningReview`, `DonorTaxDetail`, `EventOrder`, `EventOrderLine`, `EventPayeeReview`,
  `EventPayeeRevision`, `EventPayoutObligation`, `EventPayoutObligationRevision`, `FinanceAttachment`,
  `GrantAward`, `GrantRequest`, `HackathonPrizeClaim`, `MachineSession`, `MachineSessionAmendment`, `Payment`,
  `PaymentClaim`, `PaymentDispute`, `PaymentDocument`, `PayoutHold`, `PriceDiscount`, `ReceiptAllocationOverride`, `Refund`,
  `RefundCase`, `ReimbursementClaim`, `ServiceRequestConsumableUsage`, `ServiceRequestConsumption`,
  `ShopOrderLine`, `VolunteerCredit`.
- Signed or issued to prove something later; the database refuses any change. `EventAttendanceCertificate`,
  `EventFeedbackResponse`, `GuardianConsent`, `MembershipTermStatusEvent`.
- Append-only history of an event and its judging; the database refuses any change. `AdmissionStageReview`,
  `ApplicationReview`, `EventContributionHoursEntry`, `EventHelpAction`, `EventHelpComment`,
  `EventRequirementOverride`, `EventRoleAnswerRevision`, `EventShiftAttendanceCorrection`, `GalleryConsentRevision`,
  `HackathonApplicationAnswerRevision`, `JudgePairwiseComparison`, `JudgeScore`, `JudgingReason`,
  `MentorRoundCheckin`, `OfficeHoursChange`, `StageFormResponseRevision`, `SubmissionSnapshot`, `TeamComment`.
- Handover evidence: who had an item, and its state when it came back. `BookingDepartureEvent`,
  `HardwareRequestItem`, `MachineUsageEntry`, `PublicToolLoan`, `RequesterAccountability`, `ReturnEvent`.
- Replay receipts: they hold what was asked for, as numbers, and stop it from being done twice.
  `EquipmentConsumablePlan`, `EquipmentConsumableUseReceipt`, `EquipmentKitAllocation`,
  `EquipmentProposalReceipt`, `EventBookingDecision`.
- It describes a thing, not the person; staff need it to keep equipment safe. `BookingIssue`, `PrinterJob`,
  `PublicProblemReport`.
- Work of a team or decisions of the staff; shared with other people.
  `EventCertificateSignatory`, `HackathonSubmission`, `MakerspaceMembership`, `MentorConflict`,
  `MentorImportPreview`, `MentorRoundLock`, `StageFormAssignment`, `SubmissionIntegrityFlag`.
- The encrypted birth date behind a submitted age answer; it goes with the event's own records, a draft at
  once. `EventAnswerDerivation`.
- Permissions, keys and settings, ended when the account closed; no contact details or free text about the
  person. `BookingSpaceStaffGrant`, `DeviceGrant`, `EventStaffGrant`,
  `NotificationPreference`, `OrganizationMembership`, `SavedView`.
- Messages a space sent to many people. `BookingBroadcast`, `EventBroadcast`, `MemberBroadcast`.
- Contact details of a business or of the space itself. `Makerspace`, `MembershipPlan`, `Organization`,
  `PlatformEmailSettings`, `Sponsor`, `Vendor`, `Warranty`.
- Proof of which platform operator opened personal data, whose, and why. `PlatformPiiAccessGrant`.
- Which imported account became which; the space move's own evidence. `ImportIdentityDecision`.
- A donor's name and postal address stay only when a tax receipt was asked for (`DonorTaxDetail`).
- `GuardianConsent`: the signature of a guardian is the proof that a minor was allowed to take part.

In more detail, the following records remain after account deletion:

- `AuditLog`.
- `Payment`, `Refund` and `ManualSettlement`.
- `PaymentDocument.payer_label`: the historical username; walk-in usernames may embed a name.
- `RequesterAccountability` and `ReturnEvent`.
- `EvidencePhoto` rows; photo bytes follow the separate evidence-retention policy.
- `MachineUsageEntry`, `EventAttendanceCertificate` and `EventFeedbackResponse`, protected by immutable triggers.
- Staff-addressed notification emails mentioning the member, until EmailLog's existing retention expires.
- `NotificationDeliveryLog` text, deleted by `notifications/retention.py` on its existing windows.
- Staff actor snapshots on other people's memberships.
- Consumable cost records and machine status changes, which carry no person; a machine usage entry keeps its link to the anonymized account.
- Email-log delivery facts (provider, bounce and complaint times) after the address, subject, body and provider message id are scrubbed.
- Anonymous outcome records for SMS sends, device-attestation checks and email-provider events.
- A late return fee that is raised after the account was deleted is still recorded as a debt and audited as `account.obligation_after_deletion`; refunds stay possible.

Backups age out under their own retention. The newest backup that holds every file is kept longer when
later ones lack some, but for at most 90 days beyond its normal end; so are its offsite copies.
The operator gets a notice at least 14 days before; if the mail cannot be delivered, the list still shows the date. After a
long pause without backups the notice comes late, and the backup ends 14 days after it. Offsite
copies of a purged space end at the latest 90 days after the purge. Space Works cannot delete copies at a
destination that was retired; those, of the space and of the whole server, hold the data until the operator deletes them
there. The purge screen counts them and names the destination. Only when no newer backup exists at all
does the last one stay until there is one. Restoring or importing deletion-requested
identities keeps them inactive and preserves their deletion timestamps; purged identities
remain anonymous.

For Sign in with Apple, the service attempts to revoke the stored refresh token for each
Apple client used by the account. Older sign-ins may have no stored token. If a token is
captured for revocation, recovery and a subsequent sign-in do not replace that queued
token: only the original token is revoked. If a token is
unavailable or revocation keeps failing through day 80, that outcome is audited and the
identity purge can complete. You can also remove Space Works under **Sign in with Apple**
in your [Apple Account settings](https://account.apple.com/account/manage).

Sign-in protection keeps very little about addresses. Failed sign-ins are counted under a
keyed hash of the address, never the address itself; an address that fails against many
accounts is blocked for an hour, and its network is kept only on that block, deleted seven
days after the block ends. django-axes lockout records (username and address) are deleted
after 30 days. When the optional Cloudflare Turnstile CAPTCHA is configured, a person asked to
solve it (after failed sign-ins, or always on a space that chose that) loads Cloudflare's
widget, so Cloudflare sees their address and browser. The breached-password check sends
Have I Been Pwned only the first five characters of the password's SHA-1 hash.

Operators should include these facts and their configured retention periods in the
deployment's published privacy notice.
