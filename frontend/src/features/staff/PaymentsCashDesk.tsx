import { t } from "@lingui/core/macro";

import { capabilityOn } from "../../lib/features";
import { CashInHand } from "../finance/CashInHand";
import { CollectionSheet } from "../finance/CollectionSheet";
import { MoneyQueues } from "../finance/MoneyQueues";

type Space = { enabled_modules?: string[]; enabled_features?: string[] } | undefined;
export type CashDeskView = "collection" | "cash" | "queues";

/**
 * Decision 1115 (F-23): the cash desk works from Payments. Whoever records payments (`record_payment`, which the
 * cashier holds) gets the collection sheet, cash in hand with the hand-over, and the offline-payments queue here, each
 * behind its own switch. These are the Finance components, reused as they are; the narrow cashier console keeps no
 * Finance tab (rbacF6, the staffAccess matrix).
 */
export function cashDeskViews(space: Space, actions: readonly string[], isSuperadmin: boolean): { key: CashDeskView; label: string }[] {
  if (!isSuperadmin && !actions.includes("record_payment")) return [];
  return [
    ...(capabilityOn(space, "billing.offline_claims") || capabilityOn(space, "billing.maker_checker")
      ? [{ key: "queues" as const, label: t`Offline payments` }] : []),
    ...(capabilityOn(space, "billing.collection_sheet") ? [{ key: "collection" as const, label: t`Collection sheet` },
      { key: "cash" as const, label: t`Cash in hand` }] : []),
  ];
}

export function CashDeskSection({ view, makerspaceId, space, self }: {
  view: CashDeskView; makerspaceId: number; space: Space; self?: { id: number; name: string };
}) {
  if (view === "queues") return <MoneyQueues makerspaceId={makerspaceId} claimsOn={capabilityOn(space, "billing.offline_claims")} />;
  if (view === "collection") return <CollectionSheet makerspaceId={makerspaceId} makerChecker={capabilityOn(space, "billing.maker_checker")} />;
  return <CashInHand makerspaceId={makerspaceId} canHandover self={self} />;
}
