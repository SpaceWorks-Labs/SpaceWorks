import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { CollapsibleSection, ErrorText, Field } from "../../../components/ui";
import { deadlineText } from "../../events/stageTime";
import { EventTimeInput } from "../../events/EventTimeInput";
import type { PickerOption } from "../AsyncSearchPicker";
import { TeamPicker } from "../eventPickers";
import { useStageCommands } from "./api";
import { stageErrorMessage } from "./stageDraft";
import { StageShortlistPanel } from "./StageShortlistPanel";
import type { SavedStage } from "./types";
import { useUnsavedWork } from "../../../lib/unsavedWork";

/** Per saved stage: its shortlist (when it ends with one) and per-team deadline extensions (S2). */
export function StageTools({ eventId, stage, timezone, makerspaceId }: { eventId: number; stage: SavedStage; timezone: string; makerspaceId?: number }) {
  const [open, setOpen] = useState<"" | "shortlist" | "extensions">("");
  if (stage.id === null) return null;
  const saved = { ...stage, id: stage.id };
  const toggle = (name: "shortlist" | "extensions") => setOpen(open === name ? "" : name);
  return <div className="grid gap-3">
    {stage.shortlist_after ? <CollapsibleSection title={stage.shortlist_label || t`Shortlist`} open={open === "shortlist"} onToggle={() => toggle("shortlist")}>
      {open === "shortlist" ? <StageShortlistPanel eventId={eventId} stage={saved} makerspaceId={makerspaceId} /> : null}</CollapsibleSection> : null}
    <CollapsibleSection title={t`Deadline extensions`} count={stage.extensions?.length ?? 0} open={open === "extensions"} onToggle={() => toggle("extensions")}>
      {open === "extensions" ? <Extensions eventId={eventId} stage={saved} timezone={timezone} /> : null}</CollapsibleSection>
  </div>;
}

function Extensions({ eventId, stage, timezone }: { eventId: number; stage: SavedStage & { id: number }; timezone: string }) {
  const { extend } = useStageCommands(eventId, stage.id);
  const [team, setTeam] = useState<PickerOption | null>(null); const [until, setUntil] = useState<string | null>(null); const [reason, setReason] = useState("");
  useUnsavedWork([until, reason].some(Boolean));
  return <div className="grid gap-3">
    <ul className="grid gap-1 text-sm">{(stage.extensions ?? []).map(row => <li key={row.id}>{row.team_name
      ? t`${ph({ teamName: row.team_name })}: until ${ph({ deadlineText: deadlineText(row.until, timezone) })}. ${ph({ reason: row.reason })}`
      : t`Team ${ph({ teamId: row.team_id })}: until ${ph({ deadlineText: deadlineText(row.until, timezone) })}. ${ph({ reason: row.reason })}`}</li>)}</ul>
    <form className="grid gap-3 md:grid-cols-3" onSubmit={event => { event.preventDefault();
      if (team && until) extend.mutate({ team_id: team.id, until, reason }, { onSuccess: () => { setTeam(null); setUntil(null); setReason(""); } }); }}>
      <TeamPicker eventId={eventId} label={t`Team`} value={team} onChange={setTeam} />
      <EventTimeInput label={t`New deadline`} timeZone={timezone} required value={until} onChange={setUntil} />
      <Field label={t`Reason`}><input className="desk-input min-h-11" required maxLength={1000} value={reason} onChange={e => setReason(e.target.value)} /></Field>
      <button type="submit" className="desk-button min-h-11 justify-self-start" disabled={extend.isPending || !team || !until}>{t`Extend this team's deadline`}</button>
    </form>
    <p className="text-sm text-muted">{t`Work submitted after the stage deadline is still marked late.`}</p>
    {extend.error ? <ErrorText message={stageErrorMessage(extend.error)} /> : null}
  </div>;
}
