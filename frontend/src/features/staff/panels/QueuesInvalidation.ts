import type { QueryClient } from "@tanstack/react-query";
import { invalidateInventoryViews } from "../queryInvalidation";
import type { HardwareRequest } from "./Queues";

export type InvalidationScope = {
  inventory: boolean;
  needsFix: boolean;
  ledger: boolean;
};

export function actionInvalidationScope(path: string): InvalidationScope {
  const inventory = path.endsWith("/accept") || path.endsWith("/issue") || path.endsWith("/return");
  const ledger = path.endsWith("/issue") || path.endsWith("/return") || path.endsWith("/return-due");
  const needsFix = path.endsWith("/issue") || path.endsWith("/return");
  return { inventory, ledger, needsFix };
}

export function invalidateRequestQueues(queryClient: QueryClient, makerspaceId: number, scope: InvalidationScope,
  request?: Pick<HardwareRequest, "id" | "items">) {
  queryClient.invalidateQueries({ queryKey: ["pending", makerspaceId] });
  queryClient.invalidateQueries({ queryKey: ["accepted", makerspaceId] });
  queryClient.invalidateQueries({ queryKey: ["active", makerspaceId] });
  queryClient.invalidateQueries({ queryKey: ["request-history", makerspaceId] });
  queryClient.invalidateQueries({ queryKey: ["audit"], predicate: ({ queryKey }) =>
    typeof queryKey[1] === "string" && new URLSearchParams(queryKey[1]).get("makerspace") === String(makerspaceId) });
  if (request?.id) queryClient.invalidateQueries({ queryKey: ["request-timeline", request.id] });

  if (scope.inventory) {
    invalidateInventoryViews(queryClient, makerspaceId);
    for (const productId of new Set(request?.items?.map(item => item.product_id))) {
      queryClient.invalidateQueries({ queryKey: ["chain-of-custody", productId] });
    }
  }
  if (scope.needsFix) {
    queryClient.invalidateQueries({ queryKey: ["needs-fix-shelf", makerspaceId] });
  }
  if (scope.ledger) {
    queryClient.invalidateQueries({ queryKey: ["ledger", makerspaceId] });
    queryClient.invalidateQueries({ queryKey: ["ledger", "all"] });
  }
}
