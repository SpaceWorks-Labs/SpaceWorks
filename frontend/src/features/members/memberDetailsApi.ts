import { memberRequest } from "../../lib/api";
import type { VersionedCustomFormSchema } from "../forms/customFormTypes";

// Mirrors `apps/member_answers/views.py` (join package, decision 10).
export type MemberDetailsStatus = {
  complete: boolean;
  /** The space holds incomplete members at the details task (`membership.details_gate_access`). */
  blocking: boolean;
  missing: { id: string; label: string; type: string }[];
  /** The form the member completes; staff-only questions are never in it. */
  application_schema: VersionedCustomFormSchema;
  /** Question id -> the answer already on file, used to pre-fill the form. */
  answers: Record<string, unknown>;
};

// The space id is part of the key so one makerspace's details never serve another's.
export const detailsKey = (makerspaceId: number) => ["member", makerspaceId, "details"] as const;
const url = (id: number) => `/member/makerspaces/${id}/details`;

/** Rejects (404) while the space has `membership.member_answers` off or the person is not an active member. */
export const ownDetails = (id: number) => memberRequest<MemberDetailsStatus>(url(id));
export const saveDetails = (id: number, answers: Record<string, unknown>) =>
  memberRequest<MemberDetailsStatus>(url(id), { method: "PUT", body: JSON.stringify({ answers }) });
