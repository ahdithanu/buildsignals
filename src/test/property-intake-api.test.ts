import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient, apiClient, setAccessToken, setUnauthorizedHandler } from '@/api/client';
import { propertyIntakeApi } from '@/api/propertyIntake';

describe('Property intake multipart API', () => {
  beforeEach(() => { setAccessToken('synthetic-token'); });
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); setAccessToken(null); setUnauthorizedHandler(null); });

  it('sends authenticated multipart with the preview binding and no JSON content type', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ imported: 1 }), { status: 200 }));
    vi.stubGlobal('fetch', fetch);
    const file = new File(['address,city,state'], 'properties.csv');
    await propertyIntakeApi.commit(file, 'preview-binding');
    const [url, init] = fetch.mock.calls[0];
    expect(url).toMatch(/\/v1\/property-intake\/commit$/);
    expect(init.credentials).toBe('include');
    expect(init.headers.Authorization).toBe('Bearer synthetic-token');
    expect(init.headers['Content-Type']).toBeUndefined();
    expect(init.body).toBeInstanceOf(FormData);
    expect(init.body.get('file')).toBe(file);
    expect(init.body.get('preview_fingerprint')).toBe('preview-binding');
  });

  it('previews without sending a commit fingerprint and uses the dedicated list endpoint', async () => {
    const form = vi.spyOn(apiClient, 'postForm').mockResolvedValue({ rows: [] });
    const list = vi.spyOn(apiClient, 'get').mockResolvedValue({ items: [] });
    await propertyIntakeApi.preview(new File(['address,city,state'], 'properties.csv'));
    expect(form).toHaveBeenCalledWith('/property-intake/preview', expect.any(FormData));
    expect(form.mock.calls[0][1].has('preview_fingerprint')).toBe(false);
    await propertyIntakeApi.list(); expect(list).toHaveBeenCalledWith('/property-intake', { limit: 100, offset: 0 });
  });

  it('rejects a late multipart response after session rotation', async () => {
    let resolve!: (value: Response) => void;
    vi.stubGlobal('fetch', vi.fn().mockReturnValue(new Promise(done => { resolve = done; })));
    const body = new FormData(); body.append('file', new File(['a'], 'a.csv'));
    const request = new ApiClient('http://api.test').postForm('/property-intake/preview', body);
    const assertion = expect(request).rejects.toMatchObject({ status: 409 });
    setAccessToken('different-session');
    resolve(new Response(JSON.stringify({ rows: [] }), { status: 200 }));
    await assertion;
  });
});
