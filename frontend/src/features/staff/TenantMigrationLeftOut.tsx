import { ph, plural, t } from "@lingui/core/macro";

type Cleared = { record: string; id: string; name: string };
type LeftOut = { record: string; count: number };

/** backend-B08 r4/r5: what did not come along with a move. Read before api.ts has these fields. */
export function MoveLeftOutNotes({ report }: { report: object }) {
  const pictures = Number(Reflect.get(report, "pictures_left_out") ?? 0);
  const links = (Reflect.get(report, "organization_links") ?? {}) as { cleared?: Cleared[]; left_out?: LeftOut[] };
  const cleared = links.cleared ?? [];
  const leftOut = links.left_out ?? [];
  return <>
    {pictures ? <p className="mt-2 text-sm text-muted">{plural(ph({ pictures }), {
      one: "# profile picture changed during the move and was left out.",
      other: "# profile pictures changed during the move and were left out.",
    })}</p> : null}
    {cleared.length || leftOut.length ? <div className="mt-2 grid gap-1 rounded border border-warn bg-warn-soft p-2 text-sm text-warn-ink">
      <p className="font-semibold">{t`Organizations did not move`}</p>
      {cleared.length ? <p>{t`These records pointed to an organization on the old server. Choose one here.`}</p> : null}
      <ul className="grid gap-1">
        {cleared.map(row => <li key={`${row.record}-${row.id}`} className="break-words">
          {t`${ph({ record: row.record })} ${ph({ id: row.id })} ${ph({ name: row.name })}`}</li>)}
        {leftOut.map(row => <li key={row.record} className="break-words">
          {t`Left out because they belong to an organization: ${ph({ count: row.count })} of ${ph({ record: row.record })}`}</li>)}
      </ul>
    </div> : null}
  </>;
}
