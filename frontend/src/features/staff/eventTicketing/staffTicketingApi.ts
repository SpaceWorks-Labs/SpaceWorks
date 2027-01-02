import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { invalidateRefundViews } from "../refunds/refundsApi";
import { staffRequest } from "../../../lib/api";
import { saveBody, type SaveBody } from "../../../lib/groupedChanges";
import type { Paginated } from "../eventsApiTypes";
import type { RefundPolicySummary, TicketOrder } from "../../events/ticketing/ticketingApi";

/** Release 2 L6 staff surfaces: orders, add-ons, sales rules, refund override, venue fee, passes, desk. */

// B-2 (decision 1103): the server now sends the currency it prices these in; older payloads omit it.
export type StaffAddon = { id: number; name: string; description: string; kind: string; amount: string; currency?: string; stock: number;
  per_order_limit: number; is_active: boolean; remaining: number | null; sold: number;
  variants: { id?: number; label: string; stock: number; is_active?: boolean; remaining?: number | null }[] };
export type SalesSettings = { booking_fee_fixed: string; booking_fee_bps: number; max_tickets_per_order: number;
  transfers_allowed: boolean; type_changes_allowed: boolean; transfer_cutoff_hours: number };
export type StaffRefundPolicy = RefundPolicySummary & { locked: boolean };
export type RefundPolicyInput = { enabled: boolean; full_before_minutes: number; partial_before_minutes: number;
  partial_percent: number; cancellation_fee: string; policy_text: string };
export type VenueFee = { id: number; payer: number; payer_name: string; organization: number | null; room: number | null;
  mode: "inherit" | "free" | "custom"; basis: "flat" | "per_hour"; amount: string | null;
  status: "configured" | "charged" | "free"; charged_at: string | null; quote_total: string; currency: string; payment_id: number | null;
  charge_attempts?: number; last_charge_error?: string; charge_retry_blocked?: boolean };
export type VenueFeeInput = { payer_id: number; organization_id?: number | null; room_id?: number | null;
  mode: VenueFee["mode"]; basis: VenueFee["basis"]; amount?: string | null };
/** What each empty paid place cost, got back and is still owed; only the order's own screen has it. */
export type PlaceMoney = { seat_id: number; price: string; returned: string; owed: string; unknown: string };
export type StaffOrder = TicketOrder & { buyer: number; buyer_name: string; place_money?: PlaceMoney[] };
/** Ends one paid place nobody has taken; its share goes to the refunds to decide (decision 2265). */
export const giveBackPlace = (orderId: number, seatId: number) =>
  staffRequest<StaffOrder>(`/admin/event-orders/${orderId}/seats/${seatId}/give-back/`, send("POST"));
export type PassType = { id?: number; name: string; amount: string; currency?: string; capacity: number; occurrence_refund_amount: string;
  sales_end_at: string | null; is_active: boolean; sold?: number };

const send = (method: string, body: unknown = {}): RequestInit => ({ method, body: JSON.stringify(body) });
const eventPath = (eventId: number, rest: string) => `/admin/events/${eventId}/${rest}/`;

function useRefresh(keys: unknown[][]) {
  const client = useQueryClient();
  return () => Promise.all(keys.map(queryKey => client.invalidateQueries({ queryKey })));
}

export function useEventAddons(eventId: number) {
  const key = ["event", eventId, "addons"];
  const refresh = useRefresh([key, ["event-ticket-shop"]]);
  const rows = useQuery({ queryKey: key, queryFn: () => staffRequest<Paginated<StaffAddon>>(eventPath(eventId, "addons")) });
  const create = useMutation({ onSuccess: refresh, mutationFn: (body: Partial<StaffAddon>) =>
    staffRequest<StaffAddon>(eventPath(eventId, "addons"), send("POST", body)) });
  const update = useMutation({ onSuccess: refresh, mutationFn: ({ id, patch }: { id: number; patch: Partial<StaffAddon> }) =>
    staffRequest<StaffAddon>(`/admin/event-addons/${id}/`, send("PATCH", patch)) });
  const remove = useMutation({ onSuccess: refresh, mutationFn: (id: number) =>
    staffRequest<void>(`/admin/event-addons/${id}/`, { method: "DELETE" }) });
  return { rows, create, update, remove };
}

