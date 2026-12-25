import { ph, t } from "@lingui/core/macro";

import { memberRequest } from "../../lib/api";
import type { CustomFormSchema } from "../forms/customFormTypes";
import type { PhotoPresign } from "./membershipAdmissionApi";
import { uploadToStorage } from "../../lib/storageUpload";
import { photoConsentRecord } from "./memberCard/photoConsentVersion";

// Mirrors `apps/makerspaces/views_renewal_self_service.py`.
export type PaymentMode = "free" | "online_or_hand" | "hand_only";
export type RenewalStatus = {
  term_id: number;
  plan_name: string;
  ends_at: string;
  target_plan_name: string;
  waiting_for: "staff_approval" | "you" | null;
  /** The plan asks for details but no application is on file: only staff can renew this membership. */
  ask_staff?: boolean;
  asks_answers: boolean;
  asks_photo: boolean;
  /** Join package (decision 10): a required question on the join form has no answer yet. */
  details_incomplete?: boolean;
  application_schema: CustomFormSchema;
  payment_mode: PaymentMode;
  payment_instructions: string;
  renewal_payment_id: number | null;
};
export type RenewalPhoto = { object_key: string; content_type: string; consent: true; consent_version?: string; consent_locale?: string };
export type RenewalConfirm = { answers?: unknown; photo?: RenewalPhoto };

// The space id is part of every key so one makerspace's renewal never serves another's.
export const renewalKey = (makerspaceId: number) => ["member", "account", makerspaceId, "renewal"] as const;
const base = (id: number) => `/member/makerspaces/${id}/account/renewal`;

export const ownRenewal = (id: number) => memberRequest<RenewalStatus | null>(base(id));
export const confirmRenewal = (id: number, body: RenewalConfirm) =>
  memberRequest<RenewalStatus | null>(base(id), { method: "POST", body: JSON.stringify(body) });

/** Put the renewal photo in the bucket's staging area; the key then travels with `confirmRenewal`. */
export async function uploadRenewalPhoto(id: number, file: File): Promise<RenewalPhoto> {
  const presigned = await memberRequest<PhotoPresign>(`${base(id)}/photo`, {
    method: "POST", body: JSON.stringify({ content_type: file.type, size: file.size }),
  });
  const response = presigned.method === "PUT"
    ? await uploadToStorage(presigned.url, { method: "PUT", body: file, headers: presigned.headers })
    : await uploadToStorage(presigned.url, { method: "POST", body: (() => {
      const form = new FormData();
      Object.entries(presigned.fields ?? {}).forEach(([key, value]) => form.append(key, value));
      form.append("file", file);
      return form;
    })() });
  if (!response.ok) throw new Error(t`The photo did not upload (storage answered ${ph({ status: response.status })}). Try again.`);
  // Decision 2099: the panel shows the versioned `renewal` consent text; the record says which, and in what language.
  return { object_key: presigned.object_key, content_type: presigned.content_type, consent: true, ...photoConsentRecord() };
}
