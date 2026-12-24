import { ph, t } from "@lingui/core/macro";
import { formatDate } from "../../../lib/format";
import { Card } from "../../../components/ui";
import { ScrollRegion } from "../../../components/ui/ScrollRegion";

function capacityStateLabel(state: string) {
  switch (state) {
    case "unlimited": return t`unlimited`;
    case "over_capacity": return t`over capacity`;
    case "full": return t`full`;
    case "available": return t`places available`;
    default: return state.replace(/_/g, " ");
  }
}
export type Funnel = {
  event_id: number; timezone_name: string;
  // AN-c1: `application_stage` rows (one per live review stage, by `stage_position`) sit between responded and going.
  stages: { key: string; label: string; count: number; denominator: number; percent: number | null; stage_position?: number | null }[];
  timeline: { date: string; count: number; previous_count: number }[];
  capacity: { limit: number | null; going: number; remaining: number | null; state: string };
  caveat: string; reading: string; hint: string;
};
export function EventFunnel({ data }: { data: Funnel }) {
  return <Card><section className="grid gap-4" aria-label={t`Event participation funnel`}><h4 className="font-semibold">{t`From interest to feedback`}</h4>
    <ol className="grid gap-4 sm:grid-cols-4">{data.stages.map(stage => <li key={`${stage.key}-${stage.stage_position ?? ""}`} className="grid gap-2"><span className="text-sm text-muted">{stage.key === "application_stage" ? t`Stage ${ph({ stagePosition: String(stage.stage_position) })}: ${ph({ stageLabel: stage.label })}` : stage.label}</span><span className="text-2xl font-semibold tabular-nums">{stage.count}</span><progress className="h-3 w-full accent-brand" max={100} value={Math.max(0, Math.min(100, stage.percent ?? 0))} aria-label={t`Share for ${ph({ stageLabel: stage.label })}`} /><span className="text-xs text-muted">{stage.denominator ? t`${ph({ stageCount: stage.count })} of ${ph({ denominator: stage.denominator })} · ${ph({ stagePercent: Math.round(stage.percent ?? 0) })}%` : t`No denominator yet`}</span></li>)}</ol>
    <p className="text-sm">{data.reading}</p><p className="text-sm text-muted">{data.caveat}</p><p className="rounded-xl border border-line bg-surface p-3 text-sm">{data.hint}</p>
    <p className="text-sm">{data.capacity.limit !== null ? t`Capacity: ${ph({ capacityStateLabel: capacityStateLabel(data.capacity.state) })} · ${ph({ going: data.capacity.going })} of ${ph({ capacityLimit: data.capacity.limit })} going` : t`Capacity: no limit`}</p>
    <ScrollRegion label={t`14-day signups · ${ph({ timezoneName: data.timezone_name })}`}><table className="w-full text-left text-sm"><caption className="mb-2 text-left font-semibold">{t`14-day signups · ${ph({ timezoneName: data.timezone_name })}`}</caption><thead><tr><th scope="col" className="p-2">{t`Day`}</th><th scope="col" className="p-2">{t`Signups`}</th><th scope="col" className="p-2">{t`Prior comparable day`}</th></tr></thead><tbody>{data.timeline.map(day => <tr key={day.date}><th className="p-2 font-normal" scope="row">{formatDate(`${day.date}T00:00:00`)}</th><td className="p-2 tabular-nums">{day.count}</td><td className="p-2 tabular-nums">{day.previous_count}</td></tr>)}</tbody></table></ScrollRegion>
  </section></Card>;
}
