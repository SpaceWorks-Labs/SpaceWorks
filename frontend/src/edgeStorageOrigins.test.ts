// @vitest-environment node
/** Line-web-02-r3 F20: the static deploy variants publish the storage origin, as the Docker image does. */
import { describe, expect, it } from 'vitest';
// @ts-ignore security.mjs ships without a declaration file; the checks below pin its behaviour.
import { publicConfig, securityHeaders } from '../../deploy/static/shared/security.mjs';

const connect = (env: Record<string, string>) => String(securityHeaders(env, new Headers()).get('Content-Security-Policy'))
  .split('; ').find(part => part.startsWith('connect-src '));

describe('static deploy storageOrigins', () => {
  it('publishes STORAGE_ORIGINS as storageOrigins in config.js', () => {
    expect(publicConfig({ STORAGE_ORIGINS: 'https://r2.example' }).storageOrigins).toEqual(['https://r2.example']);
    expect(publicConfig({ STORAGE_ORIGINS: 'https://r2.example, https://cdn.example https://r2.example' }).storageOrigins)
      .toEqual(['https://r2.example', 'https://cdn.example']);
  });
  it('keeps today’s config when unset', () => {
    expect(publicConfig({})).toEqual({ apiUrl: '/api', originBootstrap: false });
  });
  it.each(['http://x', 'https://r2.example/bucket', 'https://user:pw@r2.example', '*', 'not a url'])('fails closed on %s', value => {
    expect(() => publicConfig({ STORAGE_ORIGINS: value })).toThrow('invalid_storage_origins');
  });
  it('admits the storage origins in connect-src for uploads, once', () => {
    expect(connect({ STORAGE_ORIGINS: 'https://r2.example', CONNECT_ORIGINS: 'https://r2.example https://api.example' }))
      .toBe("connect-src 'self' https://r2.example https://api.example");
  });
});
