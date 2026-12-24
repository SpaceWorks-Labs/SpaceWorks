import { ph, plural, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { LogoLoader } from "../../../components/LogoLoader";
import { ConfirmDialog, EmptyState, ErrorText, Modal, PagePager, StatusPill } from "../../../components/ui";
import { RouteLink } from "../../../components/ui/RouteLink";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { isRetryable } from "../../../lib/api/errors";
import { formatDateTime } from "../../../lib/format";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { guestErrorText } from "../../guestPasses/api";
import { UnitLimitNote } from "../../staff/units/unitLimit";
import { useMemberUnits } from "../../staff/units/unitsApi";
import { noticeKeys, noticeStaffApi, type NoticeInput, type NoticeStatus, type StaffNotice } from "./api";
import { NoticeForm } from "./NoticeForm";
import { NoticeImageControls } from "./NoticeImageControls";

const statusLabel = (status: NoticeStatus) => ({ live: t`Live`, scheduled: t`Scheduled`, ended: t`Ended`, removed: t`Removed` })[status];
const tone = (status: NoticeStatus) => (status === "live" ? "success" : status === "scheduled" ? "warn" : "neutral") as "success" | "warn" | "neutral";

/** One message per line, with the author named and the dismissal count pluralised (line-web-02-r2 F7, P1-F12). */
function postedText({ created_by_name, dismissed_count: dismissed }: StaffNotice) {
  const author = created_by_name || t`a former staff member`;
  return plural(dismissed, { one: `Posted by ${author} · dismissed by # person`, other: `Posted by ${author} · dismissed by # people` });
}

/** Members › Notice board (decision 980): post, edit and remove notices, and read the full history. */
export function NoticeDesk({ makerspaceId, publicHref }: { makerspaceId: number; /** The space's public page, where "Everyone" notices appear (omitted: no link). */ publicHref?: string }) {
  const client = useQueryClient();
  const [removing, setRemoving] = useState<StaffNotice | null>(null);
  const [editing, setEditing] = useState<StaffNotice | null>(null);
  const [page, setPage] = useState(1);
  const units = useMemberUnits(makerspaceId);
  const unitLimited = units.data?.scoped === true;
  const unitChoices = { units: units.data?.units ?? [], unitLimited };
  const [formVersion, setFormVersion] = useState(0);
  const list = useQuery({ queryKey: noticeKeys.staff(makerspaceId, page), queryFn: () => noticeStaffApi.list(makerspaceId, page) });
  const leaving = useStepBackPage(list, page, setPage);
  const refresh = () => Promise.all([
    client.invalidateQueries({ queryKey: noticeKeys.staff(makerspaceId).slice(0, 3) }),
    client.invalidateQueries({ queryKey: noticeKeys.member(makerspaceId) }),
    client.invalidateQueries({ queryKey: noticeKeys.public("").slice(0, 2) }),
  ]);
  const done = () => { setEditing(null); return refresh(); };
  const save = useMutation({
    mutationFn: (input: NoticeInput) => editing ? noticeStaffApi.edit(makerspaceId, editing.id, input) : noticeStaffApi.post(makerspaceId, input),
    onSuccess: () => { if (!editing) setFormVersion((value) => value + 1); return done(); },
  });
  const remove = useMutation({ mutationFn: (notice: StaffNotice) => noticeStaffApi.remove(makerspaceId, notice.id),
    onSuccess: () => { setRemoving(null); return done(); } });
  const form = { busy: save.isPending, error: isRetryable(save.error) ? null : save.error, onSubmit: (input: NoticeInput) => { if (!save.isPending) save.mutate(input); },
    onCancel: () => { if (!save.isPending) { setEditing(null); save.reset(); } } };
  const outage = save.error && save.variables && isRetryable(save.error) ? <ErrorText message={guestErrorText(save.error)} onRetry={() => save.mutate(save.variables!)} /> : null;
  const rows = list.isError ? [] : list.data?.results ?? [];
  return <div className="grid gap-5">
    {unitLimited ? <p role="note" className="text-sm text-muted">{t`Your role is limited to one unit, so your notices go to that unit's members only.`}</p> : null}
    {list.isSuccess ? <NoticeForm key={`new-${formVersion}`} editing={null} {...form} {...unitChoices} {...(editing ? { busy: false, error: null } : {})} /> : null}
    {list.isSuccess && !editing ? outage : null}
    {/* screens-07 F4: editing opens over the row, never in a form far above it. */}
    {editing ? <Modal open size="xl" title={t`Edit notice`} busy={save.isPending} onClose={form.onCancel}>
      <div className="grid gap-3"><NoticeForm key={editing.id} editing={editing} {...form} {...unitChoices} />{outage}</div></Modal> : null}
    <section aria-label={t`Notice history`} className="grid gap-3">
      <h2 className="title-panel">{t`Notice history`}</h2>
      {publicHref ? <p className="text-sm text-muted"><Trans>Notices for everyone also show on <RouteLink href={publicHref} className="font-semibold text-accent-ink underline-offset-2 hover:underline">your public page</RouteLink>.</Trans></p> : null}
      {list.isLoading ? <LogoLoader label={t`Loading notices…`} size={48} className="min-h-16 py-3" /> : null}
      {leaving ? null : <QueryErrors queries={[list]} />}
      {list.isSuccess && !rows.length ? <EmptyState message={t`No notices yet.`} /> : null}
      <ul className="grid gap-3">
        {rows.map((notice) => <li key={notice.id} className="flex flex-wrap items-start gap-3 rounded-2xl border border-line bg-panel p-4">
          <div className="min-w-0 flex-1 basis-56">
            <p className="title-section break-words">{notice.title}</p>
            <p className="text-sm text-muted">
              {notice.unit ? t`Members of ${ph({ unitName: notice.unit_name ?? "" })}` : notice.audience === "public" ? t`Everyone` : t`Members`}
              {notice.pinned ? ` · ${t`Pinned`}` : ""} · {formatDateTime(notice.starts_at)}{notice.ends_at ? ` – ${formatDateTime(notice.ends_at)}` : ""}
            </p>
            <p className="text-xs text-muted">{postedText(notice)}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill tone={tone(notice.status)} label={statusLabel(notice.status)} />
            {notice.status !== "removed" && notice.can_edit !== false ? <>
              <button type="button" className="desk-button min-h-11" disabled={save.isPending} onClick={() => { save.reset(); setEditing(notice); }}>{t`Edit`}</button>
              <button type="button" className="desk-button-ghost min-h-11" disabled={remove.isPending || save.isPending}
                aria-label={t`Remove notice: ${ph({ title: notice.title })}`} onClick={() => { remove.reset(); setRemoving(notice); }}>{t`Remove`}</button>
            </> : null}
          </div>
          {notice.status !== "removed" && notice.can_edit === false ? <div className="w-full"><UnitLimitNote /></div> : null}
          {notice.status !== "removed" && notice.can_edit !== false ? <NoticeImageControls makerspaceId={makerspaceId} notice={notice} onChanged={() => { void refresh(); }} /> : null}
        </li>)}
      </ul>
      <PagePager page={page} setPage={setPage} count={list.data?.count} next={list.data?.next} disabled={list.isFetching} />
      {removing && list.isSuccess ? <ConfirmDialog open tone="danger" title={removing.title} confirmLabel={remove.error && isRetryable(remove.error) ? t`Retry` : t`Remove`}
        message={t`The notice stops showing immediately and stays in history. You cannot restore it here.`}
        pending={remove.isPending} error={remove.error} onCancel={() => setRemoving(null)} onConfirm={() => remove.mutate(removing)} /> : null}
    </section>
  </div>;
}
