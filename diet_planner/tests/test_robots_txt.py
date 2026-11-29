"""/robots.txt must be served at the site root.

Crawlers only look at /robots.txt; Vite's `/static/` base put the old
public/robots.txt at /static/robots.txt, and the React catch-all 404'd the
root (found while wiring Google Search Console 2026-10-28).
"""
from django.test import TestCase, override_settings


class RobotsTxtTest(TestCase):
    def test_served_at_root_as_plain_text(self):
        resp = self.client.get('/robots.txt')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp['Content-Type'].startswith('text/plain'))

    def test_allows_crawling_and_points_at_sitemap(self):
        body = self.client.get('/robots.txt').content.decode()
        self.assertIn('User-agent: *', body)
        self.assertIn('Allow: /', body)
        self.assertIn('Sitemap: https://uvarto.eu/sitemap.xml', body)
        self.assertNotIn('Disallow: /\n', body)

    @override_settings(PUBLIC_SITE_URL='https://example.org/')
    def test_sitemap_host_follows_public_site_url(self):
        body = self.client.get('/robots.txt').content.decode()
        self.assertIn('Sitemap: https://example.org/sitemap.xml', body)

    @override_settings(PUBLIC_SITE_URL='https://example.org')
    def test_security_txt_canonical_follows_public_site_url(self):
        body = self.client.get('/.well-known/security.txt').content.decode()
        self.assertIn('Canonical: https://example.org/.well-known/security.txt', body)


class SiteDomainTest(TestCase):
    def test_default_site_is_the_public_domain(self):
        from django.contrib.sites.models import Site
        self.assertEqual(Site.objects.get(id=1).domain, 'uvarto.eu')
