import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { LogoLoader } from "../../../components/LogoLoader";
import { DangerZone, EmptyState, ErrorBlock } from "../../../components/ui";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { StructuredApiError } from "../../../lib/api";
import { useMigrationConfirmation } from "../MigrationConfirmation";
import { getSpaceHealth, healthKey } from "../platformSpaces/spacesApi";
import {
  archiveSource, listMigrationExports, listPairings, recoverSource, tenantMigrationKeys, type Pairing, type ReceiptEnvelope,
} from "../tenantMigrationApi";
import { ErrorText, parseReceipt, ReceiptOutput } from "../tenantMigrationUi";

type MovedSpace = { id: number; name: string; pairing: Pairing };

/** A space id in a pairing may belong to the other server, where it means nothing here. */
async function orMissing<T>(request: Promise<T>): Promise<T | null> {
  try { return await request; }
  catch (error) {
    if (error instanceof StructuredApiError && error.status === 404) return null;
    throw error;
  }
}

/**
 * Archived spaces this server exported for a linked move. Only an archived space is listed: asking for the
 * receipt repeats the archive call, which answers with the stored receipt once the space has moved.
 */
async function listMovedSpaces(): Promise<MovedSpace[]> {
  const pairings = (await listPairings()).filter(pairing => /^\d+$/.test(pairing.source_tenant_id));
  const ids = [...new Set(pairings.map(pairing => Number(pairing.source_tenant_id)))];
  const spaces = await Promise.all(ids.map(async id => {
    const card = await orMissing(getSpaceHealth(id));
    if (!card?.archived_at) return [];
    const digests = new Set((await orMissing(listMigrationExports(id)) ?? []).map(job => job.archive_digest));
    return pairings.filter(pairing => Number(pairing.source_tenant_id) === id && digests.has(pairing.archive_digest))
      .map(pairing => ({ id, name: card.name, pairing }));
  }));
  return spaces.flat();
}

/** Data & recovery › Moved spaces: the way back to a move once its space has left the console (screens-01b F1). */
export function MovedSpacesSection({ hideEmpty = false }: { hideEmpty?: boolean }) {
  const moved = useQuery({ queryKey: tenantMigrationKeys.movedOut, queryFn: listMovedSpaces });
  if (hideEmpty && !moved.data?.length && !moved.isError) return null;
  return <div className="grid min-w-0 gap-4 py-5">
    <p className="text-sm text-muted">{t`Spaces archived here when they moved to another server. Get the switch-over receipt again, or bring a space back after the new server aborted its import.`}</p>
    {moved.isLoading ? <LogoLoader label={t`Loading moved spaces…`} size={48} className="min-h-16 py-3" />
      : moved.isError ? <ErrorBlock error={moved.error} resource={t`moved spaces`} onRetry={() => { void moved.refetch(); }} />
      : !moved.data?.length ? <EmptyState message={t`No archived space has moved to another server.`} />
      : moved.data.map(space => <MovedSpaceCard key={space.pairing.id} space={space} />)}
  </div>;
}

function MovedSpaceCard({ space }: { space: MovedSpace }) {
  const { id, name, pairing } = space;
  const client = useQueryClient();
  const [abortText, setAbortText] = useState("");
  const [confirm, confirmation] = useMigrationConfirmation();
  const abortReceipt = parseReceipt(abortText);
  const receipt = useMutation({ mutationFn: () => archiveSource(id, pairing.id) });
  const recover = useMutation({
    mutationFn: (proof: ReceiptEnvelope) => recoverSource(id, pairing.id, { receipt: proof }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
      void client.invalidateQueries({ queryKey: healthKey });
    },
  });
  return <article className="min-w-0 rounded-md border border-line bg-surface p-3">
    <h3 className="font-semibold text-ink">{name}</h3>
    <p className="mt-1 break-all text-xs text-muted">{t`Migration ${ph({ migrationId: pairing.migration_id })} · archive ${ph({ archiveDigest: pairing.archive_digest })}`}</p>
    {recover.isSuccess ? <LiveStatus className="mt-3 text-sm text-success-ink">{t`${ph({ spaceName: name })} is open again on this server.`}</LiveStatus> : <>
      <button className="desk-button mt-3" type="button" disabled={receipt.isPending} onClick={() => receipt.mutate()}>
        {receipt.isPending ? t`Getting the receipt…` : t`Get the switch-over receipt`}</button>
      <ErrorText error={receipt.error} />
      <ReceiptOutput label={t`Source switch-over receipt — transfer to target`} receipt={receipt.data?.receipt} fileName={`switch-over-receipt-${id}.json`} />
      <label className="mt-3 block text-sm text-ink">{t`Target ABORTED receipt (only for recovery after target abort)`}
        <textarea className="desk-input mt-1 min-h-24 w-full code-text text-base md:text-xs" value={abortText} onChange={event => setAbortText(event.target.value)} /></label>
      <DangerZone title={t`Recover source ${name}`} consequence={t`Recover only after the target is ABORTED and its signed receipt is available.`}
        action={{ label: t`Recover source ${name}`, disabled: !abortReceipt, disabledReason: t`Paste a valid signed target ABORTED receipt first.`,
          pending: recover.isPending, pendingLabel: t`Recovering source…`,
          onClick: () => { if (abortReceipt) confirm({ title: t`Recover source ${name}`, name, consequence: t`Recover only after the target is ABORTED.`, onConfirm: () => recover.mutate(abortReceipt) }); } }} />
      <ErrorText error={recover.error} field="receipt" />
    </>}
    {confirmation}
  </article>;
}
