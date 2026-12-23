import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";

import { BoxArt } from "../../components/BoxSpinner";
import {
  beginSupabase, exchangeHostedToken, finishFirebaseRedirect, hostedFailureMessage, linkHostedToken, runFirebase, upstreamLabel,
  type HostedProvider, type HostedResult,
} from "./hostedIdp";
import type { SocialIdentity } from "./LinkedSignInList";
import type { SocialConfig } from "./socialSdk";

/**
 * Member sign-in buttons for Supabase Auth and Firebase Auth providers (decision 949), in the same
 * shape and states as the other provider buttons. One button per upstream choice; a provider with a
 * single choice is labelled by its own name.
 */
function useNavigationPending() {
  const [pending, setPending] = useState("");
  useEffect(() => {
    const restore = (event: PageTransitionEvent) => { if (event.persisted) setPending(""); };
    window.addEventListener("pageshow", restore);
    return () => window.removeEventListener("pageshow", restore);
  }, []);
  return [pending, setPending] as const;
}

export function HostedIdpButtons({ providers, config, onResult, onError }: {
  providers: HostedProvider[];
  config: SocialConfig | undefined;
  onResult: (result: HostedResult) => void;
  onError: (message: string) => void;
}) {
  const [pending, setPending] = useNavigationPending();
  const handlers = useRef({ onResult, onError });
  handlers.current = { onResult, onError };
  const finished = useRef(false);

  useEffect(() => {
    if (finished.current || !config) return;
    finished.current = true;
    // Returning from a Firebase redirect (popup blocked): finish the sign-in this tab started.
    void finishFirebaseRedirect(config, "signin")
      .then(async (returned) => {
        if (!returned) return;
        handlers.current.onResult(await exchangeHostedToken(returned.pending.slug, returned.token, returned.pending.nonce));
      })
      .catch((failure: unknown) => handlers.current.onError(hostedFailureMessage(failure)));
  }, [config]);

  const start = async (provider: HostedProvider, upstream: string, key: string) => {
    setPending(key);
    onError("");
    try {
      if (provider.kind === "supabase") {
        await beginSupabase(provider, upstream, "signin");
        return; // the page is leaving; the callback route finishes the sign-in
      }
      const result = await runFirebase(provider, upstream, "signin");
      if (!result) return; // left for the Firebase redirect
      const outcome = await exchangeHostedToken(provider.slug, result.token, result.nonce);
      setPending("");
      onResult(outcome);
    } catch (failure) {
      setPending("");
      onError(hostedFailureMessage(failure));
    }
  };

  return <>{providers.flatMap(provider => provider.upstream.map(upstream => {
    const key = `${provider.key}:${upstream}`;
    const name = provider.upstream.length === 1 ? provider.displayName
      : `${upstreamLabel(upstream)} (${provider.displayName})`;
    return <button key={key} className="desk-button w-full max-w-[360px]" type="button" disabled={Boolean(pending)}
      onClick={() => void start(provider, upstream, key)}>
      {pending === key ? <><BoxArt size={16} mono />{t`Connecting to ${name}…`}</> : t`Continue with ${name}`}
    </button>;
  }))}</>;
}

/**
 * "Link Supabase" / "Link Firebase" for a signed-in member. Supabase leaves for the hosted sign-in and
 * the callback page links on return; Firebase links from its popup (or finishes its redirect here).
 */
export function HostedLinkButtons({ providers, config, onLinked, onError }: {
  providers: HostedProvider[];
  config: SocialConfig | undefined;
  onLinked: (row: SocialIdentity) => void;
  onError: (error: unknown) => void;
}) {
  const [pending, setPending] = useNavigationPending();
  const handlers = useRef({ onLinked, onError });
  handlers.current = { onLinked, onError };
  const finished = useRef(false);
  useEffect(() => {
    if (finished.current || !config) return;
    finished.current = true;
    void finishFirebaseRedirect(config, "link")
      .then(async (returned) => {
        if (returned) handlers.current.onLinked(await linkHostedToken(returned.pending.slug, returned.token, returned.pending.nonce));
      })
      .catch((failure: unknown) => handlers.current.onError(failure));
  }, [config]);
  const link = async (provider: HostedProvider) => {
    setPending(provider.key);
    try {
      if (provider.kind === "supabase") return await beginSupabase(provider, provider.upstream[0], "link");
      const result = await runFirebase(provider, provider.upstream[0], "link");
      if (!result) return;
      const row = await linkHostedToken(provider.slug, result.token, result.nonce);
      setPending("");
      onLinked(row);
    } catch (failure) {
      setPending("");
      onError(failure);
    }
  };
  return <>{providers.map(provider => <button key={provider.key} type="button" className="desk-button min-h-11"
    disabled={Boolean(pending)} onClick={() => void link(provider)}>
    {pending === provider.key ? <><BoxArt size={16} mono />{t`Opening ${ph({ displayName: provider.displayName })}…`}</> : t`Link ${ph({ displayName: provider.displayName })}`}
  </button>)}</>;
}
