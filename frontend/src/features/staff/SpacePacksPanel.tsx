import { ph, t } from "@lingui/core/macro";
import { SettingsRow } from "../../components/ui";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Field } from "../../components/ui";
import { SpacePackProfilePicker } from "./SpacePackProfilePicker";
import { exportSpacePack, importSpacePack, savePackProfile, type PackPreview, type SpacePack } from "./spacePacksApi";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function SpacePacksPanel({ makerspaceId, isSuperadmin }: { makerspaceId: number; isSuperadmin: boolean }) {
  const queries = useQueryClient();
  const [source, setSource] = useState("");
  const [preview, setPreview] = useState<PackPreview | null>(null);
  const [profileName, setProfileName] = useState("");
  const [profileId, setProfileId] = useState<number | "">("");
  const [message, setMessage] = useState("");
  const [inputError, setInputError] = useState("");
  const setPack = (text: string) => { setSource(text); setPreview(null); setMessage(""); setInputError(""); };
  const parse = (): SpacePack => {
    try { return JSON.parse(source) as SpacePack; }
    catch { throw new Error(t`Enter valid JSON or export a pack first.`); }
  };
  const exportPack = useMutation({ mutationFn: () => exportSpacePack(makerspaceId),
    onSuccess: (pack) => setPack(JSON.stringify(pack, null, 2)) });
  const previewPack = useMutation({ mutationFn: () => importSpacePack(makerspaceId, parse()),
    onSuccess: (result) => { setPreview(result); setMessage(t`Preview ready. No configuration changed.`); } });
  const applyPack = useMutation({
    mutationFn: () => importSpacePack(makerspaceId, parse(), preview?.base_checksum),
    onSuccess: () => {
      setPreview(null); setMessage(t`Pack applied.`);
      // A pack can affect multiple domain caches. Refresh all active server-state
      // queries once rather than maintaining a second list of every settings key.
      void queries.invalidateQueries();
    },
    onError: () => setPreview(null),
  });
  const saveProfile = useMutation({ mutationFn: () => savePackProfile(profileName.trim(), parse()),
    onSuccess: () => { setMessage(t`Install profile saved.`); void queries.invalidateQueries({ queryKey: ["space-pack-profiles"] }); } });
  const pending = exportPack.isPending || previewPack.isPending || applyPack.isPending || saveProfile.isPending;
  const error = inputError || exportPack.error?.message || previewPack.error?.message || applyPack.error?.message || saveProfile.error?.message;
  return <SettingsRow label={t`Space packs`} helper={t`Copy configuration between spaces. Packs contain policies, templates and catalogue definitions. Item templates start with zero stock. Review template text before sharing a pack.`}><div className="@container grid min-w-0 gap-4">
    <button type="button" className="desk-button justify-self-start" disabled={pending} onClick={() => exportPack.mutate()}>{t`Export configuration`}</button>
    <Field label={t`Space pack JSON`}>
      <textarea className="desk-input min-h-48 w-full code-text text-base md:text-xs" value={source} disabled={pending}
        onChange={(event) => setPack(event.target.value)} />
    </Field>
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button" disabled={pending || !source.trim()} onClick={() => { setPreview(null); previewPack.mutate(); }}>{t`Preview import`}</button>
      <button type="button" className="desk-button-primary" disabled={pending || !preview || !preview.changes.length} onClick={() => applyPack.mutate()}>{t`Apply reviewed pack`}</button>
      <button type="button" className="desk-button" disabled={pending || !source.trim()} onClick={() => {
        try {
          const url = URL.createObjectURL(new Blob([JSON.stringify(parse(), null, 2)], { type: "application/json" }));
          const anchor = document.createElement("a"); anchor.href = url; anchor.download = "space-pack.json"; anchor.click(); URL.revokeObjectURL(url);
        } catch (failure) { setInputError((failure as Error).message); }
      }}>{t`Download JSON`}</button>
    </div>
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
    {message ? <LiveStatus className="text-sm text-ink">{message}</LiveStatus> : null}
    {preview ? <div className="grid gap-2">
      <p className="text-sm">{t`${ph({ changesCount: preview.changes.length })} changes. Entries absent from the pack are retained.`}</p>
      {preview.changes.map((change) => <details key={`${change.section}/${change.key}`} className="min-w-0 text-sm">
        <summary>{change.section}: {change.key}</summary>
        <div className="grid gap-2 @md:grid-cols-2">
          <pre className="overflow-auto whitespace-pre-wrap break-all rounded border border-line p-2">{t`Before: ${ph({ stringify: JSON.stringify(change.before, null, 2) })}`}</pre>
          <pre className="overflow-auto whitespace-pre-wrap break-all rounded border border-line p-2">{t`After: ${ph({ stringify: JSON.stringify(change.after, null, 2) })}`}</pre>
        </div>
      </details>)}
    </div> : null}
    {isSuperadmin ? <div className="grid gap-3 border-t border-line pt-3">
      <SpacePackProfilePicker value={profileId} disabled={pending} onChange={(profile) => {
        setProfileId(profile?.id ?? ""); if (profile) setPack(JSON.stringify(profile.pack, null, 2));
      }} />
      <Field label={t`New install profile name`}><input className="desk-input w-full" value={profileName} maxLength={120}
        disabled={pending} onChange={(event) => setProfileName(event.target.value)} /></Field>
      <button type="button" className="desk-button justify-self-start" disabled={pending || !profileName.trim() || !source.trim()}
        onClick={() => saveProfile.mutate()}>{t`Save platform profile`}</button>
    </div> : null}
  </div></SettingsRow>;
}
