import { QueryErrors } from "../../components/ui/QueryErrors";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createPairing,
  getDeploymentIdentity,
  tenantMigrationKeys,
  type DeploymentIdentity,
  type Pairing,
} from "./tenantMigrationApi";
import { ErrorText } from "./tenantMigrationUi";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { useUnsavedForm } from "../../lib/unsavedWork";

export function TenantMigrationPairings({ pairings, active = true }: { pairings: Pairing[]; active?: boolean }) {
  const client = useQueryClient();
  const [migrationId, setMigrationId] = useState("");
  const [sourceTenantId, setSourceTenantId] = useState("");
  const [archiveDigest, setArchiveDigest] = useState("");
  const [sourceText, setSourceText] = useState("");
  const [targetText, setTargetText] = useState("");
  const [localError, setLocalError] = useState("");
  const sent = useUnsavedForm([migrationId, sourceTenantId, archiveDigest, sourceText, targetText]);
  const identity = useQuery({
    queryKey: tenantMigrationKeys.deploymentIdentity,
    queryFn: getDeploymentIdentity,
    // The step stays mounted while it is closed, to keep what was typed; it reads nothing until it opens.
    enabled: active,
  });
  const localPairingIdentity = identity.data ? pairingIdentity(identity.data) : null;
  const effectiveTarget = targetText || (localPairingIdentity ? JSON.stringify(localPairingIdentity, null, 2) : "");
  const create = useMutation({
    mutationFn: (payload: Parameters<typeof createPairing>[0]) => createPairing(payload),
    onSuccess: () => client.invalidateQueries({ queryKey: tenantMigrationKeys.pairings }),
  });

  const submit = () => {
    try {
      const source = JSON.parse(sourceText) as Record<string, unknown>;
      const target = JSON.parse(effectiveTarget) as Record<string, unknown>;
      setLocalError("");
      create.mutate({
        migration_id: migrationId.trim(),
        source_tenant_id: sourceTenantId.trim(),
        archive_digest: archiveDigest.trim(),
        source,
        target,
      }, { onSuccess: sent });
    } catch {
      setLocalError(t`Source and target deployment identities must be valid JSON objects.`);
    }
  };

  if (!active) return null;
  if (identity.error) return <QueryErrors queries={[identity]} />;
  return (
    <section aria-labelledby="migration-pairing-title" className="min-w-0">
      <p className="eyebrow">{t`Two-deployment protocol`}</p>
      <h3 className="title-section" id="migration-pairing-title">{t`Pin source and target identities`}</h3>
      <p className="mt-2 text-sm text-ink">
        {t`Compare fingerprints out of band before pinning. Create the same pairing on both deployments; a receipt from an identity outside this pinned pair is refused.`}</p>
      {identity.data ? (
        <div className="mt-3 rounded-md border border-line bg-accent-soft p-3 text-sm">
          <p className="font-semibold text-accent-ink">{t`This deployment: ${ph({ deploymentId: identity.data.deployment_id })}`}</p>
          <p className="mt-1 break-all code-text text-xs text-muted">{t`Fingerprint: ${ph({ fingerprint: identity.data.fingerprint })}`}</p>
          <p className="mt-1 break-all code-text text-xs text-muted">{t`Age recipient: ${ph({ ageRecipient: identity.data.age_recipient })}`}</p>
          <label className="mt-2 block text-sm font-semibold text-ink">
            {t`This deployment identity JSON`}<textarea className="desk-input mt-1 min-h-32 w-full code-text text-base md:text-xs" readOnly value={JSON.stringify(localPairingIdentity, null, 2)} />
          </label>
          <button className="desk-button mt-2" type="button" onClick={() => setSourceText(JSON.stringify(localPairingIdentity, null, 2))}>{t`Use this deployment as source`}</button>
        </div>
      ) : null}
      {identity.isLoading ? <LogoLoader label={t`Loading this deployment identity…`} size={48} className="min-h-16 py-3" /> : null}

      <div className="mt-3 grid gap-3 @2xl:grid-cols-3">
        <label className="text-sm text-ink">{t`Migration/import job ID`}<input className="desk-input mt-1 w-full code-text" value={migrationId} onChange={(event) => setMigrationId(event.target.value)} /></label>
        <label className="text-sm text-ink">{t`Source space ID`}<input className="desk-input mt-1 w-full code-text" value={sourceTenantId} onChange={(event) => setSourceTenantId(event.target.value)} /></label>
        <label className="text-sm text-ink">{t`Archive digest`}<input className="desk-input mt-1 w-full code-text" value={archiveDigest} onChange={(event) => setArchiveDigest(event.target.value)} /></label>
      </div>
      <div className="mt-3 grid gap-3 @xl:grid-cols-2">
        <label className="text-sm text-ink">{t`Source deployment identity JSON`}<textarea className="desk-input mt-1 min-h-40 w-full code-text text-base md:text-xs" value={sourceText} onChange={(event) => setSourceText(event.target.value)} /></label>
        <label className="text-sm text-ink">{t`Target deployment identity JSON`}<textarea className="desk-input mt-1 min-h-40 w-full code-text text-base md:text-xs" value={effectiveTarget} onChange={(event) => setTargetText(event.target.value)} /></label>
      </div>
      <button className="desk-button-primary mt-3" type="button" disabled={!migrationId.trim() || !sourceTenantId.trim() || !archiveDigest.trim() || !sourceText.trim() || !effectiveTarget.trim() || create.isPending} onClick={submit}>
        {create.isPending ? <><BoxArt size={16} mono />{t`Pinning identities…`}</> : t`Pin this deployment pairing`}
      </button>
      {localError ? <p className="mt-2 text-sm text-danger" role="alert">{localError}</p> : null}
      <ErrorText error={create.error} field="source" />

      <div className="mt-4 grid gap-2">
        {pairings.length === 0 ? <p className="text-sm text-muted">{t`No migration pairings are pinned on this deployment.`}</p> : null}
        {pairings.map((pairing) => (
          <article className="rounded-md border border-line bg-surface p-3 text-xs" key={pairing.id}>
            <p className="font-semibold text-ink">{t`Pairing ${ph({ pairingId: pairing.id })}`}</p>
            <p className="mt-1 break-all text-muted">{t`Migration ${ph({ migrationId: pairing.migration_id })} · archive ${ph({ archiveDigest: pairing.archive_digest })}`}</p>
            <p className="mt-1 break-all code-text text-muted">{pairing.source_fingerprint} → {pairing.target_fingerprint}</p>
          </article>
        ))}
      </div>
    </section>
  );
}

function pairingIdentity(identity: DeploymentIdentity) {
  const { algorithm, deployment_id, public_key, fingerprint } = identity;
  return { algorithm, deployment_id, public_key, fingerprint };
}