export function useSalesSettings(eventId: number) {
  const key = ["event", eventId, "sales-settings"];
  const refresh = useRefresh([key]);
  const settings = useQuery({ queryKey: key, queryFn: () => staffRequest<SalesSettings>(eventPath(eventId, "sales-settings")) });
  const save = useMutation({ onSuccess: refresh, mutationFn: async (body: SaveBody<SalesSettings>) =>
    staffRequest<SalesSettings>(eventPath(eventId, "sales-settings"), send("PUT", await saveBody(body))) });
  return { settings, save };
}

export function useEventOrders(eventId: number, page = 1) {
  return useQuery({ queryKey: ["event", eventId, "orders", page],
    queryFn: () => staffRequest<Paginated<StaffOrder>>(`${eventPath(eventId, "orders")}?page=${page}`) });
}

export function useRefundPolicy(eventId: number) {
  const key = ["event", eventId, "refund-policy"];
  const refresh = useRefresh([key, ["event-ticket-shop"]]);
  const policy = useQuery({ queryKey: key, queryFn: () => staffRequest<StaffRefundPolicy>(eventPath(eventId, "refund-policy")) });
  const save = useMutation({ onSuccess: refresh, mutationFn: async (body: SaveBody<RefundPolicyInput>) =>
    staffRequest<StaffRefundPolicy>(eventPath(eventId, "refund-policy"), send("POST", await saveBody(body))) });
  return { policy, save };
}

export function useVenueFee(eventId: number, makerspaceId = 0) {
  const client = useQueryClient();
  const key = ["event", eventId, "venue-fee"];
  const refresh = useRefresh([key]);
  const fee = useQuery({ queryKey: key, retry: false,
    queryFn: () => staffRequest<VenueFee>(eventPath(eventId, "venue-fee")) });
  const save = useMutation({ onSuccess: refresh, mutationFn: async (body: SaveBody<VenueFeeInput>) =>
    staffRequest<VenueFee>(eventPath(eventId, "venue-fee"), send("PUT", await saveBody(body))) });
  const charge = useMutation({ onSuccess: () => {
    if (makerspaceId) invalidateRefundViews(client, makerspaceId);
    return refresh();
  }, mutationFn: () =>
    staffRequest<VenueFee>(`/admin/events/${eventId}/venue-fee/charge/`, send("POST")) });
  return { fee, save, charge };
}

export function usePassTypes(seriesId: number) {
  const key = ["event-series", seriesId, "pass-types"];
  const refresh = useRefresh([key]);
  const rows = useQuery({ queryKey: key, queryFn: () => staffRequest<Paginated<PassType>>(`/admin/event-series/${seriesId}/pass-types/`) });
  const save = useMutation({ onSuccess: refresh, mutationFn: (body: PassType) => body.id
    ? staffRequest<PassType>(`/admin/event-pass-types/${body.id}/`, send("PATCH", body))
    : staffRequest<PassType>(`/admin/event-series/${seriesId}/pass-types/`, send("POST", body)) });
  return { rows, save };
}

export type DeskCollectInput = { terminal: boolean; method?: string; reference?: string };
export type DeskCharge = { payment_id: number; amount: string; currency: string; seats: number };
export const deskCharge = (registrationId: number) =>
  staffRequest<DeskCharge>(`/admin/event-registrations/${registrationId}/collect-payment/`);
export const collectAtDesk = (registrationId: number, body: DeskCollectInput) =>
  staffRequest<{ payment_id: number; payment_status: string; checkout_url: string }>(
    `/admin/event-registrations/${registrationId}/collect-payment/`, send("POST", body));
export const guestPayLink = (registrationId: number, sendEmail: boolean) =>
  staffRequest<{ pay_link: string; sent: boolean; reason?: string; sent_at?: string }>(`/admin/event-registrations/${registrationId}/pay-link/`,
    send("POST", { send: sendEmail }));
