import { t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Card } from "../../components/ui";
import { memberRequest } from "../../lib/api";
import { isVersionConflict } from "../../lib/api/errors";
import { refreshOrganizationAuthority } from "../organizations/refreshOrganizationAuthority";
import { eventErrorText } from "../staff/eventUi";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function OrganizationLeaveCard({ organizationId, name, version, onLeft }: { organizationId: number; name: string; version: number; onLeft?: () => void }) {
  const [confirmedVersion, setConfirmedVersion] = useState<number>();
  const operation = useRef<{ id: string; version: number } | null>(null);
  const client = useQueryClient();
  const leave = useMutation({ mutationFn: () => {
    if (operation.current?.version !== version) operation.current = { id: crypto.randomUUID(), version };
    const id = operation.current.id;
    return memberRequest<{ organization_id: number; state: "left"; allowed_actions: string[] }>(`/member/organizations/${organizationId}/leave/`, {
      method: "POST", headers: { "Idempotency-Key": id }, body: JSON.stringify({ operation_id: id, expected_version: version }),
    });
  }, onSuccess: async () => { onLeft?.(); await refreshOrganizationAuthority(client); },
  onError: error => { if (isVersionConflict(error)) { setConfirmedVersion(undefined); void refreshOrganizationAuthority(client); } } });
  const stale = isVersionConflict(leave.error) && operation.current?.version === version;
  const confirmed = confirmedVersion === version;
  return <Card><section className="grid gap-3" aria-label={t`Leave ${name}`}><h2 className="title-section">{t`Leave ${name}`}</h2><p className="text-sm text-muted">{t`Your organization access will end immediately. A sole active owner must appoint another owner before leaving. A recent identity check may be required.`}</p>
    {leave.isSuccess ? onLeft ? null : <LiveStatus className="text-sm">{t`You have left ${name}.`}</LiveStatus> : <><label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={confirmed} disabled={leave.isPending || stale} onChange={e => setConfirmedVersion(e.target.checked ? version : undefined)} />{t`I understand that my organization access will end`}</label><button className="desk-button-danger-outline justify-self-start" type="button" disabled={!confirmed || leave.isPending} onClick={() => leave.mutate()}>{leave.isPending ? t`Leaving…` : t`Leave organization`}</button></>}
    {leave.error ? <p role="alert" className="text-sm text-danger">{eventErrorText(leave.error)}</p> : null}
  </section></Card>;
}
