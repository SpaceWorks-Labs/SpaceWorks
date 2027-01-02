import { StructuredApiError, staffRequest } from "../../lib/api";
import type { PaginatedAdminRequestList } from "../../generated/api";

/** Decision 2434: a return form tells the server how many units it showed as still out. */
export const outstandingUnits = (items: { issued_quantity: number; returned_quantity: number; damaged_quantity: number; missing_quantity: number }[]) =>
  items.reduce((sum, item) => sum + item.issued_quantity - item.returned_quantity - item.damaged_quantity - item.missing_quantity, 0);

/** The server's numbers moved on: reload them and keep what was typed. */
export const isOldReturnNumbers = (error: unknown) =>
  error instanceof StructuredApiError && error.code === "return_numbers_changed";

/** One open loan as the server has it now. */
export async function reloadLoan(makerspaceId: number, id: number) {
  const page = await staffRequest<PaginatedAdminRequestList>(`/admin/makerspace/${makerspaceId}/active-loans?id=${id}`);
  return page.results.find((row) => row.id === id);
}
