import { ph, plural, t } from "@lingui/core/macro";
import { ConfirmDialog, SettingsRow } from "../../components/ui";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Field } from "../../components/ui";
import { SpacePackProfilePicker } from "./SpacePackProfilePicker";
import { exportSpacePack, importSpacePack, packSectionLabel, savePackProfile, type PackPreview, type SpacePack } from "./spacePacksApi";
import { agreementIn, liftsStaffLimits, type LimitAgreement } from "./units/limitRelease";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

export function SpacePacksPanel({ makerspaceId, isSuperadmin }: { makerspaceId: number; isSuperadmin: boolean }) {
  const queries = useQueryClient();
  const [source, setSource] = useState("");
  const [preview, setPreview] = useState<PackPreview | null>(null);
  const [profileName, setProfileName] = useState("");
  const [profileId, setProfileId] = useState<number | "">("");
  const [message, setMessage] = useState("");
  const [inputError, setInputError] = useState("");
  // An exported or applied pack is on the server; only text typed or pasted since then can be lost.
  const [kept, setKept] = useState("");
  useUnsavedWork(Boolean(profileName) || Boolean(source) && source !== kept);
  const setPack = (text: string) => { setSource(text); setPreview(null); setMessage(""); setInputError(""); };
  const parse = (): SpacePack => {
    try { return JSON.parse(source) as SpacePack; }
    catch { throw new Error(t`Enter valid JSON or export a pack first.`); }
  };
  const exportPack = useMutation({ mutationFn: () => exportSpacePack(makerspaceId),
    onSuccess: (pack) => { const text = JSON.stringify(pack, null, 2); setPack(text); setKept(text); } });
  const previewPack = useMutation({ mutationFn: () => importSpacePack(makerspaceId, parse()),
    onSuccess: (result) => { setPreview(result); setMessage(t`Preview ready. No configuration changed.`); } });
  const applyPack = useMutation({
    mutationFn: (confirmed?: LimitAgreement) => importSpacePack(makerspaceId, parse(), preview?.base_checksum, confirmed),
    onSuccess: () => {
      setPreview(null); setKept(source); setMessage(t`Pack applied.`);
      // A pack can affect multiple domain caches. Refresh all active server-state
      // queries once rather than maintaining a second list of every settings key.
      void queries.invalidateQueries();
    },
    // Decision 2200: a pack that lifts a limit on staff is refused until a person agreed; the preview stays for that answer.
    onError: error => { if (!liftsStaffLimits(error)) setPreview(null); },
  });
  const staffLimits = liftsStaffLimits(applyPack.error) ? applyPack.error : null;
  const saveProfile = useMutation({ mutationFn: () => savePackProfile(profileName.trim(), parse()),
    onSuccess: () => { setKept(source); setProfileName(""); setMessage(t`Install profile saved.`); void queries.invalidateQueries({ queryKey: ["space-pack-profiles"] }); } });
  // F20: each press answers for itself; the last failure does not stand beside a new action.
  const fresh = () => { exportPack.reset(); previewPack.reset(); applyPack.reset(); saveProfile.reset(); setInputError(""); setMessage(""); };
  const pending = exportPack.isPending || previewPack.isPending || applyPack.isPending || saveProfile.isPending;
  const error = inputError || exportPack.error?.message || previewPack.error?.message || (staffLimits ? "" : applyPack.error?.message) || saveProfile.error?.message;
  return <SettingsRow label={t`Space packs`} helper={t`Copy configuration between spaces. Packs contain policies, templates and catalogue definitions. Item templates start with zero stock. Review template text before sharing a pack.`}><div className="@container grid min-w-0 gap-4">
    <button type="button" className="desk-button justify-self-start" disabled={pending} onClick={() => { fresh(); exportPack.mutate(); }}>{t`Export configuration`}</button>
    <Field label={t`Space pack JSON`}>
      <textarea className="desk-input min-h-48 w-full code-text text-base md:text-xs" value={source} disabled={pending}
        onChange={(event) => { fresh(); setPack(event.target.value); }} />
    </Field>
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button" disabled={pending || !source.trim()} onClick={() => { fresh(); setPreview(null); previewPack.mutate(); }}>{t`Preview import`}</button>
      <button type="button" className="desk-button-primary" disabled={pending || !preview || !preview.changes.length} onClick={() => { fresh(); applyPack.mutate(undefined); }}>{t`Apply reviewed pack`}</button>
      <button type="button" className="desk-button" disabled={pending || !source.trim()} onClick={() => {
        fresh();
        try {
          const url = URL.createObjectURL(new Blob([JSON.stringify(parse(), null, 2)], { type: "application/json" }));
          const anchor = document.createElement("a"); anchor.href = url; anchor.download = "space-pack.json"; anchor.click(); URL.revokeObjectURL(url);
        } catch (failure) { setInputError((failure as Error).message); }
      }}>{t`Download JSON`}</button>
    </div>
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
    {message ? <LiveStatus className="text-sm text-ink">{message}</LiveStatus> : null}
    {preview ? <div className="grid gap-2">
      <p className="text-sm">{plural(ph({ changesCount: preview.changes.length }), { one: "# change. Entries that are not in the pack are kept.", other: "# changes. Entries that are not in the pack are kept." })}</p>
      {preview.changes.map((change) => <details key={`${change.section}/${change.key}`} className="min-w-0 text-sm">
        <summary>{packSectionLabel(change.section)}: {change.key}</summary>
        <div className="grid gap-2 @md:grid-cols-2">
          <pre tabIndex={0} className="overflow-auto whitespace-pre-wrap break-all rounded border border-line p-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">{t`Before: ${ph({ previousValue: JSON.stringify(change.before, null, 2) })}`}</pre>
          <pre tabIndex={0} className="overflow-auto whitespace-pre-wrap break-all rounded border border-line p-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">{t`After: ${ph({ newValue: JSON.stringify(change.after, null, 2) })}`}</pre>
        </div>
      </details>)}
    </div> : null}
    {isSuperadmin ? <div className="grid gap-3 border-t border-line pt-3">
      <SpacePackProfilePicker value={profileId} disabled={pending} onChange={(profile) => {
        setProfileId(profile?.id ?? ""); if (profile) { const text = JSON.stringify(profile.pack, null, 2); setPack(text); setKept(text); }
      }} />
      <Field label={t`New install profile name`}><input className="desk-input w-full" value={profileName} maxLength={120}
        disabled={pending} onChange={(event) => setProfileName(event.target.value)} /></Field>
      <button type="button" className="desk-button justify-self-start" disabled={pending || !profileName.trim() || !source.trim()}
        onClick={() => { fresh(); saveProfile.mutate(); }}>{t`Save platform profile`}</button>
    </div> : null}
    <ConfirmDialog open={staffLimits !== null} tone="danger" title={t`Lift the limits on staff?`} message={staffLimits?.detail ?? ""} confirmLabel={t`Apply reviewed pack`}
      pending={applyPack.isPending} onCancel={() => applyPack.reset()} onConfirm={() => applyPack.mutate(staffLimits ? agreementIn(staffLimits) : undefined)} />
  </div></SettingsRow>;
}
