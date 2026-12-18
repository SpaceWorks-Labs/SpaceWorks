/** End-user navigation to an absolute secure address supplied by a server. */
export function safeExternalUrl(value: string | null | undefined, options?: { allow?: readonly string[] }): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password) return null;
    return !options?.allow || options.allow.includes(url.hostname) ? url.href : null;
  } catch {
    return null;
  }
}

export function safeDecodeURIComponent(value: string, decode = decodeURIComponent): string {
  try { return decode(value); } catch { return value; }
}
