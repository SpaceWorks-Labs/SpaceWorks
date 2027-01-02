import type { QueryClient } from "@tanstack/react-query";

const spaceInventoryKeys = [
  "inventory", "inventory-all", "dashboard", "needs-fix-shelf", "reorder-suggestions",
  "consumables", "machine-type-consumable-stock", "ledger", "inventory-search", "event-equipment-desk",
];
const productAndContainerKeys = [
  "inventory-assets", "container-contents", "container-history", "lending-history",
  "machine-consumables", "machine-consumable-candidates", "kit-checklist-preview", "operations-report",
];
const publicInventoryKeys = ["public-inventory", "public-inventory-detail", "public-stats", "public-printer-consumable-pools"];

export function invalidateInventoryViews(queryClient: QueryClient, makerspaceId?: number, slug?: string) {
  const space = makerspaceId === undefined ? [] : [makerspaceId];
  const queryKeys = [
    ...spaceInventoryKeys.map(key => [key, ...space]),
    ...productAndContainerKeys.map(key => [key]),
    ...(makerspaceId === undefined ? [] : [["ledger", "all"]]),
    ...publicInventoryKeys.map(key => [key]),
    ...(slug ? [
      ["public-categories", slug], ["tenant-bootstrap", slug],
      ["member", slug, "activity"], ["member", "borrowing-history"],
    ] : []),
  ];
  return Promise.all(queryKeys.map(queryKey => queryClient.invalidateQueries({ queryKey })));
}

export function invalidatePublicInventory(queryClient: QueryClient, slug?: string) {
  return invalidateInventoryViews(queryClient, undefined, slug);
}

export function invalidatePrintingViews(queryClient: QueryClient) {
  queryClient.invalidateQueries({ queryKey: ["printer-service-report"] });
  queryClient.invalidateQueries({ queryKey: ["operations-report"] });
}

export function invalidateContainerViews(queryClient: QueryClient, makerspaceId: number, containerId?: number) {
  queryClient.invalidateQueries({ queryKey: ["kit-checklist-preview"] });
  queryClient.invalidateQueries({ queryKey: ["containers", makerspaceId] });
  queryClient.invalidateQueries({ queryKey: ["containers-all", makerspaceId] });
  if (containerId) {
    queryClient.invalidateQueries({ queryKey: ["container-contents", containerId] });
    queryClient.invalidateQueries({ queryKey: ["container-history", containerId] });
  }
}

export function invalidateQrViews(queryClient: QueryClient, makerspaceId: number, qrId?: number) {
  invalidateContainerViews(queryClient, makerspaceId);
  queryClient.invalidateQueries({ queryKey: ["qr-batches", makerspaceId] });
  if (qrId) queryClient.invalidateQueries({ queryKey: ["qr-image", qrId] });
}
