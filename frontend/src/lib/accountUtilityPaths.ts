/** The page that offers one prepared copy of a person's data; it works while the space is paused (decision 2365). */
export function isPreparedCopyPath(pathname: string) {
  return /^\/(?:m\/[^/]+\/)?member\/your-data\/\d+\/[^/]+\/?$/.test(pathname);
}

/** These routes use the personal account even on a tenant URL. */
export function isAccountUtilityPath(pathname: string) {
  return /^\/(?:m\/[^/]+\/)?member\/account\/(?:saved-details|security-activity)\/?$/.test(pathname) || isPreparedCopyPath(pathname);
}
