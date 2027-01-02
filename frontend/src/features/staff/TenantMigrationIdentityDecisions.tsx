import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  accountUnlinkableIds,
  addressDiffersIds,
  addressHeldIds,
  listImportIdentities,
  submitIdentityDecisions,
  tenantMigrationKeys,
  type IdentityDecisionInput,
  type ImportJob,
} from "./tenantMigrationApi";
import { TargetAccountPicker } from "./TargetAccountPicker";
import { ErrorText } from "./tenantMigrationUi";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";

type DraftDecision = Omit<IdentityDecisionInput, "source_user_id">;

const defaultDecision: DraftDecision = {
  identity_resolution: "create_walk_in",
  membership_disposition: "import_membership",
  target_user_id: null,
};

export function TenantMigrationIdentityDecisions({ job, active = true }: { job: ImportJob; active?: boolean }) {
  const client = useQueryClient();
  const [drafts, setDrafts] = useState<Record<string, DraftDecision>>({});
  // import-without-address: the people the server refused because an account here already uses their address.
  const [heldIds, setHeldIds] = useState<string[]>([]);
  // backend-B07-r7 F2: linked people whose account here has another address; each is confirmed on its own.
  const [differIds, setDifferIds] = useState<string[]>([]);
  // backend-B07-r8 F2: the account each refused person was linked to; the note goes once another account is chosen.
  const [unlinkable, setUnlinkable] = useState<Record<string, number | null | undefined>>({});
  const identities = useQuery({
    queryKey: tenantMigrationKeys.identities(job.id),
    queryFn: () => listImportIdentities(job.id),
    enabled: job.status === "awaiting_identity" || job.status === "ready",
  });
  const submit = useMutation({
    mutationFn: () => submitIdentityDecisions(job.id, {
      decisions: (identities.data ?? []).map((identity) => ({
        source_user_id: String(identity.id),
        ...(drafts[String(identity.id)] ?? defaultDecision),
      })),
    }),
    onError: (error) => {
      const ids = addressHeldIds(error);
      if (ids.length) setHeldIds(ids);
      const differing = addressDiffersIds(error);
      if (differing.length) setDifferIds(differing);
      const closed = accountUnlinkableIds(error);
      if (closed.length) setUnlinkable(Object.fromEntries(closed.map((id) => [id, (drafts[id] ?? defaultDecision).target_user_id])));
    },
    onSuccess: (next) => {
      client.setQueryData(tenantMigrationKeys.import(job.id), next);
      client.invalidateQueries({ queryKey: tenantMigrationKeys.imports });
    },
  });
  const decisionFor = (id: number) => drafts[String(id)] ?? defaultDecision;
  const choicesAvailable = job.status === "awaiting_identity" || Boolean(submit.data);
  const update = (id: number, patch: Partial<DraftDecision>) => setDrafts((current) => ({
    ...current,
    [String(id)]: { ...decisionFor(id), ...patch },
  }));

  if (!active) return null;
  return (
    <section className="mt-3 rounded-md border border-line bg-bg p-3" aria-labelledby={`identity-title-${job.id}`}>
      <h4 className="title-section" id={`identity-title-${job.id}`}>{t`Per-person identity decisions`}</h4>
      <p className="mt-1 text-sm text-muted">{t`Review every mapping before starting materialization. Linking preserves an existing target account; walk-in creates a non-login identity for attribution.`}</p>
      {identities.isLoading ? <p className="mt-3 text-sm text-muted">{t`Reading archived identities…`}</p> : null}
      <ErrorText error={identities.error} />
      <div className="mt-3 grid gap-3">
        {(identities.data ?? []).map((identity) => {
          const decision = decisionFor(identity.id);
          return (
            <article className="rounded-md border border-line bg-surface p-3" key={identity.id}>
              <p className="font-semibold text-ink">{identity.display_name || identity.username}</p>
              <p className="break-words text-xs text-muted">{identity.email || t`No email`} · {identity.phone || t`No phone`} · {t`source user ${ph({ identityId: identity.id })}`}</p>
              {choicesAvailable ? <div className="mt-2 grid gap-3 @2xl:grid-cols-3">
                <label className="text-sm text-ink">
                  {t`Identity resolution`}<select
                    aria-label={t`Identity resolution for ${ph({ identityDisplayName: identity.display_name || identity.username })}`}
                    className="desk-input mt-1 w-full"
                    value={decision.identity_resolution}
                    onChange={(event) => update(identity.id, {
                      identity_resolution: event.target.value as DraftDecision["identity_resolution"],
                      target_user_id: event.target.value === "link_existing" ? decision.target_user_id : null,
                      without_address: event.target.value === "link_existing" ? undefined : decision.without_address,
                      other_address: undefined,
                    })}
                  >
                    <option value="create_walk_in">{t`Create walk-in`}</option>
                    <option value="link_existing">{t`Link existing account`}</option>
                  </select>
                </label>
                {decision.identity_resolution === "link_existing" ? (
                  <TargetAccountPicker personName={identity.display_name || identity.username} targetId={decision.target_user_id ?? null}
                    onChange={(id) => update(identity.id, { target_user_id: id, other_address: undefined })} />
                ) : null}
                <label className="text-sm text-ink">
                  {t`Membership`}<select
                    aria-label={t`Membership for ${ph({ identityDisplayName: identity.display_name || identity.username })}`}
                    className="desk-input mt-1 w-full"
                    value={decision.membership_disposition}
                    onChange={(event) => update(identity.id, { membership_disposition: event.target.value as DraftDecision["membership_disposition"] })}
                  >
                    <option value="import_membership">{t`Import membership`}</option>
                    <option value="no_membership">{t`Do not import membership`}</option>
                  </select>
                </label>
              </div> : null}
              {choicesAvailable && heldIds.includes(String(identity.id)) ? (
                <AddressHeldChoice id={`${job.id}-${identity.id}`} decision={decision}
                  onChange={(withoutAddress) => update(identity.id, { without_address: withoutAddress })} />
              ) : null}
              {choicesAvailable && decision.target_user_id && unlinkable[String(identity.id)] === decision.target_user_id ? (
                <p className="mt-3 rounded-md border border-danger-line bg-surface p-3 text-sm text-danger">
                  {t`Account ${ph({ accountId: decision.target_user_id })} here is closed, erased or cannot hold this person's staff roles, so they cannot be linked to it. Choose another account, or create a walk-in.`}
                </p>
              ) : null}
              {choicesAvailable && differIds.includes(String(identity.id)) && decision.identity_resolution === "link_existing" && decision.target_user_id ? (
                <OtherAddressChoice id={`${job.id}-${identity.id}`} personName={identity.display_name || identity.username} decision={decision}
                  onChange={(confirmed) => update(identity.id, { other_address: confirmed || undefined })} />
              ) : null}
            </article>
          );
        })}
      </div>
      {job.status === "awaiting_identity" ? (
        <button
          className="desk-button-primary mt-3"
          type="button"
          disabled={submit.isPending || !identities.data || identities.data.some((identity) => {
            const decision = decisionFor(identity.id);
            return decision.identity_resolution === "link_existing" && !decision.target_user_id;
          })}
          onClick={() => submit.mutate()}
        >
          {submit.isPending ? <><BoxArt size={16} mono />{t`Submitting decisions…`}</> : t`Submit all identity decisions`}
        </button>
      ) : submit.data ? <LiveStatus className="mt-3 text-sm font-semibold text-success-ink">{t`Identity decisions accepted. Review the choices above before running the import.`}</LiveStatus> : (
        <p className="mt-3 text-sm text-warn-ink">{t`Decisions were accepted in an earlier session. The API returns the exact people but not the saved mapping choices; verify the prior review record before running.`}</p>
      )}
      <ErrorText error={submit.error} field="decisions" />
    </section>
  );
}

