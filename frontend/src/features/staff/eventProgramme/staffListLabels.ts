import { t } from "@lingui/core/macro";
import { formatDateTime } from "../../../lib/format";
import { opsStatusLabel } from "../opsPresentation";

/** Translated names for the event staff lists, their filters and filter values (label maps are functions). */
export const listLabel = (key: string) => ({
  guests: t`Guests`, teams: t`Teams`, submissions: t`Submissions`, results: t`Results`, progress: t`Judging progress`,
} as Record<string, string>)[key] ?? key;

/** Whole sentences per list, so no translation is lowercased or spliced into another one. */
export const listSearchLabel = (key: string) => ({
  guests: t`Search guests`, teams: t`Search teams`, submissions: t`Search submissions`, results: t`Search results`,
  progress: t`Search judging progress`,
} as Record<string, string>)[key] ?? key;

export const listLoadingLabel = (key: string) => ({
  guests: t`Loading guests…`, teams: t`Loading teams…`, submissions: t`Loading submissions…`, results: t`Loading results…`,
  progress: t`Loading judging progress…`,
} as Record<string, string>)[key] ?? key;

export const filterLabel = (key: string) => ({
  status: t`Status`, state: t`State`, triage: t`Eligibility`, below_target: t`Below the review target`,
  reply: t`Still coming?`, list: t`Check-in list`, collected: t`Collected`,
} as Record<string, string>)[key] ?? key;

export function optionLabel(filter: string, value: string) {
  if (filter === "status") return opsStatusLabel(value);
  const labels: Record<string, Record<string, string>> = {
    reply: { yes: t`Said yes`, no: t`Said no`, waiting: t`Not replied yet`, not_asked: t`Not asked` },
    collected: { yes: t`Collected`, no: t`Not collected yet` },
    below_target: { true: t`Yes` },
    triage: { pending: t`Not screened`, eligible: t`Eligible`, ineligible: t`Not eligible`, hidden: t`Hidden` },
    state: { forming: t`Forming`, locked: t`Locked`, disbanded: t`Disbanded`, draft: t`Draft`, submitted: t`Submitted`,
      under_review: t`Under review`, judged: t`Judged`, disqualified: t`Disqualified`, withdrawn: t`Withdrawn` },
  };
  return labels[filter]?.[value] ?? value.replace(/_/g, " ");
}

/** One table cell in words: stored states read like the filters, times like everywhere else. */
export function staffListCell(column: string, value: unknown): string {
  if (column === "reply") return optionLabel("reply", String(value || "not_asked"));
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "boolean") return value ? t`Yes` : t`No`;
  if (["status", "state", "triage"].includes(column)) return optionLabel(column, String(value));
  if (column.endsWith("_at") && !Number.isNaN(Date.parse(String(value)))) return formatDateTime(String(value));
  return String(value);
}

/** F-18: translated column headers for the server's fixed column keys (`events/staff_list_specs.py`). Event-specific
 *  extra columns (check-in list names) already arrive as their human labels and are shown as sent. */
export const columnLabel = (key: string) => ({
  id: t`ID`, name: t`Name`, email: t`Email`, phone: t`Phone`, status: t`Status`, ticket: t`Ticket`, registered_at: t`Registered`,
  reply: t`Still coming?`, state: t`State`, members: t`Members`, eligibility_issue: t`Eligibility issue`, locked_at: t`Locked`,
  team_id: t`Team`, title: t`Title`, triage: t`Eligibility`, submitted_at: t`Submitted`, prize: t`Prize`, rank: t`Rank`,
  version: t`Version`, published: t`Published`, round: t`Round`, reviews: t`Reviews`, target: t`Target`,
} as Record<string, string>)[key] ?? key;
