import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LogoLoader } from "../../components/LogoLoader";
import { ErrorBlock, Field } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { presenceKeys } from "../presence/api";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Preference = { hidden_from_screens: boolean };

export function StaffScreenPrivacy({ makerspaceId, slug, accountId }: { makerspaceId: number; slug: string; accountId?: number }) {
  const client = useQueryClient();
  const queryKey = ["presence", "staff-screen-privacy", accountId, makerspaceId];
  const path = `/admin/makerspace/${makerspaceId}/presence-sessions/my-screen-privacy`;
  const preference = useQuery({ queryKey, queryFn: () => staffRequest<Preference>(path), retry: false });
  const save = useMutation({
    mutationFn: (hidden: boolean) => staffRequest<Preference>(path, {
      method: "PATCH", body: JSON.stringify({ hidden_from_screens: hidden }),
    }),
    onSuccess: (value) => {
      client.setQueryData(queryKey, value);
      void client.invalidateQueries({ queryKey: presenceKeys.member(slug) });
    },
  });
  return <div className="grid gap-3">
    <p className="text-sm text-muted">{t`Hide your check-in from this space’s public presence page and paired screens. Staff can still see your check-in in the roster.`}</p>
    {preference.isLoading ? <LogoLoader label={t`Loading screen privacy…`} size={48} /> : null}
    {preference.error ? <ErrorBlock error={preference.error} onRetry={() => { void preference.refetch(); }} /> : null}
    {preference.data ? <Field label={t`Hide me from screens`} className="min-h-11">
      <input type="checkbox" className="h-5 w-5 accent-accent" checked={preference.data.hidden_from_screens} disabled={save.isPending}
        onChange={event => save.mutate(event.target.checked)} />
    </Field> : null}
    {save.error ? <ErrorBlock error={save.error} /> : null}
    {save.isSuccess ? <LiveStatus className="text-sm">{t`Screen privacy saved.`}</LiveStatus> : null}
  </div>;
}
