import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';

// Umami visitor analytics (becomeLocal's instance, website record "varto").
// The tracker loads only after the visitor accepts cookies, like the Meta Pixel.

async function freshModule(websiteId: string | undefined) {
  vi.resetModules();
  vi.stubEnv('VITE_UMAMI_WEBSITE_ID', websiteId ?? '');
  return import('./umami');
}

const scriptTags = () => document.querySelectorAll('script[data-website-id]');

describe('Umami tracker', () => {
  beforeEach(() => { localStorage.clear(); document.head.innerHTML = ''; });
  afterEach(() => { vi.unstubAllEnvs(); });

  it('adds no script without a stored consent decision', async () => {
    const { loadUmami } = await freshModule('a340d367-e011-4c83-96c9-9cc0d9774a07');
    loadUmami();
    expect(scriptTags()).toHaveLength(0);
  });

  it('adds no script when the visitor declined', async () => {
    localStorage.setItem('mkt_consent_v1', JSON.stringify({ consent: false, version: '1', ts: 0 }));
    const { loadUmami } = await freshModule('a340d367-e011-4c83-96c9-9cc0d9774a07');
    loadUmami();
    expect(scriptTags()).toHaveLength(0);
  });

  it('adds the tracker with the website id after consent', async () => {
    localStorage.setItem('mkt_consent_v1', JSON.stringify({ consent: true, version: '1', ts: 0 }));
    const { loadUmami } = await freshModule('a340d367-e011-4c83-96c9-9cc0d9774a07');
    loadUmami();
    const tag = scriptTags()[0] as HTMLScriptElement;
    expect(tag).toBeTruthy();
    expect(tag.getAttribute('data-website-id')).toBe('a340d367-e011-4c83-96c9-9cc0d9774a07');
    expect(tag.src).toBe('https://stats.becomelocal.cz/script.js');
  });

  it('loads only once', async () => {
    localStorage.setItem('mkt_consent_v1', JSON.stringify({ consent: true, version: '1', ts: 0 }));
    const { loadUmami } = await freshModule('a340d367-e011-4c83-96c9-9cc0d9774a07');
    loadUmami();
    loadUmami();
    expect(scriptTags()).toHaveLength(1);
  });

  it('does nothing when no website id is configured', async () => {
    localStorage.setItem('mkt_consent_v1', JSON.stringify({ consent: true, version: '1', ts: 0 }));
    const { loadUmami } = await freshModule(undefined);
    loadUmami();
    expect(scriptTags()).toHaveLength(0);
  });
});
