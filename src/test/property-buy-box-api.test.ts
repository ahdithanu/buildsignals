import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { propertyBuyBoxApi } from '@/api/propertyBuyBox';
import { setAccessToken } from '@/api/client';

const response = (value: unknown) => new Response(JSON.stringify(value), { status: 200, headers: { 'Content-Type': 'application/json' } });
describe('Property buy box API', () => {
  beforeEach(() => { setAccessToken('synthetic.token'); });
  afterEach(() => { setAccessToken(null); vi.unstubAllGlobals(); });
  it('uses authenticated JSON writes and preserves null versus zero bounds and the expected version', async () => {
    const fetch = vi.fn().mockResolvedValue(response({ buy_box: null })); vi.stubGlobal('fetch', fetch);
    const body = { name: 'Zero known', state: null, county: null, min_units: 0, max_units: null, expected_version: 0 };
    await propertyBuyBoxApi.save(body);
    const [url, init] = fetch.mock.calls[0];
    expect(url).toContain('/v1/property-buy-box'); expect(init.method).toBe('PUT');
    expect(init.credentials).toBe('include'); expect(new Headers(init.headers).get('Authorization')).toBe('Bearer synthetic.token');
    expect(JSON.parse(init.body)).toEqual(body);
  });
  it('binds exports to the displayed criteria version and requests a bounded page', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('csv', { status: 200, headers: { 'Content-Disposition': 'attachment; filename="fit.csv"', 'X-Exported-Count': '100', 'X-Omitted-Count': '3' } })); vi.stubGlobal('fetch', fetch);
    const exported = await propertyBuyBoxApi.export(100, 4);
    expect(fetch.mock.calls[0][0]).toContain('/property-buy-box/export?limit=100&offset=100&expected_version=4');
    expect(exported.filename).toBe('fit.csv'); expect(exported.exportedCount).toBe(100); expect(exported.omittedCount).toBe(3);
  });
});
