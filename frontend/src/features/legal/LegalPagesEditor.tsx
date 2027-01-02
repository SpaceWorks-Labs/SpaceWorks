import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ConfirmDialog, ErrorBlock, ErrorText, SegmentedControl, SettingsRow, StatusPill } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { formatDateTime } from "../../lib/format";
import { LegalMarkdown } from "./LegalMarkdown";
import { LEGAL_SLUGS, legalTitle, type LegalPageBody, type LegalSlug } from "./legalApi";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { ChangedElsewhereNote } from "../../components/ui/ChangedElsewhereNote";
import { useServerDraft } from "../../lib/useServerDraft";
import { useUnsavedChanges } from "../events/stagedForms/UnsavedChanges";

/**
 * Edit /privacy and /terms (parity A13). `platform`: the operator's text for every space (superadmin);
 * DELETE returns it to the shipped default. `space`: this space's own text; saving it blank clears it,
 * so its visitors see the platform text again. Markdown only; raw HTML is never rendered.
 */
export function LegalPagesEditor({ scope }: { scope: { kind: "platform" } | { kind: "space"; makerspaceId: number } }) {
  const [slug, setSlug] = useState<LegalSlug>("privacy");
  const [dirty, setDirty] = useState(false);
  const [leaveTo, setLeaveTo] = useState<LegalSlug | null>(null);
  return <div className="grid gap-4 py-4">
    <SegmentedControl label={t`Page`} value={slug} onChange={value => { if (value === slug) return; if (dirty) setLeaveTo(value as LegalSlug); else setSlug(value as LegalSlug); }}
      options={LEGAL_SLUGS.map(value => ({ value, label: legalTitle(value) }))} />
    <LegalPageForm key={`${scope.kind}/${scope.kind === "space" ? scope.makerspaceId : ""}/${slug}`} slug={slug} scope={scope} onDirtyChange={setDirty} />
    <ConfirmDialog open={leaveTo !== null} tone="danger" title={t`Leave without saving?`} message={t`Your changes to this page are not saved. They will be lost.`}
      confirmLabel={t`Discard changes`} cancelLabel={t`Keep editing`} onCancel={() => setLeaveTo(null)}
      onConfirm={() => { if (leaveTo) setSlug(leaveTo); setLeaveTo(null); }} />
  </div>;
}

const SOURCE_LABEL = (): Record<LegalPageBody["source"], string> => ({
  space: t`This space's own text`, platform: t`Platform text`, default: t`Shipped default`,
});

