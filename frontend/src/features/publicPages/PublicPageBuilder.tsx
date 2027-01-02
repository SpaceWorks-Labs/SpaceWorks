import { LogoLoader } from "../../components/LogoLoader";
import { t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState } from "react";
import { PageMetadata } from "../../components/PageMetadata";
import { useLayoutMedia } from "../../components/layouts/useLayoutMedia";
import { ConfirmDialog, ErrorBlock, StatusPill } from "../../components/ui";
import { hasBlankNumber } from "../../components/ui/NumberInput";
import { StructuredApiError } from "../../lib/api";
import { PageEditorAssets } from "./PageEditorAssets";
import { PageHandleForm } from "./PageHandleForm";
import { PagePresentationForm } from "./PagePresentationForm";
import { PagePreview } from "./PagePreview";
import { PageRevisionHistory } from "./PageRevisionHistory";
import { PageSectionsEditor } from "./PageSectionsEditor";
import { PageTemplatePicker } from "./PageTemplatePicker";
import { PageMemberChoices, PageMemberChoicesCut } from "./TeamMemberPicker";
import { usePageEditor, usePageOperation, type PageOperation } from "./pageApi";
import type { EditorState, PageDocument, PageOwner, PreviewProjection } from "./pageTypes";
import { isRetryable } from "../../lib/api/errors";
import { useUnsavedChanges } from "../events/stagedForms/UnsavedChanges";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { UnitLimitNote, useUnitLimited } from "../staff/units/unitLimit";

