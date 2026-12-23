// Version history, "Preview as" holders, exact previews and the calibration sheet for one
// design.
import { useQuery } from "@tanstack/react-query";

import type { CardDesignRevision, CardDesignRevisionDetail, CardDesignRevisionPage, CardHolderSample,
  CardHolderValues as WireHolderValues } from "../../generated/api";
import { usePaginatedQuery } from "../../lib/usePaginatedQuery";
import { staffRequest, staffRequestBlob } from "../../lib/api";
import type { CardDesign, CardDocument } from "./cardTypes";
import { usePagedList } from "./pagedList";

const base = (id: number) => `/admin/card-designs/${id}`;

export type ReviewState = "pending" | "approved" | "rejected" | "withdrawn" | "";
export type CardRevision = Omit<CardDesignRevision, "review"> & { review: ReviewState };
export type CardRevisionDetail = Omit<CardDesignRevisionDetail, "document" | "review"> & { document: CardDocument; review: ReviewState };
export type RevisionPage = Omit<CardDesignRevisionPage, "results"> & { results: CardRevision[] };
export type CardHolder = Omit<CardHolderSample, "cutout"> & { pii_masked?: boolean;
  cutout?: { available: boolean; use_cutout: boolean } };
/** One holder with every printable tag value (never the opt-in blood group or emergency contact), for the live canvas. */
export type CardHolderValues = CardHolder & Pick<WireHolderValues, "values">;
export type CalibrationPaper = "a4" | "letter" | "card";

export const REVISIONS_PAGE_SIZE = 24;
export const revisionsKey = (id: number) => ["card-design-revisions", id] as const;

export function useRevisions(id: number, page: number) {
  return usePaginatedQuery<CardRevision>({ key: [...revisionsKey(id)], path: `${base(id)}/revisions`,
    page, pageSize: REVISIONS_PAGE_SIZE });
}

export function useRevision(id: number, revision: number | null) {
  return useQuery({ queryKey: [...revisionsKey(id), "detail", revision], enabled: revision !== null,
    queryFn: () => staffRequest<CardRevisionDetail>(`${base(id)}/revisions/${revision}`) });
}

/** Restore `revision` as a new draft. `current` is the design's revision now (compare-and-swap; 409 if it moved). */
export function restoreRevision(id: number, revision: number, current: number) {
  return staffRequest<CardDesign>(`${base(id)}/revisions/${revision}/restore`, {
    method: "POST", body: JSON.stringify({ revision: current }),
  });
}

/** The holders page's extra flag (until the OpenAPI client is regenerated with CardHolderSamplePage): more member cards
 *  match than the picker walks, so the person should search to narrow. */
export type HolderPageExtra = { truncated?: boolean };

/** People with a live card this design prints, a page at a time; `term` (name or card number) is matched by the server
 *  inside the design's own authority, so anyone is reachable, not only the newest. */
export function useHolders(id: number, enabled = true, term = "") {
  const q = term.trim();
  return usePagedList<CardHolder, HolderPageExtra>(["card-design-holders", id, q],
    `${base(id)}/holders${q ? `?q=${encodeURIComponent(q)}` : ""}`, { enabled, staleTime: 60_000, keepPrevious: true });
}

/** The previewed holder's printable values, so the live canvas fills every field (not only name and number). Scoped by the server to
 *  people with a live card this design prints; the sensitive opt-in tags are never in the answer. The key carries the design id. */
export function useHolderValues(id: number, holderId: number | null) {
  return useQuery({ queryKey: ["card-design-holder-values", id, holderId], enabled: holderId !== null, staleTime: 60_000, retry: false,
    queryFn: () => staffRequest<CardHolderValues>(`${base(id)}/holders/${holderId}`) });
}

const CUTOUT_ROUTE: Record<string, string> = { member_card: "member-cards", staff_card: "staff-cards", event_card: "event-id-cards" };

/** The previewed holder's ready cut-out as a short-lived private link, from the existing photo-cutout status route
 *  (same staff authority as the card; null while none is ready). Fetched whatever the holder chose: a `cutout`
 *  layer prints it regardless, an `auto` layer only when they chose it (photoVariant.pickPhoto decides). */
export function useHolderCutout(holder: CardHolder | null) {
  const route = holder ? CUTOUT_ROUTE[holder.kind] : undefined;
  const wanted = Boolean(holder && route && holder.cutout?.available);
  return useQuery({ queryKey: ["card-holder-cutout", holder?.kind, holder?.id], enabled: wanted, staleTime: 60_000, retry: false,
    queryFn: async () => (await staffRequest<{ image_url: string }>(`/admin/${route}/${holder!.id}/photo-cutout`)).image_url || null });
}

/** A server render of the unsaved document. `bleedMm`/`cropMarks` give the print-ready proof (mirror bleed, crop
 *  marks, PDF trim/bleed boxes); `dpi` is the PNG resolution (150 or 300). */
export function exactPreview(id: number, document: CardDocument, side: "front" | "back",
  options: { format: "png" | "pdf"; longNames: boolean; holderId?: number | null; bleedMm?: number; cropMarks?: boolean; dpi?: 150 | 300 }) {
  return staffRequestBlob(`${base(id)}/preview`, {
    method: "POST", body: JSON.stringify({ document, side, format: options.format, long_names: options.longNames,
      ...(options.holderId ? { holder_id: options.holderId } : {}),
      ...(options.bleedMm ? { bleed_mm: options.bleedMm } : {}), ...(options.cropMarks ? { crop_marks: true } : {}),
      ...(options.dpi ? { dpi: options.dpi } : {}) }),
  });
}

export function calibrationSheet(id: number, paper: CalibrationPaper) {
  return staffRequestBlob(`${base(id)}/calibration?paper=${paper}`);
}

/** Hand a blob to the browser as a download. */
export function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = Object.assign(window.document.createElement("a"), { href: url, download: name });
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
