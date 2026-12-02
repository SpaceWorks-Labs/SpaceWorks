import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { LogoLoader } from "../../../components/LogoLoader";
import { EmptyState, PagePager, StatusPill } from "../../../components/ui";
import { RouteLink } from "../../../components/ui/RouteLink";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { formatDateTime } from "../../../lib/format";
import { guestErrorText } from "../../guestPasses/api";
import { noticeKeys, noticeStaffApi, type NoticeInput, type NoticeStatus, type StaffNotice } from "./api";
import { NoticeForm } from "./NoticeForm";
import { NoticeImageControls } from "./NoticeImageControls";

const statusLabel = (status: NoticeStatus) => ({ live: t`Live`, scheduled: t`Scheduled`, ended: t`Ended`, removed: t`Removed` })[status];
const tone = (status: NoticeStatus) => (status === "live" ? "success" : status === "scheduled" ? "warn" : "neutral") as "success" | "warn" | "neutral";

/** Members › Notice board (decision 980): post, edit and remove notices, and read the full history. */
export function NoticeDesk({ makerspaceId, publicHref }: { makerspaceId: number; /** The space's public page, where "Everyone" notices appear (omitted: no link). */ publicHref?: string }) {
  const client = useQueryClient();
  const [editing, setEditing] = useState<StaffNotice | null>(null);
  const [page, setPage] = useState(1);
  const list = useQuery({ queryKey: noticeKeys.staff(makerspaceId, page), queryFn: () => noticeStaffApi.list(makerspaceId, page) });
  const done = () => { setEditing(null); return client.invalidateQueries({ queryKey: noticeKeys.staff(makerspaceId) }); };
  const save = useMutation({
    mutationFn: (input: NoticeInput) => editing ? noticeStaffApi.edit(makerspaceId, editing.id, input) : noticeStaffApi.post(makerspaceId, input),
    onSuccess: done,
  });
  const refresh = () => client.invalidateQueries({ queryKey: noticeKeys.staff(makerspaceId) });
  const remove = useMutation({ mutationFn: (notice: StaffNotice) => noticeStaffApi.remove(makerspaceId, notice.id), onSuccess: done });
  const rows = list.data?.results ?? [];
  return <div className="grid gap-5">
    <NoticeForm key={editing?.id ?? "new"} editing={editing} busy={save.isPending} error={save.error ? guestErrorText(save.error) : null}
      onSubmit={(input) => save.mutate(input)} onCancel={() => { setEditing(null); save.reset(); }} />
    <section aria-label={t`Notice history`} className="grid gap-3">
      <h2 className="title-panel">{t`Notice history`}</h2>
      {publicHref ? <p className="text-sm text-muted">{t`Notices for everyone also show on `}<RouteLink href={publicHref} className="font-semibold text-accent-ink underline-offset-2 hover:underline">{t`your public page`}</RouteLink>.</p> : null}
      {list.isLoading ? <LogoLoader label={t`Loading notices…`} size={48} className="min-h-16 py-3" /> : null}
      <QueryErrors queries={[list]} />
      {list.isSuccess && !rows.length ? <EmptyState message={t`No notices yet.`} /> : null}
      <ul className="grid gap-3">
        {rows.map((notice) => <li key={notice.id} className="flex flex-wrap items-start gap-3 rounded-2xl border border-line bg-panel p-4">
          <div className="min-w-0 flex-1 basis-56">
            <p className="title-section break-words">{notice.title}</p>
            <p className="text-sm text-muted">
              {notice.audience === "public" ? t`Everyone` : t`Members`}
              {notice.pinned ? ` · ${t`Pinned`}` : ""} · {formatDateTime(notice.starts_at)}{notice.ends_at ? ` – ${formatDateTime(notice.ends_at)}` : ""}
            </p>
            <p className="text-xs text-muted">{t`Posted by ${notice.created_by_name || t`a former staff member`} · dismissed by ${notice.dismissed_count}`}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill tone={tone(notice.status)} label={statusLabel(notice.status)} />
            {notice.status !== "removed" ? <>
              <button type="button" className="desk-button min-h-11" onClick={() => setEditing(notice)}>{t`Edit`}</button>
              <button type="button" className="desk-button-ghost min-h-11" disabled={remove.isPending}
                aria-label={t`Remove notice: ${notice.title}`} onClick={() => remove.mutate(notice)}>{t`Remove`}</button>
            </> : null}
          </div>
          {notice.status !== "removed" ? <NoticeImageControls makerspaceId={makerspaceId} notice={notice} onChanged={() => { void refresh(); }} /> : null}
        </li>)}
      </ul>
      <PagePager page={page} setPage={setPage} count={list.data?.count} next={list.data?.next} disabled={list.isFetching} />
      {remove.error ? <p role="alert" className="text-sm text-danger">{guestErrorText(remove.error)}</p> : null}
    </section>
  </div>;
}
