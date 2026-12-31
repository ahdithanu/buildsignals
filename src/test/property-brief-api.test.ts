import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { propertyBriefApi } from '@/api/propertyBrief';
import { setAccessToken } from '@/api/client';

describe('Property brief API', () => {
  beforeEach(() => setAccessToken('synthetic.token'));
  afterEach(() => { setAccessToken(null); vi.unstubAllGlobals(); });
  it('uses private authenticated reads with an encoded property selector', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}', { status: 200 })); vi.stubGlobal('fetch', fetch); await propertyBriefApi.get('p/1'); const [url, init] = fetch.mock.calls[0]; expect(url).toContain('/v1/property-brief/p%2F1'); expect(init.credentials).toBe('include'); expect(new Headers(init.headers).get('Authorization')).toBe('Bearer synthetic.token');
  });
  it.each(['markdown', 'json'] as const)('requires the displayed fingerprint for %s export', async format => {
    const fetch = vi.fn().mockResolvedValue(new Response('synthetic', { status: 200, headers: { 'Content-Disposition': 'attachment; filename="brief.md"' } })); vi.stubGlobal('fetch', fetch); const result = await propertyBriefApi.export('p/1', 'snapshot+1', format); expect(fetch.mock.calls[0][0]).toContain(`/property-brief/p%2F1/export?expected_fingerprint=snapshot%2B1&format=${format}`); expect(result.filename).toBe('brief.md');
  });
});
