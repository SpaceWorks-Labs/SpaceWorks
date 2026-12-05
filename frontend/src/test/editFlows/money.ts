import type { AreaRegistry } from "./types";
import { flows as part1Flows } from "./money/part1";
import { flows as part2Flows } from "./money/part2";

/** UI-EDIT-B edit flows for money (decisions 1121-1123). A pending entry is a known gap; map its states and drop the ceiling. */
export const registry: AreaRegistry = {
  area: "money",
  owner: "UI-EDIT-B",
  owns: [
    "features/staff/sponsors/",
    "features/staff/pricing/",
    "features/staff/refunds/",
    "features/staff/loanCharges/",
    "features/staff/areaPayments/",
    "features/staff/shop/",
    "features/staff/priceDrop/",
    "features/staff/eventReimbursements/",
    "features/staff/hostingPlan/",
    "features/finance/",
    "features/payments/",
    "features/donations/",
    "features/shop/",
    "features/events/reimbursements/",
    "features/staff/BillingDocumentsSettings.tsx",
    "features/staff/MakerspacePaymentSettings.tsx",
    "features/staff/PaymentReconcileActions.tsx",
    "features/staff/PaymentRefundDialog.tsx",
    "features/staff/PaymentsPanel.tsx",
    "features/staff/RefundReceiptAmendDialog.tsx",
  ],
  pendingCeiling: 0,
  flows: { ...part1Flows, ...part2Flows },
};
