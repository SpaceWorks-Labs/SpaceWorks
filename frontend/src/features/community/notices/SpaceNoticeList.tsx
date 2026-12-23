import { ph, t } from "@lingui/core/macro";
import { Pin } from "lucide-react";

import { formatDate } from "../../../lib/format";
import type { SpaceNotice } from "./api";
import { NoticeImage } from "./NoticeImage";

/**
 * One list of space notices for the member area and the public page. Every row says it is a space notice, so it can
 * never be mistaken for the member's own dashboard notices; `onDismiss` appears only where a reader can dismiss.
 */
export function SpaceNoticeList({ notices, onDismiss, dismissing = false, label, imageKey, loadImage }: {
  notices: readonly SpaceNotice[]; onDismiss?: (notice: SpaceNotice) => void; dismissing?: boolean; label: string;
  /** Scopes the cached picture to the reader (space id or slug) and fetches it through the notice's own visibility. */
  imageKey: string; loadImage: (notice: SpaceNotice) => Promise<Blob>;
}) {
  return <ul className="grid gap-3" aria-label={label}>
    {notices.map((notice) => <li key={notice.id} className="grid gap-2 rounded-2xl border border-line bg-panel p-4">
      <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-muted">
        <span>{t`Space notice`}</span>
        {notice.pinned ? <span className="inline-flex items-center gap-1 text-brand-ink"><Pin aria-hidden="true" size={14} />{t`Pinned`}</span> : null}
        <span className="font-normal">{formatDate(notice.starts_at)}{notice.ends_at ? ` – ${formatDate(notice.ends_at)}` : ""}</span>
      </div>
      <h3 className="title-section break-words">{notice.title}</h3>
      {notice.has_image ? <NoticeImage queryKey={["notice-image", imageKey, notice.id]} alt={notice.image_alt} load={() => loadImage(notice)} /> : null}
      {notice.body ? <p className="whitespace-pre-line break-words text-sm text-ink">{notice.body}</p> : null}
      <div className="flex flex-wrap items-center gap-3">
        {notice.link_url ? <a className="inline-flex min-h-11 items-center text-sm font-semibold text-brand-ink underline" href={notice.link_url}
          target="_blank" rel="noopener noreferrer">{notice.link_label || notice.link_url}</a> : null}
        {onDismiss ? <button type="button" className="desk-button-ghost min-h-11" disabled={dismissing}
          aria-label={t`Dismiss notice: ${ph({ title: notice.title })}`} onClick={() => onDismiss(notice)}>{t`Dismiss`}</button> : null}
      </div>
    </li>)}
  </ul>;
}
