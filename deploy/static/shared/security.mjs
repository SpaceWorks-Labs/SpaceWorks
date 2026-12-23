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

export function securityHeaders(env, headers = new Headers(), { embed = false, privateResponse = true, publicPage = false } = {}) {
  headers.set('X-Content-Type-Options', 'nosniff');
  headers.set('Referrer-Policy', 'no-referrer');
  headers.set('Strict-Transport-Security', 'max-age=31536000');
  headers.set('Permissions-Policy', 'camera=(self), microphone=(), geolocation=(self)');
  if (!embed) {
    headers.set('X-Frame-Options', 'DENY');
    // Explicit origin lists only; no wildcard storage, preview or analytics trust.
    headers.set('Content-Security-Policy', [
      "default-src 'self'", `script-src 'self' 'wasm-unsafe-eval' ${origins(env.ANALYTICS_SCRIPT_ORIGINS)}`,
      "style-src 'self' 'unsafe-inline'", "font-src 'self'", "worker-src 'self' blob:",
      // Presigned uploads go to the published storage origins, so connect-src always admits them.
      `connect-src 'self' ${[...new Set([...origins(env.CONNECT_ORIGINS).split(' '), ...storageOrigins(env.STORAGE_ORIGINS)])].filter(Boolean).join(' ')}`,
      `img-src 'self' data: blob: ${origins(env.IMAGE_ORIGINS)}`,
      `media-src 'self' blob: ${origins(env.MEDIA_ORIGINS)}`,
      // Decision 263: embedded Metabase/Grafana dashboards; same as default-src while unset.
      `frame-src 'self' ${origins(env.FRAME_ORIGINS)}${publicPage ? ` ${PAGE_FRAME_ORIGINS}` : ''}`, "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'",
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
