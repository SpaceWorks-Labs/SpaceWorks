import type { AreaRegistry } from "./types";

/** Edit forms added by the fix rounds before the 1.0.0 push, outside every area folder above (web-reds). */
export const registry: AreaRegistry = {
  area: "late-additions",
  owner: "web-reds",
  owns: [
    "features/auth/ChangeEmail.tsx",
    "features/auth/ConfirmContactPage.tsx",
    "features/auth/ConfirmEmailPage.tsx",
    "features/events/MemberEventAnswers.tsx",
    "features/events/ticketing/TransferCard.tsx",
    "features/events/ticketing/useOwnSeatClaim.tsx",
    "features/staff/AbortedImportPurge.tsx",
    "features/staff/ForceReopenSource.tsx",
    "features/staff/PairingAbortReceipt.tsx",
    "features/staff/ReopenPausedSpace.tsx",
    "features/staff/TenantMigrationFreeze.tsx",
    "features/staff/PlatformEmailTest.tsx",
    "features/staff/RecoveredAccountReminder.tsx",
    "features/staff/UnpaidAdmissionsNotice.tsx",
    "features/staff/WalkInAccountLink.tsx",
    "features/staff/eventPickers.tsx",
    "features/staff/eventRoster/RequoteRegistration.tsx",
    "features/staff/eventTicketing/EventOrderDetail.tsx",
    "features/staff/firstRun/AreasStep.tsx",
    "features/staff/firstRun/PlaceStep.tsx",
    "features/staff/panels/ContainerQrLabel.tsx",
    "features/staff/panels/DeclareLostDialog.tsx",
    "features/staff/panels/useBulkLabelBatch.tsx",
    "features/staff/panels/useBulkSelfCheckout.tsx",
    "features/staff/panels/useSendLoanReminder.ts",
  ],
  pendingCeiling: 0,
  flows: {
    "features/auth/ChangeEmail.tsx": {
      flow: "Ask to move the account to a new e-mail address",
      states: {
        "link requested": ["features/auth/ChangeEmail.test.tsx > shows the current address and asks for a link to the new one"],
        "refused address": ["features/auth/ChangeEmail.test.tsx > ties a refused address to its field"],
      },
    },
    "features/auth/ConfirmContactPage.tsx": {
      flow: "Confirm an address for loan reminders from the e-mailed link",
      states: {
        "confirm only on press": ["features/auth/ConfirmContactPage.test.tsx > confirms only when the button is pressed"],
        "dead link": ["features/auth/ConfirmContactPage.test.tsx > explains a link that no longer works and one without a token"],
      },
    },
    "features/auth/ConfirmEmailPage.tsx": {
      flow: "Confirm the new address from the e-mailed link",
      states: {
        "confirm only on press": ["features/auth/ChangeEmail.test.tsx > changes nothing until the button, then says to sign in again"],
        "signed out": ["features/auth/ChangeEmail.test.tsx > asks a signed-out person to sign in and never sends the token"],
        "dead link": ["features/auth/ChangeEmail.test.tsx > explains a link that no longer works"],
      },
    },
    "features/events/MemberEventAnswers.tsx": {
      flow: "Change one's own registration answers",
      states: {
        "change and clear": ["features/events/EditAnswers.test.tsx > the member changes an answer and clears a private one, and keeps the stored age"],
        "too late": ["features/events/EditAnswers.test.tsx > offers no change once the server says it is too late, or without questions"],
        "questions changed": ["features/events/EditAnswers.test.tsx > after the questions changed it loads them again, keeps what was typed and sends the new revision"],
      },
    },
    "features/events/ticketing/TransferCard.tsx": {
      flow: "Offer a ticket to someone else, or take the offer back",
      states: {
        "replace the offer": ["features/events/ticketing/TransferCard.test.tsx > sends the offer to a different address, which replaces the first"],
        "cancel refused": ["features/events/ticketing/TransferCard.test.tsx > keeps the offer on screen when the cancel fails, and explains a ticket that was accepted meanwhile"],
        "past the deadline": ["features/events/ticketing/TransferCard.test.tsx > still cancels after the transfer deadline, but offers nothing new"],
      },
    },
    "features/events/ticketing/useOwnSeatClaim.tsx": {
      flow: "Claim one's own seat of an order",
      states: {
        "waiver and answers first": ["features/events/ticketing/useOwnSeatClaim.test.tsx > asks for the waiver and required answers before claiming"],
        "nothing to ask": ["features/events/ticketing/useOwnSeatClaim.test.tsx > claims at once when nothing is asked"],
      },
    },
    "features/staff/AbortedImportPurge.tsx": {
      flow: "Purge the data of an aborted import",
      states: {
        "abort receipt of a linked pair": ["features/staff/PairingAbortReceipt.test.tsx > signs the abort receipt of a linked pair whose import is gone, after a typed confirmation"],
        "receipt for the old server": ["features/staff/SourceReopen.test.tsx > a failed import gives the receipt that lets the old server reopen"],
      },
    },
    "features/staff/ForceReopenSource.tsx": {
      flow: "Reopen a source whose new server is gone",
      states: {
        "risk named first": ["features/staff/SourceReopen.test.tsx > names the risk before it reopens a space whose new server is gone"],
      },
    },
    "features/staff/PairingAbortReceipt.tsx": {
      flow: "Sign the abort receipt of a pairing",
      states: {
        "sign after typed confirmation": ["features/staff/PairingAbortReceipt.test.tsx > signs the abort receipt of a linked pair whose import is gone, after a typed confirmation"],
        "signed before": ["features/staff/PairingAbortReceipt.test.tsx > reads the receipt again when it was signed before"],
        "move succeeded": ["features/staff/PairingAbortReceipt.test.tsx > offers nothing for a move that succeeded, however old its import is"],
      },
    },
    "features/staff/ReopenPausedSpace.tsx": {
      flow: "End an unused pause on the old server",
      states: {
        "typed name and seen pause": ["features/staff/SourceReopen.test.tsx > ends an unused pause after the name was typed, with the pause the operator saw"],
        "open or moved": ["features/staff/SourceReopen.test.tsx > shows nothing while the space is open or has moved"],
      },
    },
    "features/staff/TenantMigrationFreeze.tsx": {
      flow: "Keep the pause of a move alive",
      states: {
        "renewed": ["features/staff/TenantMigrationFreeze.test.tsx > is renewed every ten minutes while the move is open, also on the other steps"],
        "lost": ["features/staff/TenantMigrationFreeze.test.tsx > stops renewing and says what to do when the server reports the freeze was lost"],
        "reopened source": ["features/staff/TenantMigrationFreeze.test.tsx > refuses an export whose source was reopened"],
      },
    },
    "features/staff/PlatformEmailTest.tsx": {
      flow: "Send a test e-mail from the platform settings",
      states: {
        "sent": ["features/staff/PlatformEmailTest.test.tsx > sends the test and says to look in the inbox"],
        "refused": ["features/staff/PlatformEmailTest.test.tsx > explains %s in plain words"],
        "unsaved changes": ["features/staff/PlatformEmailTest.test.tsx > waits for unsaved changes"],
      },
    },
    "features/staff/RecoveredAccountReminder.tsx": {
      flow: "Dismiss the reminder after an account recovery",
      states: {
        "dismissed by choice": ["features/staff/RecoveredAccountReminder.test.tsx > leads to the two-step page and goes away by choice only"],
        "save failed": ["features/staff/RecoveredAccountReminder.test.tsx > stays and says why when saving fails"],
      },
    },
    "features/staff/UnpaidAdmissionsNotice.tsx": {
      flow: "Cancel the charges of admissions nobody paid for",
      states: {
        "confirmed cancel": ["features/staff/UnpaidAdmissionsNotice.b05.test.tsx > says how many have not paid and cancels their charges after a confirmation"],
      },
    },
    "features/staff/WalkInAccountLink.tsx": {
      flow: "E-mail a walk-in a link to their account",
      states: {
        "sent": ["features/staff/WalkInAccountLink.test.tsx > sends the link for this walk-in and says where it went"],
        "daily limit": ["features/staff/WalkInAccountLink.test.tsx > explains the daily limit in its own words"],
      },
    },
    "features/staff/eventPickers.tsx": {
      flow: "Choose people of an event or space, or everyone registered",
      states: {
        "everyone registered": ["features/staff/eventStageForms/participantNames.test.tsx > activates for everyone with a live place and names who can get the form"],
      },
    },
    "features/staff/eventRoster/RequoteRegistration.tsx": {
      flow: "Enter a new price for an outdated quote",
      states: {
        "current quote": ["features/staff/eventRoster/RequoteRegistration.test.tsx > says nothing while the quote is current"],
        "new price": ["features/staff/eventRoster/RequoteRegistration.test.tsx > sends the price staff enter for an outdated quote"],
      },
    },
    "features/staff/eventTicketing/EventOrderDetail.tsx": {
      flow: "Act on one ticket order at the desk",
      states: {
        "place not given": ["features/events/ticketing/seatProblems.test.tsx > tells the desk in the list and in the order"],
        "paid and being confirmed": ["features/events/ticketing/seatProblems.test.tsx > never asks for the money again while a paid order is being confirmed"],
      },
    },
    "features/staff/firstRun/AreasStep.tsx": {
      flow: "Switch areas on during first setup",
      states: {
        "ticked areas saved": ["features/staff/firstRun/AreasStep.test.tsx > saves the ticked areas in one request and moves on"],
        "limited staff": ["features/staff/firstRun/AreasStep.test.tsx > asks before staff limited to part of the members see everyone"],
        "platform-only area": ["features/staff/firstRun/AreasStep.test.tsx > does not offer an area only the platform administrator may add"],
      },
    },
    "features/staff/firstRun/PlaceStep.tsx": {
      flow: "Save the place's details during first setup",
      states: {
        "saved": ["features/staff/firstRun/PlaceStep.test.tsx > saves time zone, currency, address and contact email (persona-fx-setup F2)"],
        "unchanged": ["features/staff/firstRun/PlaceStep.test.tsx > moves on without a request when nothing changed"],
      },
    },
    "features/staff/panels/ContainerQrLabel.tsx": {
      flow: "Give a container a new QR code",
      states: {
        "revoked code": ["features/staff/panels/ContainerQrLabel.test.tsx > gives a container whose code was revoked a new one and reloads it (journeys-leads-2 L1)"],
        "refused": ["features/staff/panels/ContainerQrLabel.test.tsx > says why no new code was given"],
        "label still works": ["features/staff/panels/ContainerQrLabel.test.tsx > offers no new code while the label works"],
      },
    },
    "features/staff/panels/DeclareLostDialog.tsx": {
      flow: "Declare a lent tool lost",
      states: {
        "reason and remark": ["features/staff/panels/DeclareLostDialog.test.tsx > declares a tool lost with a reason and remark and no photo (decision 2129)"],
        "refusal not carried over": ["features/staff/panels/DeclareLostDialog.test.tsx > does not carry one request's refusal to the next (screens-02a F21)"],
      },
    },
    "features/staff/panels/useBulkLabelBatch.tsx": {
      flow: "Make a label batch for the selected items",
      states: {
        "half-done retry": ["features/staff/panels/bulkBar.screens02b.test.tsx > fills the batch it already made when the first try stopped half way"],
        "dialog closed and reopened": ["features/staff/panels/bulkBar.screens02b.test.tsx > still fills that batch after the dialog was closed and opened again, and reloads the drafts (r2 F8)"],
      },
    },
    "features/staff/panels/useBulkSelfCheckout.tsx": {
      flow: "Change self checkout for the selected items",
      states: {
        "five at a time, all counted": ["features/staff/panels/bulkBar.screens02b.test.tsx > sends five changes at a time and counts them all"],
      },
    },
    "features/staff/panels/useSendLoanReminder.ts": {
      flow: "Send one loan reminder",
      states: {
        "sent, hidden without authority": ["features/staff/panels/useSendLoanReminder.test.tsx > sends one reminder for the row and is hidden without return_request (persona-fx-lending F9)"],
      },
    },
  },
};
