import { ph, t } from "@lingui/core/macro";
import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Callout, ConfirmDialog, ErrorText, Field, SettingsActions, StatusPill } from "../../../components/ui";
import { DetailLayout } from "../../../components/layouts";
import { useSearchParams } from "react-router-dom";
import { DefaultReference, MergeFields, PreviewPane, TemplateHeader, templateCategoryLabel } from "./EmailTemplateEditorParts";
import { staffRequest } from "../../../lib/api";
import { EmailTemplateTypeSelector, type MachineTypeOption } from "./EmailTemplateTypeSelector";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { changedOnly } from "../../../lib/keepTyped";
import { useServerDraft } from "../../../lib/useServerDraft";
export type TemplateSummary = {
  stream: string;
  audience: string;
  key: string;
  label: string;
  is_active: boolean;
  is_overridden: boolean;
  can_edit_space_default: boolean;
  overridable_types: MachineTypeOption[];
  /** Why sending skips the stored text and uses the built-in one; empty when it is used. */
  problem?: string | null;
};
export type SelectedTemplate = Pick<TemplateSummary, "stream" | "audience" | "key"> & {
  machineType: MachineTypeOption | null;
  canEditSpaceDefault: boolean;
  overridableTypes: MachineTypeOption[];
};
export type TemplateDetail = TemplateSummary & {
  description: string;
  fields: { name: string; description: string }[];
  subject: string;
  text_body: string;
  html_body: string;
  default_subject: string;
  default_text: string;
  default_html: string;
};
type Draft = { subject: string; text_body: string; html_body: string; is_active: boolean };
type FocusedField = "subject" | "text_body" | "html_body";
export type Preview = Pick<Draft, "subject" | "text_body" | "html_body">;
const emptyDraft: Draft = { subject: "", text_body: "", html_body: "", is_active: true };

type EditorProps = {
  makerspaceId: number;
  onBack?: () => void;
  selected: SelectedTemplate;
  onSelectMachineType: (machineType: MachineTypeOption | null) => void;
};

/** One editor per text: a save that ends after another text was opened must not reach that text's draft (screens-04-r4 F2). */
export function EmailTemplateEditor(props: EditorProps) {
  const { stream, audience, key, machineType } = props.selected;
  return <TemplateEditor key={[props.makerspaceId, stream, audience, key, machineType?.id ?? "space"].join("/")} {...props} />;
}

