"""SSR routes live at slash URLs (/recepty/, /recepty/<pk>/<slug>/). The SPA
catch-all matched the slashless form first, so APPEND_SLASH never fired and
/recepty was served the landing shell with canonical=/ (QA 2026-11-29). Header
and footer linked exactly that form."""
from django.test import TestCase


class TrailingSlashRedirectTest(TestCase):
    def test_recipe_index_without_slash_redirects(self):
        resp = self.client.get('/recepty')
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp['Location'], '/recepty/')

    def test_query_string_is_kept(self):
        resp = self.client.get('/recepty?page=2')
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp['Location'], '/recepty/?page=2')

    def test_recipe_detail_without_slash_redirects(self):
        resp = self.client.get('/recepty/12/peceny-losos')
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp['Location'], '/recepty/12/peceny-losos/')

    def test_non_get_keeps_its_method(self):
        resp = self.client.post('/api/discover', {'q': 'x'}, content_type='application/json')
        self.assertEqual(resp.status_code, 308)
        self.assertEqual(resp['Location'], '/api/discover/')

    def test_spa_only_routes_are_untouched(self):
        # /pricing has no slash route: the SPA serves it as before.
        resp = self.client.get('/pricing')
        self.assertNotEqual(resp.status_code, 301)

    def test_slash_form_is_not_redirected(self):
        resp = self.client.get('/recepty/')
        self.assertNotIn(resp.status_code, (301, 302))
