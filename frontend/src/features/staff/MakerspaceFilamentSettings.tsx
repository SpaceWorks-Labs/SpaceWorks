import { t } from "@lingui/core/macro";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { ErrorText, Field, SettingsRow } from "../../components/ui";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { StatusPill as Badge } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import type { Makerspace } from "./StaffPanels";
import { readTypedNumber } from "../../lib/typedNumber";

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
        body: JSON.stringify({ filament_low_stock_threshold_grams: next }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["makerspace-settings", makerspace.id] });
      queryClient.invalidateQueries({ queryKey: ["makerspaces"] });
      queryClient.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
    },
  });

  // r4 F4 (decision 2326): an emptied threshold is refused, never saved as 0 (which turns the alert off).
  const typed = readTypedNumber(thresholdInput, 2);
  const currentNumber = Number(currentThreshold);
  const nextNumber = typed.state === "number" ? typed.value : Number.NaN;
  const invalid = typed.state !== "number" || nextNumber < 0;
  const saveDisabled =
    loading || updateThreshold.isPending || invalid || nextNumber === currentNumber;
  const errors = placeFieldErrors(updateThreshold.error, ["filament_low_stock_threshold_grams"]);
  const submit = () => { if (!saveDisabled && typed.state === "number") updateThreshold.mutate(typed.exact); };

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
        <Field label={t`Threshold (g)`} error={typed.state === "empty" ? t`Enter a weight in grams. Use 0 to turn the alert off.` : invalid ? t`Enter zero or a positive gram value.` : errors.on("filament_low_stock_threshold_grams")}><input
            className="desk-input"
            inputMode="decimal"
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
