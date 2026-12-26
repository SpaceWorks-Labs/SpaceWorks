import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { StaffListContext } from "../StaffListContext";
import { AsyncSearchPicker } from "../AsyncSearchPicker";
import { useStaffGet } from "../panels/shared";
import { borrowerOptionLabel } from "../DirectLoanIssueFields";
import type { DirectLoanMember, DirectLoanMemberResponse, ProductOption } from "../DirectLoansTypes";

const membersPath = (makerspaceId: number, query: string) => `/admin/makerspace/${makerspaceId}/direct-loan-members?${query}`;
const memberRows = (data?: DirectLoanMemberResponse) => Array.isArray(data) ? data : data?.results ?? [];
const memberCount = (data?: DirectLoanMemberResponse) => Array.isArray(data) ? data.length : data?.count ?? data?.results.length ?? 0;

/** The borrower a desk form holds, read by id so it need not be on the current search page. */
export function useBorrower(makerspaceId: number, userId: string): DirectLoanMember | undefined {
  const query = useStaffGet<DirectLoanMemberResponse>(["direct-loan-members", makerspaceId, "user", userId],
    membersPath(makerspaceId, `user_id=${encodeURIComponent(userId)}`), Boolean(userId));
  return memberRows(query.data).find(member => String(member.user_id) === userId);
}

/** UX-PRO R1 (+ UX-PRO-FIX-2): choose the borrower by typing a name, username, email or a walk-in's phone number. The
 * server searches every eligible borrower (`q`), so nobody past the first page is out of reach.
 * `walkIn` limits it to walk-in members (claim codes). */
export function BorrowerPicker({ makerspaceId, label, value, onChange, walkIn = false, disabled = false }: {
  makerspaceId: number; label: string; value: string; onChange: (userId: string, member?: DirectLoanMember) => void;
  walkIn?: boolean; disabled?: boolean;
}) {
  const [term, setTerm] = useState("");
  const filters = [walkIn ? "walk_in=true" : "", term ? `q=${encodeURIComponent(term)}` : ""].filter(Boolean).join("&");
  const query = useStaffGet<DirectLoanMemberResponse>(["direct-loan-members", makerspaceId, "search", filters], membersPath(makerspaceId, filters));
  const rows = memberRows(query.data);
  const chosen = useBorrower(makerspaceId, value);
  const zone = useContext(StaffListContext).makerspace?.timezone;
  const option = (member: DirectLoanMember) => ({ id: member.user_id, label: borrowerOptionLabel(member, zone), detail: member.username });
  return <AsyncSearchPicker label={label} placeholder={t`Type a name, email or walk-in phone number`}
    helper={memberCount(query.data) > rows.length ? t`Showing the first ${ph({ rowsCount: rows.length })}. Type to narrow the list.` : undefined}
    selected={chosen ? [option(chosen)] : []} options={rows.map(option)} loading={query.isLoading}
    error={query.error instanceof Error ? query.error.message : null}
    emptyText={walkIn ? t`No walk-in member matches.` : t`No eligible borrower matches.`} disabled={disabled} onSearch={setTerm}
    onChange={next => {
      const picked = next.length ? next[next.length - 1].id : null;
      onChange(picked === null ? "" : String(picked), rows.find(member => member.user_id === picked));
    }} />;
}

/** UX-PRO R1: find an inventory item by name or code on the server (`q`), so an item past the
 * first page can still be chosen. `eligible` narrows the results (for example, bulk items in stock). */
export function ProductSearchPicker({ makerspaceId, label, value, onChange, eligible, disabled = false }: {
  makerspaceId: number; label: string; value: ProductOption | null; onChange: (product: ProductOption | null) => void;
  eligible?: (product: ProductOption) => boolean; disabled?: boolean;
}) {
  const [term, setTerm] = useState("");
  const query = useStaffGet<{ results: ProductOption[] }>(["inventory-search", makerspaceId, term],
    `/admin/makerspace/${makerspaceId}/inventory?archived=false${term ? `&q=${encodeURIComponent(term)}` : ""}`);
  const rows = (query.data?.results ?? []).filter(row => !row.is_archived && (!eligible || eligible(row)));
  const option = (product: ProductOption) => ({ id: product.id, label: product.name,
    detail: [t`${ph({ availableQuantity: product.available_quantity })} available`, product.storage_location ? t`Shelf: ${ph({ storageLocation: product.storage_location })}` : ""].filter(Boolean).join(" · ") });
  return <AsyncSearchPicker label={label} placeholder={t`Type an item name or code`} selected={value ? [option(value)] : []}
    options={rows.map(option)} loading={query.isLoading} error={query.error instanceof Error ? query.error.message : null}
    emptyText={t`No matching item.`} disabled={disabled} onSearch={setTerm}
    onChange={next => onChange(next.length ? rows.find(row => row.id === next[next.length - 1].id) ?? value : null)} />;
}
