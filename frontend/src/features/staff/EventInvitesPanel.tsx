import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ActionControl, Card, StatusPill } from "../../components/ui";
import { useEventTicketing, type EventCode } from "./eventTicketingApi";
import { EventBulkInvites } from "./EventBulkInvites";
import { EventPanelPager } from "./EventPanelPager";
import { panelEmpty, panelField, panelInput, panelReveal, panelRow } from "./eventPanelStyles";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { EventTimeInput } from "../events/EventTimeInput";
import { NumberInput } from "../../components/ui/NumberInput";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { useUnsavedForm } from "../../lib/unsavedWork";

export function EventInvitesPanel({ visible = true,  eventId, disabled = false }: { visible?: boolean;  eventId: number; disabled?: boolean }) {
  const [page, setPage] = useState(1);
  const { rows, create, revoke } = useEventTicketing<EventCode>(eventId, "invites", page);
  useStepBackPage(rows, page, setPage);
  const [email, setEmail] = useState("");
  const [limit, setLimit] = useState(1);
  const [expires, setExpires] = useState("");
  const [code, setCode] = useState("");
  const sent = useUnsavedForm([email, limit, expires]);
  const error = rows.error || create.error || revoke.error;
  if (!visible) return null;
  return <section className="grid gap-4" aria-label={t`Event invitations`}>
    <h3 className="title-section">{t`Invitations`}</h3>
    <Card><EventBulkInvites eventId={eventId} disabled={disabled} /></Card>
    <Card><form className="grid gap-4" aria-label={t`Invitation code`} onSubmit={(e) => { e.preventDefault(); create.mutate({ email, max_uses: limit, expires_at: expires || null }, { onSuccess: (row) => { sent(); setCode(row.code ?? ""); } }); }}>
      <label className={panelField}>{t`Recipient email (optional)`}<input className={panelInput} type="email" autoComplete="email" value={email} disabled={disabled} onChange={(e) => setEmail(e.target.value)} /></label>
      <label className={panelField}>{t`Maximum uses`}<NumberInput className={panelInput} min="1" required value={limit} disabled={disabled} onChange={next => setLimit(next)} /></label>
      <EventTimeInput label={t`Expires`} value={expires} disabled={disabled} onChange={iso => setExpires(iso ?? "")} />
      <button className="desk-button-primary justify-self-start" type="submit" disabled={disabled || create.isPending}>{t`Create invitation`}</button>
    </form></Card>
    {code ? <LiveStatus as="div" className={panelReveal}><p>{t`Copy this code now. It is shown once.`}</p><output className="break-all code-text">{code}</output><button className="desk-button" type="button" onClick={() => setCode("")}>{t`Hide code`}</button></LiveStatus> : null}
    {error ? <p role="alert" className="text-sm text-danger">{error.message}</p> : null}
    {rows.isLoading ? <LogoLoader label={t`Loading invitations…`} size={48} className="min-h-16 py-3" /> : null}
    {rows.data?.results.length === 0 ? <p className={panelEmpty}>{t`No invitation codes yet.`}</p> : null}
    {rows.data?.results.length ? <ul className="grid gap-3">{rows.data.results.map((row) => <li key={row.id} className={panelRow}>
      <div className="min-w-0"><p className="title-section">{t`Invitation ${ph({ id: row.id })}`}</p><p className="mt-1 text-sm tabular-nums text-muted">{t`${ph({ used: row.uses })}/${ph({ allowed: row.max_uses })} uses`}</p></div>
      {row.revoked_at ? <StatusPill label={t`Revoked`} /> : <ActionControl action={{ label: t`Revoke invitation ${ph({ id: row.id })}`, tone: "danger", disabled: disabled || revoke.isPending, onClick: () => revoke.mutate(row.id),
        confirm: { title: t`Revoke invitation ${ph({ id: row.id })}?`, message: t`Its code stops working at once and cannot be turned back on. People who already registered with it keep their place.`, confirmLabel: t`Revoke` } }} />}
    </li>)}</ul> : null}
    <EventPanelPager page={page} setPage={setPage} count={rows.data?.count} previous={rows.data?.previous} next={rows.data?.next} />
  </section>;
}