function TemplateEditor({ makerspaceId, selected, onSelectMachineType, onBack }: EditorProps) {
  const queryClient = useQueryClient();
  const [debouncedDraft, setDebouncedDraft] = useState<Draft>(emptyDraft);
  const [search, setSearch] = useSearchParams();
  const tab = search.get("template_view") ?? "edit";
  const setTab = (value: string) => { const next = new URLSearchParams(search); next.set("template_view", value); setSearch(next); };
  const [switchTo, setSwitchTo] = useState<{ type: MachineTypeOption | null } | null>(null);
  const [resetDialogOpen, setResetDialogOpen] = useState(false);
  const [lastFocused, setLastFocused] = useState<FocusedField>("text_body");
  const subjectRef = useRef<HTMLInputElement>(null);
  const textRef = useRef<HTMLTextAreaElement>(null);
  const htmlRef = useRef<HTMLTextAreaElement>(null);
  const detailKey = [
    "email-template",
    makerspaceId,
    selected.stream,
    selected.audience,
    selected.key,
    selected.machineType?.id ?? "space",
  ];
  const path = templatePath(makerspaceId, selected);
  const detail = useQuery({
    queryKey: detailKey,
    queryFn: () => staffRequest<TemplateDetail>(path),
  });
  const server = useMemo(() => detail.data ? detailToDraft(detail.data) : emptyDraft, [detail.data]);
  const { value: draft, loaded, set: setDraft, saved, reset: followServer } = useServerDraft(server);
  useEffect(() => { setDebouncedDraft(server); }, [server]);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedDraft(draft), 400);
    return () => window.clearTimeout(timer);
  }, [draft]);
  const preview = useQuery({
    queryKey: [
      "email-template-preview",
      makerspaceId,
      selected.stream,
      selected.audience,
      selected.key,
      selected.machineType?.id ?? "space",
      debouncedDraft,
    ],
    queryFn: () =>
      staffRequest<Preview>(`/admin/makerspace/${makerspaceId}/email-templates/preview`, {
        method: "POST",
        body: JSON.stringify({
          stream: selected.stream,
          audience: selected.audience,
          key: selected.key,
          ...(selected.machineType ? { machine_type_id: selected.machineType.id } : {}),
          subject: debouncedDraft.subject,
          text_body: debouncedDraft.text_body,
          html_body: debouncedDraft.html_body,
        }),
      }),
    enabled: Boolean(detail.data),
  });
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["email-templates", makerspaceId] });
    queryClient.invalidateQueries({ queryKey: detailKey });
  };
  const save = useMutation({
    mutationFn: () =>
      staffRequest<TemplateDetail>(path, { method: "PATCH", body: JSON.stringify(changedOnly(draft, loaded)) }),
    onMutate: () => ({ draft, detailKey }),
    onSuccess: (updated, _sent, sent) => {
      queryClient.setQueryData(sent.detailKey, updated);
      saved(sent.draft, detailToDraft(updated));
      setResetDialogOpen(false);
      invalidate();
    },
  });
  const reset = useMutation({
    mutationFn: () => staffRequest<TemplateDetail>(`${path}/reset`, { method: "POST" }),
    onSuccess: (updated) => {
      queryClient.setQueryData(detailKey, updated);
      followServer();
      setResetDialogOpen(false);
      invalidate();
    },
  });
  const insertField = (name: string) => {
    const token = `{{ ${name} }}`;
    const target = { subject: subjectRef, text_body: textRef, html_body: htmlRef }[lastFocused].current;
    const start = target?.selectionStart ?? draft[lastFocused].length;
    const end = target?.selectionEnd ?? start;
    setDraft((current) => ({
      ...current,
      [lastFocused]: `${current[lastFocused].slice(0, start)}${token}${current[lastFocused].slice(end)}`,
    }));
    window.requestAnimationFrame(() => {
      target?.focus();
      target?.setSelectionRange(start + token.length, start + token.length);
    });
  };
  const dirty = Boolean(detail.data && JSON.stringify(draft) !== JSON.stringify(loaded));
  const submit = () => { if (detail.data && !save.isPending && !reset.isPending) save.mutate(); };
  const errors = placeFieldErrors(save.error, ["subject", "text_body", "html_body"]);
  const problem = detail.data?.is_active ? detail.data.problem : "";
  const edit = <div className="grid gap-4">
    {detail.data ? <TemplateHeader detail={detail.data} active={draft.is_active} typeOverride={Boolean(selected.machineType)} onActive={is_active => setDraft({ ...draft, is_active })} /> : null}
    <Field label={t`Subject`} error={errors.on("subject")}><input ref={subjectRef} className="desk-input" value={draft.subject} onFocus={() => setLastFocused("subject")} onChange={event => setDraft({ ...draft, subject: event.target.value })} /></Field>
    <Field label={t`Plain text body`} error={errors.on("text_body")}><textarea ref={textRef} className="desk-input min-h-48 text-base md:text-sm" value={draft.text_body} onFocus={() => setLastFocused("text_body")} onChange={event => setDraft({ ...draft, text_body: event.target.value })} /></Field>
    <Field label={t`HTML body`} error={errors.on("html_body")}><textarea ref={htmlRef} className="desk-input min-h-56 text-base md:text-sm" value={draft.html_body} onFocus={() => setLastFocused("html_body")} onChange={event => setDraft({ ...draft, html_body: event.target.value })} /></Field>
  </div>;
  return <>
    <DetailLayout title={detail.data?.label ?? t`Email template`} leaveGuard={dirty ? t`Your unsaved changes will be lost.` : undefined} back={onBack ? { label: t`All templates`, onClick: onBack } : undefined}
      status={<StatusPill label={problem ? t`Built-in text is sent` : detail.data?.is_overridden ? t`Edited` : t`Default`} tone={problem || detail.data?.is_overridden ? "warn" : "neutral"} />}
      meta={[t`${ph({ templateCategoryLabel: templateCategoryLabel(selected.stream) })} · To ${ph({ audience: templateCategoryLabel(selected.audience) })}`]}
      state={{ status: detail.isLoading ? "loading" : detail.error ? "error" : "ready", error: isRetryable(detail.error) ? (t`Couldn't load the template. Try again.`) : (detail.error instanceof Error ? detail.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(detail.error) ? () => { void detail.refetch(); } : undefined }}
      actions={{ primary: { label: t`Save`, pending: save.isPending, onClick: submit,
        // Never save before the template has loaded: an empty draft would overwrite it.
        disabled: !detail.data, disabledReason: !detail.data ? t`Wait for the template to load.` : undefined },
        secondary: { label: t`Preview`, onClick: () => setTab("preview") },
        overflow: [{ label: selected.machineType ? t`Fall back to space default` : t`Reset to built-in default`, onClick: () => { reset.reset(); setResetDialogOpen(true); }, confirms: true, disabled: reset.isPending || save.isPending }] }}
      tabs={[["edit", t`Edit`], ["preview", t`Preview`], ["default", t`Default`]].map(([value, label]) => {
        const next = new URLSearchParams(search); next.set("template_view", value); return { key: value, label, href: `?${next}` };
      })} activeTab={tab}
      main={<div className="grid gap-6">
        <EmailTemplateTypeSelector canEditSpaceDefault={selected.canEditSpaceDefault} types={selected.overridableTypes} selectedTypeId={selected.machineType?.id ?? null} onSelect={type => { if (dirty) setSwitchTo({ type }); else onSelectMachineType(type); }} />
        {problem ? <Callout size="inline" tone="warn" lead={t`This template cannot be used, so the built-in text is sent instead.`} body={t`${ph({ problem })} Edit the message to fix it.`} /> : null}
        {tab === "edit" ? edit : tab === "preview" ? <PreviewPane preview={preview.data} loading={preview.isFetching} error={preview.error} onRetry={isRetryable(preview.error) ? () => { void preview.refetch(); } : undefined} /> : detail.data ? <DefaultReference detail={detail.data} typeOverride={Boolean(selected.machineType)} /> : null}
        {errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(save.error) ? submit : undefined} /> : null}
        {dirty && detail.data ? <><p className="text-sm text-muted">{t`Unsaved changes`}</p><SettingsActions pending={save.isPending} onSave={submit} onDiscard={followServer} /></> : null}
      </div>} aside={detail.data && tab === "edit" ? <MergeFields detail={detail.data} onInsert={insertField} /> : undefined} />
    <ConfirmDialog open={Boolean(switchTo)} title={t`Leave without saving?`} message={t`Your unsaved changes will be lost.`} confirmLabel={t`Leave`} cancelLabel={t`Keep editing`}
      onCancel={() => setSwitchTo(null)} onConfirm={() => { const next = switchTo; setSwitchTo(null); if (next) onSelectMachineType(next.type); }} />
    <ConfirmDialog open={resetDialogOpen} title={t`Reset email template?`} message={selected.machineType ? t`Reset this override to the space default?` : t`Reset this email template to the built-in default?`}
      confirmLabel={reset.error && isRetryable(reset.error) ? t`Retry` : t`Reset template`} tone="danger" pending={reset.isPending} error={reset.error}
      onConfirm={() => { if (!reset.isPending && !save.isPending) reset.mutate(); }} onCancel={() => setResetDialogOpen(false)} />
  </>;
}

function templatePath(makerspaceId: number, selected: SelectedTemplate) {
  const base = `/admin/makerspace/${makerspaceId}/email-templates/${[selected.stream, selected.audience, selected.key].map(encodeURIComponent).join("/")}`;
  return selected.machineType ? `${base}/types/${selected.machineType.id}` : base;
}

function detailToDraft(detail: TemplateDetail): Draft {
  return {
    subject: detail.subject,
    text_body: detail.text_body,
    html_body: detail.html_body,
    is_active: detail.is_active,
  };
}
