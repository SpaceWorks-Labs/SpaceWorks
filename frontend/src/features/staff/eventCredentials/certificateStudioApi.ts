// Server calls the certificate studio adds on top of the shared card engine: who the draft can be previewed as (the issue
// plan's recipients), the printed merge values for one of them, the print-ready export of the draft, and version history.
import { useQuery } from "@tanstack/react-query";

import type { CardDocument } from "../../../components/card-designer/cardTypes";
import { staffRequest, staffRequestBlob } from "../../../lib/api";
import { sessionScope } from "../eventProgramme/sessionScope";
import type { CertificateDesign } from "./api";
import { compileCertificateV2 } from "./certificateLayout";
import type { IssuePlan, PlannedRow } from "./issueApi";
import { upgradeDocument } from "./layout";

const base = (eventId: number) => `/admin/events/${eventId}/certificates/`;
export const plannedSubject = (row: PlannedRow) => ({ subject_kind: row.subject_kind, subject_id: row.subject_id, kind: row.kind,
  award_id: row.award_id, result_revision_id: row.result_revision_id });

/** Every recipient the issue plan would give a certificate to (all four groups); read-only, writes nothing. */
export function useRecipients(eventId: number, enabled: boolean) {
  return useQuery({ queryKey: ["events", "credentials", eventId, "certificate-recipients", ...sessionScope()], enabled, staleTime: 60_000,
    queryFn: () => staffRequest<IssuePlan>(`${base(eventId)}issue-plan/`, { method: "POST",
      body: JSON.stringify({ groups: ["attendance", "participants", "awards", "roles"] }) }) });
}

/** The tag values one recipient's certificate prints (names are masked server-side for a superadmin without a PII window). */
export function useRecipientValues(eventId: number, row: PlannedRow | null) {
  return useQuery({ queryKey: ["events", "credentials", eventId, "certificate-recipient-values", row && plannedSubject(row), ...sessionScope()],
    enabled: row !== null, staleTime: 60_000,
    queryFn: () => staffRequest<{ values: Record<string, string> }>(`${base(eventId)}issue-plan/values/`, { method: "POST",
      body: JSON.stringify(plannedSubject(row as PlannedRow)) }) });
}

export type ExportOptions = { format: "pdf" | "png"; bleedMm: number; cropMarks: boolean };

/** The draft as a print-ready PDF or PNG, drawn by the same engine as the issued certificate (proof-marked). */
export function exportDraft(eventId: number, input: { document: CardDocument; artworkId: number | null; kind: string; sampleName: string;
  recipient: PlannedRow | null }, options: ExportOptions) {
  return staffRequestBlob(`/admin/events/${eventId}/certificate-template/preview.pdf`, { method: "POST", body: JSON.stringify({
    parameters: { ...input.document, version: 3, kind: "certificate" }, artwork_id: input.artworkId, certificate_kind: input.kind,
    sample_name: input.sampleName, recipient: input.recipient ? plannedSubject(input.recipient) : null,
    format: options.format, bleed_mm: options.bleedMm, crop_marks: options.cropMarks }) });
}

export type RevisionRef = { id: number; created_at: string };

/** One earlier saved revision of this kind, as a Studio document (v2 revisions are compiled, never rewritten). */
export async function fetchRevision(eventId: number, kind: string, revision: number): Promise<CardDocument> {
  const query = new URLSearchParams({ revision: String(revision), ...(kind ? { kind } : {}) });
  return studioDocumentOf(await staffRequest<CertificateDesign>(`/admin/events/${eventId}/certificate-template/?${query}`));
}

/** A stored revision as a Studio document: v3 as is; v2 (and the old v1 name box) compiled, never rewritten until saved. */
export function studioDocumentOf(design: CertificateDesign): CardDocument {
  const parameters = design.parameters;
  if (parameters.version === 3) return parameters as CardDocument;
  return compileCertificateV2(upgradeDocument(parameters as Parameters<typeof upgradeDocument>[0]), design.artwork_id !== null);
}
