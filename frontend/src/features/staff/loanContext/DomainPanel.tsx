import { ph, t } from "@lingui/core/macro";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Choices, choiceName, Participants } from "./Choices";
import { deleteContext, getContext, putContext, type Context, type Domain } from "./api";
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { ErrorBlock } from "../../../components/ui/ErrorBlock";

const OFF_CODES = ["module_disabled", "feature_disabled", "capability_disabled"];
/** Only a refusal conceals the editor. An outage or a dropped connection is an error the desk can retry. */
const isDenial = (error: unknown) => {
  const { status, code } = (error ?? {}) as { status?: number; code?: string };
  return status === 401 || status === 403 || status === 404 || OFF_CODES.includes(code ?? "");
};

export function DomainPanel({ tenant, request, domain, scope }: { tenant: number; request: number; domain: Domain; scope: string }) {
  const client = useQueryClient();
  const [intended, setIntended] = useState<number | undefined>();
  const [target, setTarget] = useState<number | undefined>();
  const [participant, setParticipant] = useState<number | null | undefined>(undefined);
  const [base, setBase] = useState<Context | null>(null);
  // What the person picked, in words; a saved link comes with its own.
  const [names, setNames] = useState<Record<number, string>>({});
  const [choosing, setChoosing] = useState(false);
  const [needsReview, setNeedsReview] = useState(false);
  const [pending, setPending] = useState(false);
  const [denied, setDenied] = useState(false);
  const [message, setMessage] = useState("");
  const key = ["loan-context", scope, domain, intended ?? "discovery"] as const;
  const query = useQuery({ queryKey: key, queryFn: () => getContext(tenant, request, domain, intended), enabled: !denied, retry: false });
  const blocked = query.isError && isDenial(query.error);
  useEffect(() => {
    if (!blocked) return;
    setDenied(true); setBase(null); setTarget(undefined); setParticipant(undefined);
    setIntended(undefined); setChoosing(false); setNeedsReview(false); setMessage("");
    client.removeQueries({ queryKey: ["loan-context", scope, domain] });
    client.removeQueries({ queryKey: ["loan-context-choices", scope] });
    client.removeQueries({ queryKey: ["loan-context-participants", scope] });
  }, [blocked, client, domain, scope]);
  const current = !query.isError ? query.data : undefined;
  const selected = current?.active ? domain === "event" ? current.event_id : current.booking_id : intended;
  const editAllowed = Boolean(current?.can_write);
  const currentMatchesBase = Boolean(base && current && base.generation === current.generation && base.revision === current.revision);
  const choose = (id: number, name: string) => {
    setNames(known => ({ ...known, [id]: name }));
    setTarget(id); setChoosing(false); setMessage("");
    if (!current?.active) { setBase(null); setIntended(id); }
    else { setBase(current); setParticipant(id === selected ? current.participant_registration_id ?? null : undefined); }
  };
  const review = () => { if (current) { setBase(current); setNeedsReview(false); setMessage(""); } };
  const mutate = async (remove: boolean) => {
    if (!base || !currentMatchesBase || !editAllowed || needsReview || pending) return;
    const id = remove ? selected : target;
    if (!remove && domain === "event" && participant === undefined) return;
    if (!id || !Number.isSafeInteger(id)) return;
    setPending(true); setMessage("");
    try {
      const next = remove ? await deleteContext(tenant, request, domain, id, base) : await putContext(tenant, request, domain, id, participant ?? null, base);
      client.setQueryData(key, next); setBase(null); setTarget(undefined); setNeedsReview(false);
      setMessage(remove ? t`Link removed.` : t`Link saved.`);
    } catch (caught) {
      const failure = caught as { status?: number; code?: string; message?: string };
      if (isDenial(caught)) {
        // A known loss of access must conceal the entire editor before any reread.
        setDenied(true); setBase(null); setTarget(undefined); setParticipant(undefined);
        setIntended(undefined); setChoosing(false); setNeedsReview(false); setMessage("");
        client.removeQueries({ queryKey: ["loan-context", scope, domain] });
        client.removeQueries({ queryKey: ["loan-context-choices", scope] });
        client.removeQueries({ queryKey: ["loan-context-participants", scope] });
      } else if (failure?.status === 400) {
        setMessage(failure.message || t`Check what you chose and try again.`);
      } else {
        // Conflict, busy lock and unknown transport outcome require a fresh comparison; only a refusal points at a colleague.
        const refusal = failure?.status !== undefined && failure.status >= 400 && failure.status < 500;
        setNeedsReview(true); setMessage(refusal ? t`Someone may have changed this link. Check the latest state before trying again.`
          : t`We could not tell whether the link was saved. Check the latest state.`);
        await query.refetch();
      }
    } finally { setPending(false); }
  };
  const heading = domain === "event" ? t`Linked event` : t`Linked booking`;
  const refused = domain === "event" ? t`Your role can't see which event this loan is linked to.` : t`Your role can't see which booking this loan is linked to.`;
  const saved = current?.active && (domain === "event" ? current.event_title : current.room_name)
    ? choiceName({ id: selected!, title: current.event_title, starts_at: current.starts_at, timezone_name: current.timezone_name }, domain, current.room_name) : undefined;
  const nameOf = (id: number) => (id === selected ? saved : undefined) ?? names[id] ?? (domain === "event" ? t`Event #${id}` : t`Booking #${id}`);
  if (denied) return <section className="grid gap-3 rounded-xl border border-line p-4" aria-label={heading}>
    <h3 className="title-section">{heading}</h3>
    <LiveStatus>{refused}</LiveStatus>
  </section>;
  return <section className="grid gap-3 rounded-xl border border-line p-4" aria-label={heading}>
    <h3 className="title-section">{heading}</h3>
    {query.isPending ? <LogoLoader label={domain === "event" ? t`Loading the linked event…` : t`Loading the linked booking…`} size={48} className="min-h-16 py-3" /> : query.isError ? (blocked ? <LiveStatus>{refused}</LiveStatus>
      : <ErrorBlock error={query.error} resource={domain === "event" ? t`the linked event` : t`the linked booking`} onRetry={() => { void query.refetch(); }} />) : current?.active ? <>
      {selected !== undefined ? <p>{nameOf(selected)}</p> : null}
      {domain === "event" && current.may_view_participant === false ? <p>{t`Participant details are unavailable for this access.`}</p> : null}
      {domain === "event" && !current.can_write ? <p>{t`Changes require the appropriate request and event registration permissions and an editable request.`}</p> : null}
      {domain === "event" && current.may_view_participant && current.participant_registration_id ? <p>{current.participant_name ? t`Participant: ${ph({ participantName: current.participant_name })}`
        : t`Participant #${ph({ participantRegistrationId: current.participant_registration_id })}`}</p> : null}
    </> : <p>{domain === "event" ? t`This loan is not linked to an event.` : t`This loan is not linked to a booking.`}</p>}
    {target && current && (base || !current.active) ? <p>{t`You chose: ${ph({ choice: nameOf(target) })}`}</p> : null}
    {message ? <LiveStatus>{message}</LiveStatus> : null}
    {needsReview && current ? <button className="desk-button" type="button" onClick={review}>{t`Check the latest state`}</button> : null}
    {!query.isError && (!current?.active || editAllowed) && !pending ? <button className="desk-button w-fit" type="button" aria-expanded={choosing} onClick={() => setChoosing(!choosing)}>{current?.active || target ? domain === "event" ? t`Choose another event` : t`Choose another booking` : domain === "event" ? t`Choose an event` : t`Choose a booking`}</button> : null}
    {choosing && !query.isError ? <Choices tenant={tenant} domain={domain} scope={scope} onSelect={choose} /> : null}
    {target && current && !current.active && intended === target && !base && current.can_write ? <button className="desk-button" type="button" onClick={() => { setBase(current); setParticipant(undefined); }}>{domain === "event" ? t`Link this event` : t`Link this booking`}</button> : null}
    {target && base && editAllowed && domain === "event" ? <Participants key={`${scope}:${target}`} eventId={target} scope={scope} value={participant} onChange={setParticipant} /> : null}
    {target && base && editAllowed ? <button className="desk-button-brand" type="button" disabled={pending || needsReview || !currentMatchesBase || (domain === "event" && participant === undefined)} onClick={() => void mutate(false)}>{t`Save link`}</button> : null}
    {current?.active && editAllowed ? <button className="desk-button" type="button" disabled={pending || needsReview || !currentMatchesBase} onClick={() => void mutate(true)}>{t`Remove link`}</button> : null}
    {current?.active && editAllowed && !base ? <button className="desk-button" type="button" onClick={() => { setBase(current); setTarget(selected); setParticipant(current.participant_registration_id ?? null); }}>{t`Edit or remove`}</button> : null}
  </section>;
}
