import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { useServerDraft } from "../../lib/useServerDraft";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function WebsiteEmbedOrigins({ makerspaceId }: { makerspaceId: number }) {
  const key = ["website-embed-origins", makerspaceId];
  const path = `/admin/makerspaces/${makerspaceId}/website-embed-origins/`;
  const client = useQueryClient();
  const query = useQuery({ queryKey: key, queryFn: async () => {
    const data = await staffRequest<{ origins: string[] }>(path);
    if (!Array.isArray(data.origins) || data.origins.some((value) => typeof value !== "string")) throw new Error(t`Embed settings are unavailable.`);
    return data;
  } });
  const { value: origins, set: setOrigins, saved } = useServerDraft(query.data?.origins.join("\n") ?? "");
  const dirty = origins !== (query.data?.origins.join("\n") ?? "");
  const save = useMutation({ mutationFn: () => staffRequest(path, { method: "PUT", body: JSON.stringify({ origins: origins.split("\n").map((row) => row.trim()).filter(Boolean) }) }),
    onMutate: () => origins,
    onSuccess: async (_data, _next, sent) => { await client.invalidateQueries({ queryKey: key }); saved(sent); },
  });
  return <form data-settings-unsaved={dirty || undefined} className="grid gap-2 border-t border-line pt-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
    <label className="grid gap-2 text-sm font-semibold text-ink">{t`Website embed origins`}<textarea className="desk-input w-full min-w-0 font-normal" rows={3} value={origins} onChange={(e) => setOrigins(e.target.value)} disabled={query.isLoading || Boolean(query.error)} /></label>
    <p className="text-sm text-muted">{t`One exact HTTPS origin per line, for example https://partner.example. No paths or wildcards. Empty disables embeds. Each domain's website and embed features must also be enabled.`}</p>
    {query.isLoading ? <LogoLoader label={t`Loading embed settings…`} size={48} className="min-h-16 py-3" /> : null}
    {query.error || save.error ? <p role="alert" className="text-sm text-danger">{(query.error || save.error)?.message}</p> : null}
    {query.error && isRetryable(query.error) ? <button className="desk-button w-fit" type="button" onClick={() => query.refetch()}>{t`Retry embed settings`}</button> : null}
    <button className="desk-button-primary w-fit" type="submit" disabled={query.isLoading || Boolean(query.error) || save.isPending || !dirty}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save embed origins`}</button>
    {save.isSuccess && !dirty ? <LiveStatus className="text-sm text-success-ink">{t`Embed origins saved.`}</LiveStatus> : null}
  </form>;
}
