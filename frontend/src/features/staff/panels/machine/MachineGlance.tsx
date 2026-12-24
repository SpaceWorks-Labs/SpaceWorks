import { ph, plural, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";

import { formatDate } from "../../../../lib/format";
import { fetchStaffSessions, sessionKeys } from "../../../machine-sessions/api";
import { getMachineConsumables, machineKeys, type Machine } from "../../machinesApi";
import type { MachineTab } from "./MachineDrawer";
import { useMaintenanceSchedules } from "./maintenanceApi";

type Card = { key: string; label: string; value: string; detail: string; tab: MachineTab; tone: "neutral" | "danger" | "attention" };

/** The SessionList key for page 1 of one machine's sessions, so the drawer's Sessions tab reuses the cache. */
const sessionFilter = (status: string, machineId: number) => new URLSearchParams({ status, page: "1", machine: String(machineId) }).toString();

/**
 * DEEP-UX-4: one machine at a glance. Jobs, maintenance, sessions and consumables sit together at
 * the top of the drawer, each a jump to its tab, with the single most urgent next action spelled
 * out. Every number reuses the query its tab already makes; a failed read shows "—", never 0.
 */
export function MachineGlance({ machine, makerspaceId, tabs, onJump, maintenanceAllowed, sessionsShown }: {
  machine: Machine; makerspaceId: number; tabs: readonly MachineTab[]; onJump: (tab: MachineTab) => void;
  maintenanceAllowed: boolean; sessionsShown: boolean;
}) {
  const schedules = useMaintenanceSchedules(makerspaceId, machine.id, maintenanceAllowed);
  const consumables = useQuery({ queryKey: machineKeys.consumables(machine.id), queryFn: () => getMachineConsumables(machine.id) });
  const live = useQuery({ queryKey: sessionKeys.staff(makerspaceId, sessionFilter("live", machine.id)), enabled: sessionsShown,
    queryFn: () => fetchStaffSessions(makerspaceId, sessionFilter("live", machine.id)), refetchInterval: 60_000 });
  const review = useQuery({ queryKey: sessionKeys.staff(makerspaceId, sessionFilter("review", machine.id)), enabled: sessionsShown,
    queryFn: () => fetchStaffSessions(makerspaceId, sessionFilter("review", machine.id)) });

  const active = (schedules.data?.results ?? []).filter(row => row.is_active);
  const overdue = active.filter(row => row.overdue).length;
  const nextDue = [...active].sort((a, b) => a.next_due.localeCompare(b.next_due))[0]?.next_due;
  const items = Array.isArray(consumables.data) ? consumables.data : [];
  const low = items.filter(item => {
    const level = item.remaining ?? (item.available === null ? null : String(item.available));
    return level !== null && item.low_threshold !== null && Number(level) <= Number(item.low_threshold);
  }).length;
  const liveCount = live.data?.count;
  const reviewCount = review.data?.count;
  const queue = machine.service_queue_summary;
  const dash = "—";
  // "Nothing needs attention" is a claim about every check, so it needs every check's answer (screens-02b F4).
  const checks = [...(maintenanceAllowed ? [schedules] : []), consumables, ...(sessionsShown ? [live, review] : [])];
  const failed = checks.filter(check => check.isError);
  const allLoaded = checks.every(check => check.isSuccess);

  const cards: Card[] = [
    ...(queue && tabs.includes("Related") ? [{ key: "jobs", label: t`Service queue`, tab: "Related" as const,
      value: String(queue.length), tone: "neutral" as const,
      detail: queue.length && queue.eta_minutes !== null ? t`Clears in about ${plural(ph({ etaMinutes: queue.eta_minutes }), { one: "# minute", other: "# minutes" })}` : t`Jobs waiting for this machine`,
    }] : []),
    ...(maintenanceAllowed && tabs.includes("Maintenance") ? [{ key: "maintenance", label: t`Maintenance`, tab: "Maintenance" as const,
      value: schedules.data ? String(overdue) : dash, tone: overdue ? "danger" as const : "neutral" as const,
      detail: schedules.isError ? t`Couldn’t load schedules` : !schedules.data ? t`Loading…` : overdue ? plural(overdue, { one: "# task overdue", other: "# tasks overdue" })
        : nextDue ? t`Next due ${ph({ nextDue: formatDate(nextDue) })}` : t`No schedule set`,
    }] : []),
    ...(sessionsShown ? [{ key: "sessions", label: t`Sessions`, tab: "Sessions" as const,
      value: liveCount === undefined ? dash : String(liveCount), tone: reviewCount ? "attention" as const : "neutral" as const,
      detail: live.isError || review.isError ? t`Couldn’t load sessions` : !live.data || !review.data ? t`Loading…` : reviewCount ? t`In use now · ${reviewCount} to check` : t`In use now`,
    }] : []),
    { key: "consumables", label: t`Consumables`, tab: "Consumables", value: consumables.data ? String(low) : dash,
      tone: low ? "attention" : "neutral",
      detail: consumables.isError ? t`Couldn’t load consumables` : !consumables.data ? t`Loading…` : items.length ? plural(low, { one: "# running low", other: "# running low" }) : t`None linked`,
    },
  ];

  const next = overdue ? { text: t`Maintenance is overdue. Log it before the next job.`, tab: "Maintenance" as const }
    : reviewCount ? { text: plural(reviewCount, { one: "# session needs checking.", other: "# sessions need checking." }), tab: "Sessions" as const }
    : low ? { text: plural(low, { one: "# consumable is running low. Restock or order more.", other: "# consumables are running low. Restock or order more." }), tab: "Consumables" as const }
    : null;

  return <section aria-labelledby="machine-glance-title" className="grid gap-3">
    <h3 id="machine-glance-title" className="title-section">{t`At a glance`}</h3>
    {next ? <p className="flex flex-wrap items-center gap-2 text-sm text-ink">
      <span className="font-semibold">{t`Next:`}</span> {next.text}
      <button type="button" className="desk-button-ghost min-h-11" onClick={() => onJump(next.tab)}>{t`Go there`}</button>
    </p> : !allLoaded ? null : <p className="text-sm text-muted">{t`Nothing needs attention on this machine.`}</p>}
    {failed.length ? <p role="alert" className="flex flex-wrap items-center gap-2 text-sm text-danger">{t`Some checks could not be loaded.`}
      <button type="button" className="desk-button-ghost min-h-11" onClick={() => failed.forEach(check => { void check.refetch(); })}>{t`Try again`}</button></p> : null}
    <ul className="grid gap-3 sm:grid-cols-2">
      {cards.map(card => <li key={card.key}>
        <button type="button" onClick={() => onJump(card.tab)}
          className="block min-h-28 w-full min-w-0 rounded-xl border border-line bg-panel p-4 text-left hover:border-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          aria-label={t`${ph({ cardLabel: card.label })}: ${ph({ cardValue: card.value })}. ${ph({ cardDetail: card.detail })}. Open the ${ph({ cardLabel: card.label })} tab.`}>
          <span className="block text-sm text-muted">{card.label}</span>
          <span className={`mt-2 block font-display text-heading font-semibold tabular-nums ${card.tone === "danger" ? "text-danger" : "text-ink"}`}>{card.value}</span>
          <span className={`mt-1 block text-sm ${card.tone === "neutral" ? "text-muted" : card.tone === "danger" ? "text-danger" : "text-ink"}`}>{card.detail}</span>
        </button>
      </li>)}
    </ul>
  </section>;
}
