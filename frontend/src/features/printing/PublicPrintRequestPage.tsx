import { t } from "@lingui/core/macro";
import { readStorage, writeStorage } from "../../lib/safeStorage"; // blocked site data must not crash the page (UIUX-AUDIT-1.0.0 UX-A)
import { useParams } from "react-router-dom";
import { PublicDetailLayout, PublicLayout } from "../../components/layouts";
import { Callout, EmptyState } from "../../components/ui";
import { publicPageChrome } from "../inventory/PublicPageChrome";
import { tenantPublicRequest } from "../../lib/api";
import type { TypeIntake } from "../inventory/MachineIntakeForm";
import { useTenantBranding } from "../../lib/useTenantBranding";
import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { formatSlug } from "../inventory/PublicInventoryParts";
import { useTenantBootstrap } from "../inventory/usePublicInventory";
import { PrintDetailsForm, initialForm, optional, type FormState } from "./PublicPrintRequestForm";
import { fetchPrintQueues, fetchPublicConsumablePools, fetchPrintStatus, presignPrintUpload, submitPrintRequest, uploadToStorage } from "./publicApi";
import { PrintStatusPanel } from "./PublicPrintRequestPanels";
import { uploadPrintFilesBounded } from "./PublicPrintUploads";
import { machineIntakeAvailable } from "../inventory/machineIntakeAvailability";
import { statusRefetchInterval } from "../machine-service/types";
import { PricePreview } from "../payments/PricePreview";
import { isRetryable } from "../../lib/api/errors";
import { prefersReducedMotion } from "../../lib/motion";
import { useJobSubmissionKey } from "../machine-jobs/useJobSubmissionKey";

