const RESERVED = new Set(('.well-known about account admin api assets auth bookings boot.js browser-alerts-sw.js checkout config.js control '
  + 'discover display docs e embed event-check-in events favicon.ico features fonts guest-admin health '
  + 'healthz help hosting index.html install inventory items kiosk m machine-jobs machine-service machines '
  + 'media member member-sw.js mfa now o oauth organization-invitations organizations pay print privacy redoc '
  + 'reset-password robots.txt scanner schema security setup share shop sitemap.xml spaces staff '
  + 'staff-invitations static stats superadmin sw.js technician-opt-in terms verify').split(' '));
const UUID = '[0-9a-fA-F-]{36}';

export function safePath(pathname) {
  if (/%2f/i.test(pathname)) return null;
  let path;
  try { path = decodeURIComponent(pathname); } catch { return null; }
  // Refuse ambiguous encodings before a downstream proxy can decode them again.
  if (/[\\\u0000-\u0020\u007f%#?]/.test(path) || path.includes('//')
      || path.split('/').some(part => part === '.' || part === '..')) return null;
  return path;
}

/** A tenant public page document: /m/<slug>, /o/<slug> or a single-segment page handle. */
export function isPublicPagePath(path) {
  if (/^\/(?:m|o)\/[^/]+\/?$/.test(path)) return true;
  const handle = path.match(/^\/([a-z0-9](?:[a-z0-9._-]{1,28}[a-z0-9]))\/?$/);
  return Boolean(handle && !RESERVED.has(handle[1]));
}

export function route(path, userAgent = '') {
  if (/^\/(?:control|mfa\/control)(?:\/|$)/i.test(path)
      || /^\/api\/v1\/(?:internal|metrics)(?:\/|$)/i.test(path)) return { kind: 'deny' };
  if (/^\/config\.js\/?$/.test(path)) return { kind: 'config' };
  if (/^\/(?:api|share|embed|static|redoc|schema)(?:\/|$)/.test(path)
      || /^\/(?:robots\.txt|sitemap\.xml)$/.test(path)) return { kind: 'proxy', path };
  if (/bot|crawler|spider|slack|facebookexternalhit|twitter|whatsapp|linkedin/i.test(userAgent)) {
    const event = path.match(new RegExp(`^/(?:m/[^/]+/)?events/(${UUID})/?$`))
      || path.match(new RegExp(`^/e/(${UUID})/?$`));
    if (event) return { kind: 'proxy', path: `/share/events/${event[1]}/` };
    const booking = path.match(new RegExp(`^/(?:m/[^/]+/)?bookings/(${UUID})/?$`));
    if (booking) return { kind: 'proxy', path: `/share/bookings/${booking[1]}/` };
    const member = path.match(/^\/@([a-z0-9](?:[a-z0-9._-]{1,28}[a-z0-9]))\/?$/i);
    if (member) return { kind: 'proxy', path: `/share/profiles/${member[1]}/` };
    const handle = path.match(/^\/([a-z0-9](?:[a-z0-9._-]{1,28}[a-z0-9]))\/?$/);
    if (handle && !RESERVED.has(handle[1])) return { kind: 'proxy', path: `/share/pages/${handle[1]}/` };
  }
  return { kind: 'asset' };
}
