import { t } from "@lingui/core/macro";

/** The mail server gave no answer, so the message may have arrived: never "Failed", and a repeat asks first (decision 2257). */
export const mayHaveArrived = (row: { status: string; error: string }) =>
  row.status === "failed" && row.error === "email_not_confirmed";

export const notConfirmedLabel = () => t({ id: "delivery.not_confirmed", message: "Not confirmed" });
export const notConfirmedText = () => t({ id: "delivery.not_confirmed.text",
  message: "The message may have arrived. Ask the person before you send it again." });