export function PublicPrintRequestPage() {
  const queryClient = useQueryClient();
  const { slug } = useParams();
  const tenant = useTenant();
  const makerspaceSlug = tenant.mode === "single" ? tenant.slug : slug ?? "";
  const tenantPath = useTenantPath(makerspaceSlug);
  const [form, setForm] = useState<FormState>(initialForm);
  const [modelFiles, setModelFiles] = useState<File[]>([]);
  const [screenshotFiles, setScreenshotFiles] = useState<File[]>([]);
  const [uploadProgress, setUploadProgress] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [activeStatusToken, setActiveStatusToken] = useState("");
  const [website, setWebsite] = useState("");
  const statusLinkHandledRef = useRef(false);
  const submitting = useRef(false);
  const submission = useJobSubmissionKey();
  const staged = useRef<{ slug: string; queueId: number | null; files: Map<File, number> } | null>(null);
  const trackerRef = useRef<HTMLDivElement>(null);
  useEffect(() => { if (submitted) trackerRef.current?.scrollIntoView?.({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "center" }); }, [submitted]);
  const bootstrapQuery = useTenantBootstrap(makerspaceSlug, tenant.mode === "central");
  const bootstrap = tenant.mode === "single" ? tenant.bootstrap : bootstrapQuery.data;
  // The print queue is a machine type inside Machine service (decision 340b folded the `printing` module in).
  const printingAvailable = bootstrap?.makerspace.slug === makerspaceSlug && Boolean(bootstrap?.modules.includes("machine_service"));
  const intakeAvailable = machineIntakeAvailable(bootstrap, makerspaceSlug) && printingAvailable;
  const currentIntake = useRef({ available: intakeAvailable, slug: makerspaceSlug }); currentIntake.current = { available: intakeAvailable, slug: makerspaceSlug };
  const brandStyle = useTenantBranding(bootstrap);
  const modules = useMemo(() => tenant.mode === "single" ? tenant.modules : new Set(bootstrap?.modules ?? []), [bootstrap?.modules, tenant]);
  const moduleEnabled = modules.has("machine_service") && intakeAvailable;
  const queuesQuery = useQuery({ queryKey: ["public-printer-queues", makerspaceSlug], queryFn: () => fetchPrintQueues(makerspaceSlug), enabled: Boolean(makerspaceSlug) && moduleEnabled });
  const poolsQuery = useQuery({ queryKey: ["public-printer-consumable-pools", makerspaceSlug], queryFn: () => fetchPublicConsumablePools(makerspaceSlug), enabled: Boolean(makerspaceSlug) && moduleEnabled });
  const catalogueQuery = useQuery({ queryKey: ["print-materials", makerspaceSlug, queuesQuery.data?.[0]?.machine_type_id], queryFn: () => tenantPublicRequest<TypeIntake>(makerspaceSlug, `/public/${encodeURIComponent(makerspaceSlug)}/machine-types/${queuesQuery.data?.[0]?.machine_type_id}/intake`), enabled: intakeAvailable && Boolean(queuesQuery.data?.[0]?.machine_type_id) && Boolean(bootstrap?.features.includes("machines.material_catalogue")) });
  const printerAvailable = Boolean(queuesQuery.data?.length);
  const enabled = moduleEnabled && printerAvailable;
  const statusQuery = useQuery({ queryKey: ["public-printer-status", activeStatusToken], queryFn: () => fetchPrintStatus(activeStatusToken), enabled: Boolean(activeStatusToken) && printingAvailable, refetchInterval: (query) => statusRefetchInterval(query.state.data?.status) });
  const statusStorageKey = makerspaceSlug ? `tinkerspace.printStatus.${makerspaceSlug}` : "";
  useEffect(() => { if (statusLinkHandledRef.current) return; statusLinkHandledRef.current = true; const token = new URLSearchParams(window.location.search).get("token")?.trim(); const stored = statusStorageKey ? readStorage(statusStorageKey).trim() : ""; if (token || stored) setActiveStatusToken(token || stored || ""); }, [statusStorageKey]);
  useEffect(() => { if (statusStorageKey && activeStatusToken) writeStorage(statusStorageKey, activeStatusToken); }, [activeStatusToken, statusStorageKey]);
  function updateField<K extends keyof FormState>(key: K, value: FormState[K]) { setForm((current) => ({ ...current, [key]: value })); }
  const submitMutation = useMutation({ mutationFn: async () => {
    const allowed = () => currentIntake.current.available && currentIntake.current.slug === makerspaceSlug;
    if (!allowed()) throw new Error(t`Online machine requests aren't available here. Ask space staff for help.`);
    const files = [...modelFiles.map((file) => ({ file, kind: "stl" as const })), ...screenshotFiles.map((file) => ({ file, kind: "screenshot" as const }))];
    const queueId = queuesQuery.data?.[0]?.id ?? null;
    if (staged.current?.slug !== makerspaceSlug || staged.current.queueId !== queueId) {
      staged.current = { slug: makerspaceSlug, queueId, files: new Map() };
    }
    const uploaded = staged.current.files;
    const fileIds = await uploadPrintFilesBounded(files, async (item) => {
      if (!allowed()) throw new Error(t`Online machine requests aren't available here. Ask space staff for help.`);
      const previous = uploaded.get(item.file);
      if (previous !== undefined) return previous;
      const presigned = await presignPrintUpload(makerspaceSlug, { kind: item.kind, filename: item.file.name,
        size: item.file.size, content_type: item.kind === "stl" ? item.file.type || "application/octet-stream" : item.file.type });
      if (!allowed()) throw new Error(t`Online machine requests aren't available here. Ask space staff for help.`);
      await uploadToStorage(presigned.upload, item.file);
      uploaded.set(item.file, presigned.file_id);
      return presigned.file_id;
    }, setUploadProgress);
    const chosenPool = poolsQuery.data?.find((pool) => String(pool.id) === form.consumablePoolId);
    if (!allowed()) throw new Error(t`Online machine requests aren't available here. Ask space staff for help.`);
    const body = { website, queue_id: queueId, title: form.title.trim(), project_brief: optional(form.projectBrief),
      preferred_settings: optional(form.preferredSettings), material: chosenPool?.material || optional(form.material),
      color: chosenPool?.color || optional(form.color), consumable_pool_id: form.consumablePoolId ? Number(form.consumablePoolId) : null,
      estimated_filament_grams: form.estimatedFilamentGrams.trim() || null, quantity: form.quantity,
      source_link: optional(form.sourceLink), file_ids: fileIds };
    return submitPrintRequest(makerspaceSlug, body, submission.keyFor(makerspaceSlug, body));
  }, onSuccess: (response) => {
    submission.reset();
    staged.current = null;
    // "Send another request" opens a fresh form: the old title, settings and files would re-send the same job.
    setForm(initialForm); setModelFiles([]); setScreenshotFiles([]); setWebsite("");
    queryClient.invalidateQueries({ queryKey: ["public-printer-consumable-pools", makerspaceSlug] });
    setUploadProgress(""); setSubmitted(true); setActiveStatusToken(response.public_token);
  }, onError: () => setUploadProgress(""),
    onSettled: () => { submitting.current = false; } });
  const displayName = bootstrap?.branding.display_name || bootstrap?.makerspace.name || formatSlug(makerspaceSlug) || t`Makerspace`;
  const trackingUrl = new URL(window.location.href);
  if (activeStatusToken) trackingUrl.searchParams.set("token", activeStatusToken);
  const loading = bootstrapQuery.isLoading || (moduleEnabled && queuesQuery.isLoading);
  const failed = bootstrapQuery.isError || queuesQuery.isError;
  const state = loading ? { status: "loading" as const } : failed ? { status: "error" as const, error: [bootstrapQuery.error, queuesQuery.error].filter(Boolean).some(isRetryable) ? t`Couldn't reach the print service. Try again.` : (bootstrapQuery.error ?? queuesQuery.error)?.message, onRetry: [bootstrapQuery.error, queuesQuery.error].filter(Boolean).some(isRetryable) ? () => { void bootstrapQuery.refetch(); void queuesQuery.refetch(); } : undefined } : { status: "ready" as const };
  return <div style={brandStyle}><PublicLayout {...publicPageChrome(makerspaceSlug, displayName, tenantPath, bootstrap)} state={state}>
    <PublicDetailLayout state={state} title={t`Send a print job to ${displayName}`}
      chips={[{ label: t`3D printing`, tone: "accent" }]} sections={[{ id: "your-print", label: t`Your print`, content:
        submitted ? <Callout size="panel" tone="success" lead={t`Request sent.`} body={t`We'll update this page as it moves.`} action={{ label: t`Send another request`, onClick: () => setSubmitted(false) }} />
          : enabled ? <><PrintDetailsForm catalogue={catalogueQuery.data} form={form} updateField={updateField} poolsQuery={poolsQuery}
            modelFiles={modelFiles} setModelFiles={setModelFiles} screenshotFiles={screenshotFiles} setScreenshotFiles={setScreenshotFiles}
            submitPending={submitMutation.isPending} submitError={submitMutation.error} uploadProgress={uploadProgress} website={website} onWebsiteChange={setWebsite}
            onSubmit={(event: FormEvent<HTMLFormElement>) => {
              event.preventDefault();
              if (submitting.current || !form.title.trim()) return;
              submitting.current = true;
              submitMutation.mutate();
            }} />
            <PricePreview className="mt-4" makerspaceSlug={makerspaceSlug} request={{ domain: "machines", machine_type_id: queuesQuery.data?.[0]?.machine_type_id, pool_id: form.consumablePoolId ? Number(form.consumablePoolId) : undefined, quantity: Number(form.estimatedFilamentGrams) > 0 ? form.estimatedFilamentGrams.trim() : undefined }} /></>
          : <EmptyState message={intakeAvailable ? t`3D printing isn't open for requests right now.` : t`Online machine requests aren't available here. Ask space staff for help.`} action={{ label: t`Back to home`, href: tenantPath() }} /> } ]}
      actionCard={{ title: t`Track your job`, state: "open", summary: !activeStatusToken ? t`After you send it, you'll get a private link to follow progress here.` : undefined,
        form: <div ref={trackerRef} id="print-tracker">{printingAvailable ? <PrintStatusPanel submitted={submitted} tokenStatus={statusQuery.data} tokenStatusPending={Boolean(activeStatusToken) && statusQuery.isPending} tokenStatusError={statusQuery.error} trackingHref={activeStatusToken ? trackingUrl.href : undefined} onRetry={isRetryable(statusQuery.error) ? () => { void statusQuery.refetch(); } : undefined} publicToken={activeStatusToken || undefined} makerspaceSlug={makerspaceSlug} /> : <p>{t`Print tracking isn’t available here right now. Ask space staff for help.`}</p>}</div>,
        mobileBar: { summary: submitted ? t`Request sent` : t`Follow your print`, label: t`Track your job` } }} />
  </PublicLayout></div>;
}
