"""One public host for search engines and users.

- www.<public domain> 301s to the bare public domain (found 2026-10-29: www
  served the whole site with 200).
- Legacy hosts (eatalnicek.eu, www.eatalnicek.eu) 301 same-path to the public
  domain after the 2026-11 move to uvarto.eu, so old links and search rankings
  carry over.
- Machine callbacks that don't follow redirects (Stripe webhook, Slack
  interactions, Shopify) are served on any host.
"""
from django.test import TestCase, override_settings

HOSTS = ['uvarto.eu', 'www.uvarto.eu', 'eatalnicek.eu', 'www.eatalnicek.eu', 'testserver']


@override_settings(
    ALLOWED_HOSTS=HOSTS,
    PUBLIC_SITE_URL='https://uvarto.eu',
    LEGACY_SITE_HOSTS=['eatalnicek.eu', 'www.eatalnicek.eu'],
)
class HostRedirectTest(TestCase):
    def test_www_get_redirects_permanently_keeping_path_and_query(self):
        resp = self.client.get('/recepty/?page=2', HTTP_HOST='www.uvarto.eu')
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp['Location'], 'https://uvarto.eu/recepty/?page=2')

    def test_www_post_keeps_method(self):
        resp = self.client.post('/api/auth/login/', HTTP_HOST='www.uvarto.eu')
        self.assertEqual(resp.status_code, 308)
        self.assertEqual(resp['Location'], 'https://uvarto.eu/api/auth/login/')

    def test_legacy_domain_redirects_same_path(self):
        resp = self.client.get('/recepty/95/kulajda/?utm_source=fb', HTTP_HOST='eatalnicek.eu')
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp['Location'], 'https://uvarto.eu/recepty/95/kulajda/?utm_source=fb')

    def test_legacy_www_redirects_in_one_hop(self):
        resp = self.client.get('/cenik', HTTP_HOST='www.eatalnicek.eu')
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp['Location'], 'https://uvarto.eu/cenik')

    def test_legacy_host_match_ignores_case_and_port(self):
        resp = self.client.get('/', HTTP_HOST='EatAlnicek.eu:443')
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp['Location'], 'https://uvarto.eu/')

    def test_legacy_post_keeps_method(self):
        resp = self.client.post('/api/auth/login/', HTTP_HOST='eatalnicek.eu')
        self.assertEqual(resp.status_code, 308)
        self.assertEqual(resp['Location'], 'https://uvarto.eu/api/auth/login/')

    def test_stripe_webhook_is_served_on_legacy_host(self):
        # Stripe does not follow redirects; the endpoint may still point here.
        resp = self.client.post('/api/billing/webhook/', HTTP_HOST='eatalnicek.eu')
        self.assertNotIn(resp.status_code, (301, 308))

    def test_slack_interactions_are_served_on_legacy_host(self):
        resp = self.client.post('/api/social/slack/interact/', HTTP_HOST='eatalnicek.eu')
        self.assertNotIn(resp.status_code, (301, 308))

    def test_public_domain_is_served(self):
        resp = self.client.get('/robots.txt', HTTP_HOST='uvarto.eu')
        self.assertEqual(resp.status_code, 200)

    def test_other_hosts_untouched(self):
        # DO health checks and the dev box hit other hostnames
        resp = self.client.get('/robots.txt')
        self.assertEqual(resp.status_code, 200)