/** An account here already uses this person's address: link that account above, or bring them in without it. */
function AddressHeldChoice({ id, decision, onChange }: { id: string; decision: DraftDecision; onChange: (withoutAddress: boolean) => void }) {
  const hint = `address-held-${id}`;
  return (
    <div className="mt-3 grid gap-1 rounded-md border border-warn bg-warn-soft p-3">
      <p className="text-sm text-warn-ink">{t`An account here already uses this person's address. Link that account, or add them without it.`}</p>
      {decision.identity_resolution === "create_walk_in" ? <>
        <label className="flex min-h-11 items-center gap-3 text-sm font-semibold text-ink">
          <input type="checkbox" className="h-5 w-5 shrink-0" aria-describedby={hint} checked={Boolean(decision.without_address)}
            onChange={(event) => onChange(event.target.checked)} />
          {t`Add as a walk-in without address or sign-in`}
        </label>
        <p id={hint} className="text-sm text-muted">{t`They arrive as a walk-in without sign-in or staff role.`}</p>
      </> : null}
    </div>
  );
}

/** The chosen account here has another address than the old server had, or none: confirmed per person, never for all. */
function OtherAddressChoice({ id, personName, decision, onChange }: {
  id: string; personName: string; decision: DraftDecision; onChange: (confirmed: boolean) => void;
}) {
  const hint = `other-address-${id}`;
  return (
    <div className="mt-3 grid gap-1 rounded-md border border-warn bg-warn-soft p-3">
      <p className="text-sm text-warn-ink">{t`The account chosen for ${ph({ personName })} has another address than on the old server, or one of them has none. Check that it is the same person.`}</p>
      <label className="flex min-h-11 items-center gap-3 text-sm font-semibold text-ink">
        <input type="checkbox" className="h-5 w-5 shrink-0" aria-describedby={hint} checked={Boolean(decision.other_address)}
          onChange={(event) => onChange(event.target.checked)} />
        {t`Account ${ph({ accountId: decision.target_user_id ?? "" })} is ${ph({ personName })}`}
      </label>
      <p id={hint} className="text-sm text-muted">{t`Whoever signs in to that account gets ${ph({ personName })}'s history, memberships and payments from the old server.`}</p>
    </div>
  );
}