export function PublicPageBuilder({ owner }: { owner: PageOwner }) {
  return <Builder key={`${owner.kind}-${owner.id}`} owner={owner} />;
}
function Builder({ owner }: { owner: PageOwner }) {
  const query = usePageEditor(owner);
  const operation = usePageOperation(owner);
  // The space's page is changed by whole-space staff only; a limited role reads and previews it (decision 2304).
  const unitLimited = useUnitLimited(owner.id, owner.kind === "makerspace");
  const [local, setLocal] = useState<{ base: EditorState; document: PageDocument } | null>(null);
  const [preview, setPreview] = useState<PreviewProjection | null>(null);
  const [message, setMessage] = useState("");
  const [stale, setStale] = useState(false);
  const [unpublishVersion, setUnpublishVersion] = useState<number | null>(null);
  useEffect(() => {
    if (query.data) setLocal(current => current && JSON.stringify(current.document) !== JSON.stringify(current.base.document)
      ? current : { base: query.data!, document: query.data!.document });
  }, [query.data]);
  const state = query.error ? undefined : query.data;
  const dirty = Boolean(local && JSON.stringify(local.document) !== JSON.stringify(local.base.document));
  const formId = useId();
  const narrow = useLayoutMedia("(max-width: 639px)");
  useUnsavedChanges(dirty);
  // While an operation settles the editor cache can lead the local base by one version; that is not a conflict.
  const conflict = stale || Boolean(!operation.isPending && local && state && local.base.version !== state.version);
  // The pressed button disappears with the conflict, so the focus goes on to the next step instead of the page top.
  const heading = useRef<HTMLHeadingElement>(null);
  const saveButton = useRef<HTMLButtonElement>(null);
  const settled = useRef<"reapplied" | "discarded" | null>(null);
  useEffect(() => {
    if (conflict || !settled.current) return;
    const next = settled.current === "reapplied" && saveButton.current && !saveButton.current.disabled ? saveButton.current : heading.current;
    settled.current = null;
    next?.focus();
  }, [conflict]);
  const pending = operation.isPending;
  const disabled = pending || unitLimited || !state?.capabilities.can_edit_details;
  const change = (document: PageDocument) => { setLocal(current => current ? { ...current, document } : current); setPreview(null); setMessage(""); };
  const run = (input: PageOperation) => operation.mutate(input, {
    onSuccess: result => {
      if (!("document" in result)) { setPreview(result); setMessage(t`Preview validated. This is still a draft.`); return; }
      setLocal({ base: result, document: result.document }); setStale(false); setPreview(null);
      setMessage(input.action === "save" ? t`Draft saved. Your published page stays unchanged until you publish.`
        : input.action === "publish" ? t`Latest saved draft published.` : input.action === "unpublish" || input.action === "release_handle" ? t`Page unpublished. Your draft and history are retained.` : t`Page settings updated.`);
    },
    onError: error => {
      if (error instanceof StructuredApiError && error.code === "stale_version") { setStale(true); void query.refetch(); }
    },
  });
  if (query.isLoading || !local && !query.error) return <LogoLoader label={t`Loading public page builder…`} />;
  if (query.error instanceof StructuredApiError && query.error.status === 403) return <p className="text-sm text-muted">{owner.kind === "makerspace"
    ? t`Only this makerspace's Space Manager can edit the public page.` : t`Only this organization's profile managers can edit the public page.`}</p>;
  if (query.error) return <ErrorBlock error={query.error} onRetry={isRetryable(query.error) ? () => { void query.refetch(); } : undefined} />;
  if (!state || !local) return null;
  const document = local.document;
  const caps = state.capabilities;
  const saved = Boolean(state.draft_revision_id);
  const currentPublished = saved && state.draft_revision_id === state.published_revision_id;
  const canUnpublish = !unitLimited && caps.can_publish && Boolean(state.published_revision_id) && !pending && !dirty && !conflict;
  const settle = (kept: PageDocument, how: "reapplied" | "discarded") => {
    settled.current = how;
    setLocal({ base: state, document: kept }); setStale(false); setPreview(null); operation.reset();
    setMessage(how === "reapplied" ? t`Your edits are on the latest version. Review and save.` : t`The saved version is loaded.`);
  };
  const more = <div className="flex flex-wrap gap-2">
    <button type="button" className="desk-button" disabled={pending || conflict || !caps.can_edit_details} onClick={() => run({ action: "preview", version: local.base.version, document })}>{t`Validate and preview draft`}</button>
    {state.published_revision_id ? <button type="button" className="desk-button" disabled={!canUnpublish} onClick={() => setUnpublishVersion(state.version)}>{t`Unpublish page`}</button> : null}
  </div>;
  const notes = <>
    {dirty ? <p className="text-sm text-muted">{t`Save changes before publishing, claiming a handle or uploading images.`}</p> : null}
    {!state.handle ? <p className="text-sm text-muted">{t`Claim a handle before publishing.`}</p> : null}
  </>;
  return <section className="min-w-0 py-4" aria-label={t`Public page builder`}><div className="grid min-w-0 gap-6">
    <PageMetadata title={t`Public page builder · Space Works`} description={t`Private draft editor`} path={window.location.pathname} noindex />
    <div className="flex flex-wrap items-center gap-3"><h2 ref={heading} tabIndex={-1} className="title-panel">{t`Public page builder`}</h2><StatusPill label={state.published_revision_id ? currentPublished ? t`Published` : t`Draft changes pending` : t`Unpublished`} tone={currentPublished ? "success" : "neutral"} /></div>
    <p className="text-sm text-muted">{t`Save creates a private draft. Publish selects the latest saved draft. Public collections and member links are checked live by the server.`}</p>
    {unitLimited ? <UnitLimitNote /> : null}
    <PageHandleForm key={state.handle ?? "unclaimed"} state={state} owner={owner} disabled={disabled || dirty || conflict} run={run} />
    <form id={formId} className="grid gap-6" onSubmit={e => { e.preventDefault(); if (!disabled && !conflict && !hasBlankNumber(document)) run({ action: "save", version: local.base.version, document }); }}>
      <PagePresentationForm document={document} assets={state.assets} choices={caps.palette_choices} disabled={disabled} onChange={change} />
      <PageTemplatePicker document={document} allowed={caps.allowed_section_types} maxSections={state.limits.sections} disabled={disabled} onChange={change} />
      <PageMemberChoices.Provider value={state.member_choices ?? []}><PageMemberChoicesCut.Provider value={state.member_choices_cut ?? false}><PageSectionsEditor document={document} assets={state.assets} allowed={caps.allowed_section_types} required={caps.required_groups} maxSections={state.limits.sections} kind={owner.kind} disabled={disabled} onChange={change} /></PageMemberChoicesCut.Provider></PageMemberChoices.Provider>
    </form>
    <ConfirmDialog open={unpublishVersion !== null} title={t`Unpublish this page?`} tone="danger"
      message={t`The public page will be hidden. Your draft and history are kept, and you can publish the page again.`}
      confirmLabel={t`Unpublish page`} onCancel={() => setUnpublishVersion(null)}
      onConfirm={() => {
        if (!canUnpublish || unpublishVersion === null) return;
        setUnpublishVersion(null);
        run({ action: "unpublish", version: unpublishVersion });
      }} />
    {preview ? <PagePreview page={preview} /> : null}
    <PageEditorAssets state={state} pending={pending || conflict || unitLimited} dirty={dirty} run={run} />
    <PageRevisionHistory owner={owner} />
    {narrow && !conflict ? <div className="grid gap-2">{more}{notes}</div> : null}
    </div>
    {/* screens-07 F10 and r2 F7: a result, and the choice a conflict asks for, show where the buttons are, wherever the page
        is scrolled. On a phone only the two saving buttons stay, so the bar never covers the field being typed in. */}
    <div role="group" aria-label={t`Save and publish`} data-settings-unsaved={dirty ? "" : undefined}
      className="sw-sticky-footer mt-6 grid gap-2 border-t border-line bg-panel pt-4">
      {operation.error && !conflict ? <ErrorBlock error={operation.error} /> : null}
      <LiveStatus className={message && !conflict ? "text-sm text-brand-ink" : "sr-only"}>{conflict ? "" : message}</LiveStatus>
      {conflict ? <div role="alert" className="grid gap-3 rounded-xl border border-warn bg-warn-soft p-3 text-sm text-warn-ink">
        <p>{t`The server version changed. Your local edits are retained. Reload the saved version or reapply your edits to the latest version, then review and save.`}</p>
        <div className="flex flex-wrap gap-2">
          <button className="desk-button" type="button" disabled={pending || query.isFetching} onClick={() => settle(state.document, "discarded")}>{t`Discard edits and reload`}</button>
          <button className="desk-button" type="button" disabled={pending || query.isFetching || local.base.version === state.version} onClick={() => settle(document, "reapplied")}>{t`Reapply local edits for review`}</button></div>
      </div> : <div className="flex flex-wrap gap-2">
        <button ref={saveButton} type="submit" form={formId} className="desk-button-primary" disabled={disabled || hasBlankNumber(document)}>{operation.isPending && operation.variables?.action === "save" ? t`Saving draft…` : t`Save draft`}</button>
        <button type="button" className="desk-button" disabled={pending || unitLimited || dirty || !caps.can_publish || !state.handle || !saved || currentPublished} onClick={() => { if (state.draft_revision_id) run({ action: "publish", version: state.version, draft_revision_id: state.draft_revision_id }); }}>{t`Publish saved draft`}</button>
        {narrow ? null : more}
      </div>}
      {narrow || conflict ? null : notes}
    </div>
  </section>;
}
