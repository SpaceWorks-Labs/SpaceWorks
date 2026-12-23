import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { DetailDrawer, ErrorBlock, ListRow, StatusPill } from "../../../components/ui";
import { LogoLoader } from "../../../components/LogoLoader";
import { toast } from "../../../components/ui/toastStore";
import { staffRequest } from "../../../lib/api";
import { formatNumber } from "../../../lib/format";
import { post } from "../platformSpaces/spacesApi";
import { TypedConfirmDialog } from "../platformSpaceKeys/TypedConfirmDialog";

type Plan = { key: string; summary: string; installed: boolean };
type Preview = { key: string; counts: Record<string, number>; private_keys: number; public_keys: number;
  pending_shop_charges: number };
type PurgeRead = { plans: Plan[]; preview: Preview | null };

/** "events.EventRegistration" reads as "Event registration"; the preview counts records, not Python classes. */
function recordName(model: string) {
  const words = (model.split(".").pop() ?? model).replace(/_/g, " ").replace(/([a-z0-9])([A-Z])/g, "$1 $2").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function ModulePurgeDrawer({ spaceId, name, labels, onClose }: {
  spaceId: number; name: string; labels: Record<string, string>; onClose: () => void;
}) {
  const client = useQueryClient();
  const [selected, setSelected] = useState("");
  const [confirming, setConfirming] = useState(false);
  const path = `/admin/platform/spaces/${spaceId}/module-purge`;
  const queryKey = ["module-purge", spaceId];
  const plans = useQuery({ queryKey, retry: false, queryFn: ({ signal }) => staffRequest<PurgeRead>(path, { signal }, "platform") });
  const previewQuery = useQuery({ queryKey: [...queryKey, selected], enabled: Boolean(selected), retry: false,
    queryFn: ({ signal }) => staffRequest<PurgeRead>(`${path}?key=${encodeURIComponent(selected)}`, { signal, cache: "no-store" }, "platform") });
  const purge = useMutation({ mutationFn: (confirm: string) => post(path, { key: selected, confirm }),
    onSuccess: () => {
      toast(t`Module data purged.`);
      setConfirming(false);
      setSelected("");
      void client.invalidateQueries({ queryKey });
      void client.invalidateQueries({ queryKey: ["modules", spaceId] });
    } });
  const preview = previewQuery.data?.preview;
  // The preview opens below a long module list: bring it into view and move the reader to it.
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (selected) heading.current?.focus(); }, [selected]);
  const label = (key: string) => labels[key] ?? key;
  const counts = Object.entries(preview?.counts ?? {});
  const hasData = Boolean(counts.length || preview?.private_keys || preview?.public_keys || preview?.pending_shop_charges);

  return <DetailDrawer open title={t`Module data of ${name}`} onClose={onClose}>
    <div className="grid gap-3">
      {plans.isLoading ? <LogoLoader label={t`Loading modules`} size={48} /> : null}
      <ErrorBlock error={plans.error} onRetry={() => void plans.refetch()} />
      {plans.data?.plans.map(plan => <ListRow key={plan.key} title={label(plan.key)} meta={plan.summary}
        right={plan.installed ? <StatusPill label={t`Installed`} /> :
          <button type="button" className="desk-button" onClick={() => { purge.reset(); setSelected(plan.key); }}
            aria-label={t`Preview purge of ${ph({ label: label(plan.key) })}`}>{t`Preview`}</button>} />)}
      {selected ? <section className="grid gap-2" aria-label={t`Purge preview`} aria-busy={previewQuery.isFetching}>
        <h3 ref={heading} tabIndex={-1} className="title-section">{t`Purge preview for ${ph({ label: label(selected) })}`}</h3>
        {previewQuery.isLoading ? <LogoLoader label={t`Counting rows and files`} size={48} /> : null}
        <ErrorBlock error={previewQuery.error} onRetry={() => void previewQuery.refetch()} />
        {preview && !previewQuery.error ? <>
          {hasData ? <dl className="grid gap-2">{counts.map(([model, count]) => <div key={model} className="flex flex-wrap justify-between gap-2">
            <dt className="break-words">{recordName(model)}</dt><dd>{formatNumber(count)}</dd></div>)}
            {preview.private_keys ? <div><dt>{t`Private storage keys`}</dt><dd>{formatNumber(preview.private_keys)}</dd></div> : null}
            {preview.public_keys ? <div><dt>{t`Public storage keys`}</dt><dd>{formatNumber(preview.public_keys)}</dd></div> : null}
            {preview.pending_shop_charges ? <div><dt>{t`Pending shop charges to void`}</dt><dd>{formatNumber(preview.pending_shop_charges)}</dd></div> : null}
          </dl> : <p>{t`No rows or storage keys to delete.`}</p>}
          <button type="button" className="desk-button-danger-outline w-fit" disabled={previewQuery.isFetching}
            onClick={() => setConfirming(true)}>{t`Purge module data…`}</button>
        </> : null}
      </section> : null}
    </div>
    {confirming && preview ? <TypedConfirmDialog title={t`Purge ${ph({ label: label(preview.key) })} data`} expected={preview.key} hint={t`The module key, exactly.`}
      message={t`This permanently deletes the data in the preview for ${name}.`} confirmLabel={t`Purge for good`}
      pending={purge.isPending} error={purge.error} onConfirm={purge.mutate} onCancel={() => setConfirming(false)} /> : null}
  </DetailDrawer>;
}
