import { t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { ActionControl, ErrorText, RelativeTime } from "../../components/ui";
import { adminDisplayApi, type AdminDisplay } from "./api";
import { anthiasApi, type AnthiasPlayer } from "./anthiasApi";
import { DisplayConfigFields, displayConfigFields, displayConfigProblems, draftOf, toInput } from "./DisplayConfigFields";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { DisplayPreview } from "./DisplayPreview";
import { ScreenLinkBlock } from "./ScreenLinkBlock";

function PlayerChoice({ players, chosen, busy, onChange }: { players: AnthiasPlayer[]; chosen: number[]; busy: boolean; onChange: (ids: number[]) => void }) {
  if (!players.length) return null;
  return <fieldset className="grid gap-1" disabled={busy}><legend className="text-sm font-semibold text-ink">{t`Show on these Anthias players`}</legend>
    {players.map((player) => <label key={player.id} className="flex min-h-11 items-center gap-3 text-sm">
      <input type="checkbox" className="h-5 w-5 accent-accent" checked={chosen.includes(player.id)}
        onChange={(e) => onChange(e.target.checked ? [...chosen, player.id] : chosen.filter((id) => id !== player.id))} />{player.name}
    </label>)}
  </fieldset>;
}

/** `issuedUrl` is the address from this page's provision or New address response; lists never carry it (L-D3). */
export function DisplayRow({ makerspaceId, spaceName, row, players, onChanged, issuedUrl = "", onIssued }:
  { makerspaceId: number; spaceName: string; row: AdminDisplay; players: AnthiasPlayer[]; onChanged: () => void;
    issuedUrl?: string; onIssued?: (url: string) => void }) {
  const [draft, setDraft] = useState(() => draftOf(row));
  const save = useMutation({ mutationFn: () => adminDisplayApi.update(makerspaceId, row.id, toInput(draft)), onSuccess: onChanged });
  const unpair = useMutation({ mutationFn: () => adminDisplayApi.unpair(makerspaceId, row.id), onSuccess: onChanged });
  const rotate = useMutation({ mutationFn: () => adminDisplayApi.rotateLink(makerspaceId, row.id),
    onSuccess: (next) => { onIssued?.(next.url); onChanged(); } });
  const choose = useMutation({ mutationFn: (ids: number[]) => anthiasApi.setPlayers(makerspaceId, row.id, ids), onSuccess: onChanged });
  const error = save.error ?? unpair.error ?? rotate.error ?? choose.error;
  const errors = placeFieldErrors(error, save.error ? displayConfigFields : []);
  const valid = !Object.values(displayConfigProblems(draft)).some(Boolean) && draft.panels.length > 0;
  const busy = save.isPending || unpair.isPending || rotate.isPending || choose.isPending;
  return <li className="grid gap-3 rounded-xl border border-line bg-panel p-4">
    <p className="flex items-center justify-between gap-3"><span className="font-semibold">{row.name || t`Unnamed screen`}</span>
      {/* DEEP-UX-4: an offline screen says when it was last seen, so staff know whether to go and check it. */}
      <span className="text-sm text-muted">{row.online ? t`Online` : row.last_seen_at
        ? <Trans>Offline, last seen <RelativeTime date={row.last_seen_at} inline /></Trans> : t`Offline, never connected`}</span></p>
    <DisplayConfigFields draft={draft} setDraft={(next) => { if (!busy) { save.reset(); setDraft(next); } }} serverError={errors.on} />
    <DisplayPreview draft={draft} spaceName={spaceName} />
    {row.has_link ? <ScreenLinkBlock row={row} url={issuedUrl} busy={rotate.isPending} onRotate={() => rotate.mutate()} /> : null}
    {row.has_link ? <PlayerChoice players={players} chosen={row.player_ids} busy={busy} onChange={(ids) => choose.mutate(ids)} /> : null}
    {!row.has_link && (players.length > 0 || row.player_ids.length > 0) ? <div className="grid gap-2">
      <p className="text-sm text-muted">{t`Anthias needs a screen link. Create a screen link to show this display on an Anthias player.`}</p>
      {row.player_ids.length > 0 ? <div><ActionControl action={{ label: t`Remove Anthias assignments`,
        pending: choose.isPending, disabled: busy, onClick: () => choose.mutate([]) }} /></div> : null}
    </div> : null}
    {errors.general ? <ErrorText message={errors.general} onRetry={busy || !isRetryable(error) || save.error && !valid ? undefined : () => {
      if (save.error) save.mutate();
      else if (unpair.error) unpair.mutate();
      else if (rotate.error) rotate.mutate();
      else if (choose.variables) choose.mutate(choose.variables);
    }} /> : null}
    <div className="flex flex-wrap gap-2">
      <ActionControl primary action={{ label: t`Save changes`, pending: save.isPending, disabled: busy || !valid,
        disabledReason: t`Choose a section and check the display settings.`, onClick: () => save.mutate() }} />
      <ActionControl action={{ label: t`Unpair`, tone: "danger", pending: unpair.isPending, disabled: busy, onClick: () => unpair.mutate(),
        confirm: { title: t`Unpair this screen?`, message: t`The screen stops showing this space at once and shows a new pairing code.`, confirmLabel: t`Unpair` } }} />
    </div>
  </li>;
}
