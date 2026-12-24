import { formatCalendarDate, formatDate } from "../../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { EmptyState } from "../../../../components/ui/EmptyState";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ConfirmDialog, PagePager } from "../../../../components/ui";
import {
  certificationKeys, getCertificationGrants, getCertificationMembers,
  grantCertification, renewCertification, revokeCertification,
} from "../../certificationsApi";
import { LogoLoader } from "../../../../components/LogoLoader";
import { BoxArt } from "../../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../../lib/unsavedWork";
import { useStepBackPage } from "../../../../lib/useStepBackPage";

export function CertificationGrants({ typeId, active }: { typeId: number; active: boolean }) {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const [grantPage, setGrantPage] = useState(1);
  const [member, setMember] = useState("");
  const [notes, setNotes] = useState("");
  const [action, setAction] = useState<{ id: number; kind: "renew" | "revoke" } | null>(null);
  useUnsavedWork(Boolean(action) && notes !== "");
  const grants = useQuery({ queryKey: certificationKeys.grants(typeId, grantPage), queryFn: () => getCertificationGrants(typeId, grantPage) });
  useStepBackPage(grants, grantPage, setGrantPage);
  const members = useQuery({ queryKey: certificationKeys.members(typeId, page), queryFn: () => getCertificationMembers(typeId, page), enabled: active });
  useStepBackPage(members, page, setPage);
  const mutate = useMutation({
    mutationFn: (input: { id: number; kind: "renew" | "revoke" } | null) => input
      ? (input.kind === "renew" ? renewCertification(input.id, notes) : revokeCertification(input.id, notes))
      : grantCertification(typeId, Number(member), notes),
    onSuccess: async () => {
      setAction(null); setNotes(""); setMember("");
      await Promise.all([
        client.invalidateQueries({ queryKey: certificationKeys.grants(typeId) }),
        client.invalidateQueries({ queryKey: ["member"] }),
      ]);
    },
  });
  return <div className="grid gap-3">
    {grants.isLoading ? <LogoLoader label={t`Loading training records…`} size={48} className="min-h-16 py-3" /> : null}
    {grants.isSuccess && !grants.data.count ? <EmptyState message={t`No grants yet.`} /> : null}
    <ul className="grid gap-2">{grants.data?.results.map((grant) => <li key={grant.id} className="rounded-lg border border-line p-3 text-sm">
      <strong>{grant.member_name}</strong><p className="text-muted">{t`Granted ${ph({ grantedAt: formatDate(grant.granted_at) })} · `}{grant.revoked_at ? t`Revoked` : grant.is_live ? t`Valid` : t`Expired`} · {grant.expires_at ? t`Expires ${ph({ expiresAt: formatCalendarDate(grant.expires_at) })}` : t`No expiry`}</p>
      {grant.notes ? <p>{grant.notes}</p> : null}
      <div className="mt-2 flex flex-wrap gap-2">{active ? <button className="desk-button-ghost" disabled={mutate.isPending} onClick={() => setAction({ id: grant.id, kind: "renew" })}>{t`Renew`}</button> : null}{!grant.revoked_at ? <button className="desk-button-danger" disabled={mutate.isPending} onClick={() => setAction({ id: grant.id, kind: "revoke" })}>{t`Revoke`}</button> : null}</div>
    </li>)}</ul>
    {grants.data ? <PagePager page={grantPage} setPage={setGrantPage} count={grants.data.count} next={grants.data.next} disabled={grants.isFetching} /> : null}
    <label className="grid gap-1 text-sm">{t`Training notes / revocation reason`}<textarea className="desk-input" value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
    {active ? <form className="grid gap-2" onSubmit={(e) => { e.preventDefault(); mutate.mutate(null); }}>
      <label className="grid gap-1 text-sm">{t`Member`}<select className="desk-input" required value={member} onChange={(e) => setMember(e.target.value)}><option value="">{t`Select a member`}</option>{members.data?.results.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>
      <PagePager page={page} setPage={next => { setPage(next); setMember(""); }} count={members.data?.count} next={members.data?.next} disabled={members.isFetching} />
      <button className="desk-button-primary w-fit" disabled={!member || mutate.isPending}>{mutate.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Grant certification`}</button>
    </form> : null}
    {[grants.error, members.error, mutate.error].map((error, index) => error instanceof Error ? <p role="alert" className="text-sm text-danger" key={index}>{error.message}</p> : null)}
    <ConfirmDialog open={action !== null} title={action?.kind === "renew" ? t`Renew certification?` : t`Revoke certification?`} message={action?.kind === "renew" ? t`A new grant will record reassessed training from today. The previous record stays in history.` : t`The member will lose this grant immediately. The training record stays in history.`} confirmLabel={action?.kind === "renew" ? t`Renew` : t`Revoke`} tone={action?.kind === "revoke" ? "danger" : "default"} pending={mutate.isPending} error={mutate.error} onConfirm={() => { if (action) mutate.mutate(action); }} onCancel={() => setAction(null)} />
  </div>;
}
