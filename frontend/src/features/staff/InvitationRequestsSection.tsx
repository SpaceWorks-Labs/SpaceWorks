import { ph, plural, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, EmptyState, ListRow, Pagination, RelativeTime, StatusPill } from "../../components/ui";
import {
  declineInvitationRequest,
  inviteFromRequest,
  listInvitationRequests,
  membershipPlanKeys,
  planErrorText,
  type InvitationRequest,
} from "./membershipPlansApi";
import { Panel } from "./panels/shared";
import { isUnitLimited } from "../../lib/api/errors";
import { LogoLoader } from "../../components/LogoLoader";
import { useStepBackPage } from "../../lib/useStepBackPage";

type Role = { id: number; name: string; slug: string };
const statusLabels = (): Record<InvitationRequest["status"], string> => ({
  pending: t`Pending`, invited: t`Invited`, declined: t`Declined`,
});

const STATUS_ORDER: Record<InvitationRequest["status"], number> = { pending: 0, invited: 1, declined: 2 };

/** Pending first, then newest first inside each status -- staff work the open queue. */
export function sortInvitationRequests(rows: InvitationRequest[]) {
  return [...rows].sort((a, b) =>
    STATUS_ORDER[a.status] - STATUS_ORDER[b.status] || b.created_at.localeCompare(a.created_at));
}

export function InvitationRequestsSection({ makerspaceId, roles }: { makerspaceId: number; roles: Role[] }) {
  const client = useQueryClient();
  const reasonId = useId();
  const [page, setPage] = useState(1);
  const requests = useQuery({
    queryKey: [...membershipPlanKeys.invitationRequests(makerspaceId), page],
    queryFn: () => listInvitationRequests(makerspaceId, page),
  });
  useStepBackPage(requests, page, setPage);
  const roleId = roles.find(role => role.slug === "member")?.id;
  const [declining, setDeclining] = useState<InvitationRequest | null>(null);
  const refresh = () => {
    client.invalidateQueries({ queryKey: membershipPlanKeys.invitationRequests(makerspaceId) });
    // "Invite" creates an ordinary membership invitation, which the requests panel lists.
    client.invalidateQueries({ queryKey: ["members", makerspaceId] });
  };
  const invite = useMutation({
    mutationFn: ({ id, roleId }: { id: number; roleId: number }) => inviteFromRequest(id, roleId),
    onSuccess: refresh,
  });
  const decline = useMutation({ mutationFn: (id: number) => declineInvitationRequest(id), onSuccess: refresh });
  const error = invite.error;
  const rows = sortInvitationRequests(requests.data?.results ?? []);
  // Join requests with no unit belong to the whole space: nothing to show a limited role, not a failure.
  if (isUnitLimited(requests.error)) return null;
  const count = requests.data?.count ?? 0;
  const pendingCount = requests.data?.pending_count ?? 0;

  return (
    <Panel title={t`Invitation requests`}>
      <p className="mb-3 text-sm text-muted">
        {t`People who asked to be invited from the public page.`}
        {pendingCount > 0 ? <> {plural(pendingCount, { one: "# pending request.", other: "# pending requests." })}</> : null}
      </p>
      {requests.isLoading ? <LogoLoader label={t`Loading invitation requests…`} size={48} className="min-h-16 py-3" /> : null}
      {requests.isError ? <p className="text-sm text-danger" role="alert">{planErrorText(requests.error, t`Could not load invitation requests.`)}</p> : null}
      {requests.data && count === 0 ? <EmptyState message={t`No invitation requests yet. New requests appear here.`} /> : null}
      {!roleId && pendingCount > 0 ? <p id={reasonId} className="mb-2 text-sm text-muted">{t`No role to invite with is available yet, so Invite is off.`}</p> : null}
      {rows.map((row) => {
        return (
          <ListRow key={row.id} title={row.name || row.email} identity={{ kind: "avatar", name: row.name || row.email, seed: row.email }}
            meta={<>
                <span className="[overflow-wrap:anywhere]">{row.email}</span>{row.phone ? ` · ${row.phone}` : ""} · <RelativeTime date={row.created_at} />
              {row.message ? <span className="mt-1 block whitespace-pre-wrap">{row.message}</span> : null}
            </>}
            right={<div className="flex flex-wrap items-center gap-2">
              <StatusPill tone={row.status === "pending" ? "warn" : row.status === "invited" ? "success" : "neutral"} label={statusLabels()[row.status]} />
              {row.status === "pending" ? (
                <>
                  <button
                    className="desk-button-primary"
                    type="button"
                    aria-label={t`Invite ${ph({ name: row.name || row.email })}`}
                    aria-describedby={!roleId ? reasonId : undefined}
                    disabled={!roleId || invite.isPending || decline.isPending}
                    onClick={() => roleId && invite.mutate({ id: row.id, roleId })}
                  >
                    {t`Invite`}</button>
                  <button className="desk-button" type="button" disabled={decline.isPending} aria-label={t`Decline ${ph({ name: row.name || row.email })}`} onClick={() => { decline.reset(); setDeclining(row); }}>
                    {t`Decline`}</button>
                </>
              ) : null}
            </div>} />
        );
      })}
      <Pagination page={page} pageSize={24} count={count} totalPages={Math.ceil(count / 24)} onChange={setPage} />
      {declining ? <ConfirmDialog open tone="danger" safePrimary
        title={t`Decline the request from ${ph({ decliningName: declining.name || declining.email })}?`}
        message={t`The invitation request will be closed permanently.`} confirmLabel={t`Decline request`}
        pending={decline.isPending} error={decline.error} onCancel={() => setDeclining(null)}
        onConfirm={() => decline.mutate(declining.id, { onSuccess: () => setDeclining(null) })} /> : null}
      {error ? <p className="mt-2 text-sm text-danger" role="alert">{planErrorText(error, t`Could not update the request.`)}</p> : null}
    </Panel>
  );
}
