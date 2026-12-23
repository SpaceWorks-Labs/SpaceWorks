import { LogoLoader } from "../../components/LogoLoader";
import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useEffect, useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Callout, ErrorText, Field, Modal, SegmentedControl } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { presenceApi, presenceKeys, usePresenceMutations, type PresenceStartInput } from "./api";
import { LOCATION_FAILURE_TEXT, locationPermission, readLocation, type LocationFailure } from "./location";
import { presenceErrorText, presetLabel, staffAlternative, presenceStatusLabels } from "./presenceCopy";

export type PresenceCheckInSheetProps = {
  slug: string; open: boolean; onClose: () => void; presets: number[];
  /** An active member here may work or visit; anyone else checks in as a guest (server-enforced). */
  member: boolean;
  /** A staff-issued claim session cannot read or edit durable display preferences. */
  claim?: boolean;
  /** The makerspace has a configured geofence; without one, self check-in is always refused. */
  selfCheckIn: boolean;
  /** undefined = not yet known (no session seen); the server still applies the real rule. */
  optOutAllowed?: boolean;
  hiddenFromScreens?: boolean;
};

type Phase = { kind: "idle" } | { kind: "locating" } | { kind: "failed"; reason: LocationFailure };

export function PresenceCheckInSheet({ slug, open, onClose, presets, member, claim = false, selfCheckIn, optOutAllowed, hiddenFromScreens }: PresenceCheckInSheetProps) {
  const { start } = usePresenceMutations(slug);
  const reasonId = useId();
  const [minutes, setMinutes] = useState(() => presets.includes(120) ? 120 : presets[0]);
  const [status, setStatus] = useState<"working" | "visiting">("visiting");
  const [projectId, setProjectId] = useState<number | null>(null);
  const [hide, setHide] = useState<boolean | null>(null);
  const [phase, setPhase] = useState<Phase>({ kind: "idle" });
  const [blocked, setBlocked] = useState(false);
  const projects = useQuery({ queryKey: presenceKeys.projects(slug), queryFn: () => presenceApi.projects(slug), enabled: open && selfCheckIn && member, retry: false });
  const offerPersonalOptOut = !hiddenFromScreens && optOutAllowed !== false;
  const preference = useQuery({ queryKey: presenceKeys.preference(slug), queryFn: () => presenceApi.preference(slug), enabled: open && selfCheckIn && !claim && offerPersonalOptOut, retry: false });
  useEffect(() => {
    if (!open || !selfCheckIn) return;
    let live = true;
    void locationPermission().then((state) => { if (live) setBlocked(state === "denied"); });
    return () => { live = false; };
  }, [open, selfCheckIn]);
  const projectRows = projects.data?.results ?? [];
  // A claim session has no saved choice to read; everyone else chooses only once theirs is on screen (decision 2207).
  const choiceKnown = claim || preference.isSuccess;
  const hideValue = hide ?? preference.data?.hide_on_display ?? false;
  const needsProject = member && status === "working" && projectId === null;
  const close = () => { setPhase({ kind: "idle" }); start.reset(); onClose(); };

  const submit = async () => {
    start.reset();
    setPhase({ kind: "locating" });
    const outcome = await readLocation();
    if (!outcome.ok) { setPhase({ kind: "failed", reason: outcome.reason }); return; }
    setPhase({ kind: "idle" });
    const input: PresenceStartInput = { duration_minutes: minutes, ...outcome.reading,
      status: member ? status : "guest", ...(member && status === "working" ? { project_id: projectId } : {}),
      // Untouched, the server keeps the saved choice; sending our guess would overwrite it (screens-09 F4).
      ...(offerPersonalOptOut && choiceKnown && hide !== null ? { hide_on_display: hide } : {}) };
    start.mutate(input, { onSuccess: close });
  };

  const failure = phase.kind === "failed" ? LOCATION_FAILURE_TEXT[phase.reason] : blocked && phase.kind === "idle" && !start.error ? LOCATION_FAILURE_TEXT.denied : null;
  const serverError = start.error ? presenceErrorText(start.error) : null;
  const busy = phase.kind === "locating" || start.isPending;
  const disabledReason = selfCheckIn && needsProject ? t`Choose one of your projects.` : undefined;
  const staffHelp = staffAlternative();

  return <Modal open={open} onClose={close} busy={busy} title={t`Check in`} footer={<div className="flex flex-wrap justify-end gap-3">
    <button type="button" className="desk-button" onClick={close} disabled={busy}>{t`Cancel`}</button>
    {selfCheckIn ? <button type="button" className="desk-button-brand" disabled={busy || Boolean(disabledReason)} aria-describedby={disabledReason ? reasonId : undefined} onClick={() => void submit()}>
      {phase.kind === "locating" ? t`Finding your location…` : start.isPending ? t`Checking in…` : t`Check in`}</button> : null}
  </div>}>
    <div className="grid gap-5">
      {!selfCheckIn ? <Callout size="inline" tone="warn" lead={t`Self check-in isn't set up here.`} body={staffHelp} /> : <>
        <p className="text-sm text-muted">{t`We use your location once to confirm you're inside the makerspace. It isn't stored.`}</p>
        <div className="grid gap-2"><span className="text-sm font-semibold text-ink">{t`How long are you staying?`}</span>
          <SegmentedControl fullWidth label={t`How long are you staying?`} value={String(minutes)} onChange={(value) => setMinutes(Number(value))}
            options={presets.map((value) => ({ value: String(value), label: presetLabel(value) }))} /></div>
        {member ? <div className="grid gap-2"><span className="text-sm font-semibold text-ink">{t`What are you here for?`}</span>
          <SegmentedControl fullWidth label={t`What are you here for?`} value={status} onChange={(value) => setStatus(value as "working" | "visiting")}
            options={[{ value: "working", label: presenceStatusLabels().working }, { value: "visiting", label: presenceStatusLabels().visiting }]} /></div>
          : <p className="text-sm text-muted"><Trans>You'll check in as a <strong className="text-ink">guest</strong>.</Trans></p>}
        {member && status === "working" ? <ProjectPicker loading={projects.isLoading} error={projects.isError} rows={projectRows} value={projectId} onChange={setProjectId} /> : null}
        {hiddenFromScreens ? <p className="text-sm text-muted">{t`Your check-in is hidden from public screens.`}</p>
          : optOutAllowed === false ? <p className="text-sm text-muted">{t`This space's “who's in” display shows names, and hiding yours isn't offered here.`}</p>
          : !choiceKnown ? preference.isError ? <ErrorText message={t`Couldn't load your saved display choice. You can still check in; your saved choice stays as it is.`}
              onRetry={isRetryable(preference.error) ? () => { void preference.refetch(); } : undefined} />
            : <LogoLoader label={t`Loading your saved display choice…`} size={48} className="min-h-11 py-3" />
          : <label className="flex min-h-11 items-start gap-3 text-sm"><input type="checkbox" role="switch" className="mt-0.5 h-5 w-5 accent-accent" checked={hideValue} onChange={(event) => setHide(event.target.checked)} />
            <span><span className="font-semibold text-ink">{t`Hide me on the display`}</span><span className="block text-muted">{optOutAllowed ? t`You'll appear as “A member” or “A guest”.` : t`Applies if this space lets people hide their name; you'll see the outcome after checking in.`}</span></span></label>}
        {disabledReason ? <p id={reasonId} className="text-sm text-muted">{disabledReason}</p> : null}
        {failure ? <div role="alert"><Callout size="inline" tone="warn" lead={failure} body={staffHelp} /></div> : null}
        {serverError ? <div role="alert"><Callout size="inline" tone="danger" lead={serverError.text} body={serverError.staffRoute ? staffHelp : undefined} /></div> : null}
      </>}
    </div>
  </Modal>;
}

function ProjectPicker({ loading, error, rows, value, onChange }: { loading: boolean; error: boolean;
  rows: { id: number; title: string; public_visible: boolean }[]; value: number | null; onChange: (id: number | null) => void }) {
  if (loading) return <LogoLoader label={t`Loading your projects…`} size={48} className="min-h-16 py-3" />;
  if (error) return <p role="alert" className="text-sm text-danger">{t`Couldn't load your projects. Choose Visiting, or retry later.`}</p>;
  if (!rows.length) return <p className="text-sm text-muted">{t`You have no projects on your profile yet. Add one to your profile, or check in as Visiting.`}</p>;
  return <Field label={t`Which project?`} hint={t`Private projects are never named on the display.`}>
    <select className="desk-input max-w-full" value={value ?? ""} onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}>
      <option value="">{t`Choose a project`}</option>
      {rows.map((row) => <option key={row.id} value={row.id}>{row.public_visible ? row.title : t`${ph({ title: row.title })} (private)`}</option>)}
    </select>
  </Field>;
}
