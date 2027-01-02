import { t } from "@lingui/core/macro";
import { deliveryReason } from "./deliveryReasons";

const HANDED_OVER = "email_delivery_unexpected_after_handover";

/** The message may have arrived: never "Failed". The mail server gave no answer, or it had the mail already. */
export const mayHaveArrived = (row: { status: string; error: string }) => row.status === "failed"
  && (row.error === "email_not_confirmed" || row.error === HANDED_OVER);

export const notConfirmedLabel = () => t({ id: "delivery.not_confirmed", message: "Not confirmed" });
export const notConfirmedText = (error = "") => error === HANDED_OVER ? deliveryReason(error)
  : t({ id: "delivery.not_confirmed.text", message: "The message may have arrived. Ask the person before you send it again." });
