"""Popular recipes for the signed-in home's first visit (owner choice 2026-11-30):
the no-LLM popularity ranking, never an AI call, never the search quota."""
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from diet_planner.models import CuratedRecipe


def _recipe(slug, name):
    return CuratedRecipe.objects.create(
        slug=slug, name_cs=name, meal_types=['dinner'], dish_role='main', base_servings=1,
        ingredients=[{'name': 'čočka', 'canonical': 'čočka', 'quantity': 100, 'unit': 'g'}],
        instructions=['x'], source_url='https://e.com', source_name='E',
        status=CuratedRecipe.Status.PUBLISHED, prep_time=5, cook_time=10)


@override_settings(TURNSTILE_SECRET_KEY='')
class PopularRecipesTest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        for i in range(8):
            _recipe(f'r{i}', f'Recept {i}')
        for target, kw in (('diet_planner.views_discover.active_deal_index', {'return_value': {}}),
                           ('diet_planner.services.prompt_facets._default_generate',
                            {'side_effect': AssertionError('real Gemini call')})):
            p = mock.patch(target, **kw)
            p.start()
            self.addCleanup(p.stop)

    def test_six_cards_without_an_llm_call(self):
        with mock.patch('diet_planner.views_discover.discover', wraps=__import__(
                'diet_planner.services.discover', fromlist=['discover']).discover) as d:
            resp = self.client.get('/api/discover/popular/')
        self.assertEqual(resp.status_code, 200)
        cards = resp.json()['data']['recipes']
        self.assertEqual(len(cards), 6)
        self.assertEqual(set(cards[0]) >= {'id', 'name', 'image_url', 'deals'}, True)
        self.assertEqual(d.call_args.kwargs.get('llm_allowed'), False)

    def test_does_not_trigger_the_robot_challenge(self):
        with mock.patch('diet_planner.views_discover.challenge_needed', return_value=True):
            resp = self.client.get('/api/discover/popular/')
        self.assertEqual(resp.status_code, 200)
