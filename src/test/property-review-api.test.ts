import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { setAccessToken } from '@/api/client';
import { propertyReviewApi } from '@/api/propertyReview';
const response = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
describe('Property review API', () => {
  beforeEach(() => { setAccessToken('synthetic.token'); });
  afterEach(() => { setAccessToken(null); vi.unstubAllGlobals(); });
  it('requests bounded authenticated status pages', async () => {
    const fetch = vi.fn().mockResolvedValue(response({ items: [] })); vi.stubGlobal('fetch', fetch);
    await propertyReviewApi.list('follow_up', 50);
    const [url, init] = fetch.mock.calls[0];
    expect(url).toContain('/v1/property-review?status=follow_up&limit=50&offset=50');
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer synthetic.token');
  });
  it('writes a version-bound review without converting dates or sending property facts', async () => {
    const fetch = vi.fn().mockResolvedValue(response({ review: {} })); vi.stubGlobal('fetch', fetch);
    const body = { status: 'follow_up' as const, expected_version: 0, note: 'Check recorded owner', follow_up_date: '2026-12-31' };
    await propertyReviewApi.save('property/id', body);
    const [url, init] = fetch.mock.calls[0];
    expect(url).toContain('/v1/property-review/property%2Fid'); expect(init.method).toBe('PUT');
    expect(init.credentials).toBe('include'); expect(JSON.parse(init.body)).toEqual(body);
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer synthetic.token');
  });
});
