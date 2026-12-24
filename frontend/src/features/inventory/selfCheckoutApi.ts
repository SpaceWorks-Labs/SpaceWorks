import { ph, t } from "@lingui/core/macro";
import { tenantPublicRequest } from "../../lib/api";
import type { KitCount } from "./KitChecklist";
import { uploadToStorage } from "../../lib/storageUpload";

export type PublicToolLoanResult = {
  public_token: string;
  status: string;
  items: { product_name: string; quantity: number }[];
  /** persona-fx-lending F8: due back, shown in the space's own time zone. */
  due_at?: string | null;
  time_zone?: string;
};

export type PublicEvidenceUploadResponse = {
  evidence_id: number;
  upload_url: string;
  fields: Record<string, string>;
  object_key: string;
  method?: string;
  headers?: Record<string, string>;
  // Account-less upload only (#91): send it back with the checkout or return.
  evidence_grant?: string;
};

/** Present only where the makerspace has no member accounts (#91). */
export type ContactHandover = {
  contact_name?: string;
  contact_phone?: string;
  contact_email?: string;
  email_code?: string;
  evidence_grant?: string;
};

export function requestPublicEvidenceUpload(
  slug: string,
  body: {
    evidence_type: "issue" | "return";
    content_type: string;
    size?: number; size_bytes?: number;
    contact_email?: string;
    email_code?: string;
  },
) {
  return tenantPublicRequest<PublicEvidenceUploadResponse>(
    slug,
    `/public/${encodeURIComponent(slug)}/tools/evidence-url`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}

/** persona-fx-lending F13: a stalled photo upload gives up after a minute instead of spinning forever. */
const UPLOAD_TIMEOUT_MS = 60_000;

export async function uploadPublicEvidenceFile(
  presigned: PublicEvidenceUploadResponse,
  file: File,
) {
  if (presigned.method === "PUT") {
    const upload = await uploadToStorage(presigned.upload_url, {
      method: "PUT",
      body: file,
      headers: presigned.headers,
      signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS),
    });
    if (!upload.ok) throw new Error(t`Storage upload failed (${ph({ uploadStatus: upload.status })})`);
    return;
  }

  const formData = new FormData();
  Object.entries(presigned.fields).forEach(([key, value]) => formData.append(key, value));
  formData.append("file", file);
  const upload = await uploadToStorage(presigned.upload_url, { method: "POST", body: formData, signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS) });
  if (!upload.ok) throw new Error(t`Storage upload failed (${ph({ uploadStatus: upload.status })})`);
}

export function checkoutTool(
  slug: string,
  body: {
    payload: string;
    evidence_id: number;
    remark?: string;
    kit_checklist?: KitCount[];
  } & ContactHandover,
) {
  return tenantPublicRequest<PublicToolLoanResult>(
    slug,
    `/public/${encodeURIComponent(slug)}/tools/checkout`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}

export function returnTool(
  slug: string,
  body: {
    payload: string;
    evidence_id: number;
    remark: string;
    report_problem?: boolean;
    problem_note?: string;
    kit_checklist?: KitCount[];
  } & ContactHandover,
) {
  return tenantPublicRequest<PublicToolLoanResult>(
    slug,
    `/public/${encodeURIComponent(slug)}/tools/return`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}
