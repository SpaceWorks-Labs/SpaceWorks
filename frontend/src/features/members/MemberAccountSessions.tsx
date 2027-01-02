import { formatDateTime } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { ConfirmDialog, ErrorBlock, EmptyState, ListRow, Pagination, StatusPill, RelativeTime } from "../../components/ui";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { isRetryable } from "../../lib/api/errors";
import { clearAccessToken } from "../../lib/api";
import { accountKey, ownSessions, revokeSession, type AccountSession } from "./memberAccountApi";
import { LogoLoader } from "../../components/LogoLoader";
import { useStepBackPage } from "../../lib/useStepBackPage";

export function MemberAccountSessions({ makerspaceId, onSignedOut }: { makerspaceId: number; onSignedOut: () => void }) {
  const [page, setPage] = useState(1);
  const [selectedSession, setSelectedSession] = useState<AccountSession | null>(null);
  const client = useQueryClient();
  const rows = useQuery({ queryKey: [...accountKey(makerspaceId), "sessions", page], queryFn: () => ownSessions(makerspaceId, page), retry: false });
  useStepBackPage(rows, page, setPage);
  const revoking = useRef(false);
  const revoke = useMutation({ mutationFn: (session: AccountSession) => revokeSession(makerspaceId, session.id), onSuccess: (_, session) => {
    if (session.current) { clearAccessToken(); onSignedOut(); void client.cancelQueries({ queryKey: ["member"] }).then(() => client.removeQueries({ queryKey: ["member"] })); }
    else return client.invalidateQueries({ queryKey: [...accountKey(makerspaceId), "sessions"] });
  }, onSettled: () => { revoking.current = false; } });
  const close = () => { revoke.reset(); setSelectedSession(null); };
  const refused = revoke.error && !isRetryable(revoke.error);
  // A sub-part of the account page's Security settings section, so its heading sits one level below it.
  return <section aria-labelledby="account-sessions-heading" className="grid min-w-0 gap-3"><h3 id="account-sessions-heading" className="title-section">{t`Sessions and devices`}</h3>
    {rows.isLoading ? <LogoLoader label={t`Loading sessions…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock error={rows.error} onRetry={() => void rows.refetch()} />
    {rows.data?.results.length === 0 ? <EmptyState message={t`No other devices are signed in.`} /> : null}
    <div className="grid gap-3">{rows.data?.results.map(session => <ListRow key={session.id} title={session.kind === "device" ? t`Native device` : t`Browser session`}
      identity={{ kind: "icon", icon: "User", tone: "info" }} meta={<>{t`Started ${ph({ createdAt: formatDateTime(session.created_at) })}`}{session.last_used_at ? <span className="block"><Trans>Last used <RelativeTime date={session.last_used_at} inline /></Trans></span> : null}{session.id.startsWith("web-legacy:") ? <span className="block">{t`This older session loses refresh access immediately; its current access token lasts until its original expiry.`}</span> : null}</>}
      right={<div className="flex flex-wrap items-center gap-3">{session.current ? <StatusPill label={t`This device`} tone="info" /> : null}<button type="button" className="desk-button" disabled={revoke.isPending} onClick={() => setSelectedSession(session)}>{session.current ? t`Revoke this session…` : session.kind === "device" ? t`Revoke device` : t`Revoke session`}</button></div>} />)}</div>
    <Pagination page={page} hasNext={Boolean(rows.data?.next)} onChange={setPage} />
    <ConfirmDialog open={selectedSession !== null} tone="danger" error={revoke.error}
      title={selectedSession?.current ? t`Sign out of this device?` : t`Revoke this session?`}
      message={selectedSession?.current ? t`This revokes the session you are using now, and you will need to sign in again here.`
        : t`This removes the session. You will need to sign in again on that device.`}
      confirmLabel={refused ? t`Close` : revoke.error ? t`Retry` : selectedSession?.current ? t`Sign out here` : t`Revoke session`}
      pending={revoke.isPending} onCancel={close} onConfirm={() => {
        if (refused) close();
        else if (selectedSession && !revoking.current) {
          revoking.current = true;
          revoke.mutate(selectedSession, { onSuccess: () => setSelectedSession(null) });
        }
      }} />
  </section>;
}
