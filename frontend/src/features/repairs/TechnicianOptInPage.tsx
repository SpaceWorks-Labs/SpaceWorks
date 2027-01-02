import { ph, t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { CenteredCardLayout } from "../../components/layouts";
import { ErrorText } from "../../components/ui";
import { publicV1Request, StructuredApiError } from "../../lib/api";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";

const CHAT_CHANNELS = ["whatsapp", "sms"] as const;
type ChatChannel = typeof CHAT_CHANNELS[number];
type OptIn = { makerspace_name: string; technician_name: string; has_phone: boolean; telegram_start: string | null;
  consent: { email: boolean; telegram: boolean; whatsapp: boolean; sms: boolean } };

/**
 * `technician-opt-in/:token`: the one-time link staff send a technician (#128 C-4). They agree
 * to repair requests by WhatsApp and/or SMS here; Telegram is a `/start` message to the bot.
 * Nothing else is possible from this page and it never shows their contact details.
 */
export function TechnicianOptInPage() {
  const { token = "" } = useParams();
  const client = useQueryClient();
  const path = `/public/technician-opt-in/${encodeURIComponent(token)}`;
  const query = useQuery({ queryKey: ["technician-opt-in", token], queryFn: () => publicV1Request<OptIn>(path), retry: false });
  const [channels, setChannels] = useState<ChatChannel[]>(["whatsapp"]);
  const accepting = useRef(false);
  const accept = useMutation({
    mutationFn: () => publicV1Request<OptIn>(path, { method: "POST", body: JSON.stringify({ channels }) }),
    onSuccess: data => client.setQueryData(["technician-opt-in", token], data),
    onSettled: () => { accepting.current = false; },
  });
  const data = query.data;
  const canAgree = data?.has_phone && channels.some(channel => !data.consent[channel]);
  function agree() {
    if (!canAgree || accepting.current) return;
    accepting.current = true;
    accept.mutate();
  }
  const invalidLink = query.error instanceof StructuredApiError && query.error.code === "opt_in_invalid";
  const errors = placeFieldErrors(accept.error, ["channels"]);
  const channelError = errors.on("channels");
  const labels = { whatsapp: t`WhatsApp`, sms: t`SMS` };
  const [first, second] = data ? CHAT_CHANNELS.filter(channel => data.consent[channel]).map(channel => labels[channel]) : [];
  const agreedList = second ? t`${first} and ${second}` : first;
  return <CenteredCardLayout media={{ icon: "HardHat", tone: "accent" }} eyebrow={data?.makerspace_name}
    title={data ? t`Repair requests for ${ph({ technicianName: data.technician_name })}` : t`Repair requests`}
    state={query.isLoading ? { status: "loading" } : query.isError ? { status: "error", error: invalidLink ? t`This link is invalid or has expired. Ask the space for a new one.` : query.error.message,
      onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined } : { status: "ready" }}
    body={data ? <>{t`${ph({ makerspaceName: data.makerspace_name })} would like to send you repair requests. Email always works. Choose the chat channels you agree to.`}</> : ""}
    content={data ? <div className="grid gap-3">
      {data.has_phone ? <fieldset className="grid gap-2" aria-describedby={channelError ? "technician-channel-error" : undefined}><legend className="eyebrow mb-1">{t`On the number the space has for you`}</legend>
        {CHAT_CHANNELS.map(channel => <label key={channel} className="flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" checked={channels.includes(channel) || data.consent[channel]} disabled={data.consent[channel]}
            onChange={() => setChannels(current => current.includes(channel) ? current.filter(item => item !== channel) : [...current, channel])} />
          {data.consent[channel] ? t`${ph({ label: labels[channel] })} (agreed)` : labels[channel]}</label>)}
        {channelError ? <p id="technician-channel-error" role="alert" className="text-sm text-danger">{channelError}</p> : null}
      </fieldset> : <p className="text-sm text-muted">{t`The space has no phone number for you, so only Telegram and email are possible.`}</p>}
      {data.consent.telegram ? <p className="text-sm">{t`You agreed to receive repair requests on Telegram.`}</p> : null}
      {data.telegram_start ? <p className="text-sm">{t`For Telegram, send `}<span className="code-text">{data.telegram_start}</span> {t` to the space's Telegram bot.`}</p> : null}
      {!data.consent.telegram && !data.telegram_start ? <p className="text-sm">{t`Ask the space for a fresh link to opt in to Telegram.`}</p> : null}
      {agreedList ? <LiveStatus className="text-sm text-success-ink">{t`Thanks, you agreed to ${agreedList}.`}</LiveStatus> : null}
      {errors.general ? <ErrorText message={errors.general} onRetry={canAgree && isRetryable(accept.error) ? agree : undefined} /> : null}
    </div> : null}
    primary={{ label: t`I agree`, pending: accept.isPending, disabled: !canAgree,
      disabledReason: data && !data.has_phone ? t`WhatsApp and SMS need a phone number. Ask the space to add yours.` : t`Choose a channel you have not agreed to yet.`, onClick: agree }} />;
}
