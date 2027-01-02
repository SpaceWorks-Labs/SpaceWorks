import { t } from "@lingui/core/macro";
import { useId } from "react";

import { ErrorText } from "../../../components/ui";
import { isRetryable, placeFieldErrors, StructuredApiError } from "../../../lib/api/errors";
import { wireFieldErrors } from "../fieldErrorWiring";
import type { AnalyticsProvider, AnalyticsScope } from "./analyticsApi";
import { useGrafanaMutations } from "./grafanaApi";

/** Decision 263: show Metabase, Grafana or both. Saved straight away; nothing else changes. */
export function AnalyticsProviderChoice({ scope, value }: { scope: AnalyticsScope; value: AnalyticsProvider }) {
  return <ProviderEditor key={scope.kind === "space" ? scope.makerspaceId : scope.kind} scope={scope} value={value} />;
}

function ProviderEditor({ scope, value }: { scope: AnalyticsScope; value: AnalyticsProvider }) {
  const { update } = useGrafanaMutations(scope);
  const error = update.error;
  const failedPatch = update.variables;
  const retryable = error instanceof StructuredApiError ? error.status >= 500 : isRetryable(error);
  const errors = placeFieldErrors(error, ["provider"], error instanceof StructuredApiError ? error.message : t`Try again.`);
  const field = wireFieldErrors(errors.on, useId())("provider");
  const options: { key: AnalyticsProvider; label: string; help: string }[] = [
    { key: "metabase", label: t`Metabase`, help: t`Dashboards from your Metabase, signed by SpaceWorks.` },
    { key: "grafana", label: t`Grafana`, help: t`Dashboards from your Grafana, as public dashboards or rendered images.` },
    { key: "both", label: t`Both`, help: t`Show Metabase and Grafana dashboards side by side.` },
  ];
  return (
    <fieldset className="grid gap-2" aria-label={t`Dashboard tool`}>
      <legend className="text-sm font-semibold text-ink">{t`Dashboard tool`}</legend>
      {options.map((option) => (
        <label key={option.key} className="flex items-start gap-2 text-sm text-ink">
          <input type="radio" name={`analytics-provider-${scope.kind}`} value={option.key}
            checked={value === option.key} disabled={update.isPending}
            {...field.control} onChange={() => { if (!update.isPending) update.mutate({ provider: option.key }); }} />
          <span><span className="font-semibold">{option.label}</span> <span className="text-muted">{option.help}</span></span>
        </label>
      ))}
      {field.message}
      <ErrorText message={errors.general}
        onRetry={error && retryable && failedPatch ? () => update.mutate(failedPatch) : undefined} />
    </fieldset>
  );
}
