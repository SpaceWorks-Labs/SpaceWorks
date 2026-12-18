import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { LogoLoader } from "../../components/LogoLoader";
import { ActionControl, EmptyState, ErrorBlock, ErrorText, Field, SettingsSection } from "../../components/ui";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { AnthiasSettings } from "./AnthiasSettings";
import { anthiasApi, anthiasKeys } from "./anthiasApi";
import { blank, DisplayConfigFields, displayConfigFields, displayConfigProblems, toInput } from "./DisplayConfigFields";
import { DisplayRow } from "./DisplayRow";
import { PublicPageSettings } from "./PublicPageSettings";
import { adminDisplayApi, spaceNowKeys } from "./api";
import { useOperationId } from "../staff/eventProgramme/useOperationId";

export { panelLabel } from "./DisplayConfigFields";

/** Settings, Display screens (decisions 307c, 325): pair or link screens, set what they show, Anthias, the public page. */
export function DisplaysSettings({ makerspaceId, spaceName = "" }: { makerspaceId: number; spaceName?: string }) {
  const client = useQueryClient();
  const key = spaceNowKeys.admin(makerspaceId);
  const list = useQuery({ queryKey: key, queryFn: () => adminDisplayApi.list(makerspaceId), refetchInterval: 30_000 });
  const anthias = useQuery({ queryKey: anthiasKeys.players(makerspaceId), queryFn: () => anthiasApi.list(makerspaceId), retry: false });
  const [code, setCode] = useState("");
  const [draft, setDraft] = useState(blank);
  /** Addresses made on this page, by screen id: the only time the server returns one (L-D3). */
  const [issued, setIssued] = useState<Record<number, string>>({});
  const refresh = () => { void client.invalidateQueries({ queryKey: key }); void client.invalidateQueries({ queryKey: anthiasKeys.players(makerspaceId) }); };
  const claim = useMutation({ mutationFn: () => adminDisplayApi.claim(makerspaceId, { code: code.trim(), ...toInput(draft) }),
    onSuccess: () => { setCode(""); setDraft(blank); refresh(); } });
  const operationId = useOperationId();
  const link = useMutation({ mutationFn: () => {
    const input = toInput(draft);
    return adminDisplayApi.provision(makerspaceId, input, operationId({ makerspaceId, input }));
  }, onSuccess: (made) => {
    operationId(null);
    setIssued((old) => ({ ...old, [made.id]: made.url }));
    setDraft(blank);
    refresh();
  } });
  const players = anthias.data?.players ?? [];
  const error = claim.error ?? link.error;
  const errors = placeFieldErrors(error, ["code", ...displayConfigFields]);
  const valid = draft.panels.length > 0 && !Object.values(displayConfigProblems(draft)).some(Boolean);
  const busy = claim.isPending || link.isPending;
  const canAdd = list.data?.enabled === true;
  const offNotice = t`Turn on public displays to pair a screen or make a screen link.`;
  return <SettingsSection title={t`Display screens`}
    description={t`Show who is here, events, machines and public stats on a TV. A screen shows only what a visitor who is not signed in can see.`}>
    {list.isError ? <ErrorBlock error={list.error} onRetry={() => { void list.refetch(); }} /> : null}
    {list.isLoading ? <LogoLoader label={t`Loading screens…`} size={48} className="min-h-16 py-3" /> : null}
    {list.data?.enabled === false ? <p role="status" className="py-3 text-sm text-muted">{offNotice}</p> : null}
    <div className="grid gap-3 py-3">
      <h3 className="text-base font-semibold">{t`Add a screen`}</h3>
      <Field label={t`Pairing code`} error={errors.on("code")} hint={t`Open /display on a TV or kiosk browser and enter the code it shows. Or make a link instead, for players that cannot type a code, such as Anthias.`}>
        <input className="desk-input font-mono uppercase tracking-widest" maxLength={8} autoComplete="off" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} /></Field>
      <DisplayConfigFields draft={draft} setDraft={(next) => { if (!busy) { claim.reset(); link.reset(); setDraft(next); } }} serverError={errors.on} />
      {errors.general ? <ErrorText message={errors.general} onRetry={canAdd && valid && !busy && isRetryable(error) ? () => {
        if (claim.error) claim.mutate(); else link.mutate();
      } : undefined} /> : null}
      <div className="flex flex-wrap gap-2">
        <ActionControl primary action={{ label: t`Pair screen`, pending: claim.isPending, disabled: !canAdd || busy || code.trim().length < 4 || !valid,
          disabledReason: list.data?.enabled === false ? offNotice : t`Enter the code shown on the screen and choose a section.`, onClick: () => claim.mutate() }} />
        <ActionControl action={{ label: t`Make a screen link`, pending: link.isPending, disabled: !canAdd || busy || !valid,
          disabledReason: list.data?.enabled === false ? offNotice : undefined, onClick: () => link.mutate() }} />
      </div>
    </div>
    {list.isSuccess && list.data.displays.length === 0 ? <EmptyState message={t`No screens yet`} /> : null}
    <ul className="grid gap-3 py-3" aria-label={t`Paired screens`}>
      {(list.data?.displays ?? []).map((row) => <DisplayRow key={row.id} makerspaceId={makerspaceId} spaceName={spaceName || t`Your space`} row={row} players={players} onChanged={refresh} issuedUrl={issued[row.id]}
        onIssued={(url) => setIssued((old) => ({ ...old, [row.id]: url }))} />)}
    </ul>
    {anthias.data?.enabled ? <div className="py-3"><AnthiasSettings makerspaceId={makerspaceId} players={players} allowPrivate={anthias.data.allow_private_hosts} /></div> : null}
    <div className="py-3"><PublicPageSettings makerspaceId={makerspaceId} /></div>
  </SettingsSection>;
}
