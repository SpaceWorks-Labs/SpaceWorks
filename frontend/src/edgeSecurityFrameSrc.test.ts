// @vitest-environment node
import { describe, expect, it } from 'vitest';
// @ts-ignore security.mjs ships without a declaration file; the checks below pin its behaviour.
import { securityHeaders } from '../../deploy/static/shared/security.mjs';
// @ts-ignore routes.mjs ships without a declaration file.
import { isPublicPagePath } from '../../deploy/static/shared/routes.mjs';

type Env = Record<string, string | undefined>;
const csp = (env: Env, options?: { embed?: boolean; publicPage?: boolean }) => String(securityHeaders(env, new Headers(), options).get('Content-Security-Policy'));
const directive = (policy: string, name: string) => policy.split('; ').find(part => part.startsWith(`${name} `));

describe('edge Content-Security-Policy frame-src (AN-5, decision 263)', () => {
  it('trusts only the page itself while FRAME_ORIGINS is unset', () => {
    expect(directive(csp({}), 'frame-src')?.trim()).toBe("frame-src 'self'");
  });

  it('adds each configured https origin for embedded Metabase or Grafana dashboards', () => {
    const policy = csp({ FRAME_ORIGINS: 'https://metabase.example.com  https://grafana.example.com:3000' });
    expect(directive(policy, 'frame-src')).toBe("frame-src 'self' https://metabase.example.com https://grafana.example.com:3000");
  });

  it('keeps frame-ancestors none so SpaceWorks itself cannot be framed', () => {
    const policy = csp({ FRAME_ORIGINS: 'https://metabase.example.com' });
    expect(directive(policy, 'frame-ancestors')).toBe("frame-ancestors 'none'");
    expect(directive(policy, 'default-src')).toBe("default-src 'self'");
  });

  it.each([
    'http://metabase.example.com',
    'https://metabase.example.com/dashboards',
    'https://user:pw@metabase.example.com',
    'https://metabase.example.com?x=1',
    '*',
    'not a url',
  ])('refuses the unsafe frame origin %s', value => {
    expect(() => csp({ FRAME_ORIGINS: value })).toThrow();
  });

  it('does not use FRAME_ORIGINS to widen script, connect or image trust', () => {
    const policy = csp({ FRAME_ORIGINS: 'https://metabase.example.com' });
    for (const name of ['script-src', 'connect-src', 'img-src', 'media-src']) {
      expect(directive(policy, name)).not.toContain('metabase.example.com');
    }
  });

  it('sets no CSP on embed responses (they carry their own framing policy)', () => {
    const headers = securityHeaders({ FRAME_ORIGINS: 'https://metabase.example.com' }, new Headers(), { embed: true });
    expect(headers.get('Content-Security-Policy')).toBeNull();
    expect(headers.get('X-Frame-Options')).toBeNull();
  });
});

describe('tenant public pages may embed privacy-mode video (decision 960)', () => {
  const frames = (options?: { publicPage?: boolean }) => directive(csp({}, options), 'frame-src');
  it('widens frame-src to exactly youtube-nocookie and Vimeo player on a public page', () => {
    expect(frames({ publicPage: true })).toBe("frame-src 'self'  https://www.youtube-nocookie.com https://player.vimeo.com");
  });
  it('keeps every other route at the unchanged frame-src', () => {
    expect(frames()?.trim()).toBe("frame-src 'self'");
    expect(frames({ publicPage: false })?.trim()).toBe("frame-src 'self'");
  });
  it('adds the video hosts to nothing but frame-src', () => {
    const policy = csp({}, { publicPage: true });
    for (const name of ['script-src', 'connect-src', 'img-src', 'media-src', 'default-src']) {
      expect(directive(policy, name)).not.toMatch(/youtube|vimeo/);
    }
  });
  it.each(['/m/space', '/m/space/', '/o/org', '/my-lab', '/my-lab/'])('treats %s as a public page', path => {
    expect(isPublicPagePath(path)).toBe(true);
  });
  it.each(['/admin', '/admin/pages', '/control', '/control/', '/staff', '/m/space/admin', '/m/space/shop', '/api/v1/x', '/assets/x.js', '/'])('does not treat %s as a public page', path => {
    expect(isPublicPagePath(path)).toBe(false);
  });
});

describe('sign-in providers and the sign-in check on the static edge (aud-security P2-F12)', () => {
  it('admits nothing while no provider is switched on', () => {
    expect(csp({})).not.toMatch(/google|apple|cloudflare/);
  });
  it('admits exactly what the switched-on ones need', () => {
    const policy = csp({ SOCIAL_SIGNIN_PROVIDERS: 'google, apple', TURNSTILE_ENABLED: 'true' });
    expect(directive(policy, 'script-src')).toBe("script-src 'self' 'wasm-unsafe-eval'  https://accounts.google.com https://appleid.cdn-apple.com https://challenges.cloudflare.com");
    expect(directive(policy, 'frame-src')).toBe("frame-src 'self'  https://accounts.google.com https://appleid.apple.com https://challenges.cloudflare.com");
    expect(directive(policy, 'connect-src')).toContain('https://oauth2.googleapis.com');
  });
  it('admits the Firebase SDK hosts only for Firebase', () => {
    expect(directive(csp({ IDENTITY_PROVIDER: 'firebase' }), 'connect-src')).toContain('https://identitytoolkit.googleapis.com');
    expect(directive(csp({ IDENTITY_PROVIDER: 'supabase' }), 'connect-src')).not.toContain('googleapis');
  });
  it('fails closed on an unknown provider name', () => {
    expect(() => csp({ SOCIAL_SIGNIN_PROVIDERS: 'gogle' })).toThrow('invalid_social_signin_providers');
  });
});

describe('policies the backend already set (aud-security P2-F25)', () => {
  const own = { 'Content-Security-Policy': "sandbox; default-src 'none'", 'X-Frame-Options': 'SAMEORIGIN' };
  it('keeps the policy of a proxied private download', () => {
    const headers = securityHeaders({}, new Headers(own), { upstream: true });
    expect(headers.get('Content-Security-Policy')).toBe(own['Content-Security-Policy']);
    expect(headers.get('X-Frame-Options')).toBe('SAMEORIGIN');
  });
  it('fills in a missing one, and never trusts the static host for it', () => {
    expect(securityHeaders({}, new Headers(), { upstream: true }).get('Content-Security-Policy')).toContain("object-src 'none'");
    expect(securityHeaders({}, new Headers(own)).get('Content-Security-Policy')).toContain("frame-ancestors 'none'");
  });
});
