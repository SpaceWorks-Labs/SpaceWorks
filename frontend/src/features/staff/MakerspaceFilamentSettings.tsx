import { t } from "@lingui/core/macro";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { ErrorText, Field, SettingsRow } from "../../components/ui";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { StatusPill as Badge } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import type { Makerspace } from "./StaffPanels";

type Props = {
  makerspace: Makerspace;
  settings?: Makerspace;
  loading: boolean;
};

export function MakerspaceFilamentSettings({ makerspace, settings, loading }: Props) {
  const queryClient = useQueryClient();
  const currentThreshold =
    settings?.filament_low_stock_threshold_grams ??
    makerspace.filament_low_stock_threshold_grams ??
    "0.00";
  const [thresholdInput, setThresholdInput] = useState(String(currentThreshold));

  useEffect(() => {
    setThresholdInput(String(currentThreshold));
  }, [currentThreshold, makerspace.id]);

  const updateThreshold = useMutation({
    mutationFn: (next: string) =>
      staffRequest<Makerspace>(`/admin/makerspaces/${makerspace.id}`, {
        method: "PATCH",
        body: JSON.stringify({ filament_low_stock_threshold_grams: next || "0" }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["makerspace-settings", makerspace.id] });
      queryClient.invalidateQueries({ queryKey: ["makerspaces"] });
      queryClient.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
    },
  });

  const normalizedThreshold = thresholdInput.trim() || "0";
  const currentNumber = Number(currentThreshold);
  const nextNumber = Number(normalizedThreshold);
  const invalid = Number.isNaN(nextNumber) || nextNumber < 0;
  const saveDisabled =
    loading || updateThreshold.isPending || invalid || nextNumber === currentNumber;
  const errors = placeFieldErrors(updateThreshold.error, ["filament_low_stock_threshold_grams"]);
  const submit = () => { if (!saveDisabled) updateThreshold.mutate(normalizedThreshold); };

  return (
    <SettingsRow label={t`Filament low-stock threshold`} helper={t`Auto-add a printing to-buy item when an active spool reaches this remaining weight. Set 0 to turn it off.`}><div className="@container grid min-w-0 gap-4">
      <form
        className="grid min-w-0 gap-3  md:items-end"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <div className="grid min-w-0 max-w-2xl gap-2 md:items-start">
          <div className="flex flex-wrap items-center gap-2">

            <Badge label="" tone={currentNumber > 0 ? "success" : "neutral"}>
              {currentNumber > 0 ? `${currentThreshold}g` : t`Off`}
            </Badge>
          </div>

          {errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(updateThreshold.error) && !saveDisabled ? submit : undefined} /> : null}
        </div>
        <Field label={t`Threshold (g)`} error={invalid ? t`Enter zero or a positive gram value.` : errors.on("filament_low_stock_threshold_grams")}><input
            className="desk-input"
            type="number"
            min={0}
            step="0.01"
            value={thresholdInput}
            disabled={loading || updateThreshold.isPending}
            onChange={(event) => setThresholdInput(event.target.value)}
          />
        </Field>
        <SettingsEditorActions dirty={nextNumber !== currentNumber} onDiscard={() => setThresholdInput(String(currentThreshold))} pending={updateThreshold.isPending} disabled={saveDisabled} />
      </form>
    </div></SettingsRow>
  );
}
