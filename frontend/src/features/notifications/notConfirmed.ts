import { t } from "@lingui/core/macro";

/** The mail server gave no answer, so the message may have arrived: never "Failed", and a repeat asks first (decision 2257). */
export const mayHaveArrived = (row: { status: string; error: string }) =>
  row.status === "failed" && row.error === "email_not_confirmed";

/** Its worker stopped before the send: the server accepts a repeat after 20 minutes. A delayed message waits on purpose. */
export const waitsTooLong = (row: { status: string; error: string; created_at: string }) =>
  row.status === "pending" && !row.error.startsWith("deferred:") && Date.now() - Date.parse(row.created_at) > 20 * 60_000;

/** The stored reason in words where we have them; other reasons show as the server wrote them. */
export const deliveryReason = (error: string) => error === "delivery_not_sent_in_time"
  ? t({ id: "delivery.not_sent_in_time", message: "This message was not sent in time. Send it again if it is still needed." }) : error;

export const notConfirmedLabel = () => t({ id: "delivery.not_confirmed", message: "Not confirmed" });
export const notConfirmedText = () => t({ id: "delivery.not_confirmed.text",
  message: "The message may have arrived. Ask the person before you send it again." });
