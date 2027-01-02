import { memberRequest } from "../../../lib/api";
import type { TicketOrder } from "./ticketingApi";

/** Release 2 L6 member screens: transfer a ticket, change its type, buy a series pass. */

/** The offer still waiting for an answer, as the holder's ticket shows it. */
export type OpenTransferOffer = { to_email: string; expires_at: string };
export type TransferOffer = { id: number; status: string; expires_at: string };
export type TypeChangeResult = {
  status: "changed" | "payment_required" | "available" | "quoted" | "payment_pending";
  registration_id: number; order: TicketOrder | null; checkout_url: string;
  digest?: string; difference?: string; currency?: string;
};
export type PassType = {
  id: number; name: string; amount: string; currency: string; capacity: number | null; occurrence_refund_amount: string;
  sales_end_at: string | null; is_active: boolean;
  /** Persona F1: the public, published dates still ahead that one pass covers (the same for every pass). */
  covered_dates?: { starts_at: string; timezone_name: string }[];
};

const post = (body: unknown, operationId?: string): RequestInit => ({ method: "POST", body: JSON.stringify(body),
  headers: { "Content-Type": "application/json", ...(operationId ? { "Idempotency-Key": operationId } : {}) } });
const registrationPath = (makerspaceId: number, registrationId: number) =>
  `/member/makerspaces/${makerspaceId}/event-registrations/${registrationId}`;
const passPath = (makerspaceId: number, seriesId: number) =>
  `/member/makerspaces/${makerspaceId}/event-series/${seriesId}/passes/`;

/** `key` is the Idempotency-Key: a retry with the same key returns the first offer and sends no second email (F1). */
export const transferTicket = (makerspaceId: number, registrationId: number, email: string, key?: string) =>
  memberRequest<TransferOffer>(`${registrationPath(makerspaceId, registrationId)}/transfer/`, post({ email }, key));
export const cancelTransfer = (makerspaceId: number, registrationId: number) =>
  memberRequest<null>(`${registrationPath(makerspaceId, registrationId)}/transfer/`, { method: "DELETE" });
export const previewTicketChange = (makerspaceId: number, registrationId: number, ticketTypeId?: number) =>
  memberRequest<TypeChangeResult>(`${registrationPath(makerspaceId, registrationId)}/change-type/`,
    post({ preview: true, ticket_type_id: ticketTypeId }));
export const changeTicketType = (makerspaceId: number, registrationId: number, ticketTypeId: number, digest: string, operationId: string) =>
  memberRequest<TypeChangeResult>(`${registrationPath(makerspaceId, registrationId)}/change-type/`,
    post({ ticket_type_id: ticketTypeId, digest }, operationId));
export const listSeriesPasses = (makerspaceId: number, seriesId: number) =>
  memberRequest<PassType[]>(passPath(makerspaceId, seriesId));
export const buySeriesPass = (makerspaceId: number, seriesId: number, passTypeId: number, operationId: string = crypto.randomUUID()) =>
  memberRequest<{ order: TicketOrder; checkout_url: string }>(passPath(makerspaceId, seriesId), post({ pass_type_id: passTypeId }, operationId));

export { safeExternalUrl as safeCheckoutUrl } from "../../../lib/urlSafety";
