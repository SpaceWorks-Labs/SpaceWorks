import type { AreaRegistry } from "./types";

const queues = "features/staff/panels/RequestQueues.test.tsx";
const queueEdits = "features/staff/panels/RequestQueues.edit.test.tsx";
const cancel = "features/staff/panels/RequestCancelDialog.test.tsx";
const wizard = "features/staff/handover/HandoverWizard.test.tsx";
const direct = "features/staff/handover/DirectHandoverWizard.test.tsx";

/**
 * UI-EDIT-A edit flows for lending (decisions 1121-1123): reviewed requests (pending_approval -> accepted -> issued ->
 * returned / closed_with_issue, plus cancelled), the issue/return handover, direct handouts and their returns,
 * renewals, the repair shelf and loan repairs. Loan charges and accountability belong to UI-EDIT-B (money.ts,
 * membership.ts). A pending entry is a known gap; map its states and lower the ceiling.
 */
export const registry: AreaRegistry = {
  area: "lending",
  owner: "UI-EDIT-A",
  owns: [
    "features/staff/handover/",
    "features/staff/loanRepairs/",
    "features/staff/panels/RequestQueues.tsx",
    "features/staff/panels/RequestCancelDialog.tsx",
    "features/staff/panels/NeedsFixShelf.tsx",
    "features/staff/panels/ProblemReportCard.tsx",
    "features/staff/DirectLoans.tsx",
    "features/staff/DirectLoanIssueFields.tsx",
    "features/staff/StaffLoanRenew.tsx",
    "features/staff/useDirectLoanReturn.ts",
  ],
  pendingCeiling: 0,
  flows: {
    "features/staff/panels/RequestQueues.tsx": {
      flow: "Accept, reject, set due, cancel and start handover from the request queues",
      states: {
        pending_approval: [`${queueEdits} > offers no due date on a pending request, whose due date the workflow refuses before acceptance`,
          `${queues} > probes only the pending queue for an accept-only reviewer`],
        accepted: [`${queueEdits} > offers Set due and Cancel on an accepted request to a reviewer`],
        issued: [`${queueEdits} > offers Set due on an issued loan, but not Cancel`, "features/staff/panels/RequestQueues.dux1.test.tsx > offers the borrower's email from an overdue row"],
        closed: [`${queueEdits} > offers nothing to edit on a closed request in history`],
        "role: handover desk": [`${queueEdits} > hides Set due and Cancel from a handover desk without accept_request`, `${queues} > keeps hidden queues out of both navigation and network requests`],
        "conflict: moved on (409 invalid_transition)": [`${queueEdits} > explains a stale accept in plain words and refreshes the queue`],
      },
    },
    "features/staff/panels/RequestCancelDialog.tsx": {
      flow: "Cancel a pending or accepted request (releases its reservation)",
      states: {
        accepted: [`${cancel} > cancels with an optional reason and refreshes the queues`],
        refused: [`${cancel} > shows the server's refusal and keeps the dialog open`],
        "conflict: moved on (409 invalid_transition)": [`${cancel} > explains a stale cancel, refreshes the queues and offers only Close`],
        "issued / closed": { na: "The dialog is opened only from the pending and accepted queues (RequestQueues menu, proven by its edit tests)." },
      },
    },
    "features/staff/StaffLoanRenew.tsx": {
      flow: "Renew an issued loan",
      states: {
        issued: ["features/staff/StaffLoanRenew.test.tsx > renews through the staff route and refreshes queues and timeline"],
        "refused (renewal_limit, request_waiting, loan_not_active)": ["features/staff/StaffLoanRenew.test.tsx > explains a %s refusal in staff words"],
        "pending / accepted / closed": { na: "Rendered only on active and overdue loans with loans.renewals on (RequestQueues `extra`)." },
      },
    },
    "features/staff/handover/HandoverWizard.tsx": {
      flow: "Issue an accepted request or record its return (box scan, photo, remark)",
      states: {
        "accepted (issue)": [`${wizard} > cannot issue without verified box scan and photo; receipt follows both workflow calls`],
        "issued (return)": [`${wizard} > cannot return without both a photo and remark`],
        "partial failure": [`${wizard} > shows partial assignment failure without a receipt and allows retry`],
        "foreign tenant box": [`${wizard} > refuses a container resolved in another tenant without advancing`],
        "conflict: moved on (409 invalid_transition)": [`${wizard} > explains a stale issue in plain words and offers Close instead of a retry that cannot succeed`],
      },
    },
    "features/staff/handover/DirectHandoverWizard.tsx": {
      flow: "Direct handout to a borrower (evidence + eligible tool)",
      states: {
        new: [`${direct} > requires an eligible borrower, whole tool quantities and issue photo before writing a receipt`],
        "ineligible tool": [`${direct} > rejects a foreign tool and an unavailable tool and refuses quantities above availability`, `${direct} > rejects a box QR as a direct-handout tool`],
        "ineligible borrower": [`${direct} > refuses revoked or foreign member cards without selecting a borrower`],
        "guest borrower": [`${direct} > marks a guest-pass borrower and offers no membership waiver for them`],
      },
    },
    "features/staff/useDirectLoanReturn.ts": {
      flow: "Return a direct handout (photo, remark, outcome per unit)",
      states: {
        checked_out: ["features/staff/loanCharges/DirectLoanCharges.test.tsx > opens the charge step after a return that recorded damage, not after a clean one",
          "features/staff/DirectLoanReturnModal.test.tsx > keeps photo, required QR, notes, and every item resolution mandatory across the return steps"],
        "conflict: already returned (409 invalid_transition)": ["features/staff/DirectLoans.edit.test.tsx > explains a handout already returned at another desk and refreshes the list"],
        "refused: evidence missing": ["features/staff/DirectLoans.edit.test.tsx > explains a refused return that is not stale without refreshing the list"],
        returned: { na: "Returned handouts have no Return action (DirectLoanList shows it only on checked-out rows)." },
      },
    },
    "features/staff/DirectLoans.tsx": {
      flow: "Direct-handout desk: the quick issue form",
      states: {
        new: ["features/staff/DirectLoans.test.tsx > opens the issue form as a task from the on-loan list"],
        "refused (loan_limit, item_limit, box, evidence, stock)": ["features/staff/lendingRefusals.test.ts > %s %s reads as plain staff copy"],
      },
    },
    "features/staff/panels/NeedsFixShelf.tsx": {
      flow: "Repair or scrap units on the repair shelf",
      states: {
        needs_fix: ["features/staff/panels/NeedsFixShelf.test.tsx > confirms the named quantity before scrapping units"],
        "many rows": ["features/staff/panels/NeedsFixShelf.paging.test.tsx > pages the repair shelf instead of hiding rows past the first 24"],
        "individual item (per-unit only)": ["features/staff/panels/NeedsFixShelf.test.tsx > offers no count repair or scrap for an individually tracked item and points to its units"],
        "refused (409 individual_stock_is_unit_owned)": ["features/staff/panels/NeedsFixShelf.test.tsx > explains a refused count repair in plain words"],
      },
    },
    "features/staff/loanRepairs/LoanRepairsPanel.tsx": {
      flow: "Send a damaged loan line to repairs",
      states: {
        closed_with_issue: ["features/staff/loanRepairs/LoanRepairsPanel.test.tsx > sends a damaged line to repairs, then shows its work order, parts and cost"],
        "role: request reviewer": ["features/staff/loanRepairs/LoanRepairsPanel.reviewer.test.tsx > lets a request reviewer send a damaged line to repairs, then shows it as In repairs without detail"],
        "gate: inventory.repairs off": ["features/staff/moduleOffGating0120.test.tsx > loan repairs never asks while inventory.repairs is off, and asks once it is on"],
      },
    },
    "features/staff/DirectLoanIssueFields.tsx": {
      "flow": "Record a witnessed waiver for the borrower of a direct handout (the issue form's borrower extras)",
      "states": {
        "no borrower": [
          "features/staff/DirectLoanIssueFields.states.test.tsx > offers no waiver action before a borrower is chosen"
        ],
        "member": [
          "features/staff/DirectLoanIssueFields.states.test.tsx > records a witnessed waiver for a member and refreshes the member lists"
        ],
        "refused": [
          "features/staff/DirectLoanIssueFields.states.test.tsx > shows the server's reason and records nothing when the waiver is refused"
        ],
        "guest pass, no membership": [
          "features/staff/DirectLoanIssueFields.states.test.tsx > marks a guest-pass borrower and offers no waiver action without a membership"
        ]
      }
    },
    "features/staff/panels/ProblemReportCard.tsx": {
      flow: "Triage a member problem report (no issue, damaged, missing, needs fix)",
      states: {
        open: ["features/staff/panels/ProblemReportCard.edit.test.tsx > an open report needs a quantity before a damage outcome can be saved, then saves it"],
        "conflict: triaged elsewhere (409 invalid_transition)": ["features/staff/panels/ProblemReportCard.edit.test.tsx > a report already triaged at another desk explains itself and refreshes the queue"],
        "refused quantity (400)": ["features/staff/panels/ProblemReportCard.edit.test.tsx > a refused quantity keeps the form and does not refresh"],
      },
    },
  },
};
