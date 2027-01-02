import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { Callout, CollapsibleSection, EmptyState, ErrorText, ListRow, Pagination, RelativeTime, StatusPill } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { ActionDialog } from "../platformSpaces/ActionDialog";
import { categoryLabel } from "../../notifications/channelCatalog";
import { notificationEventLabel } from "../../notifications/notificationEventLabels";
import { ChatTemplateForm } from "./ChatTemplateForm";
import { useChatTemplates, useDeleteChatTemplate, type ChatTemplate, type ChatTemplateSurface } from "./chatTemplatesApi";
import { PAGE_SIZE } from "./parityRequest";
import { SingleSpaceSelect, type PickedSpace } from "./SingleSpaceSelect";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";

type Scope = { spaceId: number; surface: ChatTemplateSurface };

function DeleteDialog({ spaceId, surface, row, onClose }: Scope & { row: ChatTemplate; onClose: () => void }) {
  const remove = useDeleteChatTemplate(spaceId, surface);
  return <ActionDialog title={t`Delete this template`} confirmLabel={t`Delete template`} tone="danger" pending={remove.isPending}
    error={remove.error} onCancel={onClose} message={t`${ph({ feature: categoryLabel(row.feature) })} · ${ph({ event: notificationEventLabel(row.event) })}: this event goes back to the built-in text.`}
    onSubmit={() => remove.mutate(row.id, { onSuccess: () => { toast(t`Template deleted.`); onClose(); } })} />;
}

/** "changed <when>" as one message, the relative time kept as its own element. */
function ChangedAt({ at }: { at: string }) {
  const when = <RelativeTime date={at} inline exact />;
  return <Trans>changed {when}</Trans>;
}

/** One space's templates: list, add, edit, delete. Shared by the superadmin console and a Space Manager's settings. */
export function ChatTemplateList({ space, surface = "platform" }: { space: PickedSpace; surface?: ChatTemplateSurface }) {
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<ChatTemplate | null>(null);
  const list = useChatTemplates(space.id, page, surface);
  useStepBackPage(list, page, setPage);
  const rows = list.data?.results ?? [];
  const choices = list.data?.choices ?? [];
  const name = space.name;
  return <div className="grid gap-3">
    <CollapsibleSection title={t`New template`} open={adding} onToggle={() => setAdding(!adding)}><ChatTemplateForm spaceId={space.id} surface={surface} choices={choices} /></CollapsibleSection>
    {list.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" />
      : list.isError ? <ErrorText resource={t`chat templates`} onRetry={isRetryable(list.error) ? () => { void list.refetch(); } : undefined} />
      : !rows.length ? <EmptyState message={t`${name} uses the built-in text for every event.`} />
      : <div className="grid gap-3">{rows.map(row => <div key={row.id} className="grid gap-2">
        <ListRow title={`${categoryLabel(row.feature)} · ${notificationEventLabel(row.event)}`}
          meta={<><ChangedAt at={row.updated_at} /> · {row.text_body.length > 120 ? `${row.text_body.slice(0, 120)}…` : row.text_body}</>}
          right={<div className="flex flex-wrap items-center gap-2">
            <StatusPill label={!row.is_active ? t`Not in use` : row.problem ? t`Built-in text is sent` : t`In use`} tone={!row.is_active ? "neutral" : row.problem ? "warn" : "success"} />
            <button type="button" className="desk-button" aria-label={t`Edit the ${ph({ event: notificationEventLabel(row.event) })} template`} aria-expanded={editing === row.id}
              onClick={() => setEditing(editing === row.id ? null : row.id)}>{t`Edit`}</button>
            <button type="button" className="desk-button-danger-outline" aria-label={t`Delete the ${ph({ event: notificationEventLabel(row.event) })} template`}
              onClick={() => setDeleting(row)}>{t`Delete…`}</button>
          </div>} />
        {row.problem ? <Callout size="inline" tone="warn" lead={t`This template cannot be used, so the built-in text is sent instead.`}
          body={t`${ph({ problem: row.problem })} Edit the message to fix it.`} /> : null}
        {editing === row.id ? <div className="rounded-xl border border-line bg-panel">
          <ChatTemplateForm spaceId={space.id} surface={surface} row={row} choices={choices} onDone={() => setEditing(null)} />
        </div> : null}
      </div>)}</div>}
    <Pagination page={page} totalPages={Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))} onChange={setPage}
      count={list.data?.count} pageSize={PAGE_SIZE} disabled={list.isFetching} />
    {deleting ? <DeleteDialog spaceId={space.id} surface={surface} row={deleting} onClose={() => setDeleting(null)} /> : null}
  </div>;
}

/** Per-space chat message templates, one body per event, used by every chat channel. */
export function ChatTemplatesSection() {
  const [space, setSpace] = useState<PickedSpace | null>(null);
  return <div className="grid gap-4">
    <p className="text-sm text-muted">
      {t`One message per event, shared by every chat channel (Telegram, Slack, Mattermost, Discord). Chat is a staff room, so never put member-facing details in it. Messages use Django template syntax.`}</p>
    <SingleSpaceSelect value={space} onChange={setSpace} />
    {space ? <ChatTemplateList key={space.id} space={space} /> : <EmptyState message={t`Choose a space to see its chat templates.`} />}
  </div>;
}
