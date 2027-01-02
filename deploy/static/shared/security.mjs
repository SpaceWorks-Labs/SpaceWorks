export function httpsOrigin(value) {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.pathname !== '/'
      || url.search || url.hash) throw new Error('invalid_origin');
  return url.origin;
}

function origins(value = '') {
  return value.split(/\s+/).filter(Boolean).map(httpsOrigin).join(' ');
}

// Line-web-02-r3 F20: object storage is always on another origin on Pages, Vercel and Netlify, so the
// static variant publishes it like the Docker image does (frontend/docker-entrypoint.d/30-write-config.sh).
// Comma- or space-separated exact HTTPS origins; one bad entry refuses the config, like invalid_api_url.
export function storageOrigins(value = '') {
  try {
    return [...new Set(value.split(/[\s,]+/).filter(Boolean).map(httpsOrigin))];
  } catch {
    throw new Error('invalid_storage_origins');
  }
}

export function publicConfig(env) {
  const apiUrl = env.PUBLIC_API_URL || '/api';
  if (apiUrl !== '/api') {
    const url = new URL(apiUrl);
    httpsOrigin(url.origin);
    if (url.pathname !== '/api' || url.username || url.password || url.search || url.hash) throw new Error('invalid_api_url');
  }
  const config = { apiUrl, originBootstrap: env.ORIGIN_BOOTSTRAP === 'true' };
  if (env.STORAGE_ORIGINS) config.storageOrigins = storageOrigins(env.STORAGE_ORIGINS);
  if (env.PUBLIC_TENANT_TOKEN) {
    if (env.PUBLIC_TENANT_TOKEN.length > 4096 || /[\u0000-\u0020\u007f]/.test(env.PUBLIC_TENANT_TOKEN)) throw new Error('invalid_public_tenant_token');
    config.tenantToken = env.PUBLIC_TENANT_TOKEN;
  }
  return config;
}

// Decision 960: a space's public page may embed a video, from these two privacy-mode hosts only
// (the server accepts just youtube-nocookie and Vimeo dnt=1 URLs). Never the console or /control/.
export const PAGE_FRAME_ORIGINS = 'https://www.youtube-nocookie.com https://player.vimeo.com';

// Sign-in scripts, frames and calls, only for what this deployment switched on; the same origins as the Docker
// image (frontend/docker-entrypoint.d/40-web-analytics.sh) and Django (accounts/social_csp.py).
const SIGN_IN = {
  google: { script: ['https://accounts.google.com'], frame: ['https://accounts.google.com'],
    style: ['https://accounts.google.com'], connect: ['https://accounts.google.com', 'https://oauth2.googleapis.com'] },
  apple: { script: ['https://appleid.cdn-apple.com'], frame: ['https://appleid.apple.com'], style: [],
    connect: ['https://appleid.apple.com'] },
  // The project's own auth domain (its sign-in frame) differs per project: list it in FRAME_ORIGINS.
  firebase: { script: ['https://apis.google.com'], frame: [], style: [],
    connect: ['https://identitytoolkit.googleapis.com', 'https://securetoken.googleapis.com'] },
  turnstile: { script: ['https://challenges.cloudflare.com'], frame: ['https://challenges.cloudflare.com'], style: [],
    connect: ['https://challenges.cloudflare.com'] },
};

function signInOrigins(env) {
  const names = (env.SOCIAL_SIGNIN_PROVIDERS || '').split(/[\s,]+/).filter(Boolean);
  if (names.some(name => !['google', 'apple'].includes(name))) throw new Error('invalid_social_signin_providers');
  if (env.IDENTITY_PROVIDER === 'firebase') names.push('firebase');
  if (env.TURNSTILE_ENABLED === 'true') names.push('turnstile');
  return kind => names.flatMap(name => SIGN_IN[name][kind]).map(origin => ` ${origin}`).join('');
}

export function securityHeaders(env, headers = new Headers(), { embed = false, privateResponse = true, publicPage = false, upstream = false } = {}) {
  headers.set('X-Content-Type-Options', 'nosniff');
  headers.set('Referrer-Policy', 'no-referrer');
  headers.set('Strict-Transport-Security', 'max-age=31536000');
  headers.set('Permissions-Policy', 'camera=(self), microphone=(), geolocation=(self)');
  if (!embed) {
    // The backend's own policy (a sandboxed private download, say) is stricter than the page policy: keep it.
    if (!upstream || !headers.has('X-Frame-Options')) headers.set('X-Frame-Options', 'DENY');
    const signIn = signInOrigins(env);
    // Explicit origin lists only; no wildcard storage, preview or analytics trust.
    if (!upstream || !headers.has('Content-Security-Policy')) headers.set('Content-Security-Policy', [
      "default-src 'self'", `script-src 'self' 'wasm-unsafe-eval' ${origins(env.ANALYTICS_SCRIPT_ORIGINS)}${signIn('script')}`,
      `style-src 'self' 'unsafe-inline'${signIn('style')}`, "font-src 'self'", "worker-src 'self' blob:",
      // Presigned uploads go to the published storage origins, so connect-src always admits them.
      `connect-src 'self' ${[...new Set([...origins(env.CONNECT_ORIGINS).split(' '), ...storageOrigins(env.STORAGE_ORIGINS)])].filter(Boolean).join(' ')}${signIn('connect')}`,
      `img-src 'self' data: blob: ${origins(env.IMAGE_ORIGINS)}`,
      `media-src 'self' blob: ${origins(env.MEDIA_ORIGINS)}`,
      // Decision 263: embedded Metabase/Grafana dashboards; same as default-src while unset.
      `frame-src 'self' ${origins(env.FRAME_ORIGINS)}${publicPage ? ` ${PAGE_FRAME_ORIGINS}` : ''}${signIn('frame')}`, "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'",
    ].join('; '));
  }
  if (privateResponse) {
    headers.set('Cache-Control', 'no-store');
    headers.set('CDN-Cache-Control', 'no-store');
    headers.set('Vercel-CDN-Cache-Control', 'no-store');
    headers.set('Netlify-CDN-Cache-Control', 'no-store');
    headers.delete('Expires'); headers.delete('ETag');
  }
  return headers;
}

export function failure(status, code) {
  return new Response(JSON.stringify({ code }), { status, headers: {
    'Content-Type': 'application/json', 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
    'X-Content-Type-Options': 'nosniff',
  } });
}
