import { ph, t } from "@lingui/core/macro";
import { collectFromList, DeskListSwitch } from "./eventCredentials/DeskListSwitcher";
import { QuickBadgePrint } from "./eventCredentials/QuickBadgePrint";
import { useReducedMotion } from "../../components/delight";
import { opsStatusLabel } from "./opsPresentation";
import { paymentStatusLabel } from "./paymentsApi";
import { useContext, useEffect, useRef, useState } from "react";
import { QueryClientContext } from "@tanstack/react-query";

import type { CheckInList } from "./eventParticipation/api";
import { ScanWorkbench } from "../../components/ui";
import { StructuredApiError } from "../../lib/api";
import { stageReadinessErrorText } from "../events/programmeCommandErrors";
import { EventAttendanceTools } from "./EventAttendanceTools";
import { CardMatchList, cardMatchSummary, scanEventCard, type CardMatch, type CardScanRow } from "./eventCardScan";
import { eventKeys } from "./eventsApiTypes";
import {
  useMarkEventAttended,
  useResolveEventCheckIn,
  type EventCheckInResolution,
} from "./eventsApi";

const FOCUS = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

/** Staff-side QR check-in: scan, see who it is, then confirm.
 *
 * The two steps are deliberate and must not be collapsed into one. Resolving is read-only
 * and only reports a name; confirming is the mutation. Auto-confirming on scan would mean
 * a mis-aimed camera marks the wrong person present, and attendance is the record a paid
 * event is reconciled against.
 */
