import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { propertyEvidenceApi } from '@/api/propertyEvidence';
import { setAccessToken } from '@/api/client';

describe('Property evidence API', () => {
  beforeEach(() => setAccessToken('synthetic.token'));
  afterEach(() => { setAccessToken(null); vi.unstubAllGlobals(); });
  it('posts typed zero, date semantics and unconfirmed match with the authenticated session', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}', { status: 201 })); vi.stubGlobal('fetch', fetch);
    const body = { fact_key: 'unit_count' as const, value: 0, source_name: null, source_reference: 'document: synthetic', checked_date: '2026-12-20', as_of_date: '2026-01-01', note: null, property_match: 'unconfirmed' as const };
    await propertyEvidenceApi.add('p1', body);
    const [url, init] = fetch.mock.calls[0];
    expect(url).toContain('/v1/property-evidence/p1/claims'); expect(init.method).toBe('POST');
    expect(init.credentials).toBe('include'); expect(new Headers(init.headers).get('Authorization')).toBe('Bearer synthetic.token');
    expect(JSON.parse(init.body)).toEqual(body);
  });
  it('binds the JSON download to the exact displayed fingerprint and encodes the selector', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}', { status: 200, headers: { 'Content-Disposition': 'attachment; filename="evidence.json"' } })); vi.stubGlobal('fetch', fetch);
    const result = await propertyEvidenceApi.export('p/1', 'snapshot+1');
    expect(fetch.mock.calls[0][0]).toContain('/property-evidence/p%2F1/export?expected_fingerprint=snapshot%2B1');
    expect(result.filename).toBe('evidence.json');
  });
  it('retains the explicit withdrawal reason without replacing original content', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}', { status: 200 })); vi.stubGlobal('fetch', fetch);
    await propertyEvidenceApi.withdraw('p1', 'c1', 'Synthetic mismatch');
    expect(fetch.mock.calls[0][0]).toContain('/property-evidence/p1/claims/c1/withdraw');
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ reason: 'Synthetic mismatch' });
  });
});
