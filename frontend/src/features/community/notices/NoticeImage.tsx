import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { LogoLoader } from "../../../components/LogoLoader";

/**
 * A notice's picture. The bytes are fetched through the route that matches the reader (member, public or staff), so
 * a members-only picture is never reachable from the public page; the object URL is revoked when it is replaced.
 */
export function NoticeImage({ queryKey, alt, load }: { queryKey: readonly unknown[]; alt: string; load: () => Promise<Blob> }) {
  const query = useQuery({ queryKey, queryFn: load, retry: false, staleTime: 5 * 60_000, refetchOnWindowFocus: false });
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    if (!query.data) return;
    const value = URL.createObjectURL(query.data);
    setSrc(value);
    return () => URL.revokeObjectURL(value);
  }, [query.data]);
  if (query.isError) return <p className="text-sm text-muted">{t`Picture unavailable: ${alt}`}</p>;
  return src ? <img src={src} alt={alt} className="max-h-72 w-full rounded-xl object-contain" />
    : <LogoLoader label={t`Loading picture…`} size={48} className="min-h-16 py-3" />;
}
