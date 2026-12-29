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
  it('requests the explicit basis and bounded history without sending a guessed fingerprint', async () => {
    const fetch = vi.fn().mockImplementation(async () => response({})); vi.stubGlobal('fetch', fetch);
    await propertyReviewApi.decisionBasis('property/id');
    expect(fetch.mock.calls[0][0]).toContain('/v1/property-review/property%2Fid/decision-basis');
    await propertyReviewApi.history('property/id', 50);
    expect(fetch.mock.calls[1][0]).toContain('/v1/property-review/property%2Fid/history?limit=50&offset=50');
  });
  it('preserves explicit decision and idempotency fields and downloads the selected historical event', async () => {
    const fetch = vi.fn().mockResolvedValue(response({ review: {} })); vi.stubGlobal('fetch', fetch);
    const body = { status: 'saved' as const, expected_version: 1, note: null, follow_up_date: null,
      decision_capture: { idempotency_key: 'synthetic-intent-0001', expected_basis_fingerprint: 'a'.repeat(64), acquisition_decision: 'monitor' as const, rationale: 'Check evidence', investment_thesis: null, reason_codes: ['evidence_gap' as const], supersedes_event_id: null } };
    await propertyReviewApi.save('property/id', body);
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(body);
    fetch.mockResolvedValue(new Response('synthetic frozen historical bytes', { headers: { 'Content-Disposition': 'attachment; filename="decision.json"' } }));
    await propertyReviewApi.exportHistory('property/id', 'event/id', 'json');
    expect(fetch.mock.calls[1][0]).toContain('/v1/property-review/property%2Fid/history/event%2Fid/export?format=json');
    expect(new Headers(fetch.mock.calls[1][1].headers).get('Authorization')).toBe('Bearer synthetic.token');
  });

});