export default function EventCheckInScanner({
  makerspaceId,
  eventId,
  onClose,
}: {
  makerspaceId: number;
  eventId: number;
  onClose: () => void;
}) {
  const [deskList, setDeskList] = useState<CheckInList | null>(null);
  // A desk bookmarked for a list (`?list=7`) must never fall back to recording entry while that list is missing.
  const [deskBlocked, setDeskBlocked] = useState(() => new URLSearchParams(window.location.search).has("list"));
  const [overrideFor, setOverrideFor] = useState<{ id: number; name: string } | null>(null);
  const [quickPrint, setQuickPrint] = useState<{ id: number; name: string; code?: string } | null>(null);
  const scannedCode = useRef("");
  const reducedMotion = useReducedMotion();
  const [resolved, setResolved] = useState<EventCheckInResolution | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState<string | null>(null);
  const [attendedId, setAttendedId] = useState<number | null>(null);
  const [cardMatch, setCardMatch] = useState<CardMatch | null>(null);
  const resolve = useResolveEventCheckIn(eventId);
  const [cardPending, setCardPending] = useState(false);
  const queryClient = useContext(QueryClientContext);
  const attend = useMarkEventAttended(makerspaceId, eventId, "qr");
  // On a phone the workbench stacks the camera card and the code field ABOVE the result, so the
  // guest's name and the Confirm button land below the fold after every scan. Bring the result
  // panel into view whenever it changes; `nearest` leaves it alone when it is already visible.
  const sectionRef = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!resolved && !error && !confirmed) return;
    sectionRef.current?.querySelector<HTMLElement>("section[aria-labelledby]")?.scrollIntoView?.({ block: "nearest", behavior: reducedMotion ? "auto" : "smooth" });
  }, [resolved, error, confirmed, reducedMotion]);

  const handleScan = async (value: string) => {
    setError(null);
    setConfirmed(null);
    setAttendedId(null);
    setResolved(null);
    setCardMatch(null);
    // screens-01a F17: the badge panel and the override belong to the previous guest.
    setQuickPrint(null);
    setOverrideFor(null);
    try {
      const found = await resolve.mutateAsync(value.trim());
      scannedCode.current = value.trim();
      if (deskList) { await handleListCollect(found.registration_id, found.name); return; }
      setResolved(found);
    } catch (cause) {
      if (cause instanceof StructuredApiError && cause.status === 404) {
        // Not a ticket code: it may be a card (member card, this event's ID card, a programme card's check link).
        try {
          setCardPending(true);
          const found = await scanEventCard(eventId, value.trim());
          setCardMatch({ payload: value.trim(), rows: found.registrations });
          return;
        } catch (cardCause) {
          if (!(cardCause instanceof StructuredApiError && cardCause.status === 404)) {
            setError(cardCause instanceof Error ? cardCause.message : t`Could not read that card.`);
            return;
          }
        } finally {
          setCardPending(false);
        }
      }
      // A 404 covers unknown, malformed and wrong-event tokens alike -- the endpoint
      // answers them identically on purpose -- so say the one thing that is true of all
      // three rather than surfacing a bare "not found".
      setError(
        cause instanceof StructuredApiError && cause.status === 404
          ? t`That is not a check-in code or a card for this event.`
          : cause instanceof Error
            ? cause.message
            : t`Could not read that code.`,
      );
    }
  };

  // List mode (D22): a scan collects from the chosen list instead of recording entry.
  const handleListCollect = async (registrationId: number, name: string, override = false) => {
    if (!deskList) return;
    setOverrideFor(null);
    const refused = await collectFromList(eventId, deskList, registrationId, name, override);
    if (!refused) { setConfirmed(t`${name} collected from ${ph({ deskListName: deskList.name })}.`); return; }
    if (refused.code === "waitlisted") setOverrideFor({ id: registrationId, name });
    setError(refused.reason);
  };

  const handleConfirm = async () => {
    if (!resolved) return;
    setError(null);
    try {
      await attend.mutateAsync(resolved.registration_id);
      setConfirmed(t`${ph({ name: resolved.name })} checked in.`);
      setAttendedId(resolved.registration_id);
      setQuickPrint({ id: resolved.registration_id, name: resolved.name, code: scannedCode.current });
      setResolved(null);
    } catch (cause) {
      const readiness = stageReadinessErrorText(cause);
      if (readiness) {
        setResolved(null);
        setError(readiness);
        return;
      }
      if (cause instanceof StructuredApiError && cause.status === 409) {
        // A conflict is NOT proof of a duplicate check-in. `mark_attended` returns 409 for
        // every non-registered status, so between resolving and confirming another staffer
        // could have cancelled the registration or the whole event. Claiming "already
        // checked in" would then be a false statement made to someone standing at a door,
        // so say what is actually known and force a re-scan rather than leaving a stale
        // resolution with Confirm still enabled.
        setResolved(null);
        setError(
          t`${ph({ resolvedName: resolved.name })} could not be checked in -- the registration changed. Scan again to see its current state.`,
        );
        return;
      }
      setError(cause instanceof Error ? cause.message : t`Could not confirm attendance.`);
    }
  };

  const handleCardConfirm = async (row: CardScanRow) => {
    if (!cardMatch) return;
    setError(null);
    try {
      if (cardMatch.rows.length === 1) {
        setCardPending(true);
        const result = await scanEventCard(eventId, cardMatch.payload, true).finally(() => setCardPending(false));
        if (result.checked_in === null) throw new Error(t`${ph({ name: row.name })} could not be checked in. Scan the card again.`);
        await queryClient?.invalidateQueries({ queryKey: eventKeys.registrations(eventId) });
        await queryClient?.invalidateQueries({ queryKey: eventKeys.detail(eventId) });
      } else {
        await attend.mutateAsync(row.registration_id);
      }
      setConfirmed(t`${ph({ name: row.name })} checked in.`);
      setAttendedId(row.registration_id);
      setQuickPrint({ id: row.registration_id, name: row.name });
      setCardMatch(null);
    } catch (cause) {
      setCardMatch(null);
      setError(stageReadinessErrorText(cause) ?? (cause instanceof Error ? cause.message : t`Could not confirm attendance.`));
    }
  };
  const cardSummary = cardMatch ? cardMatchSummary(cardMatch) : null;

  // Gate on "registered" rather than excluding "waitlisted": `mark-attended` refuses every
  // other status, so an allow-list keeps a cancelled or already-attended code from offering
  // a button that can only fail. Excluding one status at a time is how the cancelled case
  // slipped through and reported a false "already checked in" to someone at the door.
  const confirmable = resolved?.status === "registered" && resolved.confirmable;
  const blockedReason = !resolved || confirmable
    ? null
    : resolved.status === "waitlisted"
      ? t`Waitlisted registrations cannot be checked in until they are promoted.`
      : resolved.status === "attended"
        ? t`This registration is already checked in.`
        : resolved.status === "cancelled"
          ? t`This registration was cancelled, so it cannot be checked in.`
          : resolved.event_status === "cancelled"
            ? t`This event was cancelled, so attendance cannot be confirmed.`
            : t`Attendance cannot be confirmed while this event is ${ph({ opsStatusLabel: opsStatusLabel(resolved.event_status ?? "").toLowerCase() })}.`;

  // Attendance tools (print the attended badge, correct a mistaken check-in) apply to the guest just
  // confirmed and to a scanned code that was already checked in. They carry the correction, so the
  // recent entry does not repeat it as a second, identical Undo.
  const toolsId = attendedId ?? (resolved?.status === "attended" ? resolved.registration_id : null);
  const attendanceTools = toolsId !== null ? <EventAttendanceTools eventId={eventId} makerspaceId={makerspaceId} registrationId={toolsId}
    onCorrected={() => { setAttendedId(null); setConfirmed(null); setResolved(null); }} /> : null;
  // `scroll-mb-*` keeps the scrolled-to result clear of the shell's bottom tabs and the home indicator.
  return <section ref={sectionRef} aria-labelledby="event-checkin-title" className="grid gap-4 [&_section[aria-labelledby]]:scroll-mb-[calc(var(--shell-bottom-tabs,0px)+env(safe-area-inset-bottom)+1rem)]">
    <div className="flex flex-wrap items-center justify-between gap-3"><h3 id="event-checkin-title" className="title-panel">{t`Check in by QR`}</h3><button className={`desk-button ${FOCUS}`} type="button" onClick={onClose}>{t`Done`}</button></div>
    {queryClient ? <DeskListSwitch eventId={eventId} onActive={(list, blocked) => { setDeskList(list); setDeskBlocked(blocked); }} /> : null}
    {overrideFor && deskList ? <button className="desk-button" type="button" onClick={() => void handleListCollect(overrideFor.id, overrideFor.name, true)}>{t`Let ${ph({ overrideForName: overrideFor.name })} collect anyway`}</button> : null}
    {deskBlocked ? null : <ScanWorkbench onFind={handleScan} onScan={handleScan} searchLabel={t`Find a guest by check-in code`} helper={t`Scan or paste the guest’s ticket code, or scan their member or event ID card. Confirm their name before recording attendance.`}
      findPending={resolve.isPending || attend.isPending || cardPending}
      result={resolved ? { title: resolved.name, tone: confirmable ? "success" : "warn", summary: <div className="grid gap-2"><p>{opsStatusLabel(resolved.status)}</p>{resolved.payment_status ? <p>{t`Payment: ${ph({ paymentStatusLabel: paymentStatusLabel(resolved.payment_status) })}`}</p> : null}{resolved.host_waiver_state === "missing" ? <p>{t`No host waiver on file — take one at the desk.`}</p> : null}</div>,
        next: { label: t`Confirm attendance`, onClick: handleConfirm, disabled: !confirmable || attend.isPending, disabledReason: blockedReason || (attend.isPending ? t`Attendance is being recorded.` : undefined) },
      } : cardMatch && cardSummary ? { title: cardSummary.title, tone: cardSummary.confirmable ? "success" : "warn",
        // A single blocked match shows its note once, as the Confirm button's reason.
        summary: <div className="grid gap-2">{cardMatch.rows.length === 1 && !cardSummary.confirmable ? null : <p>{cardSummary.note}</p>}
          <CardMatchList match={cardMatch} pending={cardPending || attend.isPending} onPick={(row) => void handleCardConfirm(row)} /></div>,
        next: cardMatch.rows.length === 1
          ? { label: t`Confirm attendance`, onClick: () => void handleCardConfirm(cardMatch.rows[0]), disabled: !cardSummary.confirmable || cardPending,
            disabledReason: cardSummary.confirmable ? undefined : cardSummary.note }
          : { label: t`Scan another`, onClick: () => setCardMatch(null) },
      } : error ? { title: t`Couldn’t check in`, tone: "danger", summary: error, next: { label: t`Scan another`, onClick: () => { setError(null); setResolved(null); } } } : confirmed ? { title: confirmed, tone: "success", next: { label: t`Scan another`, onClick: () => { setConfirmed(null); setAttendedId(null); } } } : undefined}
      controls={resolved || attendanceTools ? <>{resolved ? <button className="desk-button" type="button" onClick={() => setResolved(null)}>{t`Scan another`}</button> : null}{attendanceTools}</> : undefined}
      recent={confirmed ? [{ key: "latest", label: confirmed, tone: "success" }] : []} recentTitle={t`Recent check-ins`} />}
    {quickPrint ? <QuickBadgePrint key={quickPrint.id} eventId={eventId} registrationId={quickPrint.id} name={quickPrint.name} code={quickPrint.code} onClose={() => setQuickPrint(null)} /> : null}
  </section>;
}
