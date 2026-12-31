import { LogoLoader } from "../../../components/LogoLoader";
import { formatCalendarDate } from "../../../lib/format";
import { t } from "@lingui/core/macro";
import { refusalText } from "../../inventory/publicErrorState";
import { useState } from "react";
import { Award, BadgeCheck, Download, FileText, Image as ImageIcon, Share2 } from "lucide-react";
import { EmptyState, ErrorBlock, StatusPill } from "../../../components/ui";
import { PagePager } from "../../../components/ui/PagePager";
import { HOLDER_PAGE_SIZE, linkedInUrl, useCertificateImage, useCertificatePdf, useHolderName, useMyCertificates, type HolderCertificate } from "./certificateApi";
import { isRetryable, isSurfaceOff, StructuredApiError } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";

const STATUS: Record<HolderCertificate["status"], { label: string; tone: "success" | "info" | "danger" | "neutral" }> = {
  active: { label: t`Ready`, tone: "success" }, pending: { label: t`Being prepared`, tone: "info" },
  rendering: { label: t`Being prepared`, tone: "info" }, failed: { label: t`Needs a retry`, tone: "neutral" }, revoked: { label: t`Withdrawn`, tone: "danger" },
};

function CertificateCard({ row, makerspaceId }: { row: HolderCertificate; makerspaceId: number }) {
  const pdf = useCertificatePdf(makerspaceId);
  const image = useCertificateImage(makerspaceId);
  const name = useHolderName(makerspaceId);
  const ready = row.status === "active";
  return <li className="grid gap-3 rounded-control border border-line bg-surface p-4">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0">
        <p className="inline-flex items-center gap-2 font-semibold text-ink"><Award size={18} aria-hidden="true" />{row.kind_title}</p>
        {row.award ? <p className="text-sm font-semibold text-ink">{row.award}</p> : null}
        <p className="text-sm text-muted">{row.event_title} · {formatCalendarDate(row.event_date)} · {row.issuer_name}</p>
      </div>
      <StatusPill label={STATUS[row.status].label} tone={STATUS[row.status].tone} />
    </div>
    {row.status !== "revoked" ? <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button" disabled={pdf.isPending} onClick={() => pdf.mutate(row.id)}>
        <FileText size={16} aria-hidden="true" />{ready ? t`Download PDF` : row.status === "failed" ? t`Retry preparing` : t`Prepare PDF`}</button>
      {ready ? <button type="button" className="desk-button" disabled={image.isPending} onClick={() => image.mutate({ row, kind: "png" })}>
        <ImageIcon size={16} aria-hidden="true" />{t`Download image (PNG)`}</button> : null}
      {ready ? <button type="button" className="desk-button" disabled={image.isPending} onClick={() => image.mutate({ row, kind: "share-image" })}>
        <Download size={16} aria-hidden="true" />{t`Share image`}</button> : null}
      {ready && row.verifiable ? <a className="desk-button" href={linkedInUrl(row)} target="_blank" rel="noopener noreferrer">
        <Share2 size={16} aria-hidden="true" />{t`Add to LinkedIn profile`}<span className="sr-only"> {t` (opens LinkedIn in a new tab)`}</span></a> : null}
      {row.verifiable && row.verify_url ? <a className="desk-button-ghost" href={row.verify_url} target="_blank" rel="noopener noreferrer">
        <BadgeCheck size={16} aria-hidden="true" />{t`Verification page`}</a> : null}
    </div> : <p className="text-sm text-danger">{t`The organisers withdrew this certificate. Contact them if this looks wrong.`}</p>}
    {row.verifiable ? <label className="flex min-h-11 items-start gap-3 text-sm">
      <input type="checkbox" className="mt-1 h-5 w-5" checked={row.holder_name_public} disabled={name.isPending}
        onChange={(event) => name.mutate({ id: row.id, show: event.target.checked })} />
      <span>{t`Show my name on the public verification page and share image. Off by default; anyone with the link or QR code can see it while on.`}</span></label>
      : ready ? <p className="text-xs text-muted">{t`Public verification is off for this certificate, so it cannot be shared or added to LinkedIn.`}</p> : null}
    <ErrorBlock error={pdf.error} onRetry={() => pdf.mutate(row.id)} />
    <ErrorBlock error={image.error} onRetry={() => { if (image.variables) image.mutate(image.variables); }} />
    <ErrorBlock error={name.error} onRetry={() => { if (name.variables) name.mutate(name.variables); }} />
  </li>;
}

/** Every certificate the member holds from this space, with downloads, sharing and name visibility. */
export function MyCertificates({ makerspaceId }: { makerspaceId: number }) {
  const [page, setPage] = useState(1);
  const query = useMyCertificates(makerspaceId, page);
  useStepBackPage(query, page, setPage);
  if (query.isLoading) return <LogoLoader label={t`Loading your certificates…`} />;
  // A 404 means nothing to do with this space so far (a newcomer on the event history page), not a failure.
  const nothingYet = query.error instanceof StructuredApiError && query.error.status === 404 && !isSurfaceOff(query.error);
  if (query.isError && !nothingYet) return <p role="alert" className="text-sm text-danger">{isRetryable(query.error) ? t`Your certificates could not be loaded. ` : refusalText(query.error)}{isRetryable(query.error) ? <button type="button" className="desk-button-ghost" onClick={() => { void query.refetch(); }}>{t`Try again`}</button> : null}</p>;
  if (nothingYet || !query.data?.results.length) return <EmptyState message={t`No certificates yet. They appear here once organisers issue them.`} />;
  return <div className="grid gap-3">
    <ul className="grid gap-3" aria-label={t`My certificates`}>{query.data.results.map((row) => <CertificateCard key={row.id} row={row} makerspaceId={makerspaceId} />)}</ul>
    <PagePager page={page} setPage={setPage} count={query.data.count} pageSize={HOLDER_PAGE_SIZE} />
  </div>;
}