function LegalPageForm({ slug, scope, onDirtyChange }: { slug: LegalSlug; scope: Parameters<typeof LegalPagesEditor>[0]["scope"];
  onDirtyChange: (dirty: boolean) => void }) {
  const client = useQueryClient();
  const fieldId = useId();
  const path = scope.kind === "platform" ? `/admin/platform/legal-pages/${slug}` : `/admin/makerspace/${scope.makerspaceId}/legal-pages/${slug}`;
  const key = ["legal-page-editor", scope.kind, scope.kind === "space" ? scope.makerspaceId : 0, slug];
  const page = useQuery({ queryKey: key, queryFn: () => staffRequest<LegalPageBody>(path), retry: false });
  const [preview, setPreview] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [resetOf, setResetOf] = useState<Pick<LegalPageBody, "updated_at" | "language">>();
  const own = scope.kind === "platform" ? page.data?.source === "platform" : page.data?.source === "space";
  // A space starts from blank (blank = use the platform text); the operator starts from what visitors see.
  const initial = page.data ? (own || scope.kind === "platform" ? page.data.markdown : "") : "";
  const { value: draft, set: setDraft, reset: followServer, changedElsewhere } = useServerDraft(initial);
  const refresh = () => Promise.all([client.invalidateQueries({ queryKey: key }), client.invalidateQueries({ queryKey: ["legal-page", slug] })]);
  // What this text was edited from: the server refuses the save (409 `stale_version`) when someone saved the page since. The
  // text on screen without an own page is not a saved one, so it counts as none (screens-04-r4 F5).
  const readAt = own ? page.data?.updated_at ?? null : null;
  // The operator may see the text of one language only: that one is saved or removed, not the one for every language (r5 F2).
  const language = scope.kind === "platform" && own ? { language: page.data!.language } : {};
  const save = useMutation({ mutationFn: (shownAt: string | null) => staffRequest<LegalPageBody>(path, { method: "PUT", body: JSON.stringify({ markdown: draft, expected_updated_at: shownAt, ...language }) }),
    onSuccess: data => { client.setQueryData(key, data); followServer(); void refresh(); } });
  // Both dialogs remove the text that was on screen when they opened: a newer one can only be removed after it was shown
  // (r5 F2, r6 F1).
  const reset = useMutation({ mutationFn: () => staffRequest<void>(`${path}?${new URLSearchParams({
    language: resetOf?.language ?? "", ...(resetOf?.updated_at ? { expected_updated_at: resetOf.updated_at } : {}) })}`, { method: "DELETE" }), onSuccess: () => { setConfirmReset(false); followServer(); void refresh(); } });
  const dirty = draft !== initial;
  useUnsavedChanges(dirty, onDirtyChange);
  // The imprint has no shipped text, so the start page simply has none and no link to it (persona-fx-setup-r3 F7).
  const noImprint = scope.kind === "platform" && slug === "imprint" && page.isSuccess && !page.data.markdown.trim();
  const blankPlatform = scope.kind === "platform" && !draft.trim();
  const canSave = Boolean(page.data) && dirty && !save.isPending && !reset.isPending && !blankPlatform;
  const clearing = scope.kind === "space" && own && !draft.trim();
  const submit = () => { if (clearing) { setResetOf(page.data); setConfirmReset(true); } else save.mutate(readAt); };
  const errors = placeFieldErrors(save.error, ["markdown"]);
  return <SettingsRow label={legalTitle(slug)} htmlFor={fieldId}
    helper={scope.kind === "platform" ? t`Shown on every space that has not written its own. Markdown: # headings, lists, **bold** and links.`
      : t`Leave blank to show the platform's text. Markdown: # headings, lists, **bold** and links.`}>
    <form className="grid min-w-0 gap-3" data-settings-unsaved={dirty ? "" : undefined} onSubmit={event => { event.preventDefault(); if (canSave) submit(); }}>
      {page.data ? <div className="flex flex-wrap items-center gap-2">
        <StatusPill label={SOURCE_LABEL()[page.data.source]} tone={own ? "success" : "neutral"} />
        {page.data.updated_at && own ? <span className="text-sm text-muted">{t`Saved ${ph({ updatedAt: formatDateTime(page.data.updated_at) })}`}</span> : null}
      </div> : null}
      {page.error ? <ErrorBlock error={page.error} onRetry={() => { void page.refetch(); }} /> : null}
      <SegmentedControl label={t`Editor view`} value={preview ? "preview" : "write"} onChange={value => setPreview(value === "preview")}
        options={[{ value: "write", label: t`Write` }, { value: "preview", label: t`Preview` }]} />
      {preview ? <div className="rounded-control border border-line bg-panel p-4">{draft.trim() ? <LegalMarkdown body={draft} />
        : <p className="text-sm text-muted">{scope.kind === "space" ? t`Visitors see the platform's text.` : t`Nothing to preview yet.`}</p>}</div>
        : <textarea id={fieldId} className="desk-input code-text min-h-72 text-sm" value={draft} maxLength={50000} disabled={!page.data || save.isPending || reset.isPending}
          aria-invalid={Boolean(errors.on("markdown")) || undefined} aria-describedby={errors.on("markdown") ? `${fieldId}-error` : undefined}
          placeholder={scope.kind === "space" ? page.data?.markdown : undefined} onChange={event => { setDraft(event.target.value); save.reset(); }} />}
      {noImprint ? <p className="text-sm text-warn-ink">{t`Visitors see no imprint on the start page until you write one.`}</p> : null}
      {blankPlatform && !noImprint ? <p className="text-sm text-muted">{t`Write the page, or return it to the shipped default.`}</p> : null}
      {errors.on("markdown") ? <p id={`${fieldId}-error`} className="text-sm text-danger">{errors.on("markdown")}</p> : null}
      <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
      {errors.general && !confirmReset ? <ErrorText message={errors.general} onRetry={canSave && isRetryable(save.error) ? submit : undefined} /> : null}
      {save.isSuccess && !dirty ? <LiveStatus className="text-sm text-muted">{t`Saved. Visitors see the new text now.`}</LiveStatus> : null}
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="desk-button-primary" disabled={!canSave}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save page`}</button>
        {dirty ? <button type="button" className="desk-button" onClick={() => { followServer(); save.reset(); }}>{t`Discard`}</button> : null}
        {scope.kind === "platform" && own ? <button type="button" className="desk-button" disabled={save.isPending || reset.isPending} onClick={() => { reset.reset(); setResetOf(page.data); setConfirmReset(true); }}>{t`Return to the shipped default`}</button> : null}
      </div>
    </form>
    <ConfirmDialog open={confirmReset} title={clearing ? t`Use the platform's text?` : t`Return to the shipped default?`}
      message={clearing ? t`This removes the space's saved text. Visitors will see the platform's text.`
        : t`Your text for this page is removed. Spaces without their own text show the default again.`}
      confirmLabel={clearing ? t`Use platform text` : t`Use the default`} tone="danger"
      pending={clearing ? save.isPending : reset.isPending} error={clearing ? save.error : reset.error} onCancel={() => setConfirmReset(false)}
      onConfirm={() => { if (clearing) save.mutate(resetOf?.updated_at ?? null, { onSuccess: () => setConfirmReset(false) }); else reset.mutate(); }} />
  </SettingsRow>;
}
