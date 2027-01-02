import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { ActionControl } from "../../../components/ui";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { AsyncSearchPicker, type PickerOption } from "../AsyncSearchPicker";
import { useIssued } from "./issueApi";

type Policy = { enabled: boolean; event_version: number };

export function CertificatePublicationControls({ eventId }: { eventId: number }) {
  const path = `/admin/events/${eventId}/certificates/verification-policy/`;
  const query = useQuery({ queryKey: ["event-certificate-publication", eventId], queryFn: () => staffRequest<Policy>(path), retry: false });
  const [enabled, setEnabled] = useState(false);
  const [chosen, setChosen] = useState<PickerOption[]>([]);
  const [term, setTerm] = useState("");
  const issued = useIssued(eventId, 1, "", term);
  const [dirty, setDirty] = useState(false);
  useEffect(() => { if (query.data && !dirty) setEnabled(query.data.enabled); }, [query.data, dirty]);
  const valid = chosen.length <= 200;
  const apply = useMutation({ mutationFn: () => staffRequest<Policy>(path, { method: "POST", body: JSON.stringify({
    operation_id: crypto.randomUUID(), expected_version: query.data?.event_version, enabled, certificate_ids: chosen.map((row) => row.id),
  }) }), onSuccess: async () => { setDirty(false); setChosen([]); await query.refetch(); } });
  const error = query.error || apply.error;
  return <fieldset className="mt-3 grid gap-3 border-t border-line pt-3" disabled={!query.data || apply.isPending}>
    <legend className="text-sm font-semibold text-ink">{t`Certificate publication policy`}</legend>
    <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={enabled} onChange={(event) => { setDirty(true); setEnabled(event.target.checked); }} />{t`Allow event/date/status public verification for this event`}</label>
    <AsyncSearchPicker label={t`Certificates already issued (optional, up to 200)`} placeholder={t`Search by the recipient's name`} selected={chosen} onChange={setChosen} onSearch={setTerm}
      options={(issued.data?.results ?? []).map((row) => ({ id: row.id, label: row.award ? t`${ph({ recipient: row.recipient_name })} · ${ph({ award: row.award })}` : t`${ph({ recipient: row.recipient_name })} · ${ph({ kind: row.kind_title })}` }))}
      loading={issued.isFetching && !issued.data} error={issued.error?.message} />
    <p className="text-xs text-muted">{t`Historical certificates stay private until selected here. Applying the checked policy opts selected issued or revoked certificates in. Withdrawing the event policy immediately hides all verification. PDFs stay private, and a recipient's name shows only if they choose.`}</p>
    <ActionControl className="justify-self-start" action={{ label: t`Apply verification policy`, disabled: !valid || !query.data || apply.isPending, onClick: () => apply.mutate(),
      confirm: enabled ? { title: t`Let anyone check these certificates?`, message: t`Anyone with a certificate's code can see the event, the date and if it is still valid. You can turn this off again.`, confirmLabel: t`Allow checking` }
        : { title: t`Stop public checking?`, message: t`Codes on certificates already given out stop working at once, until you allow checking again.`, confirmLabel: t`Stop checking` } }} />
    {apply.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`Verification policy saved.`}</LiveStatus> : null}
    {!valid ? <p role="alert" className="text-sm text-danger">{t`Choose at most 200 certificates at a time.`}</p> : null}
    {error ? <p role="alert" className="text-sm text-danger">{error.message}</p> : null}
  </fieldset>;
}
