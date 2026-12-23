import { ph, t } from "@lingui/core/macro";
import { machineRefusalText } from "../../machineRefusals";
import { ConfirmDialog, ListRow, OverflowMenu } from "../../../../components/ui";
import { MachineTabContent } from "./MachineTabContent";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addMachineOperator,
  collectionResults,
  deleteMachineOperator,
  getMachineOperators,
  getOperatorCandidates,
  machineKeys,
  type MachineAccessLevel,
  type MachineOperator,
} from "../../machinesApi";
import { BoxArt } from "../../../../components/BoxSpinner";

export function OperatorsTab({ machineId, canDelegate }: { machineId: number; canDelegate: boolean }) {
  const queryClient = useQueryClient();
  const [userId, setUserId] = useState("");
  const [accessLevel, setAccessLevel] = useState<MachineAccessLevel>("operate");
  const [removing, setRemoving] = useState<MachineOperator | null>(null);
  const operators = useQuery({
    queryKey: machineKeys.operators(machineId),
    queryFn: () => getMachineOperators(machineId),
  });
  const candidates = useQuery({
    queryKey: machineKeys.operatorCandidates(machineId),
    queryFn: () => getOperatorCandidates(machineId),
    enabled: canDelegate,
  });
  const items = collectionResults(operators.data);
  const assignedUsers = new Set(items.map((operator) => operator.user));
  const eligibleCandidates = (candidates.data ?? []).filter((candidate) => !assignedUsers.has(candidate.user_id));
  const add = useMutation({
    mutationFn: () => addMachineOperator(machineId, {
      user_id: Number(userId),
      access_level: accessLevel,
    }),
    onSuccess: async () => {
      setUserId("");
      await queryClient.invalidateQueries({ queryKey: machineKeys.operators(machineId) });
    },
  });
  const remove = useMutation({
    mutationFn: (userPk: number) => deleteMachineOperator(machineId, userPk),
    onSuccess: async () => {
      setRemoving(null);
      await queryClient.invalidateQueries({ queryKey: machineKeys.operators(machineId) });
    },
  });
  const levelLabel = (level: string) => ({ operate: t`Operate`, manage: t`Manage`, full: t`Full` } as Record<string, string>)[level] ?? level;

  return (
    <section>
      <h3 className="title-section mb-3">{t`Machine operators`}</h3>
      <MachineTabContent query={operators} resource={t`operators`} empty={!items.length} message={t`No operators assigned. Add the first operator.`}>
      <div className="grid gap-2">
        {items.map((operator) => (
          <ListRow key={operator.id} title={operator.username} identity={{ kind: "avatar", name: operator.username, seed: String(operator.user) }}
            meta={levelLabel(operator.access_level)} right={canDelegate ? <OverflowMenu actions={[{ label: t`Remove`, tone: "danger", confirms: true, disabled: remove.isPending, disabledReason: t`Wait for the current change to finish.`, onClick: () => setRemoving(operator) }]} /> : undefined} />
        ))}
      </div>
      </MachineTabContent>
      {canDelegate ? (
        <form className="mt-3 grid gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-end"
          onSubmit={(event) => { event.preventDefault(); add.mutate(); }}>
          <label className="eyebrow grid gap-1">{t`Member`}<select className="desk-input" value={userId} disabled={candidates.isLoading}
              onChange={(event) => setUserId(event.target.value)} required>
              <option value="">{candidates.isLoading ? t`Loading members...` : t`Select a member`}</option>
              {eligibleCandidates.map((candidate) => (
                <option key={candidate.user_id} value={candidate.user_id}>
                  {candidate.display_name ? `${candidate.display_name} (${candidate.username})` : candidate.username}
                </option>
              ))}
            </select>
          </label>
          <label className="eyebrow grid gap-1">{t`Access level`}<select className="desk-input" value={accessLevel}
              onChange={(event) => setAccessLevel(event.target.value as MachineAccessLevel)}>
              <option value="operate">{t`Operate`}</option>
              <option value="manage">{t`Manage`}</option>
              <option value="full">{t`Full`}</option>
            </select>
          </label>
          <button className="desk-button-primary" type="submit" disabled={add.isPending || !userId}>
            {add.isPending ? <><BoxArt size={16} mono />{t`Adding...`}</> : t`Add`}
          </button>
        </form>
      ) : null}
      {candidates.error instanceof Error ? <p role="alert" className="mt-2 text-sm text-danger">{candidates.error.message}</p> : null}
      {add.error instanceof Error ? <p role="alert" className="mt-2 text-sm text-danger">{machineRefusalText(add.error)}</p> : null}
      <ConfirmDialog open={removing !== null} tone="danger" title={t`Remove ${ph({ removingUsername: removing?.username ?? "" })}?`}
        message={t`${ph({ removingUsername: removing?.username ?? "" })} loses ${ph({ levelLabel: levelLabel(removing?.access_level ?? "") })} access to this machine now. You can add them again later.`}
        confirmLabel={remove.isPending ? t`Removing…` : t`Remove`} pending={remove.isPending} error={remove.error ? new Error(machineRefusalText(remove.error)) : undefined}
        onCancel={() => { setRemoving(null); remove.reset(); }}
        onConfirm={() => { if (removing) remove.mutate(removing.user); }} />
    </section>
  );
}
