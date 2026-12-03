// Umami visitor analytics loader. Runs only after the visitor accepts cookies,
// on the same consent flag as the Meta Pixel, and only when a website id is set.
// The tracker is cookieless and keeps no IP addresses (see docs/analytics/umami-setup-plan.md).
import { getConsent } from './analytics';

const WEBSITE_ID = import.meta.env.VITE_UMAMI_WEBSITE_ID as string | undefined;
const SCRIPT_URL = (import.meta.env.VITE_UMAMI_SCRIPT_URL as string | undefined)
  || 'https://stats.becomelocal.cz/script.js';

let loaded = false;

export function loadUmami(): void {
  if (loaded || !WEBSITE_ID || getConsent() !== true) return;
  loaded = true;
  const tag = document.createElement('script');
  tag.defer = true;
  tag.src = SCRIPT_URL;
  tag.setAttribute('data-website-id', WEBSITE_ID);
  document.head.appendChild(tag);
}
