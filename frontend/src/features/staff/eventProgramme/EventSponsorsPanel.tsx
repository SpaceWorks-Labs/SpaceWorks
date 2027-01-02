import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ActionControl, Card, ConfirmDialog, ErrorBlock, Field, Pagination } from "../../../components/ui";
import { LogoLoader } from "../../../components/LogoLoader";
import { isSurfaceOff, isRetryable } from "../../../lib/api/errors";
import { errorText, useProgrammeCommand, useProgrammeList } from "../../events/contributions/api";
import type { Aggregate, EventScope } from "../../events/contributions/types";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { useUnsavedForm } from "../../../lib/unsavedWork";

type Sponsor = Aggregate & { label: string; active: boolean; track_ids: number[] };
type Track = Aggregate & { name: string };

export function EventSponsorsPanel({ scope, programme }: { scope: EventScope; programme: boolean }) {
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Sponsor | "new" | null>(null);
  const sponsors = useProgrammeList<Sponsor>(scope, "admin", "/sponsors/", page);
  useStepBackPage(sponsors, page, setPage);
  return <Card>
    <ActionControl action={{ label: t`Add sponsor`, onClick: () => setEditing("new") }} />
    {editing ? <SponsorEditor key={editing === "new" ? editing : editing.id} scope={scope}
      programme={programme} sponsor={editing === "new" ? undefined : editing}
      onClose={() => setEditing(null)} onDeleted={() => {
        setPage(1);
        setEditing(null);
      }} /> : null}
    {sponsors.isPending ? <LogoLoader label={t`Loading event sponsors…`} /> : null}
    {sponsors.error ? <ErrorBlock error={sponsors.error} onRetry={isRetryable(sponsors.error) ? () => { void sponsors.refetch(); } : undefined} /> : null}
    {sponsors.data?.count === 0 ? <p className="mt-3 text-muted">{t`No event sponsors yet.`}</p> : null}
    <ul className="divide-y divide-line">
      {sponsors.data?.results.map(sponsor => <li key={sponsor.id} className="flex flex-wrap items-center justify-between gap-3 py-2">
        <span className="break-words font-semibold">{sponsor.label}
          {!sponsor.active ? <span className="ml-2 text-sm font-normal text-muted">{t`Inactive`}</span> : null}
        </span>
        <ActionControl action={{ label: t`Edit ${ph({ sponsorLabel: sponsor.label })}`, onClick: () => setEditing(sponsor) }} />
      </li>)}
    </ul>
    {sponsors.data && sponsors.data.count > 24 ? <Pagination page={page} pageSize={24} count={sponsors.data.count}
      totalPages={Math.ceil(sponsors.data.count / 24)}
      onChange={setPage} /> : null}
  </Card>;
}

function SponsorEditor({ scope, sponsor, programme, onClose, onDeleted }: {
  scope: EventScope; sponsor?: Sponsor; programme: boolean; onClose: () => void; onDeleted: () => void;
}) {
  const [label, setLabel] = useState(sponsor?.label ?? "");
  const [active, setActive] = useState(sponsor?.active ?? true);
  const [tracks, setTracks] = useState(sponsor?.track_ids ?? []);
  const [tracksChanged, setTracksChanged] = useState(false);
  useUnsavedForm([label, active, tracks]);
  const [trackPage, setTrackPage] = useState(1);
  const [deleting, setDeleting] = useState(false);
  const options = useProgrammeList<Track>(scope, "admin", "/tracks/", trackPage, false, programme);
  useStepBackPage(options, trackPage, setTrackPage);
  const command = useProgrammeCommand(scope, "admin");
  const path = sponsor ? `/sponsors/${sponsor.id}/` : "/sponsors/";
  const version = sponsor?.version ?? 0;
  return <div className="my-4 rounded-control border border-line p-4">
    <h3 className="font-semibold">{sponsor ? t`Edit event sponsor` : t`Add event sponsor`}</h3>
    <form className="mt-3 grid gap-3" onSubmit={event => {
      event.preventDefault();
      if (command.isPending || !label.trim()) return;
      command.mutate({ path, version, method: sponsor ? "PATCH" : "POST",
        fields: { label: label.trim(), active, ...(tracksChanged ? { track_ids: tracks } : {}) } },
      { onSuccess: onClose });
    }}>
      <Field label={t`Sponsor name`}><input className="desk-input" value={label} required maxLength={200}
        onChange={event => setLabel(event.target.value)} /></Field>
      <label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={active}
        onChange={event => setActive(event.target.checked)} />{t`Active sponsor`}</label>
      {programme && options.isPending ? <LogoLoader label={t`Loading event tracks…`} /> : null}
      {options.error && !isSurfaceOff(options.error) ? <ErrorBlock error={options.error}
        onRetry={isRetryable(options.error) ? () => { void options.refetch(); } : undefined} /> : null}
      {options.data?.count ? <fieldset>
        <legend className="font-semibold">{t`Sponsor tracks`}</legend>
        {options.data.results.map(track => <label key={track.id} className="flex min-h-11 items-center gap-2">
          <input type="checkbox" checked={tracks.includes(track.id)} onChange={event => {
            setTracks(event.target.checked ? [...tracks, track.id] : tracks.filter(id => id !== track.id));
            setTracksChanged(true);
          }} />{track.name}
        </label>)}
        {options.data.count > 24 ? <Pagination page={trackPage} pageSize={24} count={options.data.count}
          totalPages={Math.ceil(options.data.count / 24)}
          onChange={setTrackPage} /> : null}
      </fieldset> : null}
      {command.error && !deleting ? <p role="alert" className="text-sm text-danger">{errorText(command.error)}</p> : null}
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="desk-button-primary" disabled={command.isPending || !label.trim()}>{t`Save sponsor`}</button>
        <button type="button" className="desk-button" disabled={command.isPending} onClick={onClose}>{t`Cancel`}</button>
        {sponsor ? <button type="button" className="desk-button-danger-outline" disabled={command.isPending}
          onClick={() => { command.reset(); setDeleting(true); }}>{t`Delete sponsor`}</button> : null}
      </div>
    </form>
    {sponsor && <ConfirmDialog open={deleting} title={t`Delete sponsor`} tone="danger"
      message={t`Delete ${ph({ sponsorLabel: sponsor.label })} and its event track links?`} confirmLabel={t`Delete sponsor`}
      pending={command.isPending} error={command.error ? new Error(errorText(command.error)) : undefined}
      onCancel={() => { command.reset(); setDeleting(false); }}
      onConfirm={() => command.mutate({ path: `${path}?expected_version=${version}`, version, method: "DELETE" },
        { onSuccess: onDeleted })} />}
  </div>;
}
