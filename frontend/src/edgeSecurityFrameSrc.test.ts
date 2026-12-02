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
